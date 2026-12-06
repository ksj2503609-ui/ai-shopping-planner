"""위경도(WGS84) -> 기상청 단기예보 격자(nx, ny) 변환.

기상청 격자 변환에 사용되는 Lambert Conformal Conic 설정을 따릅니다.
"""
from __future__ import annotations

from math import cos, log, pi, sin, tan


def latlon_to_grid(latitude: float, longitude: float) -> tuple[int, int]:
    """WGS84 위도/경도를 기상청 단기예보 격자 정수 좌표로 변환."""
    latitude, longitude = float(latitude), float(longitude)
    if not (33.0 <= latitude <= 39.5 and 124.0 <= longitude <= 132.0):
        raise ValueError("대한민국 주변의 유효한 위도·경도를 입력해 주세요.")

    re = 6371.00877 / 5.0
    slat1 = 30.0 * pi / 180.0
    slat2 = 60.0 * pi / 180.0
    olon = 126.0 * pi / 180.0
    olat = 38.0 * pi / 180.0
    xo, yo = 43.0, 136.0

    sn = log(cos(slat1) / cos(slat2)) / log(
        tan(pi * 0.25 + slat2 * 0.5) / tan(pi * 0.25 + slat1 * 0.5)
    )
    sf = tan(pi * 0.25 + slat1 * 0.5) ** sn * cos(slat1) / sn
    ro = re * sf / tan(pi * 0.25 + olat * 0.5) ** sn
    ra = re * sf / tan(pi * 0.25 + latitude * pi / 360.0) ** sn
    theta = longitude * pi / 180.0 - olon
    if theta > pi:
        theta -= 2 * pi
    if theta < -pi:
        theta += 2 * pi
    theta *= sn

    nx = int(ra * sin(theta) + xo + 0.5)
    ny = int(ro - ra * cos(theta) + yo + 0.5)
    return nx, ny
