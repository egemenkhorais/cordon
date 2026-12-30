from __future__ import annotations

import json
from pathlib import Path
from typing import Any
import aiosqlite

from app.config import settings
from app.models import (
    ApprovalRequest,
    EvalRunRecord,
    RunRecord,
    SpanRecord,
    WorkflowDef,
)


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS workflows (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    category TEXT NOT NULL,
    version TEXT NOT NULL,
    data_json TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS runs (
    id TEXT PRIMARY KEY,
    workflow_id TEXT NOT NULL,
    status TEXT NOT NULL,
    provider TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    data_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS spans (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    node_id TEXT NOT NULL,
    started_at TEXT NOT NULL,
    data_json TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_spans_run_id ON spans(run_id);

CREATE TABLE IF NOT EXISTS checkpoints (
    run_id TEXT NOT NULL,
    node_id TEXT NOT NULL,
    state_json TEXT NOT NULL,
    completed_nodes_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (run_id, node_id)
);

CREATE TABLE IF NOT EXISTS approvals (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    workflow_id TEXT NOT NULL,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    data_json TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_approvals_status ON approvals(status);

CREATE TABLE IF NOT EXISTS eval_runs (
    id TEXT PRIMARY KEY,
    workflow_id TEXT NOT NULL,
    created_at TEXT NOT NULL,
    data_json TEXT NOT NULL
);
"""


class Database:
    def __init__(self, db_path: str | None = None) -> None:
        self.db_path = db_path or settings.cordon_db_path

    def _ensure_parent_dir(self) -> None:
        if self.db_path != ":memory:":
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)

    async def init(self) -> None:
        self._ensure_parent_dir()
        async with aiosqlite.connect(self.db_path) as conn:
            await conn.execute("PRAGMA journal_mode=WAL;")
            await conn.executescript(SCHEMA_SQL)
            await conn.commit()

    # ---------- Workflows ----------
    async def save_workflow(self, workflow: WorkflowDef) -> None:
        async with aiosqlite.connect(self.db_path) as conn:
            await conn.execute(
                """
                INSERT INTO workflows (id, name, category, version, data_json, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    name=excluded.name,
                    category=excluded.category,
                    version=excluded.version,
                    data_json=excluded.data_json,
                    updated_at=excluded.updated_at
                """,
                (
                    workflow.id,
                    workflow.name,
                    workflow.category,
                    workflow.version,
                    workflow.model_dump_json(),
                    workflow.updated_at,
                ),
            )
            await conn.commit()

    async def list_workflows(self) -> list[WorkflowDef]:
        async with aiosqlite.connect(self.db_path) as conn:
            cursor = await conn.execute(
                "SELECT data_json FROM workflows ORDER BY name ASC"
            )
            rows = await cursor.fetchall()
            return [WorkflowDef.model_validate_json(r[0]) for r in rows]

    async def get_workflow(self, workflow_id: str) -> WorkflowDef | None:
        async with aiosqlite.connect(self.db_path) as conn:
            cursor = await conn.execute(
                "SELECT data_json FROM workflows WHERE id = ?", (workflow_id,)
            )
            row = await cursor.fetchone()
            return WorkflowDef.model_validate_json(row[0]) if row else None

    async def delete_workflow(self, workflow_id: str) -> bool:
        async with aiosqlite.connect(self.db_path) as conn:
            cursor = await conn.execute(
                "DELETE FROM workflows WHERE id = ?", (workflow_id,)
            )
            await conn.commit()
            return cursor.rowcount > 0

    # ---------- Runs & Spans ----------
    async def save_run(self, run: RunRecord) -> None:
        payload = run.model_copy(update={"spans": []}).model_dump_json()
        async with aiosqlite.connect(self.db_path) as conn:
            await conn.execute(
                """
                INSERT INTO runs (id, workflow_id, status, provider, created_at, updated_at, data_json)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    status=excluded.status,
                    provider=excluded.provider,
                    updated_at=excluded.updated_at,
                    data_json=excluded.data_json
                """,
                (
                    run.id,
                    run.workflow_id,
                    run.status.value,
                    run.provider,
                    run.created_at,
                    run.updated_at,
                    payload,
                ),
            )
            await conn.commit()

    async def save_span(self, span: SpanRecord) -> None:
        async with aiosqlite.connect(self.db_path) as conn:
            await conn.execute(
                """
                INSERT INTO spans (id, run_id, node_id, started_at, data_json)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    data_json=excluded.data_json
                """,
                (
                    span.id,
                    span.run_id,
                    span.node_id,
                    span.started_at,
                    span.model_dump_json(),
                ),
            )
            await conn.commit()

    async def get_run(self, run_id: str) -> RunRecord | None:
        async with aiosqlite.connect(self.db_path) as conn:
            cursor = await conn.execute(
                "SELECT data_json FROM runs WHERE id = ?", (run_id,)
            )
            row = await cursor.fetchone()
            if not row:
                return None
            run = RunRecord.model_validate_json(row[0])
            span_cursor = await conn.execute(
                "SELECT data_json FROM spans WHERE run_id = ? ORDER BY started_at ASC",
                (run_id,),
            )
            span_rows = await span_cursor.fetchall()
            run.spans = [SpanRecord.model_validate_json(s[0]) for s in span_rows]
            return run

    async def list_runs(
        self, workflow_id: str | None = None, limit: int = 50
    ) -> list[RunRecord]:
        async with aiosqlite.connect(self.db_path) as conn:
            if workflow_id:
                cursor = await conn.execute(
                    "SELECT data_json FROM runs WHERE workflow_id = ? ORDER BY created_at DESC LIMIT ?",
                    (workflow_id, limit),
                )
            else:
                cursor = await conn.execute(
                    "SELECT data_json FROM runs ORDER BY created_at DESC LIMIT ?",
                    (limit,),
                )
            rows = await cursor.fetchall()
            runs: list[RunRecord] = []
            for r in rows:
                run = RunRecord.model_validate_json(r[0])
                span_cursor = await conn.execute(
                    "SELECT data_json FROM spans WHERE run_id = ? ORDER BY started_at ASC",
                    (run.id,),
                )
                srows = await span_cursor.fetchall()
                run.spans = [SpanRecord.model_validate_json(s[0]) for s in srows]
                runs.append(run)
            return runs

    # ---------- Checkpoints (HITL & Time-Travel Replay) ----------
    async def save_checkpoint(
        self,
        run_id: str,
        node_id: str,
        state: dict[str, Any],
        completed_nodes: list[str],
        created_at: str,
    ) -> None:
        async with aiosqlite.connect(self.db_path) as conn:
            await conn.execute(
                """
                INSERT INTO checkpoints (run_id, node_id, state_json, completed_nodes_json, created_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(run_id, node_id) DO UPDATE SET
                    state_json=excluded.state_json,
                    completed_nodes_json=excluded.completed_nodes_json,
                    created_at=excluded.created_at
                """,
                (
                    run_id,
                    node_id,
                    json.dumps(state),
                    json.dumps(completed_nodes),
                    created_at,
                ),
            )
            await conn.commit()

    async def get_checkpoint(
        self, run_id: str, node_id: str
    ) -> dict[str, Any] | None:
        async with aiosqlite.connect(self.db_path) as conn:
            cursor = await conn.execute(
                "SELECT state_json, completed_nodes_json, created_at FROM checkpoints WHERE run_id = ? AND node_id = ?",
                (run_id, node_id),
            )
            row = await cursor.fetchone()
            if not row:
                return None
            return {
                "state": json.loads(row[0]),
                "completed_nodes": json.loads(row[1]),
                "created_at": row[2],
            }

    # ---------- Approvals (HITL) ----------
    async def save_approval(self, approval: ApprovalRequest) -> None:
        async with aiosqlite.connect(self.db_path) as conn:
            await conn.execute(
                """
                INSERT INTO approvals (id, run_id, workflow_id, status, created_at, data_json)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    status=excluded.status,
                    data_json=excluded.data_json
                """,
                (
                    approval.id,
                    approval.run_id,
                    approval.workflow_id,
                    approval.status,
                    approval.created_at,
                    approval.model_dump_json(),
                ),
            )
            await conn.commit()

    async def get_approval(self, approval_id: str) -> ApprovalRequest | None:
        async with aiosqlite.connect(self.db_path) as conn:
            cursor = await conn.execute(
                "SELECT data_json FROM approvals WHERE id = ?", (approval_id,)
            )
            row = await cursor.fetchone()
            return ApprovalRequest.model_validate_json(row[0]) if row else None

    async def list_approvals(self, status: str | None = None) -> list[ApprovalRequest]:
        async with aiosqlite.connect(self.db_path) as conn:
            if status:
                cursor = await conn.execute(
                    "SELECT data_json FROM approvals WHERE status = ? ORDER BY created_at DESC",
                    (status,),
                )
            else:
                cursor = await conn.execute(
                    "SELECT data_json FROM approvals ORDER BY created_at DESC"
                )
            rows = await cursor.fetchall()
            return [ApprovalRequest.model_validate_json(r[0]) for r in rows]

    # ---------- Evals ----------
    async def save_eval_run(self, eval_run: EvalRunRecord) -> None:
        async with aiosqlite.connect(self.db_path) as conn:
            await conn.execute(
                """
                INSERT INTO eval_runs (id, workflow_id, created_at, data_json)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    data_json=excluded.data_json
                """,
                (
                    eval_run.id,
                    eval_run.workflow_id,
                    eval_run.created_at,
                    eval_run.model_dump_json(),
                ),
            )
            await conn.commit()

    async def list_eval_runs(self, workflow_id: str | None = None) -> list[EvalRunRecord]:
        async with aiosqlite.connect(self.db_path) as conn:
            if workflow_id:
                cursor = await conn.execute(
                    "SELECT data_json FROM eval_runs WHERE workflow_id = ? ORDER BY created_at DESC LIMIT 30",
                    (workflow_id,),
                )
            else:
                cursor = await conn.execute(
                    "SELECT data_json FROM eval_runs ORDER BY created_at DESC LIMIT 30"
                )
            rows = await cursor.fetchall()
            return [EvalRunRecord.model_validate_json(r[0]) for r in rows]


db = Database()
