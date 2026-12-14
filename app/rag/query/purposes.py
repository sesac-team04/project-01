"""Extract visit purposes, preferences and facility requirements."""

from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from functools import lru_cache
import re

from .matching import (
    PARTICLES,
    exclusion_end,
    mention_matches,
    normalize,
    optional_end,
)


# ------------------------------------------------------------
# 1. 기본 검색 조건 및 표현
# ------------------------------------------------------------

DEFAULT_PURPOSE_TERMS = {
    "혼밥": ("혼자 먹기", "혼자 식사"),
    "데이트": ("연인과 식사",),
    "회식": ("회사 모임",),
    "단체 모임": ("여럿이 식사", "단체 식사"),
    "가족 식사": ("가족 모임",),
    "친구 모임": ("친구와 식사",),
    "기념일": ("기념일 식사",),
    "소개팅": (),
    "혼술": ("혼자 술 마시기",),
    "점심 식사": (),
    "저녁 식사": (),
}

_PREFERENCES = {
    "가성비": ("가격 대비", "저렴한"),
}

_FACILITIES = {
    "룸": ("개별 룸", "프라이빗 룸", "룸"),
    "단체석": ("단체석",),
    "아기 의자": ("아기 의자", "유아 의자"),
    "유모차 출입": ("유모차",),
    "계단 없는 출입": ("계단 없이", "무단차"),
    "주차": ("주차장", "주차 가능"),
    "예약": ("예약 가능",),
    "1인석": ("일인석",),
    "바 좌석": ("바 테이블",),
}

# 시설 조건을 찾을 때 추가로 사용할 입력 표현
_FACILITY_INPUT_ALIASES = {
    "주차": ("주차장",),
    "개별 룸": ("룸",),
    "유아 의자": ("아기 의자",),
    "무단차 출입": ("계단 없는 출입",),
}

_PURPOSE_SUFFIXES = (
    "할", "하기", "하는", "하려고", "하기에",
    "용", "의", *PARTICLES,
)

