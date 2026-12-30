from __future__ import annotations

import pytest
import pytest_asyncio

from app.seeds import build_seed_workflows
from app.storage import Database, db as global_db


@pytest_asyncio.fixture
async def test_db(tmp_path):
    db_file = str(tmp_path / "test_cordon.db")
    database = Database(db_path=db_file)
    await database.init()
    for wf in build_seed_workflows():
        await database.save_workflow(wf)
    return database


@pytest_asyncio.fixture
async def api_db(tmp_path, monkeypatch):
    db_file = str(tmp_path / "api_cordon.db")
    monkeypatch.setattr(global_db, "db_path", db_file)
    await global_db.init()
    for wf in build_seed_workflows():
        await global_db.save_workflow(wf)
    return global_db
