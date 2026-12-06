# AI 코디 플래너 Tool 정의서

## 공통 응답 형식

Tool은 성공 또는 실패를 다음 구조로 반환한다.

```json
{"ok": true, "data": {}}
```

```json
{"ok": false, "error": {"code": "오류코드", "message": "사용자 안내 메시지"}}
```

Tool 내부 예외는 외부 Agent 흐름으로 직접 전파하지 않고 실패 응답으로 변환한다.

## 1. search_places

구현 위치: `tools/location.py::search_places`

외부 API: 카카오 로컬 키워드 검색
환경 변수: `KAKAO_REST_API_KEY`

### 입력

| 이름 | 형식 | 필수 | 설명 |
|---|---|---|---|
| query | string | 예 | 장소명, 주소 또는 지역명 |
| limit | integer | 아니오 | 1~15, 기본값 10 |
| page | integer | 아니오 | 1~45, 기본값 1 |

### 성공 출력

```json
{
  "ok": true,
  "data": {
    "query": "성수동",
    "count": 5,
    "places": [{
      "place_id": "문자열",
      "name": "장소명",
      "category": "카테고리",
      "address": "주소",
      "latitude": 37.5,
      "longitude": 127.0,
      "place_url": "카카오맵 링크"
    }]
  }
}
```

### 주요 실패 코드

- `INVALID_INPUT`: 입력 형식 오류
- `MISSING_API_KEY`: 키 누락
- `API_TIMEOUT`: 응답 시간 초과
- `API_AUTH_ERROR`: 인증 또는 권한 오류
- `NO_RESULT`: 검색 결과 없음
- `API_ERROR`: 연결 또는 응답 해석 오류

## 2. get_weather

구현 위치: `tools/weather.py::get_weather`

외부 API: 기상청 단기예보 조회
환경 변수: `KMA_API_KEY`

### 입력

| 이름 | 형식 | 필수 | 설명 |
|---|---|---|---|
| date | string | 예 | `YYYY-MM-DD` |
| time | string | 예 | `HH:00` 정시 |
| location | string | 예 | 표시용 지역명 |
| nx | integer | 예 | 기상청 격자 X |
| ny | integer | 예 | 기상청 격자 Y |

### 성공 출력

```json
{
  "ok": true,
  "data": {
    "date": "2026-11-21",
    "time": "15:00",
    "location": "성수동",
    "temperature_c": 2,
    "precipitation_probability_pct": 0,
    "wind_speed_mps": 3.6,
    "forecast_issued_at": "발표 시각",
    "forecast_source": "기상청 단기예보"
  }
}
```

### 주요 실패 코드

- `INVALID_INPUT`: 날짜, 시각 또는 격자 좌표 오류
- `MISSING_API_KEY`: 키 누락
- `API_TIMEOUT`: 응답 시간 초과
- `FORECAST_UNAVAILABLE`: 요청 시각 예보 없음
- `NO_RESULT`: 예보 항목 없음
- `API_ERROR`: 연결 또는 응답 해석 오류

## 3. search_products

구현 위치: `tools/shopping.py::search_products`

외부 API: SerpAPI Google Shopping
환경 변수: `SERPAPI_KEY`

### 입력

| 이름 | 형식 | 필수 | 설명 |
|---|---|---|---|
| query | string | 예 | 의류 검색어 |
| max_price | integer | 아니오 | 표시 상품가 상한 |
| limit | integer | 아니오 | 1~40, 기본값 10 |

### 성공 출력

```json
{
  "ok": true,
  "data": {
    "query": "셔츠",
    "count": 10,
    "price_basis": "상품가(배송비 미포함)",
    "products": [{
      "product_id": "숫자 문자열",
      "title": "상품명",
      "price": 30000,
      "seller": "판매처",
      "product_url": "상품 링크"
    }]
  }
}
```

### 주요 실패 코드

- `INVALID_INPUT`: 검색어 또는 파라미터 오류
- `MISSING_API_KEY`: 키 누락
- `API_TIMEOUT`: 응답 시간 초과
- `RATE_LIMIT`: 호출 속도 또는 무료 크레딧 한도 초과
- `AUTH_ERROR`: 인증 또는 권한 오류
- `NO_RESULT`: 조건에 맞는 상품 없음
- `API_RESPONSE_ERROR`: API 응답 오류

## 4. get_product_details

구현 위치: `tools/shopping.py::get_product_details`

외부 API: SerpAPI Google Product
환경 변수: `SERPAPI_KEY`

### 입력

| 이름 | 형식 | 필수 | 설명 |
|---|---|---|---|
| product_id | 숫자 문자열 | 예 | 상품 검색 결과의 식별자 |

### 성공 출력

```json
{
  "ok": true,
  "data": {
    "product_id": "숫자 문자열",
    "title": "상품명",
    "store_count": 2,
    "comparison_possible": true,
    "comparison_basis": "총액",
    "cheapest_store": {
      "seller": "판매처",
      "total": 35000,
      "url": "판매처 링크"
    }
  }
}
```

### 주요 실패 코드

- `INVALID_INPUT`: 숫자 형식의 product_id가 없음
- `MISSING_API_KEY`: 키 누락
- `NO_PRODUCT_DETAIL`: 상세정보를 조회할 수 없음
- `API_TIMEOUT`: 응답 시간 초과
- `RATE_LIMIT`: 호출 속도 또는 무료 크레딧 한도 초과
- `AUTH_ERROR`: 인증 또는 권한 오류
- `API_ERROR`: 연결 또는 응답 해석 오류

## Tool 호출 원칙

- 같은 Tool을 중복 선택하지 않는다.
- 장소 검색 결과의 좌표는 날씨 조회에 전달한다.
- 상품 검색 결과의 `product_id`만 상세 조회에 전달한다.
- 누락된 속성은 임의 값으로 채우지 않는다.
- 도구 실패는 메인 대화 흐름을 중단하지 않는다.
- 실패 원인은 실행 로그의 `error_code`로 기록한다.
