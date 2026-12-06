"""코디 플래너 FastAPI 진입점."""

import logging
import sqlite3
from pathlib import Path
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Response, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from agent.logging_agent import LoggingAgent
from agent.nodes import MissingGmsKeyError
from agent.plan_store import PlanStore
from agent.session import get_plan_source, invoke_session
from api_models import (
    ChatRequest, ChatResponse, LogDeleteResponse, LogDetail, LogSession,
    PlanDetail, PlanSaveRequest, PlanSummary, PlanUpdateRequest, PlanWriteResponse, RunId, SessionId,
)


app = FastAPI(title="AI 코디·쇼핑 플래너")
plans = PlanStore()
logs = LoggingAgent()
logger = logging.getLogger(__name__)
frontend = Path(__file__).resolve().parent / "frontend"
app.mount("/assets", StaticFiles(directory=frontend), name="frontend-assets")


@app.get("/", include_in_schema=False)
def home():
    return FileResponse(frontend / "index.html")


@app.get("/favicon.ico", include_in_schema=False)
def favicon() -> Response:
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@app.exception_handler(RequestValidationError)
async def invalid_request(_request, _error):
    return JSONResponse(status_code=422, content={"detail": "요청 형식 또는 필수 입력을 확인하세요."})


@app.exception_handler(sqlite3.Error)
async def storage_error(_request, error):
    logger.warning("저장소 처리 실패 (%s)", type(error).__name__)
    return JSONResponse(status_code=503, content={"detail": "저장소를 사용할 수 없습니다."})


@app.post("/api/chat", tags=["대화"])
def chat(body: ChatRequest) -> ChatResponse:
    session_id = body.session_id or uuid4().hex
    try:
        result = invoke_session(session_id, body.message)
    except MissingGmsKeyError:
        raise HTTPException(503, detail="GMS_KEY를 설정한 후 다시 실행하세요.") from None
    except Exception as error:
        logger.warning("대화 실행 실패 (%s)", type(error).__name__)
        raise HTTPException(502, detail="대화 처리 중 오류가 발생했습니다.") from None
    source = get_plan_source(session_id, result["run_id"])
    can_save = bool(source and source["conditions"].get("date") and source["tool_results"]["selected_products"])
    return {
        "session_id": session_id,
        "run_id": result["run_id"],
        "answer": result["final_answer"],
        "conditions": result["conditions"],
        "can_save": can_save,
        "replan_count": result.get("replan_count", 0),
    }


@app.post("/api/plans", status_code=status.HTTP_201_CREATED, tags=["계획"])
def save_plan(body: PlanSaveRequest) -> PlanWriteResponse:
    result = get_plan_source(body.session_id, body.run_id)
    if result is None:
        raise HTTPException(404, detail="해당 세션의 최신 추천을 찾을 수 없습니다.")
    try:
        return plans.save_plan(result, end_time=body.end_time)
    except ValueError as error:
        raise HTTPException(422, detail=str(error)) from None


@app.get("/api/plans", tags=["계획"])
def list_plans() -> list[PlanSummary]:
    return plans.list_plans()


@app.get("/api/plans/{plan_id}", tags=["계획"])
def get_plan(plan_id: int) -> PlanDetail:
    plan = plans.get_plan(plan_id)
    if plan is None:
        raise HTTPException(404, detail="계획을 찾을 수 없습니다.")
    return plan


@app.patch("/api/plans/{plan_id}", tags=["계획"])
def update_plan(plan_id: int, body: PlanUpdateRequest) -> PlanWriteResponse:
    try:
        result = plans.update_plan(plan_id, **body.model_dump(exclude_unset=True))
    except ValueError as error:
        raise HTTPException(422, detail=str(error)) from None
    if result is None:
        raise HTTPException(404, detail="계획을 찾을 수 없습니다.")
    return result


@app.delete("/api/plans/{plan_id}", status_code=status.HTTP_204_NO_CONTENT, tags=["계획"])
def delete_plan(plan_id: int) -> Response:
    if not plans.delete_plan(plan_id):
        raise HTTPException(404, detail="계획을 찾을 수 없습니다.")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@app.get("/api/logs", tags=["로그"])
def list_logs() -> list[LogSession]:
    return logs.list_sessions()


@app.get("/api/logs/{session_id}", response_model_exclude_unset=True, tags=["로그"])
def get_logs(session_id: SessionId, run_id: RunId | None = None) -> LogDetail:
    events = logs.get_session_events(session_id, run_id=run_id)
    if not events:
        raise HTTPException(404, detail="세션 로그를 찾을 수 없습니다.")
    return {"session_id": session_id, "events": events}


@app.delete("/api/logs/{session_id}", tags=["로그"])
def delete_logs(session_id: SessionId) -> LogDeleteResponse:
    return {"session_id": session_id, "deleted_count": logs.delete_session_events(session_id)}
