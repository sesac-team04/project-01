"""Expand mentions of menu names from the supplied catalog."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
import re

from .matching import (
    PARTICLES,
    exclusion_end,
    mention_matches,
    normalize,
)
from .dictionaries import canonical_name


_MENU_SUFFIXES = (
    "집",
    "전문점",
    *(f"집{particle}" for particle in PARTICLES),
    *(f"전문점{particle}" for particle in PARTICLES),
    *PARTICLES,
)

_LIST_SEPARATOR = re.compile(
    r"\s*(?:[,·/]|과|와|하고|이랑|랑|그리고|또는|혹은|이나|나)\s*"
)

_PLACE_EXCLUSION = re.compile(
    r"\s*(?:파는|판매하는|판매 중인|취급하는)"
    r"\s*(?:곳|매장|식당)(?:은|는|을|를)?"
    r"\s*(?:빼고|빼줘|말고|제외(?:하고|해\s*줘)?)"
    r"(?![a-z가-힣])"
)


# ------------------------------------------------------------
# 1. 메뉴 분석 결과 구조
# ------------------------------------------------------------

@dataclass
class MenuMatches:
    catalog: dict[str, tuple[str, ...]]
    included: set[str]
    excluded: set[str]
    store_excluded: set[str]
    included_spans: list[tuple[int, int]]
    excluded_spans: list[tuple[int, int]]


@dataclass(frozen=True)
class MenuMention:
    names: frozenset[str]
    start: int
    end: int


@dataclass
class MenuAnalysis:
    keywords: list[str]
    mentions: list[MenuMention]
    store_exclusions: list[str]
    ranking_text: str
    unresolved_terms: list[str] = field(default_factory=list)


# ------------------------------------------------------------
# 2. 실제 메뉴와 검색 표현 연결
# ------------------------------------------------------------

def _build_menu_terms(
    menu_names: Iterable[str],
    menu_aliases: Mapping[str, Iterable[str]] | None,
) -> dict[str, tuple[str, ...]]:
    """실제 판매 메뉴에 검색 가능한 별칭을 연결한다."""

    aliases = {
        normalize(name): tuple(map(normalize, terms))
        for name, terms in (menu_aliases or {}).items()
    }

    # 별칭을 비교용 메뉴명 기준으로 미리 정리한다.
    alias_index = {}

    for name, terms in aliases.items():

        canonical = canonical_name(name)

        alias_index.setdefault(
            canonical, set()
        ).update((name, *terms))

        # 별칭으로 입력한 경우에도 원래 메뉴를 찾는다.
        for term in terms:

            alias_index.setdefault(
                canonical_name(term), set()
            ).update((name, *terms))

    menu_terms = {}

    for raw_name in menu_names:

        if not isinstance(raw_name, str):
            continue

        name = normalize(raw_name)

        if not name:
            continue

        canonical = canonical_name(name)

        # 실제 메뉴를 인식하기 위한 검색 표현
        terms = {
            name,
            canonical,
            *alias_index.get(canonical, ()),
        }

        menu_terms[name] = tuple(
            sorted(filter(None, terms))
        )

    return menu_terms


# ------------------------------------------------------------
# 3. 상위 메뉴군 및 별칭 연결
# ------------------------------------------------------------

def _normalize_menu_groups(
    menu_groups: Mapping[str, Iterable[str]] | None,
    menu_aliases: Mapping[str, Iterable[str]] | None = None,
) -> dict[str, tuple[str, ...]]:
    """상위 메뉴군을 정규화하고 별칭을 연결한다."""

    aliases = {
        normalize(name): tuple(map(normalize, terms))
        for name, terms in (menu_aliases or {}).items()
    }

    groups = {}

    for group, members in (menu_groups or {}).items():

        group = normalize(group)

        normalized_members = tuple(
            dict.fromkeys(map(normalize, members))
        )

        group_terms = {
            group,
            *aliases.get(group, ()),
        }

        for term in group_terms:

            previous = groups.get(term, ())

            groups[term] = tuple(
                dict.fromkeys(
                    (*previous, *normalized_members)
                )
            )

    return groups


# ------------------------------------------------------------
# 4. 사용자 입력에서 메뉴 표현 찾기
# ------------------------------------------------------------


# 메뉴 판매 행위를 나타내는 동사 표현
_SALE_VERB = re.compile(
    r"(?<![0-9a-z가-힣])"
    r"(?:파는|팔고|팔아서|팔아주는|"
    r"판매하는|판매하고|취급하는|취급하고)"
    r"(?![0-9a-z가-힣])"
)


def _menu_mention_matches(query, term, suffixes):
    """메뉴명과 판매 행위를 나타내는 표현을 구분한다."""

    # 문장 안에서 판매 행위를 나타내는 위치를 확인한다.
    verb_spans = [
        match.span()
        for match in _SALE_VERB.finditer(query)
    ]

    for match in mention_matches(query, term, suffixes):

        start, end = match.span("term")

        # 판매 행위를 나타내는 동사 내부의 표현은
        # 독립적인 메뉴 조건으로 처리하지 않는다.
        if any(
            verb_start <= start
            and end <= verb_end
            and match.end() <= verb_end
            and query[verb_end:].lstrip().startswith(
                ("곳", "식당", "매장", "가게", "음식점")
            )
            for verb_start, verb_end in verb_spans
        ):
            continue

        yield match


def _match_menu_terms(
    query: str,
    menu_names: Iterable[str],
    menu_aliases: Mapping[str, Iterable[str]] | None,
    menu_groups: Mapping[str, Iterable[str]] | None = None,
) -> MenuMatches:

    # 실제 등록 메뉴만 검색 대상으로 사용한다.
    menu_terms = _build_menu_terms(
        menu_names,
        menu_aliases,
    )

    # 사용자 입력에 등장하는 메뉴 표현을 찾는다.
    terms_in_query = {
        term
        for terms in menu_terms.values()
        for term in terms
        if term in query
    }

    groups = menu_groups or {}

    # 상위 메뉴군 검색 표현도 포함한다.
    terms_in_query.update(
        group
        for group in groups
        if group and group in query
    )

    matches = [
        match
        for term in sorted(terms_in_query)
        for match in _menu_mention_matches(
            query,
            term,
            _MENU_SUFFIXES,
        )
    ]

    # 특정 메뉴를 판매하는 매장 자체를 제외하는 표현
    store_clauses = {
        match.end(): clause
        for match in matches
        if (
            clause := _PLACE_EXCLUSION.match(
                query,
                match.end(),
            )
        ) is not None
    }

    excluded_starts = set()
    store_excluded_starts = set()

    included_terms = set()
    excluded_terms = set()
    store_excluded = set()

    included_spans = []
    excluded_spans = []

    # --------------------------------------------------------
    # 5. 메뉴 포함 및 제외 요청 구분
    # --------------------------------------------------------

    # 뒤에서부터 확인하여 여러 메뉴의 동시 제외를 처리한다.
    # 예: 초밥과 라멘 말고 우동
    for match in sorted(
        matches,
        key=lambda item: item.start(),
        reverse=True,
    ):

        if any(
            start <= match.start()
            and match.end("term") <= clause.end()
            for start, clause in store_clauses.items()
        ):
            continue

        # 구체적인 메뉴명 내부의 짧은 표현은
        # 별도의 메뉴 요청으로 처리하지 않는다.
        # 예: 연어초밥 내부의 초밥
        if any(
            other.start() <= match.start()
            and match.end("term") <= other.end("term")
            and len(other["term"]) > len(match["term"])
            for other in matches
        ):
            continue

        following_exclusions = {
            end
            for end in excluded_starts
            if end >= match.end("term")
            and _LIST_SEPARATOR.fullmatch(
                query[match.end("term"):end]
            )
        }

        store_clause = store_clauses.get(match.end())

        if (
            store_clause
            or following_exclusions.intersection(
                store_excluded_starts
            )
        ):
            store_excluded_starts.add(match.start())
            store_excluded.add(match["term"])

        clause_end = (
            store_clause.end()
            if store_clause
            else exclusion_end(query, match.end())
        )

        # 제외 요청
        if clause_end is not None or following_exclusions:

            span_end = max(
                following_exclusions,
                default=match.end(),
            )

            excluded_spans.append((
                match.start(),
                max(
                    span_end,
                    clause_end or match.end(),
                ),
            ))

            excluded_starts.add(match.start())
            excluded_terms.add(match["term"])

        # 포함 요청
        else:
            included_terms.add(match["term"])

            included_spans.append((
                match.start(),
                match.end("term"),
            ))

    return MenuMatches(
        catalog=menu_terms,
        included=included_terms,
        excluded=excluded_terms,
        store_excluded=store_excluded,
        included_spans=included_spans,
        excluded_spans=excluded_spans,
    )


# ------------------------------------------------------------
# 6. 제외할 실제 메뉴명 확인
# ------------------------------------------------------------

def _excluded_catalog_names(
    matches: MenuMatches,
    excluded: set[str],
    groups: Mapping[str, Iterable[str]],
) -> list[str]:

    excluded_groups = excluded - matches.included

    excluded_members = {
        member
        for group, members in groups.items()
        if group in excluded_groups
        for member in members
    }

    return [
        name
        for name, terms in matches.catalog.items()
        if (
            name in excluded_members
            or excluded.intersection(terms)
        )
        and not matches.included.intersection(terms)
    ]


# ------------------------------------------------------------
# 7. 메뉴 검색어 확장 및 최종 분석
# ------------------------------------------------------------

def analyze_menu_query(
    query: str,
    menu_names: Iterable[str],
    menu_aliases: Mapping[str, Iterable[str]] | None,
    menu_groups: Mapping[str, Iterable[str]] | None = None,
) -> MenuAnalysis:
    """사용자 입력에서 메뉴 검색 조건을 추출한다."""

    query = normalize(query)

    groups = _normalize_menu_groups(
        menu_groups,
        menu_aliases,
    )

    matches = _match_menu_terms(
        query,
        menu_names,
        menu_aliases,
        groups,
    )

    excluded_names = set(
        _excluded_catalog_names(
            matches,
            matches.excluded,
            groups,
        )
    )

    keywords = []
    mentions = []
    unresolved_terms = []

    # --------------------------------------------------------
    # 7-1. 실제 등록 메뉴 검색
    # --------------------------------------------------------

    for start, end in sorted(
        set(matches.included_spans),
        key=lambda span: (span[0], -span[1]),
    ):

        if mentions and end <= mentions[-1].end:
            continue

        term = query[start:end]

        # 직접 입력한 메뉴와 별칭에 해당하는 실제 메뉴
        direct_names = [
            name
            for name, aliases in matches.catalog.items()
            if term in aliases
        ]

        # 상위 메뉴군에 속하는 실제 메뉴
        group_names = [
            member
            for member in groups.get(term, ())
            if member in matches.catalog
        ]

        # 실제 등록 메뉴의 순서를 유지하며 중복을 제거한다.
        names = list(dict.fromkeys(
            (*direct_names, *group_names)
        ))

        # 제외 요청에 해당하는 메뉴 제거
        names = [
            name
            for name in names
            if name not in excluded_names
        ]

        if not names:
            unresolved_terms.append(term)
            continue

        # 실제 판매 메뉴만 메뉴 조건으로 저장한다.
        mentions.append(
            MenuMention(
                names=frozenset(names),
                start=start,
                end=end,
            )
        )

        # 검색 결과에는 실제 등록 메뉴명만 추가한다.
        keywords.extend(names)

    # --------------------------------------------------------
    # 7-2. 명시적으로 등록된 별칭 검색
    # --------------------------------------------------------

    # 실제 판매 메뉴를 찾지 못한 경우에도
    # 사전에 등록된 별칭은 검색용 키워드로 활용한다.
    #
    # 단, 실제 판매 메뉴로 판단하지 않으므로
    # mentions에는 추가하지 않는다.

    for raw_name, raw_aliases in (
        menu_aliases or {}
    ).items():

        name = normalize(raw_name)

        aliases = tuple(
            normalize(alias)
            for alias in raw_aliases
        )

        expressions = tuple(dict.fromkeys(
            (name, *aliases)
        ))

        for expression in expressions:

            if not expression or expression not in query:
                continue

            for match in _menu_mention_matches(
                query,
                expression,
                _MENU_SUFFIXES,
            ):

                start = match.start()
                end = match.end("term")

                # 제외 요청은 검색어로 확장하지 않는다.
                if exclusion_end(
                    query, match.end()
                ) is not None:
                    continue

                if any(
                    start < excluded_end
                    and end > excluded_start
                    for excluded_start, excluded_end
                    in matches.excluded_spans
                ):
                    continue

                # 이미 실제 메뉴로 처리한 표현은
                # 별칭으로 다시 확장하지 않는다.
                if any(
                    start < mention.end
                    and end > mention.start
                    for mention in mentions
                ):
                    continue

                unresolved_terms.append(expression)
                keywords.extend(expressions)

    # --------------------------------------------------------
    # 7-3. 제외 표현 제거
    # --------------------------------------------------------

    # 기존 위치 정보를 유지하기 위해 공백으로 대체한다.
    ranking = list(query)

    for start, end in matches.excluded_spans:
        ranking[start:end] = " " * (end - start)

    # --------------------------------------------------------
    # 7-4. 최종 분석 결과 반환
    # --------------------------------------------------------

    return MenuAnalysis(
        keywords=list(dict.fromkeys(keywords)),
        mentions=mentions,
        store_exclusions=_excluded_catalog_names(
            matches,
            matches.store_excluded,
            groups,
        ),
        ranking_text="".join(ranking),
        unresolved_terms=list(dict.fromkeys(unresolved_terms)),
    )


# ------------------------------------------------------------
# 8. 외부 호출용 함수
# ------------------------------------------------------------

def menu_keywords(
    query: str,
    menu_names: Iterable[str],
    menu_aliases: Mapping[str, Iterable[str]] | None,
    menu_groups: Mapping[str, Iterable[str]] | None = None,
) -> list[str]:
    """확장된 메뉴 검색어를 반환한다."""

    return analyze_menu_query(
        query,
        menu_names,
        menu_aliases,
        menu_groups,
    ).keywords


def extract_excluded_menus(
    query: str,
    *,
    menu_names: Iterable[str] = (),
    menu_aliases: Mapping[str, Iterable[str]] | None = None,
    menu_groups: Mapping[str, Iterable[str]] | None = None,
) -> list[str]:
    """제외 요청에 해당하는 실제 메뉴명을 반환한다."""

    groups = _normalize_menu_groups(
        menu_groups,
        menu_aliases,
    )

    matches = _match_menu_terms(
        normalize(query),
        menu_names,
        menu_aliases,
        groups,
    )

    return _excluded_catalog_names(
        matches,
        matches.excluded,
        groups,
    )