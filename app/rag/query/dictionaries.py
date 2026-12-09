"""Load and prepare query dictionaries for the CSV catalog."""

from collections import defaultdict
from collections.abc import Iterable
import json
from pathlib import Path
import re
from typing import TypedDict

from .matching import normalize


class PurposeRule(TypedDict):
    input_terms: list[str]
    review_terms: list[str]
    inferred_preferences: list[str]


class EvidenceRule(TypedDict):
    input_terms: list[str]
    positive_review_terms: list[str]
    negative_review_terms: list[str]


class DictionarySettings(TypedDict):
    menu_aliases: dict[str, list[str]]
    menu_groups: dict[str, list[str]]
    purpose_terms: dict[str, PurposeRule]
    direct_purpose_terms: dict[str, list[str]]
    preference_terms: dict[str, EvidenceRule]
    facility_terms: dict[str, EvidenceRule]


# ------------------------------------------------------------
# 1. 공통 메뉴 표기 변환 규칙
# ------------------------------------------------------------

# 음식의 종류는 유지하면서 표기 차이만 통일한다.
COMMON_VARIANTS = {
    "모듬": "모둠",
    "오리지날": "오리지널",
    "시그니쳐": "시그니처",
    "후라이": "프라이",
    "나가사끼": "나가사키",
    "계란": "달걀",
}


def compact_name(name: str) -> str:
    """띄어쓰기를 제거하여 메뉴명을 비교한다."""
    return re.sub(r"\s+", "", normalize(name))


def canonical_name(name: str) -> str:
    """공통 표기 차이를 통일한 비교용 메뉴명을 생성한다."""
    name = compact_name(name)

    for variant, standard in COMMON_VARIANTS.items():
        name = name.replace(variant, standard)

    return name


# ------------------------------------------------------------
# 2. 메뉴 별칭 구성
# ------------------------------------------------------------

def build_menu_aliases(
    raw_aliases: dict[str, list[str]],
    menu_names: Iterable[str],
) -> dict[str, list[str]]:
    """기존 별칭과 실제 메뉴에서 발견한 표기 차이를 연결한다."""

    aliases = defaultdict(set)

    # JSON에 등록된 별칭을 양방향으로 연결한다.
    for name, terms in raw_aliases.items():
        name = normalize(name)

        for term in terms:
            term = normalize(term)

            if name != term:
                aliases[name].add(term)
                aliases[term].add(name)

    # 실제 메뉴에서 띄어쓰기와 공통 표기 차이를 발견한다.
    observed_groups = defaultdict(set)

    for name in menu_names:
        normalized = normalize(name)
        compact = compact_name(normalized)

        if re.fullmatch(r"[가-힣]{3,}", compact):
            key = canonical_name(normalized)
            observed_groups[key].add(normalized)

    # 동일한 비교용 이름을 가진 메뉴를 서로 연결한다.
    for observed in observed_groups.values():
        if len(observed) < 2:
            continue

        for name in observed:
            aliases[name].update(observed - {name})

    return {
        name: sorted(terms)
        for name, terms in sorted(aliases.items())
    }


# ------------------------------------------------------------
# 3. 메뉴군 검색 표현 확장
# ------------------------------------------------------------

def expand_group_terms(
    terms: Iterable[str],
    aliases: dict[str, list[str]],
) -> set[str]:
    """메뉴군의 검색 표현에 등록된 별칭을 추가한다."""

    expanded = set()

    for term in terms:
        normalized = normalize(term)

        expanded.add(canonical_name(normalized))

        for alias in aliases.get(normalized, []):
            expanded.add(canonical_name(alias))

    return {term for term in expanded if term}


# ------------------------------------------------------------
# 4. 실제 메뉴와 상위 메뉴군 연결
# ------------------------------------------------------------

# 독립적으로 판매하는 음식이 아닌 추가 옵션을 구분한다.
OPTION_PATTERNS = (
    "토핑추가",
    "사리추가",
    "면추가",
    "소스추가",
    "치즈추가",
    "샷추가",
    "시럽추가",
    "재료추가",
)


def is_option_menu(name: str) -> bool:
    """추가 옵션에 해당하는 메뉴인지 확인한다."""

    compact = canonical_name(name)

    return (
        compact.startswith("추가")
        or compact.endswith("추가")
        or any(pattern in compact for pattern in OPTION_PATTERNS)
    )


