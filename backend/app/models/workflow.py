from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any
from pydantic import BaseModel, Field


class NodeType(str, Enum):
    TRIGGER = "trigger"
    GUARDRAIL = "guardrail"
    LLM_AGENT = "llm_agent"
    TOOL = "tool"
    ROUTER = "router"
    HUMAN_APPROVAL = "human_approval"
    OUTPUT = "output"


class NodePosition(BaseModel):
    x: float = 0.0
    y: float = 0.0


class NodeConfig(BaseModel):
    # LLM Agent settings
    system_prompt: str = ""
    user_prompt_template: str = ""
    provider: str | None = None
    model: str | None = None
    temperature: float = 0.1
    output_schema: dict[str, Any] | None = None
    agent_task: str | None = None  # semantic hint for simulated provider & structured extraction

    # Tool settings
    tool_name: str | None = None
    tool_params: dict[str, Any] = Field(default_factory=dict)

    # Guardrail settings
    guardrail_checks: list[str] = Field(default_factory=list)
    max_amount: float | None = None
    min_confidence: float | None = None
    redact_pii: bool = True
    block_on_injection: bool = True

    # Human-in-the-loop settings
    approval_title: str = "Human Review Required"
    approval_instructions: str = "Review the agent's proposed action and approve or reject."

    # Execution policies
    max_retries: int = 2
    retry_backoff_ms: int = 150
    timeout_ms: int = 15000


class NodeDef(BaseModel):
    id: str
    label: str
    type: NodeType
    description: str = ""
    position: NodePosition = Field(default_factory=NodePosition)
    config: NodeConfig = Field(default_factory=NodeConfig)


class EdgeDef(BaseModel):
    id: str
    source: str
    target: str
    label: str = ""
    condition: str | None = None  # Safe expression e.g. "decision.route == 'auto_refund'"


class SampleScenario(BaseModel):
    id: str
    name: str
    description: str
    tag: str = "happy_path"  # happy_path | hitl | adversarial | edge_case
    payload: dict[str, Any]


class WorkflowDef(BaseModel):
    id: str
    name: str
    description: str
    category: str = "Operations"
    version: str = "1.0.0"
    nodes: list[NodeDef]
    edges: list[EdgeDef]
    sample_scenarios: list[SampleScenario] = Field(default_factory=list)
    updated_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class WorkflowUpdateRequest(BaseModel):
    name: str | None = None
    description: str | None = None
    version: str | None = None
    nodes: list[NodeDef] | None = None
    edges: list[EdgeDef] | None = None
