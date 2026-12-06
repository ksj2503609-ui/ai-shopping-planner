# AI 코디 플래너 Agent 설계 문서

## 1. 목적

사용자가 방문 일정과 코디 조건을 자연어로 입력하면, 다음 순서로 추천과 계획 저장을 수행한다.

1. 요청 조건 분석
2. 필요한 Tool 계획
3. 장소·날씨·쇼핑 Tool 실행
4. 예산·제외 조건 평가
5. 필요 시 상품 대안 재계획
6. 최종 응답 생성

## 2. LangGraph 구성

전체 그래프는 `agent/graph.py`의 `build_graph()`로 구성한다.

```mermaid
flowchart TD
    START --> analyze
    analyze --> plan
    plan --> execute
    execute --> evaluate
    evaluate -->|replace_category 존재| replan
    evaluate -->|replace_category 없음| respond
    replan --> evaluate
    respond --> END
```

### 노드 목록

| 노드 | 담당 코드 | 역할 |
|---|---|---|
| analyze | `agent/nodes.py::analyze_node` | 날짜, 시각, 장소, 목적, 스타일, 예산, 제외 조건 추출 |
| plan | `agent/nodes.py::plan_node` | 필요한 Tool과 실행 순서 결정 |
| execute | `agent/nodes.py::execute_node` | 장소, 날씨, 상품 Tool 실행 |
| evaluate | `agent/nodes.py::evaluate_node` | 예산, 날씨, 스타일, 목적, 제외 조건 평가 |
| replan | `agent/nodes.py::replan_node` | 실패한 카테고리의 대안 상품 재검색 |
| respond | `agent/nodes.py::respond_node` | 확인한 조건과 후보를 한국어로 응답 |

각 노드는 `agent/events.py::instrument_node`로 감싸서 시작·종료 이벤트와 소요 시간을 발행한다.

## 3. 상태

`AgentState`는 `agent/state.py`에 정의한다.

주요 상태 필드:

- `user_input`: 현재 사용자 요청
- `session_id`, `run_id`: 세션과 실행 식별자
- `previous_turn`: 직전 대화 요약
- `intent`: `outfit_request` 또는 `general_chat`
- `conditions`: 추출한 방문 조건
- `requested_categories`: 추천 품목 카테고리
- `tool_plan`: 실행할 Tool 이름 순서
- `tool_results`: 장소, 날씨, 상품 검색 결과
- `evaluation`: 조건 충족 판단 결과
- `replan`: 재계획 카테고리 또는 중단 사유
- `replan_count`: 재계획 횟수
- `final_answer`: 최종 사용자 응답
- `execution_history`: 실행 노드 순서

## 4. 요청 분석 규칙

`analyze_node`는 LLM 구조화 출력으로 다음 정보를 추출한다.

- 사용자가 명시하지 않은 값은 추측하거나 임의로 채우지 않는다.
- 상대 날짜는 한국 기준 오늘 날짜를 기준으로 계산한다.
- 날짜는 `YYYY-MM-DD`, 시각은 `HH:MM` 형식이다.
- 장소는 검색 가능한 지역명 또는 장소명으로 정리한다.
- `카페`, `식당`, `면접` 같은 방문 목적은 장소가 아니라 `purpose`로 분리한다.
- 일반 대화는 `general_chat`, 코디 요청은 `outfit_request`로 분류한다.

후속 대화에서는 직전 조건을 기본값으로 사용하고 사용자가 명시적으로 바꾼 필드만 갱신한다.

## 5. Tool 계획 규칙

`plan_node`는 코디 요청이 아니면 빈 Tool 목록을 반환한다.

코디 요청에서는 다음 규칙을 적용한다.

- 장소가 있으면 `search_places`
- 날짜, 시각, 장소가 모두 있으면 `get_weather`
- 코디 추천에는 `search_products` 필수
- 상품 상세 조회에는 `get_product_details` 필수
- 실제 실행 순서는 장소 검색, 날씨 조회, 상품 검색, 상품 상세 조회 순이다.

일반 대화는 Tool을 호출하지 않고 분석, 계획, 실행 종료, 평가, 응답 순으로 처리한다.

## 6. 평가와 재계획

`evaluate_node`는 다음 항목을 판단한다.

- 예산: 배송비 포함 총액 또는 상품가 기준
- 날씨: 예보 확보 여부와 의류 속성 확인 여부
- 스타일 및 목적: 상품 정보만으로 판단 가능한지 여부
- 제외 조건: 상품명 기반 제외 표현 일치 여부

재계획 조건:

- 제외 조건 충돌
- 요청 카테고리 누락
- 예산 초과 또는 가격 미확인

재계획 상한은 `MAX_REPLANS = 3`이다.
상한 도달 시 대안 탐색을 중단하고 사유를 응답한다.

재계획 시 장소와 날씨 등 이미 확보한 결과는 다시 호출하지 않고 재사용한다.

## 7. 로깅과 세션

- `agent/events.py`가 단계와 Tool 이벤트를 발행한다.
- `agent/logging_agent.py`가 세션별 SQLite 로그에 원본 이벤트를 저장한다.
- `agent/session.py`가 `InMemoryStore`에 직전 대화와 최근 계획 출처를 세션별로 저장한다.
- `invoke_session()`은 같은 세션의 읽기·실행·저장이 동시에 실행되지 않도록 세션 단위 락을 사용한다.

## 8. 외부 인터페이스

FastAPI 진입점은 `server.py`이다.

- 대화: `POST /api/chat`
- 계획 저장·조회·수정·삭제: `/api/plans`
- 실행 로그 조회·삭제: `/api/logs`