_PURPOSE_WORD = r"[0-9a-z가-힣]"
_MVP_SUFFIXES = (
    *_PURPOSE_SUFFIXES, "하러", "하려는", "하려는데", "할래요", "하면서",
    "들이랑", "들과", "들하고", "들끼리",
    "이라", "이라서", "이어서", "인데", "이지만", "어요", "아요", "어",
)
_MVP_SUFFIX_PATTERN = "|".join(map(re.escape, sorted(_MVP_SUFFIXES, key=len, reverse=True)))
_MVP_CLAUSE_BREAK = re.compile(
    rf"[!?;。！？\n]+|(?<!\d)[,.]|[,.](?!\d)|"
    rf"(?<!{_PURPOSE_WORD})(?:그리고|하지만|그런데|반면에|또는|각각)(?!{_PURPOSE_WORD})"
)
_MVP_MEAL_ACTION = (
    r"먹(?:으려(?:는데|고|는|면)?|을|기|으러|고\s+싶(?:어|은)|고|는|자)|"
    r"식사(?:\s*(?:할|하기|하러|하는|하고|하려(?:고)?))?|"
    r"(?:한\s*끼|끼니)(?:를|는)?\s*(?:간단히\s*|빨리\s*)?"
    r"해결(?:할|하기|하려(?:고)?|하고(?:\s+싶(?:어|은))?|하러)"
)
_MVP_SOCIAL_ACTION = r"(?:이야기|얘기|대화|수다)(?:를|을)?\s*(?:할|하기|하러|나눌|떨(?:\s*곳|고)?|하면서)"
_MVP_GATHERING_ACTION = r"모(?:일|이기로|여(?:서)?|이는)|만날|회식할|모임|모실|참석할"
_MVP_FRIEND = r"(?:소꿉친구|친구|동창|절친|베프|단짝)(?:들)?"
_MVP_FAMILY = r"(?:가족|식구|사촌|친동생|남동생|여동생)(?:들)?"
_MVP_COMPANION_PARTICLE = r"(?:이랑|랑|과|와|하고|이|가|끼리)"
_MVP_CONTEXT_EVENT = re.compile(
    rf"(?<!{_PURPOSE_WORD})(?:"
    r"(?P<solo>혼자(?:서)?)|"
    rf"(?P<friends>{_MVP_FRIEND}{_MVP_COMPANION_PARTICLE})|"
    rf"(?P<family>{_MVP_FAMILY}{_MVP_COMPANION_PARTICLE})|"
    rf"(?P<meal>{_MVP_MEAL_ACTION})|"
    rf"(?P<social>{_MVP_SOCIAL_ACTION}|{_MVP_GATHERING_ACTION})|"
    r"(?P<drink>마실|마시러|마시고|마시기)|"
    r"(?P<visit>갈\s*(?:곳|거야|예정))|"
    r"(?:공부|작업|회의|방문|구경|휴식)\s*(?:할|하기|하러|하는|하고)|"
    r"기다릴(?:게)?|기다리고|갈|가고|쉴|쉬러|앉을"
    rf")(?!{_PURPOSE_WORD})"
)
_MVP_COMPANION_PURPOSES = {"solo": "혼밥", "friends": "친구 모임", "family": "가족 식사"}
# Input aliases used only in the MVP path; the shared dictionary and expansion remain unchanged.
_MVP_PURPOSE_ALIASES = {
    "기념일": ("생신",),
    "공부·업무": ("일하려고", "일하려는데"),
}
_MVP_RELATION_ONLY = {
    "친구 모임": re.compile(
        rf"(?:(?:친한|오랜|단짝|고향|동네)\s+|(?:초등|중|고등|대)?학교\s+)?"
        rf"{_MVP_FRIEND}(?:{_MVP_COMPANION_PARTICLE})?(?:\s*(?:같이|함께))?"
    ),
    "가족 식사": re.compile(rf"{_MVP_FAMILY}(?:{_MVP_COMPANION_PARTICLE})?(?:\s*(?:같이|함께))?"),
}
_MVP_COMPLETED_ACTIVITY = re.compile(
    r"(?:끝(?:나고|나서|난\s*(?:뒤|후))|마치고|마친\s*(?:뒤|후)|마무리하고|"
    r"마무리한\s*(?:뒤|후)|하다가|(?:나중에|이따가)\s*하고)"
    rf"(?!{_PURPOSE_WORD})"
)
_MVP_COMPLETED_TAIL = re.compile(
    rf"\s*(?:(?:은|는|이|가|을|를)\s*)?{_MVP_COMPLETED_ACTIVITY.pattern}"
)
_MVP_THIRD_PARTY_ACTIVITY = re.compile(
    r"(?<![0-9a-z가-힣])(?:친구|동료|동생|가족|부모님|아버지|어머니)(?:가|은|는)"
    r"[^.!?;。！？\n]{0,24}?(?:갔(?:다|대|다고|다는데)|갔다고\s*해서|"
    r"했(?:다|대|다고|다는데)|한다는데|간다는데|할\s*거래)"
)
_MVP_CURRENT_ACTIVITY = re.compile(r"(?:나는|내가|저는|제가|오늘은\s*나|지금은\s*나)")
_MVP_EVENT_BACKGROUND = re.compile(r"(?:선물\s*사러|가는\s*길|이지만|인데\s*오늘은)")
_MVP_PURPOSE_EXCLUSION = re.compile(
    r"\s*(?:(?:할|하는|갈|가는|가고|먹을|먹기|먹고|마시기|마시고|식사하기)\s*)?"
    r"(?:(?:곳|식당|장소|자리|건|것|거)(?:은|는|이|가|을|를|도)?\s*)?"
    r"(?:(?:은|는|이|가|을|를)\s*)?"
    r"(?:말고|빼고|제외(?:하고|해\s*줘)?|아니고|아니라|아닌(?:데)?|아니야|아니에요|아닙니다|아니지만|"
    r"안\s*(?:할래(?:요)?|해(?:요)?|할\s*거(?:야|예요))|하지\s*않(?:을|아(?:요)?|고)|"
    r"싫(?:어(?:서|요)?|지만|고)|(?:필요|생각|계획|예정)(?:이|은|는)?\s*없(?:고|어(?:서|요)?|지만|는)|"
    r"(?:원하지|싶지)\s*않(?:아(?:서|요)?|고|지만|습니다))"
    rf"(?!{_PURPOSE_WORD})"
)
_MVP_OVERLAPPING_PURPOSES = {
    "교육 동료 모임": {"친구 모임"},
    "데이트": {"친구 모임"},
    "혼술": {"술자리"},
    "팀 프로젝트·회의": {"회식"},
    "브런치": {"아침 식사", "점심 식사"},
}
_SCHOOL_FRIEND = re.compile(r"^(?:초등|중|고등|대)?학교 친구")

_MVP_MEAL = re.compile(rf"(?<!{_PURPOSE_WORD})(?:{_MVP_MEAL_ACTION})(?!{_PURPOSE_WORD})")
_MVP_MEAL_OR_MEETING = re.compile(
    rf"(?<!{_PURPOSE_WORD})(?:{_MVP_MEAL_ACTION}|{_MVP_GATHERING_ACTION}|{_MVP_SOCIAL_ACTION})(?!{_PURPOSE_WORD})"
)
_MVP_WORK_COMPANION = re.compile(
    r"(?:(?:직장|회사|부서|팀|업무)\s*)?(?:동료|회사\s*사람|팀원|부서\s*사람)(?:들)?"
    r"(?:이랑|랑|과|와|하고|끼리)?"
)
_MVP_WORK_ACTIVITY = re.compile(
    rf"(?<!{_PURPOSE_WORD})(?P<meal>{_MVP_MEAL_ACTION}|회식(?:할|하러)|술\s*마실)"
    rf"(?!{_PURPOSE_WORD})|(?<!{_PURPOSE_WORD})(?:회의|팀플|팀\s*프로젝트|공부|작업)"
    rf"(?=\s|할|하러|하기|하는|$)"
)
_MVP_MEAL_LABELS = {"아침 식사", "점심 식사", "저녁 식사", "야식", "브런치"}
_MVP_TIME = re.compile(
    rf"(?<!{_PURPOSE_WORD})(?:"
    rf"(?P<noon>정오)(?:(?!{_PURPOSE_WORD})|(?=(?:에|께|쯤(?:에)?|부터|까지)(?!{_PURPOSE_WORD})))|"
    r"(?:(?P<period>오전|오후|아침|저녁|낮|밤|새벽)\s*)?"
    r"(?P<hour>\d{1,2})(?::(?P<clock_minute>\d{2})(?!\d)|\s*시(?:\s*(?P<minute>\d{1,2})\s*분)?(?!간|대)))"
)
_MVP_OTHER_TIME_EVENT = re.compile(
    r"공부\s*(?:할|하고|하기)|작업\s*(?:할|하고|하기)|회의\s*(?:할|하고|하기)|"
    r"예약|영업|오픈|마감|도착|만나(?:서|고|는|기|ㄹ|요)?|마실|마시고"
)
_MVP_NATIVE_ONES = dict(zip("한 두 세 네 다섯 여섯 일곱 여덟 아홉".split(), range(1, 10)))
_MVP_NATIVE_TENS = {"열": 10, "스무": 20, "스물": 20, "서른": 30, "마흔": 40, "쉰": 50,
                    "예순": 60, "일흔": 70, "여든": 80, "아흔": 90}
