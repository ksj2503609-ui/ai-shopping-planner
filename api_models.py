"""FastAPI 요청·응답의 공개 형식."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, StringConstraints

from agent.schemas import UserConditions


SessionId = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128, pattern=r"^[A-Za-z0-9_-]+$")]
RunId = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{32}$")]


class RequestModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ChatRequest(RequestModel):
    session_id: SessionId | None = None
    message: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]


class ChatResponse(BaseModel):
    session_id: SessionId
    run_id: RunId
    answer: str
    conditions: UserConditions
    can_save: bool
    replan_count: int


class PlanSaveRequest(RequestModel):
    session_id: SessionId
    run_id: RunId
    end_time: str | None = None


class PlanUpdateRequest(RequestModel):
    date: str | None = None
    start_time: str | None = None
    end_time: str | None = None
    place: str | None = None


class ProductSummary(BaseModel):
    title: str
    product_id: str | None
    product_url: str | None
    comparison_basis: str | None
    seller: str | None
    price: float | None
    total: float | None
    seller_url: str | None


class PlanSummary(BaseModel):
    id: int
    date: str
    start_time: str | None
    end_time: str | None
    place: str | None
    created_at: str
    product_titles: dict[str, str]


class PlanDetail(PlanSummary):
    products: dict[str, ProductSummary]
    purpose: str | None
    style: str | None
    budget: int | None
    exclusions: list[str]
    answer: str | None
    run_id: str | None


class PlanWriteResponse(BaseModel):
    plan: PlanDetail
    overlaps: list[PlanSummary]


class LogSession(BaseModel):
    session_id: str
    run_count: int
    event_count: int
    first_event_at: str
    last_event_at: str


class ExecutionEvent(BaseModel):
    type: Literal["stage.started", "stage.finished", "tool.requested", "tool.responded", "llm.decision"]
    timestamp: str
    run_id: str
    session_id: str
    stage: str
    ok: bool | None = None
    error_code: str | None = None
    duration_ms: float | None = None
    tool: str | None = None
    call_id: str | None = None
    inputs: dict[str, str | int | None] | None = None
    summary: dict[str, bool | int | float] | None = None
    decision: str | None = None
    reason: str | None = None
    request_type: str | None = None
    changed_fields: list[str] | None = None
    extracted_fields: list[str] | None = None
    tools: list[str] | None = None
    top_query: str | None = None
    bottom_query: str | None = None


class LogDetail(BaseModel):
    session_id: str
    events: list[ExecutionEvent]


class LogDeleteResponse(BaseModel):
    session_id: str
    deleted_count: int
