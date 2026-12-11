"""Load and prepare query dictionaries for the CSV catalog."""

from collections import defaultdict
from collections.abc import Iterable
import json
from pathlib import Path
import re
from typing import TypedDict

from .matching import normalize
from .menu_classification import build_catalog_menu_groups, load_menu_exceptions, load_rules


class PurposeRule(TypedDict):
    input_terms: list[str]
    review_terms: list[str]
    inferred_preferences: list[str]


class EvidenceRule(TypedDict):
    input_terms: list[str]
    positive_review_terms: list[str]
    negative_review_terms: list[str]


class SentimentAttributeRule(TypedDict):
    target: str
    attribute_terms: list[str]
    positive_terms: list[str]
    negative_terms: list[str]
    context_terms: list[str]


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
    """독립 음식이 아닌 추가 옵션인지 판단한다."""

    normalized = normalize(name)
    compact = canonical_name(name)

    # ----------------------------------------------------
    # 1. 명시적인 추가 메뉴 표시
    # ----------------------------------------------------

    if re.search(
        r"^(?:추가|\(추가\)|\[추가\])",
        compact,
    ):
        return True

    if re.search(
        r"[\(\[](?:추가|추가메뉴|토핑추가|사리추가|면추가|소스추가|치즈추가|샷추가|시럽추가|재료추가)[\)\]]",
        compact,
    ):
        return True

    # ----------------------------------------------------
    # 2. 메뉴명 뒤에 붙은 수량 및 설명 구분
    # ----------------------------------------------------
    # 예: 삼겹살추가(150g), 곤이 추가 (인기)

    main_name = normalized

    while True:
        cleaned = re.sub(
            r"\s*[\(\[][^()\[\]]*[\)\]]\s*$",
            "",
            main_name,
        ).strip()

        if cleaned == main_name:
            break

        main_name = cleaned

    # 수량 및 제공 단위 제거
    main_name = re.sub(
        r"\s*(?:한접시|\d+\s*(?:인분|접시|조각|"
        r"마리|개|g|kg|ml|l|ea|p|pcs))\s*$",
        "",
        main_name,
        flags=re.IGNORECASE,
    ).strip()

    main_compact = canonical_name(main_name)

    # ----------------------------------------------------
    # 3. 추가 옵션으로 끝나는 표현 판단
    # ----------------------------------------------------

    if main_compact.endswith("추가"):
        return True

    if main_compact.endswith("토핑"):
        return True

    if main_compact.endswith("사리"):
        # 고사리처럼 식재료 이름인 경우는 제외한다.
        if main_compact.endswith("고사리"):
            return False

        # 여러 음식으로 구성된 경우에는
        # 전체 메뉴가 아닌 구성 음식별로 판단한다.
        if len(split_menu_components(main_name)) > 1:
            return False

        return True

    # ----------------------------------------------------
    # 4. 기존 추가 옵션 표현 유지
    # ----------------------------------------------------

    return any(
        pattern in main_compact
        for pattern in OPTION_PATTERNS
    )


def matches_word_term(name: str, term: str) -> bool:
    """다른 단어의 일부가 아닌 독립적인 표현인지 확인한다."""

    name = normalize(name)
    term = normalize(term)

    for variant, standard in COMMON_VARIANTS.items():
        name = name.replace(variant, standard)
        term = term.replace(variant, standard)

    if not term:
        return False

    pattern = (
        rf"(?<![0-9a-z가-힣])"
        rf"{re.escape(term)}"
        rf"(?![0-9a-z가-힣])"
    )

    return re.search(pattern, name) is not None



def split_menu_components(name: str) -> list[str]:
    """명확한 구분자를 기준으로 구성 음식을 분리한다."""

    # 세트 구성: +, &, 쉼표
    # 선택 구성: /, or, 또는, 혹은
    pattern = (
        r"[+＋&＆,，/／]"
        r"|(?<![a-zA-Z])or(?![a-zA-Z])"
        r"|\s+(?:또는|혹은)\s+"
    )

    components = re.split(
        pattern,
        name,
        flags=re.IGNORECASE,
    )

    return [
        component.strip()
        for component in components
        if component.strip()
    ]



def remove_option_descriptions(name: str) -> str:
    """괄호 내부의 명확한 추가 옵션 설명만 제거한다."""

    def replace_description(match: re.Match) -> str:
        description = canonical_name(match.group(0)[1:-1])

        # 추가 가능한 재료나 사리 설명
        option_patterns = (
            r"추가(?:가)?가능",
            r"추가(?:할)?수있",
            r"추가시",
            r"토핑추가",
            r"사리추가",
            r"라면사리",
            r"우동사리",
            r"면사리",
        )

        if any(
            re.search(pattern, description)
            for pattern in option_patterns
        ):
            return " "

        # 실제 음식명이나 세트 구성은 유지한다.
        return match.group(0)

    return re.sub(
        r"\([^()]*\)|\[[^\[\]]*\]",
        replace_description,
        name,
    ).strip()