_MVP_SINO_ONES = dict(zip("일이삼사오육칠팔구", range(1, 10)))
_MVP_ONES_PATTERN = "|".join(_MVP_NATIVE_ONES)
_MVP_TENS_PATTERN = "|".join(_MVP_NATIVE_TENS)
_MVP_COUNT_VALUE = rf"(?:\d+|(?:{_MVP_TENS_PATTERN})(?:\s*(?:{_MVP_ONES_PATTERN}))?|[일이삼사오육칠팔구]?십[일이삼사오육칠팔구]?|[일이삼사오육칠팔구]|{_MVP_ONES_PATTERN})"
_MVP_PEOPLE = re.compile(
    rf"(?<!{_PURPOSE_WORD})(?:총\s*)?(?P<lower>{_MVP_COUNT_VALUE})"
    rf"(?:\s*(?:(?:명|분)\s*)?(?:[~～–-]|에서|부터)\s*(?P<upper>{_MVP_COUNT_VALUE}))?"
    r"\s*(?P<unit>명|분)"
    rf"(?:\s*(?P<limit>쯤|정도|이상|이하|미만|초과))?"
    rf"(?P<particle>이서|이랑|끼리|과는|과도|과|으로|로|이|가|은|을|를)?(?!{_PURPOSE_WORD})"
)
_MVP_MINUTE_CONTEXT = re.compile(r"\s*(?:이내|이후|후|뒤|안에|정도면|동안|간|지나|걸리|기다리|남았)")
_MVP_PERSON_CONTEXT = re.compile(r"모시|모실|모일|함께|같이|오실|오시|참석|동행")
_MVP_COUNTED_RELATION = re.compile(rf"(?<!{_PURPOSE_WORD})(?:(?P<friends>{_MVP_FRIEND})|(?P<family>{_MVP_FAMILY}))\s*$")
_MVP_CAPACITY = re.compile(r"(?:예약|입장|이용|수용)\s*(?:이\s*)?(?:가능|불가)|수용할|들어갈|앉을|까지\s*예약")
_MVP_TIME_PRESSURE = re.compile(
    rf"(?<!{_PURPOSE_WORD})(?:시간(?:이)?\s*(?:없어서|없으니|촉박해서|촉박한데)|바빠서)(?!{_PURPOSE_WORD})"
)
_MVP_ALCOHOL = r"(?:술|맥주|소주|와인|막걸리|하이볼|칵테일)"
_MVP_ALCOHOL_OR_DRINK = re.compile(rf"(?<!{_PURPOSE_WORD})(?:{_MVP_ALCOHOL}|커피|음료)(?:을|를)?\s*$")
_MVP_SOLO_ALCOHOL = re.compile(rf"(?<!{_PURPOSE_WORD}){_MVP_ALCOHOL}(?:을|를)?\s*$")
_MVP_AMBIGUOUS_TERMS = {
    "가족 식사": re.compile(r"^(?:오빠|언니|누나|형|동생)(?:이랑|랑|하고|과|와)$"),
    "접대": re.compile(r"^(?:상사|임원|대표님)(?:\s+모시고|와\s+식사|과\s+식사)$"),
    "회식": re.compile(r"^팀원들(?:이랑|과|하고)$"),
    "단체 모임": re.compile(r"^(?:단체\s*(?:예약|수용|입장|이용|손님|인원|식사 가능)|많은 사람이 들어갈|여러 명이 앉을|다\s*같이 앉을|한꺼번에 들어갈)$"),
    "빠른 식사": re.compile(r"^(?:간단히|간단하게|간편하게|간편한)\s"),
    "여유로운 식사": re.compile(r"^(?:편하게|편안하게|편히)\s"),
}

# 기존 시설 조건 이름과의 호환성을 유지한다.
_FACILITY_LABELS = {
    "개별 룸": "룸",
    "유아 의자": "아기 의자",
    "무단차 출입": "계단 없는 출입",
}

# 해당 시설이 없는 곳을 요청하는 경우
_ABSENCE = re.compile(
    r"\s*(?:(?:이|가)\s*)?"
    r"(?:없(?:는|어야)|불가(?:한)?|"
    r"안\s*되(?:는|어야))"
    r"(?![가-힣])"
)

