
from pydantic import BaseModel, Field
from typing import Literal


class UserConditions(BaseModel):
    date: str | None = Field(
        description="방문 날짜 YYYY-MM-DD. 없으면 null"
    )

    time: str | None = Field(
        description="방문 시간 HH:MM, 24시간 형식. 없으면 null"
    )

    place: str | None = Field(
        description="방문 장소 또는 지역. 없으면 null"
    )

    purpose: str | None = Field(
        description="방문 목적. 없으면 null"
    )

    style: str | None = Field(
        description="선호하는 의류 스타일. 없으면 null"
    )

    budget: int | None = Field(
        description="전체 코디 예산, 원 단위 정수. 없으면 null"
    )

    exclusions: list[str] = Field(
        description="제외할 의류, 색상, 소재 등 조건"
    )


ConditionName = Literal["date", "time", "place", "purpose", "style", "budget", "exclusions"]


class AnalyzedConditions(UserConditions):
    intent: Literal["outfit_request", "general_chat"] = Field(
        default="outfit_request",
        description="코디 추천 요청이면 outfit_request, 인사·일반 대화이면 general_chat"
    )
    reason: str = Field(description="요청에서 조건을 추출한 근거를 짧게 요약")
    requested_category: Literal["top", "bottom", "outfit"] | None = Field(
        default=None,
        description="추천받으려는 의류 범위. 이미 가진 옷이나 매치할 기준 옷은 제외. 생략하면 null",
    )
    styling_reference: str | None = Field(default=None, description="사용자가 매치 기준으로 지정한 기존 의류")


class FollowUpConditions(AnalyzedConditions):
    request_type: Literal["follow_up", "new_request"]
    changed_fields: list[ConditionName] = Field(
        description="후속 요청에서 사용자가 명시적으로 변경하거나 해제한 조건"
    )
    replace_outfit: bool = Field(
        description="이전 추천과 다른 코디를 명시적으로 요청했는지 여부"
    )


ToolName = Literal[
    "search_places",
    "get_weather",
    "search_products",
    "get_product_details"
]


class ToolPlan(BaseModel):
    tool_names: list[ToolName] = Field(
        description="실행해야 할 Tool 이름 목록"
    )

    reason: str = Field(
        description="Tool을 선택한 이유"
    )



class ProductSearchQueries(BaseModel):
    top_query: str = Field(
        description="상의 검색어. 의류 종류가 포함된 구체적인 한국어 검색어"
    )

    bottom_query: str = Field(
        description="하의 검색어. 의류 종류가 포함된 구체적인 한국어 검색어"
    )
    reason: str = Field(description="상·하의 검색어에 반영한 조건을 짧게 요약")
    styling_tip: str | None = Field(
        default=None,
        description="기준 의류가 있으면 요청한 품목과 매치하는 방법과 이유 한 문장, 없으면 null",
    )
