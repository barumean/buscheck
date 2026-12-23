#!/usr/bin/env python3
"""정류소명 또는 정류소번호로 GBIS 내부 stationId 를 검색하는 CLI.

사용법:
  STATION_SERVICE_KEY=디코딩키 python scripts/lookup_station.py "인덕원퍼스비엘아파트"
  STATION_SERVICE_KEY=디코딩키 python scripts/lookup_station.py 27109

찾은 9자리 stationId 를 config/buses.json 의 해당 항목에 채워 넣으면 이후에는 검색 없이
바로 도착정보를 조회한다. STATION_SERVICE_KEY 가 없으면 BUS_SERVICE_KEY 를 쓴다.
"""
from __future__ import annotations

import sys

from check_bus_arrival import STATION_SEARCH_URL, _extract_list, _get, _unwrap, get_station_key


def main() -> None:
    if len(sys.argv) < 2:
        sys.exit("사용법: python scripts/lookup_station.py <정류소명 또는 정류소번호>")

    data = _get(
        STATION_SEARCH_URL,
        {"serviceKey": get_station_key(), "keyword": sys.argv[1], "format": "json"},
    )
    if not data:
        sys.exit(1)

    body = _unwrap(data)
    header = body.get("msgHeader") or {}
    if header.get("resultCode") in (4, "4"):
        print("검색 결과가 없습니다.")
        return
    if header.get("resultCode") not in (0, "0", 200, "200"):
        sys.exit(f"조회 실패: {header.get('resultMessage')}")

    for item in _extract_list(body.get("msgBody"), "busStationList", "busStationItem"):
        print(
            f"stationId={item.get('stationId')}\t"
            f"정류소번호={str(item.get('mobileNo') or '').strip()}\t"
            f"정류소명={item.get('stationName')}\t"
            f"지역={item.get('regionName')}"
        )


if __name__ == "__main__":
    main()
