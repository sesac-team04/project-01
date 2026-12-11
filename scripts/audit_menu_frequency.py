"""Report menu classification coverage for the supplied CSV."""

import argparse
import csv
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if __package__ in (None, ""):
    sys.path.insert(0, str(ROOT))

from app.rag.query.menu_classification import classify_menu, expand_parents, load_rules


# ==================================================
# [6-2] 메뉴군별 빈도 집계
# ==================================================

def collect_statistics(rows, rules):

    # 메뉴군별 집계 공간 생성
    statistics = {
        group: {
            "menu_names": set(),
            "row_ids": set(),
            "place_ids": set(),
        }
        for group in rules
    }

    unlinked = []
    overlaps = []

    for row_id, row in enumerate(rows):

        name = str(row.get("menu_name") or "").strip()
        place_id = str(row.get("place_id") or "").strip()

        if not name:
            continue

        # 직접 연결 및 상위 메뉴군 연결
        direct_groups = classify_menu(name, rules)
        all_groups = expand_parents(direct_groups, rules)

        # 연결된 메뉴군이 없는 경우
        if not all_groups:
            unlinked.append(row)
            continue

        # 직접 연결된 메뉴군이 여러 개인 경우
        if len(direct_groups) > 1:
            overlaps.append({
                "menu_name": name,
                "place_id": place_id,
                "groups": direct_groups,
            })

        # 메뉴군별 집계
        for group in all_groups:
            statistics[group]["menu_names"].add(name)
            statistics[group]["row_ids"].add(row_id)

            if place_id:
                statistics[group]["place_ids"].add(place_id)

    return statistics, unlinked, overlaps


# ==================================================
# [6-3] 집계 결과 정리
# ==================================================

def summarize_statistics(statistics):

    result = []

    for group, data in statistics.items():

        result.append({
            "menu_group": group,
            "unique_menu_count": len(data["menu_names"]),
            "menu_row_count": len(data["row_ids"]),
            "place_count": len(data["place_ids"]),
        })

    return sorted(
        result,
        key=lambda item: item["place_count"],
        reverse=True,
    )


# ==================================================
# [6-4] 실제 CSV 데이터 불러오기
# ==================================================

def load_menu_rows(csv_path):

    with Path(csv_path).open(
        "r", encoding="utf-8-sig", newline=""
    ) as f:

        reader = csv.DictReader(f)

        # 필수 열이 존재하는지 확인
        required = {"menu_name", "place_id"}
        missing = required - set(reader.fieldnames or [])

        if missing:
            raise ValueError(f"필수 열 누락: {missing}")

        return list(reader)


# ==================================================
# [6-5] 집계 결과 저장
# ==================================================

def save_results(statistics, unlinked, overlaps):

    output_dir = ROOT / "outputs" / "menu_audit"
    output_dir.mkdir(parents=True, exist_ok=True)

    # 메뉴군별 빈도 및 연결된 원본 메뉴명
    summary = summarize_statistics(statistics)

    for item in summary:
        group = item["menu_group"]

        item["menu_names"] = sorted(
            statistics[group]["menu_names"]
        )

    results = {
        "menu_frequency.json": summary,
        "unlinked_menus.json": unlinked,
        "overlapping_menus.json": overlaps,
    }

    for filename, data in results.items():

        path = output_dir / filename

        with path.open("w", encoding="utf-8") as f:
            json.dump(
                data, f,
                ensure_ascii=False,
                indent=2,
            )

        print(f"저장 완료: {path}")

# ==================================================
# [7] 기본 작동 검증
# ==================================================

if __name__ == "__main__":
    rules = load_rules()

    test_names = [
        "삼겹살",
        "숙성 삼겹살",
        "삼겹 구이",
        "삽겹살",
        "삼겹살김치찌개",
        "삼겹살볶음밥",
        "삼겹살 추가(100g)",
        "돼지고기구이",
        "돼지구이",
        "아메리카노",
        "삼겹살 + 돼지고기구이",
        "삼겹살김치찌개 + 삼겹살",
        "삼겹살 + 돼지고기구이 추가",
        "삼겹살 추가 + 돼지고기구이",
        "삼겹살(소금, 후추)",
        "삼겹살 + 삼겹살",
        "삼겹살 추가 + 돼지고기구이 추가",
        "돼지고기구이(삼겹살 추가 가능)",
        "돼지고기구이[삼겹살 추가가능]",
        "돼지고기구이(삼겹살 추가 시 5000원)",
        "아메리카노(삼겹살 추가 가능)",
        "삼겹살(100g)",
        "삼겹살(숙성)",
        "돼지고기구이(삼겹살 포함)",
    ]

    for name in test_names:
        direct_groups = classify_menu(name, rules)
        all_groups = expand_parents(direct_groups, rules)

        print(f"{name} → {all_groups}")

    # 메뉴군별 빈도 집계 검증
    test_rows = [
        {"place_id": "A", "menu_name": "삼겹살"},
        {"place_id": "A", "menu_name": "숙성 삼겹살"},
        {"place_id": "B", "menu_name": "삼겹살"},
        {"place_id": "C", "menu_name": "돼지고기구이"},
        {"place_id": "C", "menu_name": "삼겹살 + 돼지고기구이"},
        {"place_id": "D", "menu_name": "아메리카노"},
        {"place_id": "A", "menu_name": "삼겹살 추가"},
    ]

    statistics, unlinked, overlaps = collect_statistics(
        test_rows, rules
    )

    print("\n[메뉴군별 빈도 집계]")

    for item in summarize_statistics(statistics):
        print(item)

    print(f"\n미연결 메뉴 행 수: {len(unlinked)}")
    print(f"복수 연결 메뉴 행 수: {len(overlaps)}")

    # 실제 CSV 집계 실행
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--csv",
        type=Path,
        default=None,
    )

    args = parser.parse_args()

    if args.csv is not None:

        rows = load_menu_rows(args.csv)

        statistics, unlinked, overlaps = collect_statistics(
            rows, rules
        )

        print("\n[실제 CSV 집계 결과]")
        print(f"전체 메뉴 행 수: {len(rows)}")
        print(f"전체 메뉴군 수: {len(rules)}")
        print(f"미연결 메뉴 행 수: {len(unlinked)}")
        print(f"복수 연결 메뉴 행 수: {len(overlaps)}")

        save_results(statistics, unlinked, overlaps)