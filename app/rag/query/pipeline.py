"""Assemble search input fields from the query and matched expressions."""

from collections.abc import Iterable, Mapping
from typing import TypedDict

from .matching import normalize
from .menus import menu_keywords
from .purposes import visit_purposes
from .dictionaries import PurposeRule, EvidenceRule


# ------------------------------------------------------------
# 1. 검색 입력값의 반환 구조
# ------------------------------------------------------------

class SearchQueryFields(TypedDict):
    raw_query: str
    expanded_keywords: list[str]
    purpose_tags: list[str]


# ------------------------------------------------------------
# 2. 사용자 입력 전처리 파이프라인
# ------------------------------------------------------------

def preprocess_query(
    query: str,
    *,
    menu_names: Iterable[str] = (),
    menu_aliases: Mapping[str, Iterable[str]] | None = None,
    purpose_terms: Mapping[str, PurposeRule | Iterable[str]] | None = None,
    menu_groups: Mapping[str, Iterable[str]] | None = None,
    direct_purpose_terms: Mapping[str, Iterable[str]] | None = None,
    preference_terms: Mapping[str, EvidenceRule | Iterable[str]] | None = None,
    facility_terms: Mapping[str, EvidenceRule | Iterable[str]] | None = None,
) -> SearchQueryFields:
    """검색에 필요한 입력값을 구성한다."""


    # --------------------------------------------------------
    # 2-1. 사용자 입력 정규화 및 검증
    # --------------------------------------------------------

    normalized = normalize(query)

    if not normalized:
        raise ValueError("검색어를 입력해 주세요.")


    # --------------------------------------------------------
    # 2-2. 메뉴 검색어 추출 및 확장
    # --------------------------------------------------------

    menus = menu_keywords(
        normalized,
        menu_names,
        menu_aliases,
        menu_groups,
    )


    # --------------------------------------------------------
    # 2-3. 방문 목적 및 검색 조건 추출
    # --------------------------------------------------------

    tags, purpose_keywords = visit_purposes(
        normalized,
        purpose_terms,
        direct_purpose_terms,
        preference_terms,
        facility_terms,
    )


    # --------------------------------------------------------
    # 2-4. 검색 입력값 통합 및 반환
    # --------------------------------------------------------

    return {
        "raw_query": query,
        "expanded_keywords": list(
            dict.fromkeys([
                *menus,
                *purpose_keywords,
            ])
        ),
        "purpose_tags": tags,
    }