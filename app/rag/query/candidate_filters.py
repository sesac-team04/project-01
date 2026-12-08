"""Check explicit numeric conditions against the local CSV candidate facts."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from operator import ge, gt, le, lt
import re

from .constraints import QueryLimit
from .matching import normalize

_OPERATORS = {"ge": ge, "gt": gt, "le": le, "lt": lt}
_SINGLE_PRICE = re.compile(r"(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)\s*원?")


@dataclass(frozen=True)
class MenuCondition:
    names: frozenset[str] = frozenset()
    price_limits: tuple[QueryLimit, ...] = ()


def _distance(raw: str | None) -> Decimal | None:
    if raw is None:
        return None
    try:
        distance = Decimal(raw)
    except InvalidOperation:
        return None
    return distance if distance.is_finite() and distance >= 0 else None


def _price(raw: str | None) -> Decimal | None:
    text = normalize(raw or "")
    if not _SINGLE_PRICE.fullmatch(text):
        return None
    return Decimal(text.removesuffix("원").strip().replace(",", ""))


def eligible_place_ids(
    place_ids: Iterable[str],
    *,
    limits: Iterable[QueryLimit],
    campus_distances: Mapping[str, str],
    menus_by_place: Mapping[str, Iterable[tuple[str, str | None]]],
    requested_menus: Iterable[str] = (),
    excluded_place_menus: Iterable[str] = (),
    menu_conditions: Iterable[MenuCondition] = (),
) -> set[str]:
    """Apply all distance bounds and check all price bounds against one menu row."""
    limits = tuple(limits)
    distance_limits = tuple(bound for bound in limits if bound.kind == "distance_m")
    price_limits = tuple(bound for bound in limits if bound.kind == "price_krw")
    names = {normalize(name) for name in requested_menus}
    conditions = list(menu_conditions)
    if price_limits or names:
        conditions.append(MenuCondition(frozenset(names), price_limits))
    forbidden = {normalize(name) for name in excluded_place_menus}
    eligible = set()
    for place_id in place_ids:
        if distance_limits and not _within(_distance(campus_distances.get(place_id)), distance_limits):
            continue
        if conditions or forbidden:
            rows = [(normalize(name), raw) for name, raw in menus_by_place.get(place_id, ())]
            if forbidden and (not rows or any(name in forbidden for name, _ in rows)):
                continue
            if not all(
                any((not condition.names or name in condition.names) and
                    (not condition.price_limits or _within(_price(raw), condition.price_limits))
                    for name, raw in rows)
                for condition in conditions
            ):
                continue
        eligible.add(place_id)
    return eligible


def _within(number: Decimal | None, bounds: tuple[QueryLimit, ...]) -> bool:
    return number is not None and all(_OPERATORS[bound.operator](number, bound.value) for bound in bounds)
