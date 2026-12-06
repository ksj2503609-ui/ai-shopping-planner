"""기상청 단기예보 조회 Tool.

설치: pip install requests python-dotenv
환경변수: KMA_API_KEY=공공데이터포털 일반 인증키(Decoding)
서울시청 근처 격자(60,127)를 기본값으로 사용합니다. 다른 지역은 nx, ny를 전달하세요.
"""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from typing import Any

import requests
from dotenv import load_dotenv

load_dotenv()

API_URL = "https://apis.data.go.kr/1360000/VilageFcstInfoService_2.0/getVilageFcst"
KST = timezone(timedelta(hours=9))
ISSUE_HOURS = (2, 5, 8, 11, 14, 17, 20, 23)
SKY_LABELS = {"1": "맑음", "3": "구름많음", "4": "흐림"}
PTY_LABELS = {"0": "없음", "1": "비", "2": "비/눈", "3": "눈", "4": "소나기"}


def _fail(code: str, message: str) -> dict[str, Any]:
    return {"ok": False, "error": {"code": code, "message": message}}


def _latest_issue(now: datetime) -> datetime:
    """공표 직후 전산 반영 지연을 고려해 45분 이전의 최신 발표 시각 선택."""
    safe = now - timedelta(minutes=45)
    for day_delta in (0, 1):
        d = (safe - timedelta(days=day_delta)).date()
        dates = [datetime(d.year, d.month, d.day, hour, tzinfo=KST) for hour in ISSUE_HOURS]
        candidates = [dt for dt in dates if dt <= safe]
        if candidates:
            return candidates[-1]
    raise RuntimeError("발표 시각 계산 실패")


def get_weather(date: str, time: str, location: str = "서울", nx: int = 60, ny: int = 127) -> dict[str, Any]:
    """요청 일시의 기상청 단기예보 조회. 시각은 HH:00 형태만 지원.

    location은 표시용 이름이며 실제 조회 위치는 nx, ny 격자 좌표로 결정됨.
    기본 격자값은 서울시청 부근으로, 다른 지역에 그대로 사용하면 안 됨.
    """
    try:
        target_date = datetime.strptime(date, "%Y-%m-%d").date()
        target_time = datetime.strptime(time, "%H:%M").time()
        if target_time.minute != 0:
            return _fail("INVALID_INPUT", "예보는 정시 단위입니다. 예: 17:00")
    except (TypeError, ValueError):
        return _fail("INVALID_INPUT", "날짜는 YYYY-MM-DD, 시간은 HH:00 형식이어야 합니다.")
    if not isinstance(nx, int) or isinstance(nx, bool) or not isinstance(ny, int) or isinstance(ny, bool) or nx < 1 or ny < 1:
        return _fail("INVALID_INPUT", "격자 좌표 nx, ny는 양의 정수여야 합니다.")
    if not isinstance(location, str) or not location.strip():
        return _fail("INVALID_INPUT", "location은 지역 이름이어야 합니다.")
    if (nx, ny) == (60, 127) and location.strip() not in ("서울", "서울시청", "서울시청 부근"):
        return _fail("INVALID_INPUT", "서울 외 지역은 해당 지역의 nx, ny 격자를 함께 전달해 주세요.")

    key = os.getenv("KMA_API_KEY", "").strip()
    if not key:
        return _fail("MISSING_API_KEY", ".env에 KMA_API_KEY를 설정해 주세요.")
    now = datetime.now(KST)
    issue = _latest_issue(now)
    target = datetime.combine(target_date, target_time, tzinfo=KST)
    # API가 제공하는 실제 예보 기간은 응답으로 확인 (미래/과거 시각 임의 추정 금지)
    params = {
        "serviceKey": key,
        "pageNo": 1,
        "numOfRows": 1000,
        "dataType": "JSON",
        "base_date": issue.strftime("%Y%m%d"),
        "base_time": issue.strftime("%H%M"),
        "nx": nx, "ny": ny,
    }
    try:
        response = requests.get(API_URL, params=params, timeout=20)
        response.raise_for_status()
        payload = response.json()
        header = payload.get("response", {}).get("header", {})
        if str(header.get("resultCode")) != "00":
            return _fail("API_ERROR", "기상청 API에서 정상 결과를 받지 못했습니다.")
        items = payload.get("response", {}).get("body", {}).get("items", {}).get("item", [])
        if not isinstance(items, list) or not items:
            return _fail("NO_RESULT", "기상청 예보 결과가 없습니다.")
    except requests.Timeout:
        return _fail("API_TIMEOUT", "기상청 API 응답 시간이 초과되었습니다.")
    except requests.RequestException:
        return _fail("API_ERROR", "기상청 API 연결에 실패했습니다.")
    except (ValueError, TypeError, AttributeError):
        return _fail("API_ERROR", "기상청 API 응답을 해석할 수 없습니다.")

    when = (target.strftime("%Y%m%d"), target.strftime("%H%M"))
    matched = {item.get("category"): item.get("fcstValue") for item in items
               if isinstance(item, dict) and (item.get("fcstDate"), item.get("fcstTime")) == when}
    if not matched:
        return _fail("FORECAST_UNAVAILABLE", "요청한 날짜와 시간의 단기예보가 없습니다. 예보 제공 기간을 확인해 주세요.")
    if "TMP" not in matched:
        return _fail("FORECAST_UNAVAILABLE", "요청 시각의 기온 데이터를 확인할 수 없습니다.")

    def num(category: str) -> float | None:
        value = matched.get(category)
        try:
            return float(value) if value is not None else None
        except (TypeError, ValueError):
            return None

    return {"ok": True, "data": {
        "date": date, "time": time, "location": location.strip(),
        "nx": nx, "ny": ny,
        "temperature_c": num("TMP"),
        "precipitation_probability_pct": num("POP"),
        "wind_speed_mps": num("WSD"),
        "sky_code": matched.get("SKY"), "sky": SKY_LABELS.get(str(matched.get("SKY")), "확인 불가"),
        "precipitation_type_code": matched.get("PTY"),
        "precipitation_type": PTY_LABELS.get(str(matched.get("PTY")), "확인 불가"),
        "forecast_issued_at": issue.strftime("%Y-%m-%d %H:%M"),
        "forecast_source": "기상청 단기예보",
        "note": "예보 값이며 실측이 아닙니다. 기상청 격자 위치를 기준으로 조회했습니다.",
    }}