def matches_group(
    name: str,
    include_terms: set[str],
    exclude_terms: set[str],
    word_terms: set[str] | None = None,
    exact_terms: set[str] | None = None,
) -> bool:
    """실제 메뉴가 해당 메뉴군에 포함되는지 판단한다."""

    if is_option_menu(name):
        return False

    # 독립 음식이 아닌 세트 변경 옵션은 제외한다.
    if canonical_name(name).startswith("세트변경"):
        return False

    # 추가 옵션 설명을 제거한 후 구성 음식을 분리한다.
    name = remove_option_descriptions(name)

    # '+' 등으로 구분된 세트 메뉴는 구성 음식별로 확인한다.
    # 예: 돈까스 + 우동 세트
    components = split_menu_components(name)

    for component in components:

        if is_option_menu(component):
            continue

        compact = canonical_name(component)

        # 포함 일치: 다른 단어와 결합할 수 있다.
        included = any(
            term in compact for term in include_terms
        )

        # 독립 일치: 다른 단어 내부의 표현은 제외한다.
        word_matched = any(
            matches_word_term(component, term)
            for term in (word_terms or ())
        )

        # 완전 일치: 구성 음식의 전체 이름을 비교한다.
        exact_matched = compact in (exact_terms or set())

        included = included or word_matched or exact_matched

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

        # 독립 일치에서는 원래 단어 경계를 유지한다.
        word_terms = {
            normalize(expression)
            for term in rule.get("include_word", [])
            for expression in (
                term,
                *aliases.get(normalize(term), []),
            )
            if normalize(expression)
        }

        exact_terms = expand_group_terms(
            rule.get("include_exact", []),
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
                word_terms,
                exact_terms,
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

    raw_groups = load_rules()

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

    if all(isinstance(rule, dict) and "parents" in rule for rule in raw_groups.values()):
        groups = build_catalog_menu_groups(catalog, raw_groups, load_menu_exceptions())

        # 메뉴군 별칭은 동일한 등록 메뉴 목록을 찾기 위한 입력 표현이다.
        # 개별 메뉴의 별칭 사전에 섞으면 특정 메뉴의 판매 범위가 달라질 수 있다.
        for group, rule in raw_groups.items():
            for alias in rule["aliases"]:
                groups.setdefault(normalize(alias), list(groups[group]))
    else:
        groups = build_menu_groups(raw_groups, catalog, aliases)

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


# ------------------------------------------------------------
# 6. 감성·속성 표현 사전 로딩 및 검증
# ------------------------------------------------------------

def load_sentiment_attributes() -> dict[str, SentimentAttributeRule]:
    """리뷰의 속성별 감성 분석에 사용할 사전을 반환한다."""

    # 1. 감성 사전 파일의 위치를 설정한다.
    directory = (
        Path(__file__).resolve().parents[3]
        / "dictionaries"
    )

    # 2. JSON 파일을 읽어 Python 딕셔너리로 변환한다.
    raw = json.loads(
        (directory / "sentiment_attributes.json")
        .read_text(encoding="utf-8")
    )

    # 3. 최상위 사전 구조를 확인한다.
    if not isinstance(raw, dict):
        raise ValueError("감성 사전은 딕셔너리 형태여야 합니다.")

    attributes = raw.get("attributes")

    if not isinstance(attributes, dict):
        raise ValueError("감성 사전에 attributes 항목이 필요합니다.")

    # 4. 필수 평가 속성 12개가 등록되어 있는지 확인한다.
    required_attributes = {
        "맛",
        "양",
        "가격",
        "식감",
        "신선도",
        "온도",
        "조리 상태",
        "서비스",
        "분위기",
        "청결",
        "대기",
        "공간",
    }

    missing = required_attributes - attributes.keys()

    if missing:
        raise ValueError(
            f"누락된 평가 속성: {sorted(missing)}"
        )

    # 5. 각 속성에 필요한 항목을 정의한다.
    term_fields = (
        "attribute_terms",
        "positive_terms",
        "negative_terms",
        "context_terms",
    )

    validated = {}

    for attribute, rule in attributes.items():

        # 각 속성의 정보는 딕셔너리 형태여야 한다.
        if not isinstance(rule, dict):
            raise ValueError(
                f"{attribute}: 잘못된 속성 구조"
            )

        # 평가 대상은 메뉴, 매장 또는 둘 다여야 한다.
        target = rule.get("target")

        if target not in ("menu", "place", "both"):
            raise ValueError(
                f"{attribute}: 잘못된 평가 대상"
            )

        prepared_terms = {}

        # 6. 표현 목록의 자료형과 내용을 검증한다.
        for field in term_fields:

            terms = rule.get(field)

            if not isinstance(terms, list):
                raise ValueError(
                    f"{attribute}: {field}는 리스트여야 합니다."
                )

            if any(
                not isinstance(term, str) or not term.strip()
                for term in terms
            ):
                raise ValueError(
                    f"{attribute}: {field}에 잘못된 표현이 있습니다."
                )

            # 표기를 정리하고 중복 표현을 제거한다.
            prepared_terms[field] = list(dict.fromkeys(
                normalize(term)
                for term in terms
            ))

        # 7. 동일한 표현이 서로 다른 감성으로 등록됐는지 확인한다.
        positive = set(prepared_terms["positive_terms"])
        negative = set(prepared_terms["negative_terms"])
        context = set(prepared_terms["context_terms"])

        conflicts = (
            (positive & negative)
            | (positive & context)
            | (negative & context)
        )

        if conflicts:
            raise ValueError(
                f"{attribute}: 감성 분류가 중복된 표현 "
                f"{sorted(conflicts)}"
            )

        # 8. 검증이 완료된 속성 정보를 저장한다.
        validated[attribute] = {
            "target": target,
            "attribute_terms": prepared_terms["attribute_terms"],
            "positive_terms": prepared_terms["positive_terms"],
            "negative_terms": prepared_terms["negative_terms"],
            "context_terms": prepared_terms["context_terms"],
        }

    return validated