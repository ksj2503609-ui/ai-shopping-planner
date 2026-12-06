# AI 코디 플래너

사용자의 방문 일정과 코디 조건을 분석하고, 장소·날씨·쇼핑 정보를 활용해 상의와 하의를 추천하는 대화형 Agent 서비스입니다.

## 주요 기능

- 방문 날짜, 시각, 장소, 목적, 스타일, 예산, 제외 조건 분석
- 직전 대화를 기억하는 세션 기반 후속 대화
- LangGraph 기반 요청 분석, Tool 계획, 실행, 평가, 재계획, 응답 흐름
- 카카오 장소 검색과 기상청 날씨 조회
- 쇼핑 검색과 상품 상세·판매처 가격 비교
- 예산 초과 또는 제외 조건 충돌 시 최대 3회 재계획
- 추천 코디를 SQLite에 저장하고 일정 중복 확인
- 실행 단계, Tool 호출, 오류 로그 조회 및 삭제
- FastAPI API 문서와 웹 채팅 화면 제공

## 기술 스택

- Python 3.11
- FastAPI / Uvicorn
- LangGraph / LangChain / OpenAI 호환 API
- SQLite
- HTML5 / CSS3 / JavaScript
- 카카오 Local API
- 기상청 단기예보 조회 API
- SerpAPI

## 로컬 실행

프로젝트 루트에서 다음 명령을 실행합니다.

```bash
./venv/Scripts/python.exe -m pip install -r requirements.txt
./venv/Scripts/python.exe -m uvicorn server:app --host 127.0.0.1 --port 8000
```

실행 후 다음 주소를 사용합니다.

- 코디 플래너: http://127.0.0.1:8000/
- Swagger API 문서: http://127.0.0.1:8000/docs

대화는 `POST /api/chat`, 계획 관리는 `/api/plans`, 실행 로그는 `/api/logs`를 사용합니다.


## 환경 변수

프로젝트 루트의 `.env`에 다음 변수를 설정합니다.

```env
GMS_KEY=
KAKAO_REST_API_KEY=
KMA_API_KEY=
SERPAPI_KEY=
```

`GMS_KEY`는 대화 및 구조화 분석에 필수입니다. 나머지 키는 해당 장소, 날씨, 상품 Tool을 사용할 때 필요합니다.

- 카카오 개발자: https://developers.kakao.com/
- 기상청 공공데이터 API: https://www.data.go.kr/
- SerpAPI: https://serpapi.com/
- SSAFY GMS: https://gms.ssafy.io/web/

`.env`와 실제 API 키는 Git에 커밋하지 않습니다.

## 주요 API

- `POST /api/chat`: 대화 실행 및 코디 추천
- `POST /api/plans`: 추천 코디 저장
- `GET /api/plans`: 저장된 계획 목록
- `GET /api/plans/{plan_id}`: 계획 상세 조회
- `PATCH /api/plans/{plan_id}`: 계획 일정 수정
- `DELETE /api/plans/{plan_id}`: 계획 삭제
- `GET /api/logs`: 실행 세션 목록
- `GET /api/logs/{session_id}`: 세션 실행 로그 조회
- `DELETE /api/logs/{session_id}`: 세션 실행 로그 삭제

첫 대화 응답의 `session_id`는 후속 대화에 전달합니다. 추천을 저장하려면 최신 응답의 `session_id`와 `run_id`를 함께 전달합니다.

## 프로젝트 구조

```text
agent/       LangGraph 노드, 상태, 평가, 세션, 계획 저장, 실행 로그
tools/       장소, 날씨, 쇼핑 외부 API Tool
frontend/    HTML, CSS, JavaScript 웹 화면
tests/       자동화 테스트
server.py    FastAPI 서버와 REST 엔드포인트
api_models.py 요청 및 응답 Pydantic 모델
```

## 테스트

가상환경의 Python으로 전체 테스트를 실행합니다.

```bash
./venv/Scripts/python.exe -m unittest discover -v
```

실제 API를 호출하는 테스트는 필요한 API 키가 `.env`에 설정되어 있어야 합니다.

## 설계 및 검증 문서

- [Agent 설계 문서](Agent_설계_문서.md)
- [Tool 정의서](Tool_정의서.md)
- [API 명세서](API명세서.md)
- [대표 시나리오 검증 결과](대표_시나리오_검증결과.md)
- [실행 로그 샘플](실행_로그_샘플.json)
- [셀프체크리스트 최종본](셀프체크리스트_최종제출.xlsx)
- [외부 API 출처 및 이용 조건](외부_API_이용조건.md)
- [시연 영상](제출_증빙/시연영상/)
- [시연 스크린샷](제출_증빙/)

## 제출 제외 항목

다음 항목은 로컬 생성물이며 Git에 포함하지 않습니다.

- `.env`
- `venv/`
- `__pycache__/`
- `execution_logs.sqlite3`
- `outfit_plans.sqlite3`
