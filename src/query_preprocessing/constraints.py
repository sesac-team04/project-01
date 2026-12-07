"""Extract explicit price and distance limits from a search query."""

from dataclasses import dataclass
from decimal import Decimal
import re
from typing import Literal

from .matching import normalize


@dataclass(frozen=True)
class QueryLimit:
    kind: Literal["price_krw", "distance_m"]
    value: Decimal
    operator: Literal["le", "lt", "ge", "gt"]
    expression: str


_OPERATORS: dict[str, Literal["le", "lt", "ge", "gt"]] = {
    "이하": "le", "미만": "lt", "이상": "ge", "초과": "gt", "이내": "le",
}
_NUMBER = r"(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:\.[0-9]+)?"
_COMPOUND_PRICE = (
    r"(?P<ten_thousands>[0-9]+)\s*만\s*"
    r"(?:(?P<thousands>[1-9])\s*천(?:\s*(?P<remainder>[0-9]{1,3}))?"
    r"|(?P<won_remainder>[0-9]{1,4}))\s*원"
)
_LIMIT = re.compile(
    rf"(?<![0-9.,+−-])(?:{_COMPOUND_PRICE}|(?P<amount>{_NUMBER})?\s*"
    r"(?P<unit>만\s*원|천\s*원|원|km|킬로미터|m|미터))\s*"
    r"(?P<operator>이하|미만|이상|초과|이내)"
    r"(?=(?:이고|이며|인|로|로는)(?![0-9a-z가-힣])|[^0-9a-z가-힣]|$)"
)
_MULTIPLIERS = {"만원": 10000, "천원": 1000, "원": 1,
                "km": 1000, "킬로미터": 1000, "m": 1, "미터": 1}
_RANGE_PREFIX = re.compile(r"[0-9원m터]\s*(?:[-~∼–—]|부터)\s*$")
_SIGNED_PREFIX = re.compile(r"[+−-]\s*$")
_PRICE_FRAGMENT_PREFIX = re.compile(r"[0-9일이삼사오육칠팔구십백천만]\s*[십백천만억조]\s*$")
_EXCLUDED_LIMIT = re.compile(
    r"\s*(?:[,，]\s*)?(?:(?:그런\s*(?:데|곳)|조건)\s*(?:는|은|을|를)?\s*)?"
    r"(?:제외|빼|말고|대신|피하고|싫)"
)
_CAMPUS_ORIGINS = {"서대문캠퍼스", "청년취업사관학교서대문캠퍼스"}
_DISTANCE_ORIGIN = re.compile(
    r"(?<![0-9a-z가-힣])(?P<origin>서대문\s+캠퍼스|[a-z가-힣][0-9a-z가-힣·-]*)"
    r"(?:에서(?:부터)?|으로부터|로부터|까지|\s*(?:기준(?:으로)?|반경))"
    r"(?=\s|[0-9,.)]|$)"
)
_TRAILING_DISTANCE_ORIGIN = re.compile(r"^\s*\(\s*([^()]*)\)")


def _uses_campus_origin(prefix: str, suffix: str) -> bool:
    origins = list(_DISTANCE_ORIGIN.finditer(prefix))
    # A parenthetical origin immediately after the bound applies to that bound.
    trailing = _TRAILING_DISTANCE_ORIGIN.match(suffix)
    if trailing:
        origins.extend(_DISTANCE_ORIGIN.finditer(trailing[1].strip()))
    if not origins:
        return True
    match = origins[-1]
    if match["origin"] == "캠퍼스":
        # A qualified name such as '홍대 캠퍼스' is not the bare campus reference.
        before = match.string[:match.start()].rstrip()
        return not before or before[-1] in ",;.!?"
    return match["origin"].replace(" ", "") in _CAMPUS_ORIGINS


def extract_query_limits(query: str) -> list[QueryLimit]:
    """Return each explicit bound in query order without applying it to search."""
    normalized = normalize(query)
    limits = []
    for match in _LIMIT.finditer(normalized):
        amount, unit, operator = match.group("amount", "unit", "operator")
        if _EXCLUDED_LIMIT.match(normalized, match.end()):
            continue
        prefix = normalized[:match.start()]
        if _RANGE_PREFIX.search(prefix) or _SIGNED_PREFIX.search(prefix):
            continue
        if (unit is None or unit.endswith("원")) and _PRICE_FRAGMENT_PREFIX.search(prefix):
            continue
        ten_thousands = match["ten_thousands"]
        if ten_thousands is not None:
            value = (Decimal(ten_thousands) * 10000
                     + Decimal(match["thousands"] or "0") * 1000
                     + Decimal(match["remainder"] or match["won_remainder"] or "0"))
            unit = "원"
        else:
            unit = unit.replace(" ", "")
            if amount is None and (
                unit != "만원" or (match.start() and normalized[match.start() - 1].isalnum())
            ):
                continue
            value = Decimal(amount.replace(",", "") if amount is not None else "1")
            value *= _MULTIPLIERS[unit]
        kind = "price_krw" if unit.endswith("원") else "distance_m"
        if kind == "price_krw" and operator == "이내":
            continue
        if kind == "distance_m" and not _uses_campus_origin(prefix, normalized[match.end():]):
            continue
        limits.append(QueryLimit(kind, value, _OPERATORS[operator], match.group().strip()))
    return limits
