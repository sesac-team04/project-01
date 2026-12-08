"""카카오로 모은 음식점을 서울시 음식점 인허가 데이터와 대조해 폐업·상호변경을 표시한다.

1. 서울 열린데이터광장에서 서대문구·마포구의 일반음식점/휴게음식점 인허가 데이터를 받는다.
   (처음 한 번만 받고 outputs/kakao/license_*.csv 로 저장해 재사용)
2. 카카오 가게마다 같은 주소(도로명 또는 지번)에 있는 인허가 업소를 찾고,
   그중 상호가 비슷한 업소의 영업상태를 붙인다.

결과
- outputs/kakao/kakao_restaurants_checked.csv : 전체 + 대조 결과 컬럼
- outputs/kakao/kakao_restaurants_active.csv  : 인허가상 영업 중인 곳만

실행: collect_kakao.py 다음에 프로젝트 루트에서 `python data_pipeline/collect/check_license.py`
(.env에 SEOUL_API_KEY 필요)
"""

import csv
import os
import re
from difflib import SequenceMatcher
from pathlib import Path

import requests
from dotenv import load_dotenv

load_dotenv()
SEOUL_KEY = os.environ["SEOUL_API_KEY"]

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA = PROJECT_ROOT / "outputs" / "kakao"
KAKAO_CSV = DATA / "kakao_restaurants.csv"

# 일반음식점(072404) / 휴게음식점(072405) × 서대문구(SM) / 마포구(MP)
SERVICES = [
    "LOCALDATA_072404_SM", "LOCALDATA_072404_MP",
    "LOCALDATA_072405_SM", "LOCALDATA_072405_MP",
]
LICENSE_FIELDS = ["MGTNO", "BPLCNM", "TRDSTATENM", "DCBYMD", "APVPERMYMD",
                  "RDNWHLADDR", "SITEWHLADDR", "UPTAENM"]
PAGE = 1000           # 열린데이터광장은 한 번에 최대 1000건
NAME_THRESHOLD = 0.6  # 상호 유사도가 이 이상이면 같은 가게로 본다


# ---------- 1. 인허가 데이터 받기 ----------

def download(service):
    out = DATA / f"license_{service}.csv"
    if out.exists():
        return out

    rows, start = [], 1
    while True:
        url = f"http://openapi.seoul.go.kr:8088/{SEOUL_KEY}/json/{service}/{start}/{start + PAGE - 1}/"
        body = requests.get(url, timeout=60).json()[service]
        rows += [{k: r[k].strip() for k in LICENSE_FIELDS} for r in body["row"]]
        total = body["list_total_count"]
        print(f"  {service}: {len(rows)}/{total}")
        if len(rows) >= total:
            break
        start += PAGE

    with out.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=LICENSE_FIELDS)
        w.writeheader()
        w.writerows(rows)
    return out


def read_csv(path):
    with path.open(encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


# ---------- 2. 주소·상호 정규화 ----------

ROAD_RE = re.compile(r"(\S+구)\s+(\S+(?:로|길))\s*(\d+(?:-\d+)?)")
JIBUN_RE = re.compile(r"(\S+구)\s+(\S+동\d*가?)\s+(산?\d+(?:-\d+)?)")


def addr_key(addr, pattern):
    m = pattern.search(addr or "")
    return " ".join(m.groups()) if m else None


def norm_name(name):
    name = re.sub(r"\(.*?\)|주식회사|㈜", "", name)
    return re.sub(r"[^0-9a-zA-Z가-힣]", "", name).lower()


def name_score(a, b):
    a, b = norm_name(a), norm_name(b)
    if not a or not b:
        return 0.0
    if a in b or b in a:  # "부탄츄" vs "부탄츄신촌점"
        return 1.0
    return SequenceMatcher(None, a, b).ratio()


# ---------- 3. 대조 ----------

def main():
    licenses = []
    for s in SERVICES:
        licenses += read_csv(download(s))
    print(f"인허가 업소 {len(licenses)}건")

    by_addr = {}
    for lic in licenses:
        for key in (addr_key(lic["RDNWHLADDR"], ROAD_RE), addr_key(lic["SITEWHLADDR"], JIBUN_RE)):
            if key:
                by_addr.setdefault(key, []).append(lic)

    places = read_csv(KAKAO_CSV)
    counts = {}
    for p in places:
        cands = {}
        for key in (addr_key(p["road_address_name"], ROAD_RE), addr_key(p["address_name"], JIBUN_RE)):
            for lic in by_addr.get(key, []):
                cands[lic["MGTNO"]] = lic

        scored = [(name_score(p["place_name"], lic["BPLCNM"]), lic) for lic in cands.values()]
        matched = [(s, lic) for s, lic in scored if s >= NAME_THRESHOLD]

        if matched:
            # 같은 상호가 여러 번 신고된 경우(폐업 후 재개업 등) 영업 중인 것, 최근 인허가 순으로 고른다
            score, best = max(matched, key=lambda t: (t[1]["TRDSTATENM"] == "영업/정상",
                                                      t[0], t[1]["APVPERMYMD"]))
            status = "영업" if best["TRDSTATENM"] == "영업/정상" else "폐업"
            p.update(license_status=status, license_name=best["BPLCNM"],
                     license_state=best["TRDSTATENM"], license_closed=best["DCBYMD"],
                     match_score=round(score, 2), names_at_address="")
        else:
            active_here = sorted({lic["BPLCNM"] for lic in cands.values()
                                  if lic["TRDSTATENM"] == "영업/정상"})
            status = "상호불일치" if cands else "미확인"
            p.update(license_status=status, license_name="", license_state="",
                     license_closed="", match_score="", names_at_address=" | ".join(active_here))
        counts[status] = counts.get(status, 0) + 1

    fields = list(places[0].keys())
    for path, rows in [(DATA / "kakao_restaurants_checked.csv", places),
                       (DATA / "kakao_restaurants_active.csv",
                        [p for p in places if p["license_status"] == "영업"])]:
        with path.open("w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=fields)
            w.writeheader()
            w.writerows(rows)

    print(f"카카오 {len(places)}곳 대조 결과: {counts}")


if __name__ == "__main__":
    main()
