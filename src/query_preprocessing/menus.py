"""Expand mentions of menu names from the supplied catalog."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
import re

from .matching import PARTICLES, exclusion_end, mention_matches, normalize

_MENU_SUFFIXES = ("집", "전문점", *(f"집{particle}" for particle in PARTICLES), *PARTICLES)
_LIST_SEPARATOR = re.compile(r"\s*(?:[,·/]|과|와|하고|이랑|랑|그리고)\s*")
_PLACE_EXCLUSION = re.compile(
    r"\s*(?:파는|판매하는|판매 중인|취급하는)\s*(?:곳|매장|식당)(?:은|는|을|를)?"
    r"\s*(?:빼고|빼줘|말고|제외(?:하고|해\s*줘)?)(?![a-z가-힣])"
)


@dataclass
class MenuMatches:
    catalog: dict[str, tuple[str, ...]]
    included: set[str]
    excluded: set[str]
    store_excluded: set[str]
    included_spans: list[tuple[int, int]]
    excluded_spans: list[tuple[int, int]]


def _match_menu_terms(
    query: str,
    menu_names: Iterable[str],
    menu_aliases: Mapping[str, Iterable[str]] | None,
    menu_groups: Mapping[str, Iterable[str]] | None = None,
) -> MenuMatches:
    menus = dict.fromkeys(map(normalize, menu_names), ())
    if menu_aliases is not None:
        menus.update((normalize(name), aliases) for name, aliases in menu_aliases.items())

    menu_terms = {}
    for name, aliases in menus.items():
        menu_terms[name] = tuple(dict.fromkeys(filter(None, (name, *map(normalize, aliases)))))

    terms_in_query = {term for terms in menu_terms.values() for term in terms if term in query}
    groups = menu_groups or {}
    groups_in_query = {group for group in groups if group and group in query}
    terms_in_query.update(groups_in_query)
    specific_names = {name for members in groups.values() for name in members if name in menu_terms}
    matches = [match for term in terms_in_query for match in mention_matches(query, term, _MENU_SUFFIXES)]
    excluded_starts = set()
    store_excluded_starts = set()
    excluded_terms = set()
    store_excluded = set()
    included_spans = []
    excluded_spans = []
    included_terms = set()
    # Walk backwards so the exclusion after the last item also covers earlier items in its list.
    for match in sorted(matches, key=lambda item: item.start(), reverse=True):
        # A shorter name inside an explicit child menu is not a separate request.
        if any(
            other.start() <= match.start() and match.end("term") <= other.end("term")
            and len(other["term"]) > len(match["term"])
            and (other["term"] in specific_names or match["term"] in groups_in_query)
            for other in matches
        ):
            continue
        following_exclusions = {
            end for end in excluded_starts
            if end >= match.end("term") and _LIST_SEPARATOR.fullmatch(query[match.end("term"):end])
        }
        store_clause = _PLACE_EXCLUSION.match(query, match.end())
        if store_clause or following_exclusions.intersection(store_excluded_starts):
            store_excluded_starts.add(match.start())
            store_excluded.add(match["term"])
        clause_end = store_clause.end() if store_clause else exclusion_end(query, match.end())
        if clause_end is not None or following_exclusions:
            excluded_spans.append((match.start(), clause_end if clause_end is not None else match.end()))
            excluded_starts.add(match.start())
            excluded_terms.add(match["term"])
        else:
            included_terms.add(match["term"])
            included_spans.append((match.start(), match.end("term")))
    return MenuMatches(menu_terms, included_terms, excluded_terms, store_excluded, included_spans, excluded_spans)


def _normalize_menu_groups(menu_groups: Mapping[str, Iterable[str]] | None) -> dict[str, tuple[str, ...]]:
    return {
        normalize(group): tuple(dict.fromkeys(map(normalize, members)))
        for group, members in (menu_groups or {}).items()
    }


def menu_keywords(
    query: str,
    menu_names: Iterable[str],
    menu_aliases: Mapping[str, Iterable[str]] | None,
    menu_groups: Mapping[str, Iterable[str]] | None = None,
) -> list[str]:
    groups = _normalize_menu_groups(menu_groups)
    matches = _match_menu_terms(query, menu_names, menu_aliases, groups)
    keywords = [term for terms in matches.catalog.values() if matches.included.intersection(terms) for term in terms]
    for group, members in groups.items():
        if group not in matches.included:
            continue
        for member in members:
            terms = matches.catalog.get(member)
            if terms and not matches.excluded.intersection(terms):
                keywords.append(member)
    return keywords


def extract_excluded_menus(
    query: str,
    *,
    menu_names: Iterable[str] = (),
    menu_aliases: Mapping[str, Iterable[str]] | None = None,
    menu_groups: Mapping[str, Iterable[str]] | None = None,
) -> list[str]:
    """Return normalized catalog names for menus mentioned only as exclusions."""
    groups = _normalize_menu_groups(menu_groups)
    matches = _match_menu_terms(normalize(query), menu_names, menu_aliases, groups)
    return _excluded_catalog_names(matches, matches.excluded, groups)


def _excluded_catalog_names(
    matches: MenuMatches, excluded: set[str], groups: Mapping[str, Iterable[str]],
) -> list[str]:
    excluded_groups = excluded - matches.included
    excluded_members = {member for group, members in groups.items()
                        if group in excluded_groups for member in members}
    return [
        name
        for name, terms in matches.catalog.items()
        if (name in excluded_members or excluded.intersection(terms))
        and not matches.included.intersection(terms)
    ]
