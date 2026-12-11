"""Extract explicit price and distance limits from a search query."""

from dataclasses import dataclass
from decimal import Decimal
from math import ceil, floor
import re
from typing import Literal

from .matching import normalize


@dataclass(frozen=True)
class QueryLimit:
    kind: Literal["price_krw", "distance_m"]
    value: Decimal
    operator: Literal["le", "lt", "ge", "gt"]
    expression: str


@dataclass(frozen=True)
class LocatedLimit:
    limit: QueryLimit
    start: int
    end: int


_OPERATORS: dict[str, Literal["le", "lt", "ge", "gt"]] = {
    "이하": "le", "미만": "lt", "이상": "ge", "초과": "gt", "이내": "le",
}
_NUMBER = r"(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:\.[0-9]+)?"
_KOREAN_DIGITS = dict(zip("일이삼사오육칠팔구", "123456789"))
_COMPOUND_PRICE = (
    r"(?P<ten_thousands>[0-9]+)\s*만\s*"
    r"(?:(?P<thousands>[1-9])\s*천(?:\s*(?P<remainder>[0-9]{1,3}))?"
    r"|(?P<won_remainder>[0-9]{1,4}))\s*원"
)
_LIMIT = re.compile(
    rf"(?<![0-9.,+−-])(?:{_COMPOUND_PRICE}|(?P<amount>{_NUMBER}|[일이삼사오육칠팔구](?=\s*[만천]\s*원))?\s*"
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
    r"(?:제외|빼|말고|대신|피하고|싫|필요\s*없|원하지\s*않)"
)
_CAMPUS_ORIGINS = {"서대문캠퍼스", "청년취업사관학교서대문캠퍼스"}
_DISTANCE_ORIGIN = re.compile(
    r"(?<![0-9a-z가-힣])(?P<origin>서대문\s+캠퍼스|[a-z가-힣][0-9a-z가-힣·-]*)"
    r"(?:에서(?:부터)?|으로부터|로부터|까지|\s*(?:기준(?:으로)?|반경))"
    r"(?=\s|[0-9,.)]|$)"
)
_TRAILING_DISTANCE_ORIGIN = re.compile(r"^\s*\(\s*([^()]*)\)")
_PRICE_VALUE = rf"(?:[0-9]+\s*만\s*(?:[1-9]\s*천(?:\s*[0-9]{{1,3}})?|[0-9]{{1,4}})\s*원|(?:{_NUMBER}|[일이삼사오육칠팔구])?\s*[만천]\s*원|{_NUMBER}\s*원)"
_PRICE_RANGE = re.compile(
    rf"(?<![0-9a-z가-힣.,+−-])(?P<low>{_PRICE_VALUE})\s*[~∼–—-]\s*(?P<high>{_PRICE_VALUE})"
    r"(?:\s*(?P<upper_operator>이상|초과|이하|이내|미만))?"
    r"(?=인(?:\s|$)|[^0-9a-z가-힣]|$)"
)
_TIME_LIMIT = re.compile(r"(?:[0-9]+\s*(?:분|시간)|[한두세]\s*시간)\s*(?:이내|이하|미만|이상|초과)")
_BARE_LIMIT = re.compile(rf"(?<![0-9a-z가-힣])(?:{_PRICE_VALUE}|{_NUMBER}\s*(?:km|킬로미터|m|미터))(?![0-9a-z가-힣])")
_MVP_PRICE_CLAUSE = re.compile(
    rf"(?<![0-9a-z가-힣.,+−-])(?=\S)(?P<amount>{_PRICE_VALUE})\s*"
    rf"(?:에서\s*(?P<between>{_PRICE_VALUE})\s*사이"
    rf"|[~∼–—-]\s*(?P<range_end>{_PRICE_VALUE})(?:\s*(?P<range_operator>이하|이내|미만|이상|초과))?"
    r"|(?P<operator>이하|미만|이상|초과|이내))"
    r"(?=(?:이고|이며|인|로는|로)(?![0-9a-z가-힣])|[^0-9a-z가-힣]|$)"
)
_PRICE_ALTERNATIVE = re.compile(r"(?<![0-9a-z가-힣])(?:또는|혹은|아니면)(?![0-9a-z가-힣])")


def _limit_value(match: re.Match[str]) -> tuple[Decimal, str]:
    """Convert a matched amount to won or meters."""
    if match["ten_thousands"] is not None:
        value = (Decimal(match["ten_thousands"]) * 10000
                 + Decimal(match["thousands"] or "0") * 1000
                 + Decimal(match["remainder"] or match["won_remainder"] or "0"))
        return value, "원"
    unit = match["unit"].replace(" ", "")
    amount = match["amount"]
    text = _KOREAN_DIGITS.get(amount, amount) if amount is not None else "1"
    return Decimal(text.replace(",", "")) * _MULTIPLIERS[unit], unit


def _mvp_price_value(amount: str) -> Decimal | None:
    # _MVP_PRICE_CLAUSE and _LIMIT use the same price formats.
    match = _LIMIT.fullmatch(f"{amount.strip()} 이하")
    return _limit_value(match)[0] if match is not None else None