# 시설이 없는 매장을 제외하는 경우
# 예: 주차 안 되는 곳 제외
_NEGATIVE_PLACE_EXCLUSION = re.compile(
    r"\s*(?:(?:이|가)\s*)?"
    r"(?:없는|안\s*되는|불가능한|불가인)"
    r"\s*(?:곳|매장|식당)(?:은|는|을|를)?"
    r"\s*(?:제외(?:하고|해\s*줘)?|빼고|말고|빼줘)"
)


# ------------------------------------------------------------
# 2. 분석 결과 구조
# ------------------------------------------------------------

@dataclass
class PurposeAnalysis:
    tags: list[str]
    direct: list[str]
    inferred: list[str]
    required_evidence: tuple[str, ...]
    excluded_spans: list[tuple[int, int]]
    review_preferences: list[tuple[str, ...]]

    # 직접 요청한 선호 조건
    direct_preferences: list[str] = field(
        default_factory=list
    )

    # 방문 목적에서 간접적으로 추론한 선호 조건
    inferred_preferences: list[str] = field(
        default_factory=list
    )

    # 방문 목적을 확인하기 위한 리뷰 표현
    purpose_review_terms: dict[str, tuple[str, ...]] = field(
        default_factory=dict
    )

    # 선호 조건별 긍정·부정 리뷰 표현
    preference_evidence: dict = field(
        default_factory=dict
    )

    # 시설 조건별 긍정·부정 리뷰 표현
    facility_evidence: dict = field(
        default_factory=dict
    )


@dataclass
class ConditionMatch:
    included: list[str]
    excluded: list[str]
    absent: list[str]
    excluded_spans: list[tuple[int, int]]


@dataclass(frozen=True)
class _MvpPurposeMention:
    label: str
    term: str
    start: int
    end: int
    excluded_until: int | None


# ------------------------------------------------------------
# 3. 기존 사전과 신규 사전 구조 처리
# ------------------------------------------------------------

def _unique_terms(
    terms: Iterable[str],
) -> tuple[str, ...]:
    """표현을 정규화하고 중복을 제거한다."""

    return tuple(
        dict.fromkeys(
            normalize(term)
            for term in terms
            if isinstance(term, str) and normalize(term)
        )
    )


def _input_terms(
    label: str,
    rule,
) -> tuple[str, ...]:
    """사용자 입력에서 찾을 표현을 반환한다."""

    if isinstance(rule, Mapping):
        expressions = rule.get("input_terms", ())
    else:
        expressions = rule or ()

    return _unique_terms((label, *expressions))


def _review_terms(
    label: str,
    rule,
) -> tuple[str, ...]:
    """방문 목적에 해당하는 리뷰 표현을 반환한다."""

    if isinstance(rule, Mapping):
        expressions = rule.get("review_terms", ())
    else:
        expressions = rule or ()

    return _unique_terms((label, *expressions))


def _evidence_terms(
    label: str,
    rule,
) -> dict[str, tuple[str, ...]]:
    """긍정·부정 리뷰 표현을 구분하여 반환한다."""

    if isinstance(rule, Mapping):
        positive = rule.get("positive_review_terms", ())
        negative = rule.get("negative_review_terms", ())
    else:
        positive = (label, *(rule or ()))
        negative = ()

    return {
        "positive": _unique_terms(positive),
        "negative": _unique_terms(negative),
    }


# ------------------------------------------------------------
# 4. 사용자 입력의 조건 포함·제외 여부 확인
# ------------------------------------------------------------

@lru_cache(maxsize=4096)
def _mvp_purpose_pattern(term: str) -> re.Pattern[str]:
    # Allow joined spellings of known expressions without crossing a line boundary.
    expression = r" ?".join(map(re.escape, term.split()))
    return re.compile(
        rf"(?<!{_PURPOSE_WORD})(?P<term>{expression})"
        rf"(?:(?:{_MVP_SUFFIX_PATTERN})(?:으로|에서|에|은|는|도|만)?)?"
        rf"(?!{_PURPOSE_WORD})"
    )


def _mvp_meal_context_terms(query: str) -> dict[str, list[str]]:
    """Connect a companion to a following meal within the same request."""
    terms: dict[str, list[str]] = {}
    for clause in _MVP_CLAUSE_BREAK.split(query):
        companion = None
        for event in _MVP_CONTEXT_EVENT.finditer(clause):
            if event.lastgroup in _MVP_COMPANION_PURPOSES:
                companion = event if _mvp_exclusion_end(clause, event.end()) is None else None
                continue
            if companion is not None:
                between = clause[companion.end():event.start()]
                ordinary_meal = event.lastgroup == "meal" and not _MVP_ALCOHOL_OR_DRINK.search(between)
                friend_activity = companion.lastgroup == "friends" and event.lastgroup in {"social", "visit", "drink"}
                family_visit = companion.lastgroup == "family" and event.lastgroup == "visit"
                if ordinary_meal or friend_activity or family_visit:
                    label = _MVP_COMPANION_PURPOSES[companion.lastgroup]
                    terms.setdefault(label, []).append(clause[companion.start():event.end()])
                elif companion.lastgroup == "solo" and event.lastgroup in {"meal", "drink"} and _MVP_SOLO_ALCOHOL.search(between):
                    terms.setdefault("혼술", []).append(clause[companion.start():event.end()])
                if companion.lastgroup == "family" and event.lastgroup == "social":
                    continue
            # A meal or a competing activity ends this companion's current context.
            companion = None
    return terms


