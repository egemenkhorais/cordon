from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any
from pydantic import BaseModel, Field


class RunStatus(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    AWAITING_APPROVAL = "awaiting_approval"
    COMPLETED = "completed"
    BLOCKED = "blocked"
    FAILED = "failed"
    REJECTED = "rejected"


class SpanStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    RETRIED = "retried"
    AWAITING_APPROVAL = "awaiting_approval"
    BLOCKED = "blocked"
    SKIPPED = "skipped"
    FAILED = "failed"


class GuardrailResult(BaseModel):
    check_name: str
    passed: bool
    severity: str = "info"  # info | warning | critical
    message: str
    details: dict[str, Any] = Field(default_factory=dict)


class SpanRecord(BaseModel):
    id: str
    run_id: str
    node_id: str
    node_label: str
    node_type: str
    status: SpanStatus = SpanStatus.PENDING
    attempt: int = 1
    provider: str | None = None
    model: str | None = None
    started_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    ended_at: str | None = None
    latency_ms: float = 0.0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost_usd: float = 0.0
    rendered_prompt: str | None = None
    input_snapshot: dict[str, Any] = Field(default_factory=dict)
    output: dict[str, Any] = Field(default_factory=dict)
    guardrails: list[GuardrailResult] = Field(default_factory=list)
    audit_hash: str | None = None
    prev_hash: str | None = None
    consensus: dict[str, Any] | None = None
    error: str | None = None


class ApprovalRequest(BaseModel):
    id: str
    run_id: str
    workflow_id: str
    workflow_name: str
    node_id: str
    node_label: str
    title: str
    instructions: str
    proposed_action: dict[str, Any] = Field(default_factory=dict)
    context_summary: dict[str, Any] = Field(default_factory=dict)
    status: str = "pending"  # pending | approved | rejected
    reviewer_note: str = ""
    override_payload: dict[str, Any] | None = None
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    resolved_at: str | None = None


class RunRecord(BaseModel):
    id: str
    workflow_id: str
    workflow_name: str
    workflow_version: str = "1.0.0"
    status: RunStatus = RunStatus.QUEUED
    provider: str = "simulated"
    model: str | None = None
    parent_run_id: str | None = None
    replayed_from_node: str | None = None
    input_payload: dict[str, Any] = Field(default_factory=dict)
    state: dict[str, Any] = Field(default_factory=dict)
    final_output: dict[str, Any] = Field(default_factory=dict)
    active_node_ids: list[str] = Field(default_factory=list)
    total_tokens: int = 0
    total_cost_usd: float = 0.0
    total_latency_ms: float = 0.0
    guardrail_triggers: int = 0
    error: str | None = None
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    updated_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    spans: list[SpanRecord] = Field(default_factory=list)


class RunCreateRequest(BaseModel):
    input_payload: dict[str, Any]
    provider: str | None = None
    model: str | None = None
    inject_fault: str | None = None  # None | "schema_error" | "transient_timeout"
    enable_consensus: bool = False
    prompt_overrides: dict[str, str] = Field(default_factory=dict)


class ApprovalDecisionRequest(BaseModel):
    decision: str  # "approved" | "rejected"
    reviewer_note: str = ""
    override_payload: dict[str, Any] | None = None


class ReplayRunRequest(BaseModel):
    from_node_id: str
    prompt_override: str | None = None
    provider: str | None = None
    model: str | None = None
    input_patch: dict[str, Any] | None = None
