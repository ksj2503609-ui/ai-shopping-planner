# 외부 API 출처 및 이용 조건

본 프로젝트는 실제 결과와 호출 제한을 고려해 다음 외부 API를 사용한다.

## 1. SSAFY GMS OpenAI 호환 API

- 용도: 요청 조건 구조화, Tool 계획, 상품 검색어 생성, 일반 대화 판단
- 출처: https://gms.ssafy.io/web/
- 모델: `gpt-4.1-mini`
- 환경 변수: `GMS_KEY`
- 베이스 URL: `https://gms.ssafy.io/gmsapi/api.openai.com/v1/`
- 이용 조건: SSAFY GMS 계정 및 할당량 정책을 따른다.
- 주의: 키는 소스코드와 제출물에 포함하지 않는다.

## 2. 카카오 로컬 API

- 용도: 장소명 검색과 위도·경도·카카오맵 링크 조회
- 출처: https://developers.kakao.com/
- API 문서: https://developers.kakao.com/docs/latest/ko/local/dev-guide
- 환경 변수: `KAKAO_REST_API_KEY`
- 사용 형태: 키워드 검색, 최대 15개 제한
- 이용 조건: 카카오 개발자 콘솔의 API 이용약관과 일일 한도를 따른다.
- 주의: 장소 분류만으로 실내·실외 여부를 확정하지 않는다.

## 3. 기상청 단기예보 API

- 용도: 장소 좌표의 날짜·시각별 기온, 강수확률, 풍속 조회
- 출처: https://www.data.go.kr/
- 환경 변수: `KMA_API_KEY`
- 사용 형태: 기상청 단기예보 격자 조회
- 이용 조건: 공공데이터포털 활용신청 승인과 일반 인증키 약관을 따른다.
- 주의: 발표 시각 반영 지연을 고려한 최근 발표 시각을 사용하며 실측 데이터로 표시하지 않는다.

## 4. SerpAPI

- 용도: Google Shopping 상품 후보 검색과 판매처 상세 가격 비교
- 출처: https://serpapi.com/
- API 문서 및 이용약관: https://serpapi.com/legal
- 환경 변수: `SERPAPI_KEY`
- 사용 엔진:
  - `google_shopping`: 상품 후보 검색
  - `google_product`: 판매처와 가격 상세 조회
- 이용 조건: SerpAPI 계정의 월별 검색 크레딧과 요청 한도를 따른다.
- 현재 검증 제한: 무료 크레딧 부족 시 상세 조회가 `NO_PRODUCT_DETAIL`, `RATE_LIMIT`, `QUOTA_EXCEEDED` 계열로 실패할 수 있다.
- 주의: 검색 결과는 상품 정보의 보조 근거이며 최종 재고·옵션·결제금액은 별도 확인이 필요하다.

## 5. 코드 정책

- 모든 외부 키는 `.env`에만 저장하고 Git에서 제외한다.
- Tool은 키 누락, 인증 오류, 요청 제한, 응답 시간 초과를 표준 실패 형식으로 변환한다.
- Tool 실패가 발생해도 메인 대화는 종료하지 않고 실행 로그에 오류 코드와 소요 시간을 남긴다.
- 누락된 속성은 임의 값으로 채우지 않는다.
- 실제 시연 시 SerpAPI 무료 크레딧 부족은 외부 호출 한도에 따른 결과로 기록한다.