def _purpose_matches(
    query: str,
    terms: Iterable[str],
    *,
    _mvp_purpose: bool = False,
) -> Iterator[tuple[str, re.Match[str]]]:
    matches = [
        (term, match)
        for term in _unique_terms(terms)
        for match in (
            _mvp_purpose_pattern(term).finditer(query)
            if _mvp_purpose
            else mention_matches(query, term, _PURPOSE_SUFFIXES)
        )
    ]

    for term, match in sorted(
        matches,
        key=lambda item: (
            item[1].start(),
            -len(item[1]["term"]),
        ),
    ):

        # 긴 표현 안에 포함된 짧은 표현은 중복 처리하지 않는다.
        if any(
            other.start() <= match.start()
            and match.end("term") <= other.end("term")
            and len(other["term"]) > len(match["term"])
            for _, other in matches
        ):
            continue
        yield term, match


def _mvp_exclusion_end(query: str, end: int) -> int | None:
    boundary = _MVP_CLAUSE_BREAK.search(query, end)
    tail = query[end:boundary.start() if boundary else len(query)]
    existing = optional_end(tail, 0) or exclusion_end(tail, 0)
    if existing is not None:
        return end + existing
    excluded = _MVP_PURPOSE_EXCLUSION.match(tail)
    return end + excluded.end() if excluded else None


def _mvp_people_count(value: str) -> int:
    value = value.replace(" ", "")
    if value.isdecimal():
        return int(value)
    if "십" in value:
        tens, ones = value.split("십")
        return _MVP_SINO_ONES.get(tens, 1) * 10 + _MVP_SINO_ONES.get(ones, 0)
    for tens, count in _MVP_NATIVE_TENS.items():
        if value.startswith(tens):
            return count + _MVP_NATIVE_ONES.get(value[len(tens):], 0)
    return _MVP_NATIVE_ONES.get(value, _MVP_SINO_ONES.get(value, 0))


def _mvp_meal_time_label(clock: re.Match[str]) -> str | None:
    if clock["noon"]:
        return "점심 식사"
    hour = int(clock["hour"])
    minute = int(clock["clock_minute"] or clock["minute"] or 0)
    period = clock["period"]
    if minute >= 60 or hour >= 24 or (period and not 1 <= hour <= 12):
        return None
    if not period and clock["clock_minute"] is None and 1 <= hour <= 12:
        return None
    if period in {"오전", "아침", "새벽"}:
        hour %= 12
    elif period in {"오후", "저녁", "낮"}:
        hour = hour % 12 + 12
    elif period == "밤":
        hour = hour % 12 + (12 if 5 <= hour < 12 else 0)

    if 5 <= hour < 11:
        return "아침 식사"
    if 11 <= hour < 15:
        return "점심 식사"
    if 17 <= hour < 21:
        return "저녁 식사"
    if hour >= 21 or hour < 5:
        return "야식"
    return None


def _mvp_clause_spans(query: str) -> Iterator[tuple[int, int]]:
    start = 0
    for boundary in _MVP_CLAUSE_BREAK.finditer(query):
        yield start, boundary.start()
        start = boundary.end()
    yield start, len(query)


def _mvp_situational_mentions(
    query: str, explicit_mentions: tuple[_MvpPurposeMention, ...],
) -> Iterator[_MvpPurposeMention]:
    for start, end in _mvp_clause_spans(query):
        # Link actual attendees to a meal or social activity in the same request.
        counts = list(_MVP_PEOPLE.finditer(query, start, end))
        for index, count in enumerate(counts):
            limit = counts[index + 1].start() if index + 1 < len(counts) else end
            action = _MVP_MEAL_OR_MEETING.search(query, count.end(), limit)
            if action is None or count["limit"] in {"이하", "미만"}:
                continue
            if count["unit"] == "분" and (
                _MVP_MINUTE_CONTEXT.match(query, count.end(), limit)
                or not (count["particle"] or _MVP_PERSON_CONTEXT.search(query, count.end(), action.end()))
            ):
                continue
            lower = _mvp_people_count(count["lower"]) + (count["limit"] == "초과")
            if count["upper"] and _mvp_people_count(count["upper"]) < lower:
                continue
            if (
                re.search(r"최대\s*$", query[start:count.start()])
                or _MVP_CAPACITY.search(query, count.end(), action.start())
                or re.match(r"\s*수\s*(?:있|없)", query[action.end():limit])
            ):
                continue
            exclusion = _mvp_exclusion_end(query, action.end())
            if lower >= 6:
                yield _MvpPurposeMention("단체 모임", "단체 모임", count.start(), action.end(), exclusion)
            relation = _MVP_COUNTED_RELATION.search(query, start, count.start())
            if relation and (relation.lastgroup == "friends" or _MVP_MEAL.fullmatch(action[0])):
                label = _MVP_COMPANION_PURPOSES[relation.lastgroup]
                yield _MvpPurposeMention(label, label, relation.start(), action.end(), exclusion)

        clocks = list(_MVP_TIME.finditer(query, start, end))
        meals = list(_MVP_MEAL.finditer(query, start, end))
        for index, clock in enumerate(clocks):
            label = _mvp_meal_time_label(clock)
            limit = clocks[index + 1].start() if index + 1 < len(clocks) else end
            meal = next((m for m in meals if clock.end() <= m.start() < limit), None)
            if label is None or not meal:
                continue
            between = query[clock.end():meal.start()]
            if (
                re.match(r"\s*(?:부터|까지)", between)
                or _MVP_OTHER_TIME_EVENT.search(between)
                or _MVP_ALCOHOL_OR_DRINK.search(between)
            ):
                continue
            request_start = max((m.end() for m in meals if m.end() <= clock.start()), default=start)
            if any(
                mention.label in _MVP_MEAL_LABELS and mention.excluded_until is None
                and request_start <= mention.start < meal.end()
                for mention in explicit_mentions
            ):
                continue
            yield _MvpPurposeMention(label, label, clock.start(), meal.end(), _mvp_exclusion_end(query, meal.end()))

        for pressure in _MVP_TIME_PRESSURE.finditer(query, start, end):
            meal = _MVP_MEAL.search(query, pressure.end(), end)
            if meal and not _MVP_OTHER_TIME_EVENT.search(query, pressure.end(), meal.start()):
                yield _MvpPurposeMention(
                    "빠른 식사", "빠른 식사", pressure.start(), meal.end(), _mvp_exclusion_end(query, meal.end()),
                )


