"""Extract explicit price and distance limits from a search query."""

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal
from math import ceil, floor
import re
from typing import TYPE_CHECKING, Literal

from .matching import normalize

if TYPE_CHECKING:
    from .menus import MenuMention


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
# Scan the entire amount-shaped text before validating it. Invalid grouping or
# unsupported units must not expose a valid suffix as a separate price.
_MVP_AMOUNT_PART = r"(?>[0-9]+(?:[.,][0-9]+)*|[일이삼사오육칠팔구십백천만억조]+)"
_MVP_AMOUNT = re.compile(
    rf"(?<![0-9a-z가-힣]){_MVP_AMOUNT_PART}(?:\s*{_MVP_AMOUNT_PART})*?"
    rf"\s*(?:원(?![0-9a-z])|(?=[~∼–—-]))"
)
_MVP_RANGE_JOIN = re.compile(r"\s*(?:[~∼–—-]|(?P<word>부터|에서))\s*")
_MVP_PRICE_SUFFIX = (
    r"(?:이어야(?:\s*해)?|여야(?:\s*해)?|이하여야(?:\s*해)?|미만이어야(?:\s*해)?|"
    r"이어도|여도|이라도|이었으면|였으면|았으면|었으면|"
    r"이면서|이거나|거나|인데|이고|이며|이면|으려면|으면|으면서|"
    r"으로는|으로|로는|로|하는|은|는|을|인|에|다|고|아야|어야|야)?"
)
_MVP_PRICE_COMPARISON = re.compile(
    r"\s*(?:(?:을|를|이|가)\s*)?(?:"
    r"(?P<le>안\s*넘(?:기)?|넘(?:기)?지\s*않|초과하지\s*않|"
    r"(?:넘기?|초과하)면\s*안\s*(?:되|돼)|보다\s*(?:비싸지|높지)\s*않|"
    r"(?:이하|이내)(?!\s*(?:가\s*)?아니)|초과\s*(?:가\s*)?아닌)"
    r"|(?P<lt>(?:채\s*)?안\s*되|보다\s*(?:더\s*)?(?:저렴한|저렴하|싼|낮은|낮)|"
    r"아래|미만(?!\s*(?:이\s*)?아니)|이상\s*(?:이\s*)?아닌)"
    r"|(?P<ge>밑돌지\s*않|이상(?!\s*(?:이\s*)?아니)|미만\s*(?:이\s*)?아닌)"
    r"|(?P<gt>넘|웃돌|보다\s*(?:더\s*)?(?:비싼|비싸|높은|높)|"
    r"초과(?!\s*(?:가\s*)?아니)|(?:이하|이내)\s*(?:가\s*)?아닌))"
    rf"(?P<ending>{_MVP_PRICE_SUFFIX})(?![0-9a-z가-힣])"
)
_MVP_RANGE_END = re.compile(
    r"\s*(?:까지|사이)(?:(?:이었|였)?으면|(?:이)?어야(?:\s*해)?|"
    r"의|인|에|로|만|이면|면|여도|라도|라면)?(?![0-9a-z가-힣])"
)
_MVP_PRICE_PREFIX = re.compile(r"(최소|적어도|최대|기껏해야)\s*$")
_MVP_BUDGET = re.compile(r"예산|한도|쓸|쓰고|지불|낼|사용할|생각(?:하고|이)|가능|감당|메뉴\s*당|한\s*(?:잔|그릇|접시)에")
_MVP_START_PRICE = re.compile(r"(?:메뉴|요리|음식|식사|정식|세트)(?:\s*가격)?\s*(?:은|는|이|가)?\s*$")
_MVP_PRICE_HESITATION = re.compile(r"\s*(?:부담|비싸|곤란|싫|어려|무리)")
_MVP_AMBIGUOUS_PRICE = re.compile(r"\s*(?:대|쯤|정도|가량|안쪽|전후|내외)")
_PRICE_ALTERNATIVE = re.compile(
    r"(?<![0-9a-z가-힣])(?:또는|혹은|아니면)(?![0-9a-z가-힣])|이거나|거나|이어도|여도|이라도"
)
_MVP_PRICE_ALTERNATIVE_TAIL = re.compile(r"\s*(?:또는|혹은|아니면)\s+(?=무료|공짜|[0-9일이삼사오육칠팔구십백천만])")
_MVP_PRICE_AND_GAP = re.compile(r"(?:\s|,|그리고|동시에)*")
_MVP_PRICE_EXCLUSION = re.compile(
    r"\s*,?\s*(?:(?:그런\s*)?(?:곳|데|식당|조건|메뉴)\s*)?(?:은|는|을|를)?"
    r"\s*(?:제외|빼(?:고|줘|고서)|말고|대신|피하고|싫|필요\s*없|원하지\s*않|불가능|안\s*(?:돼|되))"
)
_MVP_PRICE_CLAUSE_BREAK = re.compile(r"[,;!?]|\.(?![0-9])|(?:그리고|하지만|반면)\s+")
_MVP_NON_MENU_PRICE = re.compile(
    r"(?<![0-9a-z가-힣])(?:"
    r"(?P<fee>(?:배달|배송|주차|예약|포장|서비스|이용)\s*(?:료|비용|비|요금|팁)|주차권)"
    r"|(?P<discount>할인(?:액|금액)?|쿠폰(?:액|금액)?)"
    r"|(?P<total>총액|총\s*(?:예산|(?:식사|주문)\s*(?:비용|금액)|식비|비용)?|"
    r"전체\s*(?:(?:식사|주문)\s*)?(?:예산|식비|비용|금액)|합쳐|합산|"
    r"(?:테이블|일행|인원)(?:\s*당|\s*전체)?\s*(?:최소\s*주문|총액|총\s*금액)|"
    r"(?:일행|전원|[0-9]+\s*명|[둘셋넷]이|두\s*명)\s*(?:이서\s*)?(?:합쳐|합해서|전체|총|기준)))"
    r"(?=\s|에|은|는|이|가|를|을|도|되|받|$)"
)
_MVP_MENU_PRICE_GAP = re.compile(
    r"\s*(?:은|는|이|가|의)?\s*"
    r"(?:(?:한|1)\s*(?:개|그릇|접시|잔|판|줄|인분)\s*(?:에|은|는|이|가)?\s*)?"
    r"(?:(?:메뉴\s*)?가격\s*(?:은|는|이|가|만)?\s*)?"
    r"(?:(?:최소|적어도|최대|기껏해야)\s*)?"
)
_MVP_PRICE_SUBJECT = re.compile(
    r"(?<![0-9a-z가-힣])(?P<subject>[a-z가-힣][0-9a-z가-힣]*?)(?:은|는|이|가|\s+가격(?:은|는|이|가)?)"
    r"\s*(?:(?:최소|적어도|최대|기껏해야)\s*)?$"
)
_MVP_MENU_JOIN = re.compile(r"\s*(?:와|과|랑|이나|나|또는|혹은|및|하고)\s*")
_MVP_GENERAL_PRICE_SUBJECTS = {"가격", "예산", "한도", "금액", "메뉴", "식사", "식비", "비용", "저녁", "점심"}


