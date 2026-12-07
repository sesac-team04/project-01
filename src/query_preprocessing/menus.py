"""Expand mentions of menu names from the supplied catalog."""

from collections.abc import Iterable, Mapping
import re

from .matching import PARTICLES, exclusion_follows, mention_matches, normalize

_MENU_SUFFIXES = ("집", "전문점", *(f"집{particle}" for particle in PARTICLES), *PARTICLES)
_LIST_SEPARATOR = re.compile(r"\s*(?:[,·/]|과|와|하고|이랑|랑|그리고)\s*")


def _match_menu_terms(
    query: str,
    menu_names: Iterable[str],
    menu_aliases: Mapping[str, Iterable[str]] | None,
    menu_groups: Mapping[str, Iterable[str]] | None = None,
) -> tuple[dict[str, tuple[str, ...]], set[str], set[str]]:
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
    excluded_terms = set()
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
        grouped_exclusion = any(
            end >= match.end("term") and _LIST_SEPARATOR.fullmatch(query[match.end("term"):end])
            for end in excluded_starts
        )
        if grouped_exclusion or exclusion_follows(query, match.end()):
            excluded_starts.add(match.start())
            excluded_terms.add(match["term"])
        else:
            included_terms.add(match["term"])
    return menu_terms, included_terms, excluded_terms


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
    menu_terms, included_terms, excluded_terms = _match_menu_terms(query, menu_names, menu_aliases, groups)
    keywords = [term for terms in menu_terms.values() if included_terms.intersection(terms) for term in terms]
    for group, members in groups.items():
        if group not in included_terms:
            continue
        for member in members:
            terms = menu_terms.get(member)
            if terms and not excluded_terms.intersection(terms):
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
    menu_terms, included_terms, excluded_terms = _match_menu_terms(
        normalize(query), menu_names, menu_aliases, groups
    )
    excluded_groups = excluded_terms - included_terms
    excluded_members = {member for group, members in groups.items()
                        if group in excluded_groups for member in members}
    return [
        name
        for name, terms in menu_terms.items()
        if (name in excluded_members or excluded_terms.intersection(terms))
        and not included_terms.intersection(terms)
    ]