def _mvp_purpose_conditions(
    query: str, inputs: Mapping[str, Iterable[str]],
) -> dict[str, ConditionMatch]:
    context_terms = _mvp_meal_context_terms(query)
    mentions = []
    for label, terms in inputs.items():
        relation_only = _MVP_RELATION_ONLY.get(label)
        matches = [
            (term, match)
            for term, match in _purpose_matches(query, (*terms, *_MVP_PURPOSE_ALIASES.get(label, ())), _mvp_purpose=True)
            if not (relation_only and relation_only.fullmatch(term))
            and not (label == "혼밥" and re.match(r"혼자(?:서)?(?:\s|$)", term) and not _MVP_MEAL.search(term))
        ]
        contextual = [
            (term, match) for term, match in _purpose_matches(
                query, context_terms.get(label, ()), _mvp_purpose=True,
            )
            if not any(
                other.start() < match.end() and match.start() < other.end()
                for _, other in matches
            )
        ]
        for term, match in (*matches, *contextual):
            tail = query[match.end("term"):]
            if _MVP_COMPLETED_TAIL.match(tail) or (
                label == "뒤풀이" and _MVP_COMPLETED_ACTIVITY.search(term)
            ):
                continue
            ambiguous = _MVP_AMBIGUOUS_TERMS.get(label)
            if ambiguous and ambiguous.match(term):
                continue
            if label == "회식" and _MVP_WORK_COMPANION.fullmatch(term):
                boundary = _MVP_CLAUSE_BREAK.search(query, match.end())
                activity = _MVP_WORK_ACTIVITY.search(query, match.end(), boundary.start() if boundary else len(query))
                if not activity or not activity["meal"]:
                    continue
            clause_start = max(
                (boundary.end() for boundary in _MVP_CLAUSE_BREAK.finditer(query, 0, match.start())),
                default=0,
            )
            clause_end_match = _MVP_CLAUSE_BREAK.search(query, match.end())
            clause_end = clause_end_match.start() if clause_end_match else len(query)
            clause = query[clause_start:clause_end]
            reported_activity = _MVP_THIRD_PARTY_ACTIVITY.search(clause)
            if reported_activity and reported_activity.start() <= match.start() - clause_start < reported_activity.end():
                continue
            if label == "기념일" and _MVP_EVENT_BACKGROUND.search(tail):
                after_event = tail[_MVP_EVENT_BACKGROUND.search(tail).end():]
                if _MVP_CURRENT_ACTIVITY.search(after_event) or re.search(r"혼자|혼밥|점심|저녁", after_event):
                    continue
            if label == "빠른 식사" and _MVP_TIME_PRESSURE.fullmatch(term):
                continue
            if label in _MVP_MEAL_LABELS and term in {"아침", "저녁"} and _MVP_TIME.match(query, match.start()):
                continue
            purpose = label
            if label == "교육 동료 모임" and "친구 모임" in inputs and _SCHOOL_FRIEND.match(term):
                purpose = "친구 모임"
            mentions.append(_MvpPurposeMention(
                purpose, term, match.start(), match.end(), _mvp_exclusion_end(query, match.end()),
            ))

    mentions.extend(
        mention for mention in _mvp_situational_mentions(query, tuple(mentions))
        if mention.label in inputs
    )
    # If a clear, later café request names its own activity, prefer that activity over
    # an earlier meal at a different place. Keep both when the question asks for both.
    later_cafe_activity = re.search(
        r"(?:카페|커피숍)[^.!?;。！？\n]{0,16}(?:에서|가서)[^.!?;。！？\n]{0,24}"
        r"(?:공부|과제|일하|업무|쉬|작업)", query,
    )
    multi_place_request = re.search(
        r"(?:식당|음식점)[^.!?;。！？\n]{0,20}(?:과|하고|및)[^.!?;。！？\n]{0,12}카페", query,
    )
    if later_cafe_activity and not multi_place_request:
        cafe_start = later_cafe_activity.start()
        earlier_meal_labels = _MVP_MEAL_LABELS | {"가족 식사", "친구 모임", "혼밥", "단체 모임", "회식"}
        mentions = [
            mention for mention in mentions
            if not (mention.start < cafe_start and mention.label in earlier_meal_labels)
        ]
    results = {label: ConditionMatch([], [], [], []) for label in inputs}
    for mention in mentions:
        result = results[mention.label]
        if mention.excluded_until is not None:
            result.excluded.append(mention.term)
            result.excluded_spans.append((mention.start, mention.excluded_until))
            continue
        # A negated specific mention also rules out its overlapping general mention.
        if any(
            mention.label in _MVP_OVERLAPPING_PURPOSES.get(other.label, ())
            and other.start < mention.end and mention.start < other.end
            for other in mentions
        ):
            continue
        result.included.append(mention.term)
    return results