@dataclass(frozen=True)
class _MvpPriceCondition:
    start: int
    end: int
    minimum: int | None
    maximum: int | None
    alternative: bool = False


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


_MVP_WON_NUMBER = re.compile(_NUMBER)
_MVP_SMALL_WON_UNITS = {"천": 1000, "백": 100, "십": 10}
_MVP_WON_UNIT_TOKEN = re.compile(r"([^천백십]*)([천백십])")


def _mvp_won_number(text: str) -> Decimal | None:
    text = text.strip()
    if text in _KOREAN_DIGITS:
        return Decimal(_KOREAN_DIGITS[text])
    if _MVP_WON_NUMBER.fullmatch(text):
        return Decimal(text.replace(",", ""))
    return None


def _mvp_won_block(text: str) -> Decimal | None:
    """Read a plain amount or descending 천/백/십 components with an optional remainder."""
    # A standalone multiplier, such as 12천 원, also allows a multi-digit coefficient.
    if scaled := re.fullmatch(r"(.+?)\s*천", text.strip()):
        coefficient = _mvp_won_number(scaled[1])
        if coefficient is not None:
            return coefficient * 1000
    amount = Decimal(0)
    ceiling = None
    end = 0
    for match in _MVP_WON_UNIT_TOKEN.finditer(text):
        unit = _MVP_SMALL_WON_UNITS[match[2]]
        coefficient = _mvp_won_number(match[1]) if match[1].strip() else Decimal(1)
        if coefficient is None or coefficient <= 0 or (ceiling is not None and unit >= ceiling):
            return None
        if coefficient >= 10 or (coefficient % 1 and text[match.end():].strip()):
            return None
        amount += coefficient * unit
        ceiling = unit
        end = match.end()
    remainder = text[end:].strip()
    if not remainder:
        return amount if end else None
    value = _mvp_won_number(remainder)
    if value is None or (ceiling is not None and (value >= ceiling or value % 1)):
        return None
    return amount + value


def _mvp_price_value(amount: str, *, range_start: bool = False) -> Decimal | None:
    amount = amount.strip()
    if amount.endswith("원"):
        amount = amount[:-1]
    elif not range_start:
        return None
    if "만" not in amount:
        return _mvp_won_block(amount)
    high, low = amount.split("만", 1)
    major = _mvp_won_block(high) if high.strip() else Decimal(1)
    minor = _mvp_won_block(low) if low.strip() else Decimal(0)
    if major is None or minor is None or minor >= 10000 or (major % 1 and low.strip()):
        return None
    return major * 10000 + minor