def extract_mvp_price_bounds(query: str) -> tuple[int | None, int | None]:
    """Return inclusive (minimum, maximum) in whole won, or empty bounds on failure."""
    normalized = normalize(query)
    lower = upper = None
    previous_end = None
    for match in _MVP_PRICE_CLAUSE.finditer(normalized):
        if _EXCLUDED_LIMIT.match(normalized, match.end()):
            continue
        prefix = normalized[:match.start()]
        if (_SIGNED_PREFIX.search(prefix) or _PRICE_FRAGMENT_PREFIX.search(prefix)
                or _RANGE_PREFIX.search(prefix) or re.search(r"원\s*에서\s*$", prefix)):
            continue
        if previous_end is not None and _PRICE_ALTERNATIVE.search(normalized[previous_end:match.start()]):
            return None, None
        previous_end = match.end()

        amount = _mvp_price_value(match["amount"])
        if amount is None:
            return None, None
        range_end = match["between"] or match["range_end"]
        if range_end is not None:
            end = _mvp_price_value(range_end)
            if end is None or match["range_operator"] in ("이상", "초과"):
                return None, None
            minimum = ceil(amount)
            maximum = ceil(end) - 1 if match["range_operator"] == "미만" else floor(end)
        elif match["operator"] in ("이상", "초과"):
            minimum = floor(amount) + 1 if match["operator"] == "초과" else ceil(amount)
            maximum = None
        else:
            minimum = None
            maximum = ceil(amount) - 1 if match["operator"] == "미만" else floor(amount)
        if minimum is not None:
            lower = minimum if lower is None else max(lower, minimum)
        if maximum is not None:
            upper = maximum if upper is None else min(upper, maximum)

    if upper is not None and upper < (lower if lower is not None else 0):
        return None, None
    return lower, upper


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
    located, _ = inspect_query_limits(normalize(query))
    return [item.limit for item in located]


def inspect_query_limits(normalized: str, *, origin_context: str = "") -> tuple[list[LocatedLimit], list[str]]:
    """Find bounds with offsets and describe recognized conditions we cannot apply."""
    limits = []
    issues = []
    ranges = list(_PRICE_RANGE.finditer(normalized))
    handled = [item.span() for item in ranges]
    for interval in ranges:
        if _EXCLUDED_LIMIT.match(normalized, interval.end()):
            continue
        lower = extract_query_limits(interval["low"] + " 이상")
        upper = extract_query_limits(interval["high"] + " " + (interval["upper_operator"] or "이하"))
        if (not lower or not upper or upper[0].operator not in ("le", "lt")
                or lower[0].value > upper[0].value
                or (lower[0].value == upper[0].value and upper[0].operator == "lt")):
            issues.append(f"가격 범위를 확인할 수 없습니다: {interval[0]}")
            continue
        limits.extend(LocatedLimit(bound, *interval.span()) for bound in (lower[0], upper[0]))
    for match in _LIMIT.finditer(normalized):
        amount, unit, operator = match.group("amount", "unit", "operator")
        if any(start <= match.start() < end for start, end in (item.span() for item in ranges)):
            continue
        handled.append(match.span())
        if _EXCLUDED_LIMIT.match(normalized, match.end()):
            continue
        prefix = normalized[:match.start()]
        if _RANGE_PREFIX.search(prefix) or _SIGNED_PREFIX.search(prefix):
            issues.append(f"비교 조건을 확인할 수 없습니다: {match[0]}")
            continue
        if (unit is None or unit.endswith("원")) and _PRICE_FRAGMENT_PREFIX.search(prefix):
            issues.append(f"가격 조건을 확인할 수 없습니다: {match[0]}")
            continue
        if match["ten_thousands"] is None and amount is None and (
            unit.replace(" ", "") != "만원"
            or (match.start() and normalized[match.start() - 1].isalnum())
        ):
            continue
        value, unit = _limit_value(match)
        kind = "price_krw" if unit.endswith("원") else "distance_m"
        if kind == "distance_m" and not _uses_campus_origin(origin_context + prefix, normalized[match.end():]):
            issues.append(f"서대문캠퍼스 기준 거리만 지원합니다: {match[0]}")
            continue
        limits.append(LocatedLimit(QueryLimit(kind, value, _OPERATORS[operator], match.group().strip()), *match.span()))
    issues.extend(f"시간 조건을 확인할 수 없습니다: {match[0]}" for match in _TIME_LIMIT.finditer(normalized)
                  if not _EXCLUDED_LIMIT.match(normalized, match.end()))
    issues.extend(
        f"비교 기준을 확인할 수 없습니다: {match[0].strip()}"
        for match in _BARE_LIMIT.finditer(normalized)
        if not any(start <= match.start() and match.end() <= end for start, end in handled)
        and not _EXCLUDED_LIMIT.match(normalized, match.end())
    )
    limits.sort(key=lambda item: item.start)
    return limits, issues