def _match_conditions(
    query: str,
    terms: Iterable[str],
    *,
    facility: bool = False,
) -> ConditionMatch:
    included = []
    excluded = []
    absent = []
    excluded_spans = []

    for term, match in _purpose_matches(query, terms):
        end = match.end()

        # 조건 해제
        # 예: 룸 없어도 괜찮아
        optional = optional_end(query, end)

        if optional is not None:
            excluded.append(term)
            excluded_spans.append(
                (match.start(), optional)
            )
            continue

        # 시설이 없는 매장을 제외하는 경우
        # 예: 주차 안 되는 곳 제외
        if facility:

            negative_place = (
                _NEGATIVE_PLACE_EXCLUSION.match(
                    query, end
                )
            )

            if negative_place:
                included.append(term)
                continue

        # 일반적인 제외 요청
        # 예: 데이트 말고 혼밥
        exclusion = exclusion_end(query, end)

        if exclusion is not None:
            excluded.append(term)
            excluded_spans.append(
                (match.start(), exclusion)
            )
            continue

        # 시설이 없는 매장을 요청하는 경우
        if facility:

            absence = _ABSENCE.match(query, end)

            if absence:
                absent.append(term)
                excluded_spans.append(
                    (match.start(), absence.end())
                )
                continue

        included.append(term)

    return ConditionMatch(
        included=list(dict.fromkeys(included)),
        excluded=list(dict.fromkeys(excluded)),
        absent=list(dict.fromkeys(absent)),
        excluded_spans=excluded_spans,
    )


# ------------------------------------------------------------
# 5. 방문 목적 및 검색 조건 분석
# ------------------------------------------------------------