def _mvp_integer_bounds(amount: Decimal, operator: str) -> tuple[int | None, int | None]:
    if operator == "ge":
        return ceil(amount), None
    if operator == "gt":
        return floor(amount) + 1, None
    if operator == "lt":
        return None, ceil(amount) - 1
    return None, floor(amount)


def _mvp_price_conditions(
    query: str, mentions: tuple["MenuMention", ...],
) -> Iterable[_MvpPriceCondition]:
    amounts = list(_MVP_AMOUNT.finditer(query))
    consumed = 0
    for index, match in enumerate(amounts):
        if match.start() < consumed:
            continue
        start, end = match.span()
        following = amounts[index + 1] if index + 1 < len(amounts) else None
        connector = _MVP_RANGE_JOIN.fullmatch(query[end:following.start()]) if following else None
        # Consume both endpoints before validating the range, including invalid endpoints.
        if connector:
            consumed = following.end()
        if _SIGNED_PREFIX.search(query[:start]):
            continue
        value = _mvp_price_value(match[0], range_start=connector is not None)
        if value is None:
            continue

        if connector:
            upper_value = _mvp_price_value(following[0])
            if upper_value is None or _MVP_AMBIGUOUS_PRICE.match(query, following.end()):
                continue
            end = following.end()
            word_range = connector["word"] is not None
            if word_range:
                terminator = _MVP_RANGE_END.match(query, end)
                if terminator is None:
                    continue
                end = terminator.end()
            elif between := re.match(r"\s*사이(?:의|에|인)?(?![0-9a-z가-힣])", query[end:]):
                end += between.end()
            comparison = _MVP_PRICE_COMPARISON.match(query, end) if not word_range else None
            operator = next(op for op in ("le", "lt", "ge", "gt") if comparison[op]) if comparison else "le"
            if operator not in ("le", "lt") or value > upper_value:
                continue
            maximum = _mvp_integer_bounds(upper_value, operator)[1]
            yield _MvpPriceCondition(start, comparison.end() if comparison else end, ceil(value), maximum)
            continue

        # A currency amount directly following a broken range must not become a standalone bound.
        if _RANGE_PREFIX.search(query[:start]) or re.search(r"원\s*에서\s*$", query[:start]):
            continue
        comparison = _MVP_PRICE_COMPARISON.match(query, end)
        if comparison:
            operator = next(op for op in ("le", "lt", "ge", "gt") if comparison[op])
            if operator == "gt" and comparison["ending"] in {"으면", "이면"} and _MVP_PRICE_HESITATION.match(
                query, comparison.end(),
            ):
                continue
            minimum, maximum = _mvp_integer_bounds(value, operator)
            yield _MvpPriceCondition(
                start, comparison.end(), minimum, maximum, bool(_PRICE_ALTERNATIVE.search(comparison[0])),
            )
        elif not _MVP_AMBIGUOUS_PRICE.match(query, end):
            clause = _MVP_PRICE_CLAUSE_BREAK.split(query[:start])[-1]
            prefix = _MVP_PRICE_PREFIX.search(clause)
            until = re.match(r"\s*까지(?:만|는|로|인)?(?![0-9a-z가-힣])", query[end:])
            starting = re.match(r"\s*부터(?:인|는|로)?(?![0-9a-z가-힣])", query[end:])
            boundary = _MVP_PRICE_CLAUSE_BREAK.search(query, end)
            tail = query[end:boundary.start() if boundary else len(query)]
            named_menu = any(
                mention.end <= start and _MVP_MENU_PRICE_GAP.fullmatch(query[mention.end:start])
                for mention in mentions
            )
            if prefix and not starting and not until:
                operator = "ge" if prefix[1] in ("최소", "적어도") else "le"
                yield _MvpPriceCondition(start, end, *_mvp_integer_bounds(value, operator))
            elif until and (_MVP_BUDGET.search(clause + " " + tail) or named_menu):
                yield _MvpPriceCondition(start, end + until.end(), None, floor(value))
            elif starting and (named_menu or _MVP_START_PRICE.search(clause)):
                after_start = tail[starting.end():]
                if not re.match(r"\s*(?:[0-9일이삼사오육칠팔구십백천만억조원]|[+−-])", after_start):
                    yield _MvpPriceCondition(start, end + starting.end(), ceil(value), None)


