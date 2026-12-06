"""카카오 로컬 키워드 검색 Tool.

환경변수: KAKAO_REST_API_KEY (프로젝트 루트 .env)
설치: pip install requests python-dotenv

이 Tool이 제공하는 위도/경도는 WGS84 실수 좌표입니다.
기상청 단기예보의 nx, ny 격자와는 다르며 별도 변환이 필요합니다.
"""
from __future__ import annotations

import os
from typing import Any

import requests
from dotenv import load_dotenv

load_dotenv()

API_URL = "https://dapi.kakao.com/v2/local/search/keyword.json"


def _fail(code: str, message: str) -> dict[str, Any]:
    return {"ok": False, "error": {"code": code, "message": message}}


def search_places(query: str, limit: int = 10, page: int = 1) -> dict[str, Any]:
    """장소명/주소/분류/위경도/카카오맵 링크 검색.

    반환 형태: {"ok": True, "data": {"query", "total_count", "places", ...}}
    검색어와 장소 분류만으로 실내/실외 및 복장 규정을 확정하지 않습니다.
    """
    if not isinstance(query, str) or not query.strip():
        return _fail("INVALID_INPUT", "검색할 장소를 입력해 주세요.")
    if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= 15:
        return _fail("INVALID_INPUT", "limit는 1~15 사이의 정수여야 합니다.")
    if not isinstance(page, int) or isinstance(page, bool) or not 1 <= page <= 45:
        return _fail("INVALID_INPUT", "page는 1~45 사이의 정수여야 합니다.")

    api_key = os.getenv("KAKAO_REST_API_KEY", "").strip()
    if not api_key:
        return _fail("MISSING_API_KEY", ".env에 KAKAO_REST_API_KEY를 설정해 주세요.")

    try:
        response = requests.get(
            API_URL,
            headers={"Authorization": f"KakaoAK {api_key}"},
            params={"query": query.strip(), "size": limit, "page": page},
            timeout=15,
        )
        response.raise_for_status()
        payload = response.json()
    except requests.Timeout:
        return _fail("API_TIMEOUT", "카카오 로컬 API 응답 시간이 초과됐습니다.")
    except requests.HTTPError as exc:
        status = exc.response.status_code if exc.response is not None else None
        code = "API_AUTH_ERROR" if status in (401, 403) else "API_ERROR"
        return _fail(code, f"카카오 로컬 API HTTP 오류({status}). 키와 서비스 활성화를 확인해 주세요.")
    except (requests.RequestException, ValueError):
        return _fail("API_ERROR", "카카오 로컬 API 요청 또는 응답 해석에 실패했습니다.")

    if not isinstance(payload, dict) or not isinstance(payload.get("documents"), list):
        return _fail("API_ERROR", "카카오 로컬 API 응답 형식이 예상과 다릅니다.")

    places = []
    for item in payload["documents"]:
        if not isinstance(item, dict):
            continue
        try:
            longitude = float(item["x"])
            latitude = float(item["y"])
        except (KeyError, ValueError, TypeError):
            longitude = None
            latitude = None
        places.append({
            "place_id": item.get("id"),
            "name": item.get("place_name"),
            "category": item.get("category_name"),
            "address": item.get("road_address_name") or item.get("address_name"),
            "road_address": item.get("road_address_name") or None,
            "latitude": latitude,
            "longitude": longitude,
            "place_url": item.get("place_url"),
            "phone": item.get("phone") or None,
        })

    if not places:
        return _fail("NO_RESULT", "검색된 장소가 없습니다. 장소명이나 지역을 변경해 주세요.")

    meta = payload.get("meta") if isinstance(payload.get("meta"), dict) else {}
    return {"ok": True, "data": {
        "query": query.strip(),
        "page": page,
        "count": len(places),
        "total_count": meta.get("total_count"),
        "is_end": meta.get("is_end"),
        "places": places,
        "note": "위도·경도(WGS84)는 기상청 nx, ny 격자 좌표와 다릅니다. 장소 분류만으로 실내·실외/복장 규정은 확정할 수 없습니다.",
    }}