def analyze_purposes(
    query: str,
    purpose_terms: Mapping | None,
    direct_purpose_terms: Mapping | None = None,
    preference_terms: Mapping | None = None,
    facility_terms: Mapping | None = None,
    *,
    _mvp: bool = False,
) -> PurposeAnalysis:
    """방문 목적, 선호 조건, 필수 시설 조건을 추출한다."""

    purpose_query = "\n".join(map(normalize, query.splitlines())) if _mvp else normalize(query)
    query = normalize(query)

    purposes = (
        DEFAULT_PURPOSE_TERMS
        if purpose_terms is None
        else purpose_terms
    )

    direct_purpose_terms = direct_purpose_terms or {}

    preferences = {
        **_PREFERENCES,
        **(preference_terms or {}),
    }

    facilities = (
        _FACILITIES
        if facility_terms is None
        else facility_terms
    )

    tags = []
    direct = []
    inferred = []
    required = []
    excluded_spans = []

    direct_preferences = []
    inferred_preferences = []
    excluded_preferences = set()

    purpose_review_terms = {}
    preference_evidence = {}
    facility_evidence = {}


    # --------------------------------------------------------
    # 5-1. 방문 목적 추출
    # --------------------------------------------------------

    labels = dict.fromkeys((*purposes, *direct_purpose_terms))
    explicit_by_label = {label: _unique_terms(direct_purpose_terms.get(label, ())) for label in labels}
    inputs = {
        label: (*_input_terms(label, purposes.get(label, ())), *explicit_by_label[label])
        for label in labels
    }
    mvp_matches = _mvp_purpose_conditions(purpose_query, inputs) if _mvp else {}
    for label, terms in inputs.items():
        rule = purposes.get(label, ())
        explicit_terms = explicit_by_label[label]
        result = mvp_matches[label] if _mvp else _match_conditions(query, terms)

        excluded_spans.extend(
            result.excluded_spans
        )

        if not result.included:
            continue

        tags.append(label)
        direct.extend(result.included)

        # 방문 목적과 관련된 리뷰 표현
        review_terms = _review_terms(label, rule)

        # 직접 요청해야 하는 표현은 자동 확장하지 않는다.
        # 예: 가족 식사 → 유모차 자동 추가 금지
        excluded_terms = set(result.excluded)
        if _mvp:
            excluded_terms.difference_update((normalize(label), *result.included))
        review_terms = tuple(
            term
            for term in review_terms
            if term not in excluded_terms
            and (
                term not in explicit_terms
                or term in result.included
            )
        )

        purpose_review_terms[label] = review_terms

        inferred.extend(review_terms)

        # 신규 사전에서는 방문 목적에 따른
        # 간접 선호 조건을 별도로 처리한다.
        if isinstance(rule, Mapping):

            inferred_preferences.extend(
                rule.get("inferred_preferences", ())
            )


    # --------------------------------------------------------
    # 5-2. 직접 요청한 선호 조건 추출
    # --------------------------------------------------------

    for label, rule in preferences.items():

        terms = _input_terms(label, rule)

        result = _match_conditions(query, terms)

        excluded_spans.extend(
            result.excluded_spans
        )

        if result.excluded and not result.included:
            excluded_preferences.add(label)

        if not result.included:
            continue

        direct_preferences.append(label)
        direct.extend(result.included)

        evidence = _evidence_terms(label, rule)

        preference_evidence[label] = evidence

        inferred.extend(evidence["positive"])

        # 기존 필수 대기 조건 처리 방식을 유지한다.
        if label == "짧은 대기":
            required.append(label)
            facility_evidence[label] = evidence


    # --------------------------------------------------------
    # 5-3. 간접 추론 선호 조건 처리
    # --------------------------------------------------------

    inferred_preferences = list(
        dict.fromkeys(
            label
            for label in inferred_preferences
            if label in preferences
            and label not in direct_preferences
            and label not in excluded_preferences
        )
    )

    for label in inferred_preferences:

        evidence = _evidence_terms(
            label,
            preferences[label],
        )

        preference_evidence[label] = evidence

        inferred.extend(evidence["positive"])


    # --------------------------------------------------------
    # 5-4. 필수 시설 조건 추출
    # --------------------------------------------------------

    for label, rule in facilities.items():

        # 사전에 등록된 표현과 추가 입력 표현을 합친다.
        # 예: 주차 → 주차장
        terms = _unique_terms((
            *_input_terms(label, rule),
            *_FACILITY_INPUT_ALIASES.get(label, ()),
        ))

        result = _match_conditions(
            query,
            terms,
            facility=True,
        )

        excluded_spans.extend(
            result.excluded_spans
        )

        # 기존 검색 코드에서 사용하는 시설명으로 변환
        required_label = _FACILITY_LABELS.get(
            label, label
        )

        evidence = _evidence_terms(label, rule)

        # 해당 시설이 있는 매장을 요청한 경우
        if result.included:

            required.append(required_label)

            direct.extend(result.included)

            facility_evidence[required_label] = (
                evidence
            )

        # 해당 시설이 없는 매장을 요청한 경우
        # 예: 주차장이 없는 곳
        if result.absent:

            absence_label = f"{required_label} 없음"

            required.append(absence_label)

            # 시설이 없다는 리뷰가 긍정 근거가 되고,
            # 시설이 있다는 리뷰가 부정 근거가 된다.
            facility_evidence[absence_label] = {
                "positive": evidence["negative"],
                "negative": evidence["positive"],
            }


    # --------------------------------------------------------
    # 6. 분석 결과 정리
    # --------------------------------------------------------

    # 기존 검색 코드와의 호환성을 위한 리뷰 표현 목록
    review_preferences = [
        evidence["positive"]
        for evidence in preference_evidence.values()
        if evidence["positive"]
    ]

    return PurposeAnalysis(
        tags=list(dict.fromkeys(tags)),
        direct=list(dict.fromkeys(direct)),
        inferred=list(dict.fromkeys(inferred)),
        required_evidence=tuple(
            dict.fromkeys(required)
        ),
        excluded_spans=sorted(
            set(excluded_spans)
        ),
        review_preferences=review_preferences,
        direct_preferences=list(
            dict.fromkeys(direct_preferences)
        ),
        inferred_preferences=inferred_preferences,
        purpose_review_terms=purpose_review_terms,
        preference_evidence=preference_evidence,
        facility_evidence=facility_evidence,
    )


# ------------------------------------------------------------
# 7. 외부 호출용 함수
# ------------------------------------------------------------

def expand_mvp_visit_purpose(
    query: str,
    *,
    purpose_terms: Mapping,
    direct_purpose_terms: Mapping | None = None,
    preference_terms: Mapping | None = None,
) -> dict[str, list[str]]:
    """Return review phrases and configured preferences for each recognized purpose."""
    analysis = analyze_purposes(
        query, purpose_terms, direct_purpose_terms, preference_terms, facility_terms={}, _mvp=True,
    )
    # An inferred preference can already be present as an explicit request.
    eligible_preferences = set(analysis.inferred_preferences).union(analysis.direct_preferences)
    result = {}
    for label in analysis.tags:
        rule = purpose_terms.get(label, ())
        configured = rule.get("inferred_preferences", ()) if isinstance(rule, Mapping) else ()
        result[label] = list(dict.fromkeys((
            *analysis.purpose_review_terms[label],
            *(term for term in configured if term in eligible_preferences),
        )))
    return result


def visit_purposes(
    query: str,
    purpose_terms: Mapping | None,
    direct_purpose_terms: Mapping | None = None,
    preference_terms: Mapping | None = None,
    facility_terms: Mapping | None = None,
) -> tuple[list[str], list[str]]:
    """방문 목적과 확장된 검색 표현을 반환한다."""

    analysis = analyze_purposes(
        query,
        purpose_terms,
        direct_purpose_terms,
        preference_terms,
        facility_terms,
    )

    return (
        analysis.tags,
        list(dict.fromkeys(
            (*analysis.inferred, *analysis.direct)
        )),
    )