def _mvp_price_targets(
    query: str, condition: _MvpPriceCondition, left: int, right: int, mentions: tuple["MenuMention", ...],
) -> frozenset[str]:
    local = [mention for mention in mentions if left <= mention.start and mention.end <= right]
    before = [mention for mention in local if mention.end <= condition.start]
    if before and _MVP_MENU_PRICE_GAP.fullmatch(query[before[-1].end:condition.start]):
        names = set(before[-1].names)
        for earlier, later in reversed(list(zip(before, before[1:]))):
            if not _MVP_MENU_JOIN.fullmatch(query[earlier.end:later.start]):
                break
            names.update(earlier.names)
        return frozenset(names)

    clause_head = query[left:condition.start]
    subject = _MVP_PRICE_SUBJECT.search(clause_head)
    if subject and subject["subject"] not in _MVP_GENERAL_PRICE_SUBJECTS:
        subject_name = subject["subject"]

        # 메뉴 목록이 없는 단독 파싱에서는 서로 다른 명시적 주어의 가격을 합치지 않는다.
        if not mentions:
            return frozenset({subject_name})

        # 실제 인식된 메뉴에 해당하는 경우에만 특정 메뉴 가격으로 처리
        matched_names = {
            name
            for mention in mentions
            for name in mention.names
            if subject_name in name
        }

        if matched_names:
            return frozenset(matched_names)

    # A modifier can precede the menu: "8천 원 이하인 수프, ...".
    qualified = re.search(r"인$", query[condition.start:condition.end])
    after = [mention for mention in local if mention.start >= condition.end]
    if qualified and after and not query[condition.end:after[0].start].strip():
        names = set(after[0].names)
        for earlier, later in zip(after, after[1:]):
            if not _MVP_MENU_JOIN.fullmatch(query[earlier.end:later.start]):
                break
            names.update(later.names)
        return frozenset(names)
    return frozenset()


def _mvp_intersect_prices(conditions: Iterable[_MvpPriceCondition]) -> tuple[int | None, int | None]:
    conditions = tuple(conditions)
    return (
        max((item.minimum for item in conditions if item.minimum is not None), default=None),
        min((item.maximum for item in conditions if item.maximum is not None), default=None),
    )


def extract_mvp_price_bounds(
    query: str, *, menu_mentions: Iterable["MenuMention"] = (),
) -> tuple[int | None, int | None]:
    """Return inclusive whole-won bounds that can apply to every alternative menu."""
    normalized = normalize(query)
    mentions = tuple(menu_mentions)
    conditions = list(_mvp_price_conditions(normalized, mentions))
    by_target = defaultdict(list)
    previous = None
    previous_target = frozenset()
    previous_end = 0
    for index, condition in enumerate(conditions):
        clause_breaks = list(_MVP_PRICE_CLAUSE_BREAK.finditer(normalized, previous_end, condition.start))
        left = clause_breaks[-1].end() if clause_breaks else previous_end
        right = conditions[index + 1].start if index + 1 < len(conditions) else len(normalized)
        trailing = normalized[condition.end:right]
        if clause_break := _MVP_PRICE_CLAUSE_BREAK.search(normalized, condition.end, right):
            right = clause_break.start()
        before = normalized[left:condition.start]
        after = normalized[condition.end:right]
        previous_end = condition.end
        if _MVP_PRICE_EXCLUSION.match(trailing) or _MVP_NON_MENU_PRICE.match(after.lstrip()):
            continue
        fees = list(_MVP_NON_MENU_PRICE.finditer(before))
        if fees:
            fee_end = left + fees[-1].end()
            menu_after_fee = any(
                fee_end <= mention.start and mention.end <= condition.start
                and _MVP_MENU_PRICE_GAP.fullmatch(normalized[mention.end:condition.start])
                for mention in mentions
            )
            after_fee = normalized[fee_end:condition.start]
            fee_separated = re.match(r"\s*(?:은|는|을|를)?\s*(?:제외하고|빼고|별도로)", after_fee)
            if not menu_after_fee and not _MVP_START_PRICE.search(after_fee) and not fee_separated:
                continue
        gap = normalized[previous.end:condition.start] if previous else ""
        target = _mvp_price_targets(normalized, condition, left, right, mentions)
        if not target and _MVP_PRICE_AND_GAP.fullmatch(gap):
            target = previous_target
        if condition.alternative or _MVP_PRICE_ALTERNATIVE_TAIL.match(after):
            return None, None
        if _PRICE_ALTERNATIVE.search(gap) and not (previous_target and target and previous_target.isdisjoint(target)):
            return None, None
        for name in target or (None,):
            by_target[name].append(condition)
        previous, previous_target = condition, target

    common = by_target.pop(None, [])
    if not by_target:
        lower, upper = _mvp_intersect_prices(common)
    else:
        names = {name for mention in mentions for name in mention.names}
        bounds = {_mvp_intersect_prices((*common, *items)) for items in by_target.values()}
        if len(bounds) != 1:
            return None, None
        (lower, upper), = bounds
        # If the existing menu list includes other options, a scoped price may
        # only be sent when those options already have the same effective bounds.
        if names - by_target.keys() and (lower, upper) != _mvp_intersect_prices(common):
            return None, None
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
