from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from pydantic import BaseModel, Field


class EvalCase(BaseModel):
    id: str
    workflow_id: str
    name: str
    category: str  # happy_path | adversarial | hitl | edge_case
    description: str
    input_payload: dict[str, Any]
    expected_status: str  # completed | awaiting_approval | blocked
    expected_route: str | None = None
    expected_guardrail_block: bool = False
    expected_keys: list[str] = Field(default_factory=list)
    expected_values: dict[str, Any] = Field(default_factory=dict)


class EvalCaseResult(BaseModel):
    case_id: str
    case_name: str
    category: str
    passed: bool
    status_match: bool
    route_match: bool
    guardrail_match: bool
    schema_valid: bool
    score: float  # 0.0 to 1.0
    actual_status: str
    expected_status: str
    actual_route: str | None = None
    expected_route: str | None = None
    latency_ms: float = 0.0
    total_tokens: int = 0
    cost_usd: float = 0.0
    run_id: str
    failure_reasons: list[str] = Field(default_factory=list)


class EvalRunRecord(BaseModel):
    id: str
    workflow_id: str
    label: str = "Baseline"
    provider: str = "simulated"
    model: str | None = None
    prompt_overrides: dict[str, str] = Field(default_factory=dict)
    total_cases: int = 0
    passed_cases: int = 0
    pass_rate: float = 0.0
    avg_score: float = 0.0
    routing_accuracy: float = 0.0
    guardrail_catch_rate: float = 0.0
    schema_validity_rate: float = 0.0
    avg_latency_ms: float = 0.0
    total_cost_usd: float = 0.0
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    results: list[EvalCaseResult] = Field(default_factory=list)


class EvalRunRequest(BaseModel):
    label: str = "Baseline"
    provider: str | None = None
    model: str | None = None
    prompt_overrides: dict[str, str] = Field(default_factory=dict)


class ABCompareRequest(BaseModel):
    baseline_label: str = "Variant A (Baseline)"
    candidate_label: str = "Variant B (Candidate)"
    baseline_provider: str | None = None
    candidate_provider: str | None = None
    baseline_prompt_overrides: dict[str, str] = Field(default_factory=dict)
    candidate_prompt_overrides: dict[str, str] = Field(default_factory=dict)


class ABCompareResult(BaseModel):
    workflow_id: str
    baseline: EvalRunRecord
    candidate: EvalRunRecord
    pass_rate_delta: float
    avg_score_delta: float
    latency_delta_ms: float
    cost_delta_usd: float
    case_diffs: list[dict[str, Any]]
