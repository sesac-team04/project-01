"""카카오 로컬 API로 청년취업사관학교 서대문캠퍼스 주변 음식점(FD6)을 수집해 CSV로 저장한다.

카테고리 검색은 한 조건당 최대 45건만 주기 때문에,
중심점을 감싸는 사각형을 4등분하며 내려가다가 45건 이하가 되는 칸에서 수집하고,
마지막에 중심에서 RADIUS_M 안에 있는 곳만 남긴다.

결과: outputs/kakao/kakao_restaurants.csv
실행: 프로젝트 루트에서 `python data_pipeline/collect/collect_kakao.py` (.env에 KAKAO_REST_KEY 필요)
"""

import csv
import math
import os
import time
from pathlib import Path

import requests
from dotenv import load_dotenv

load_dotenv()
KEY = os.environ["KAKAO_REST_KEY"]
URL = "https://dapi.kakao.com/v2/local/search/category.json"
HEADERS = {"Authorization": f"KakaoAK {KEY}"}

# 청년취업사관학교 서대문캠퍼스 (카카오 키워드 검색 결과)
CENTER_X, CENTER_Y = 126.935202516004, 37.5568478341206
RADIUS_M = 1000  # 1km면 신촌역 일대 + 홍대입구역(약 930m)까지 들어온다

MAX_RESULTS = 45  # 카카오가 한 조건에 돌려주는 최대 개수
MAX_DEPTH = 8     # 한 건물에 45곳 넘게 몰린 경우 무한히 쪼개지 않도록

PROJECT_ROOT = Path(__file__).resolve().parents[2]
OUT = PROJECT_ROOT / "outputs" / "kakao" / "kakao_restaurants.csv"
FIELDS = [
    "id", "place_name", "category_name", "phone",
    "address_name", "road_address_name", "x", "y", "place_url", "distance_m",
]


def distance_m(x, y):
    """중심점에서 (x, y)까지 거리(m)."""
    dy = (y - CENTER_Y) * 111_000
    dx = (x - CENTER_X) * 111_000 * math.cos(math.radians(CENTER_Y))
    return math.hypot(dx, dy)


def bounding_rect():
    dy = RADIUS_M / 111_000
    dx = RADIUS_M / (111_000 * math.cos(math.radians(CENTER_Y)))
    return (CENTER_X - dx, CENTER_Y - dy, CENTER_X + dx, CENTER_Y + dy)


def search(rect, page):
    x1, y1, x2, y2 = rect
    r = requests.get(URL, headers=HEADERS, params={
        "category_group_code": "FD6",
        "rect": f"{x1},{y1},{x2},{y2}",
        "page": page,
        "size": 15,
    })
    r.raise_for_status()
    time.sleep(0.1)
    return r.json()


def collect(rect, depth=0):
    first = search(rect, 1)
    total = first["meta"]["total_count"]

    if total > MAX_RESULTS and depth < MAX_DEPTH:
        x1, y1, x2, y2 = rect
        mx, my = (x1 + x2) / 2, (y1 + y2) / 2
        docs = []
        for sub in [(x1, y1, mx, my), (mx, y1, x2, my),
                    (x1, my, mx, y2), (mx, my, x2, y2)]:
            docs += collect(sub, depth + 1)
        return docs

    if total > MAX_RESULTS:
        print(f"  ! {rect} 에 {total}곳 — 최대 깊이라 {MAX_RESULTS}곳만 수집")

    docs = first["documents"]
    page = 1
    meta = first["meta"]
    while not meta["is_end"]:
        page += 1
        data = search(rect, page)
        docs += data["documents"]
        meta = data["meta"]
    return docs


def main():
    places = {}
    for d in collect(bounding_rect()):
        dist = distance_m(float(d["x"]), float(d["y"]))
        if dist <= RADIUS_M:
            places[d["id"]] = {**{k: d[k] for k in FIELDS if k != "distance_m"},
                               "distance_m": round(dist)}

    rows = sorted(places.values(), key=lambda p: p["distance_m"])
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)
    print(f"반경 {RADIUS_M}m 안 음식점 {len(rows)}곳 → {OUT}")


if __name__ == "__main__":
    main()