def matches_group(
    name: str,
    include_terms: set[str],
    exclude_terms: set[str],
) -> bool:
    """실제 메뉴가 해당 메뉴군에 포함되는지 판단한다."""

    if is_option_menu(name):
        return False

    # '+' 등으로 구분된 세트 메뉴는 구성 음식별로 확인한다.
    # 예: 돈까스 + 우동 세트
    components = re.split(r"[+＋&＆]", name)

    for component in components:
        compact = canonical_name(component)

        included = any(
            term in compact for term in include_terms
        )

        excluded = any(
            term in compact for term in exclude_terms
        )

        if included and not excluded:
            return True

    return False


def build_menu_groups(
    raw_groups: dict,
    menu_names: Iterable[str],
    aliases: dict[str, list[str]],
) -> dict[str, list[str]]:
    """포함·제외 규칙을 적용하여 실제 등록 메뉴군을 구성한다."""

    groups = {}

    # 실제 등록 메뉴의 순서와 원본 표기를 유지한다.
    catalog = list(dict.fromkeys(
        name
        for name in menu_names
        if isinstance(name, str) and name.strip()
    ))

    for label, rule in raw_groups.items():

        # ----------------------------------------------------
        # 1. 기존 리스트 형태의 메뉴군 처리
        # ----------------------------------------------------

        if isinstance(rule, list):

            members = []

            for member in rule:

                # 등록된 메뉴명과 별칭을 비교 대상으로 구성한다.
                candidates = {
                    canonical_name(member),
                    *(
                        canonical_name(alias)
                        for alias in aliases.get(
                            normalize(member), []
                        )
                    ),
                }

                # 실제 등록된 메뉴만 메뉴군에 포함한다.
                members.extend(
                    name
                    for name in catalog
                    if canonical_name(name) in candidates
                )

            groups[label] = list(dict.fromkeys(members))

            continue

        # ----------------------------------------------------
        # 2. 신규 포함·제외 규칙 형태의 메뉴군 처리
        # ----------------------------------------------------

        include_terms = expand_group_terms(
            rule.get("include", []),
            aliases,
        )

        exclude_terms = expand_group_terms(
            rule.get("exclude", []),
            aliases,
        )

        # 포함 조건을 충족하고 제외 조건에 해당하지 않는
        # 실제 등록 메뉴만 반환한다.
        groups[label] = [
            name
            for name in catalog
            if matches_group(
                name,
                include_terms,
                exclude_terms,
            )
        ]

    return groups


# ------------------------------------------------------------
# 5. JSON 사전 로딩 및 통합
# ------------------------------------------------------------

def load_query_dictionaries(
    menu_names: Iterable[str] = (),
) -> DictionarySettings:
    """검색 및 입력 전처리에 사용할 사전을 반환한다."""

    directory = (
        Path(__file__).resolve().parents[3]
        / "dictionaries"
    )

    raw_aliases = json.loads(
        (directory / "menu_aliases.json")
        .read_text(encoding="utf-8")
    )

    raw_groups = json.loads(
        (directory / "menu_groups.json")
        .read_text(encoding="utf-8")
    )

    expansion = json.loads(
        (directory / "query_expansion.json")
        .read_text(encoding="utf-8")
    )

    # 여러 함수에서 반복 사용할 수 있도록 리스트로 변환한다.
    catalog = [
        name
        for name in menu_names
        if isinstance(name, str) and name.strip()
    ]

    # 메뉴 별칭 구성
    aliases = build_menu_aliases(
        raw_aliases,
        catalog,
    )

    # 실제 등록 메뉴를 상위 메뉴군과 연결
    groups = build_menu_groups(
        raw_groups,
        catalog,
        aliases,
    )

    # 검색어 확장 사전과 함께 반환
    return {
        "menu_aliases": aliases,
        "menu_groups": groups,
        "purpose_terms": expansion["purpose_terms"],
        "direct_purpose_terms": expansion.get(
            "direct_purpose_terms", {}
        ),
        "preference_terms": expansion["preference_terms"],
        "facility_terms": expansion.get(
            "facility_terms", {}
        ),
    }