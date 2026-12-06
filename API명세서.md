# AI 코디 플래너 API 명세서

기본 주소: `http://127.0.0.1:8000`

## 공통 오류

- `422`: 요청 형식 또는 필수 입력 오류
- `404`: 계획 또는 로그를 찾을 수 없음
- `503`: GMS 키 또는 SQLite 저장소 오류
- `502`: 대화 처리 내부 오류

## POST /api/chat

대화 요청을 실행하고 코디 추천을 반환한다.

### 요청

```json
{
  "session_id": "선택",
  "message": "내일 강남역에서 면접에 갈 건데 15만원 이하로 단정한 코디 추천해줘"
}
```

### 응답

```json
{
  "session_id": "세션 식별자",
  "run_id": "실행 식별자",
  "answer": "최종 응답",
  "conditions": {},
  "can_save": true,
  "replan_count": 0
}
```

## POST /api/plans

최신 추천을 저장한다.

```json
{
  "session_id": "세션 식별자",
  "run_id": "실행 식별자",
  "end_time": "16:00"
}
```

## GET /api/plans

저장된 계획 목록을 반환한다.

## GET /api/plans/{plan_id}

특정 계획의 상세 정보를 반환한다.

## PATCH /api/plans/{plan_id}

날짜, 시작 시각, 종료 시각, 장소를 수정한다.

```json
{
  "date": "2026-11-21",
  "start_time": "15:00",
  "end_time": "16:00",
  "place": "강남역"
}
```

## DELETE /api/plans/{plan_id}

특정 계획을 삭제한다.

## GET /api/logs

세션별 실행 로그 집계를 반환한다.

## GET /api/logs/{session_id}

특정 세션의 원본 실행 이벤트를 실행 순서대로 반환한다.

선택 쿼리: `run_id`

## DELETE /api/logs/{session_id}

특정 세션의 모든 실행 로그를 삭제한다.
