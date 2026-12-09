"""Extract attribute-level sentiment candidates from review sentences."""

from dataclasses import dataclass, replace
from collections.abc import Iterator
import re

from .dictionaries import (
    SentimentAttributeRule,
    load_sentiment_attributes,
)

from .matching import (
    normalize,
    review_matches,
    is_negated,
    is_hypothetical,
)


# ------------------------------------------------------------
# 1. 분석 결과 구조
# ------------------------------------------------------------

@dataclass(frozen=True)
class SentimentEvidence:
    """리뷰에서 발견한 속성별 감성 근거 후보."""

    attribute: str
    target: str
    sentiment: str
    evidence: str
    start: int
    end: int


# ------------------------------------------------------------
# 2. 감성 표현 검색에 필요한 규칙
# ------------------------------------------------------------

# 짧지만 뒤에 활용형이 붙을 수 있는 표현
# 예: 맵 → 맵다, 맵고, 맵지
# 예: 싱싱 → 싱싱하고, 싱싱해요
_SHORT_STEMS = {
    "맛있", "맛잇", "맛없", "존맛", "꿀맛",
    "친절", "고소", "담백", "매콤",
    "맵", "매워", "매웠", "달달", "달콤",
    "느끼", "짭짤", "싱겁", "싱거",
    "짜지", "달지", "달았", "짰어", "짜고",
    "밍밍", "구수", "칼칼", "새콤",
    "상큼", "얼큰", "알싸", "감칠맛",
    "푸짐", "저렴", "비싸", "혜자",
    "바삭", "쫄깃", "질기", "질겨",
    "퍽퍽", "눅눅", "촉촉", "아삭",
    "고슬", "쫀득", "딱딱", "물컹",
    "탱글", "졸깃", "쫀쫀", "꼬들",
    "꾸덕", "퍼석", "물렁", "흐물",
    "신선", "싱싱", "비린", "비릿",
    "잡내", "냄새", "누린내",
    "따뜻", "뜨끈", "뜨겁", "뜨거",
    "차갑", "차가", "시원", "식었",
    "식어", "식은", "따끈", "따스",
    "뜨뜻", "얼음",
    "배부", "배불", "양많", "양적",
    "듬뿍", "수북",
    "덜 익", "잘 익", "설익", "타서",
    "조용", "아늑", "쾌적", "북적",
    "세련", "은은", "한적", "차분",
    "복작", "소란", "활기",
    "깔끔", "깨끗", "더럽", "정갈",
    "끈적", "얼룩", "물때",
    "무례", "답답", "협소",
    "넓고", "넓은", "넓어", "넓다",
    "좁고", "좁은", "좁아", "좁다",
    "넓었", "좁았", "줄서", "줄 서",
    "대기",
}


# 감성 표현이 다른 의미로 사용되는 경우
# 예: 입맛없다 → 음식이 맛없다는 뜻이 아님
_FALSE_MATCHES = {
    "맛없": (
        "입맛없",
    ),
    "맛이 없": (
        "입맛이 없",
        "비린맛이 없",
        "비린 맛이 없",
    ),
    "느끼": (
        "느끼다",
        "느끼는",
        "느끼지만",
        "느끼고",
        "느끼며",
        "느끼게",
    ),
    "차가": (
        "차가 막",
        "차가 많",
        "차가 없",
        "차가 있",
        "차가 지나",
    ),
    "고소": (
        "고소장",
        "고소당",
        "고소할",
    ),
    "대기": (
        "대기업",
        "대기오염",
        "기대기",
    ),
        "식은": (
        "음식은",
        "간식은",
        "후식은",
        "양식은",
        "한식은",
        "중식은",
        "일식은",
        "분식은",
        "디저트식은",
        "식은땀",
        "식은 땀",
    ),
}



# 짧은 표현의 추가 활용형
_SHORT_STEMS.update({
    "마시써", "비리고", "신선한", "신선합",
    "맛 좋", "맛이있", "맛 없",
})

# 실제 감성 표현과 관계없는 부분 일치
_FALSE_MATCHES.update({
    "상한 냄새": (
        "이상한 냄새",
        "이상한냄새",
    ),
    "간이 안 맞": (
        "시간이 안 맞",
        "시간이안맞",
    ),
    "탄맛": (
        "물탄맛",
        "물 탄맛",
    ),
    "탄 맛": (
        "물탄맛",
        "물 탄 맛",
    ),
    "맛 없": (
        "입맛 없",
        "입맛없",
        "비린맛 없",
        "비린 맛 없",
    ),
    "양도 너무 적": (
        "양도 너무 적절",
        "양도너무적절",
    ),
    "양이 너무 적": (
        "양이 너무 적절",
        "양이너무적절",
    ),
})

_FALSE_MATCHES["차가"] += (
    "주차가",
    "헛개차가",
    "보리차가",
    "녹차가",
    "홍차가",
    "자동차가",
    "유자차가",
    "메밀차가",
)

_FALSE_MATCHES["대기"] += (
    "대기실",
    "다대기",
    "대기권",
    "대기질",
)

_FALSE_MATCHES["답답"] = (
    "가슴이 답답",
    "속이 답답",
)


# 4차 추가 표현의 활용형 검색
_SHORT_STEMS.update({
    "마싯", "마딛", "슴슴", "시큼",
})

# 사람의 특성을 음식의 맛으로 판단하지 않는다.
_FALSE_MATCHES["맵"] = (
    "맵찔이",
    "맵찔",
)

# 행동을 나타내는 표현과 음식의 식감을 구분한다.
_FALSE_MATCHES["딱딱"] = (
    "딱딱 챙겨",
    "딱딱 맞춰",
    "딱딱 처리",
    "딱딱 알려",
)

# 짧은 표현 뒤에 붙으면 다른 의미가 되는 글자
_INVALID_CONTINUATIONS = {
    "차가": re.compile(r"(?![운워웠울움])"),
    "양이 적": re.compile(r"절"),
    "양도 적": re.compile(r"절"),
    "양은 적": re.compile(r"절"),
    "양이 너무 적": re.compile(r"절"),
    "양도 너무 적": re.compile(r"절"),
    "양적": re.compile(r"인|으로|성장|확대"),
}

# 표현 앞에 다른 글자가 붙으면 의미가 달라지는 경우
_STRICT_LEFT_TERMS = {
    "상한 냄새",
    "간이 안 맞",
    "탄 맛",
    "탄맛",
}

# 감성 평가가 아닌 단순한 속성 식별 표현

# 예: 사장님이 주문을 받았어요.
# 직원이나 주문이라는 단어만으로 서비스 평가를 만들지 않는다.
_NEUTRAL_TERMS = {
    "서비스": {
        "직원", "사장님", "서비스",
        "응대", "주문", "말투", "친화력",
    },
    "가격": {
        "가성비", "가격 대비",
        "가격대비", "가격에 비해",
    },
    "분위기": {
        "조명", "음악 소리",
    },
    "청결": {
        "위생", "청소",
    },
    "공간": {
        "테이블 간격", "좌석 간격",
    },
    "신선도": {
        "재료 상태",
    },
    "조리 상태": {
        "굽기",
    },
}


# 감성 표현 앞에 붙는 부정
# 예: 안 맛있어요, 안친절해요.
_PREFIX_NEGATION = re.compile(
    r"(?<![가-힣a-z0-9])(?:안|못)\s*$"
)


# 감성 표현 뒤에 붙는 부정
# 예: 맛있지 않아요, 친절하지않아요.
_SUFFIX_NEGATION = re.compile(
    r"\s*(?:"
    r"(?:하|해)?(?:지는|지|진)\s*(?:않|못)"
    r"|(?:은|는|이|가|도)?\s*아니"
    r")"
)


# 기대, 희망, 가정에 해당하는 표현
_EXPECTATION = re.compile(
    r"\s*(?:"

    # 예: 맛있었으면 좋겠어요.
    r"(?:었으|았으|했으|했|었|았|하|으)?면\s*좋"

    # 예: 맛있을 줄 알았어요.
    r"|(?:을|할|일|ㄹ)?\s*줄\s*알"

    # 예: 맛있기를 기대했어요.
    r"|(?:기|기를)?\s*(?:바라|기대)"

    # 예: 조용한 분위기를 기대했어요.
    r"|(?:한|은|는|운|인)?\s*"
    r"(?:분위기|서비스|음식|맛|식감|공간|매장|재료)"
    r"(?:을|를|이|가)?\s*"
    r"(?:기대|예상|바라|생각(?:하고|했))"

    # 예: 양이 부족할 듯 싶었어요.
    r"|(?:할|을|일|ㄹ)?\s*듯\s*(?:싶|했|하|보)"

    # 예: 양이 부족할 수도 있어요.
    r"|(?:할|을|일|ㄹ)?\s*수(?:도|가)?\s*있"

    # 예: 양이 부족하면, 웨이팅 없으면
    r"|(?:이|하|으|었으|았으|했으)?면"

    # 예: 양이 부족하신 분들은
    r"|(?:하신|한|하는|은|는)?\s*분(?:들)?"

    # 예: 덜 맵게 해달라고 했어요.
    r"|(?:게|도록)\s*해\s*달"

    # 예: 다음에 웨이팅이 길어도
    r"|(?:어|아|해|하|었어|았어)도"

    r")"
)


# 실제 경험을 통해 예상과 다른 결과를 확인한 경우
# 예: 이렇게 맛있을 줄 몰랐어요.
_ACTUAL_EXPERIENCE = re.compile(
    r"\s*(?:을|할|일|ㄹ)?\s*줄(?:은|도)?\s*몰랐"
)



# 가능성을 나타내는 표현이지만 실제 경험을 설명하는 경우
# 예: 바로 입장할 수 있었습니다.
_ACTUAL_PAST = re.compile(
    r"\s*(?:을|할|일|ㄹ)?\s*"
    r"수(?:도|가)?\s*있었"
)

# 실제 경험으로 확정하기 어려운 추가 가정 표현
_ADDITIONAL_EXPECTATION = re.compile(
    r"\s*(?:"
    r"(?:을|할|일|ㄹ)?\s*것\s*같"
    r"|(?:은|는|을|할)?\s*경우"
    r"|(?:어야|아야|해야)\s*했을\s*듯"
    r"|(?:었으|았으|했으)?면\s*좋"
    r")"
)


# 미래 예상과 조건부 평가
_V4_HYPOTHETICAL = re.compile(
    r"\s*(?:"
    r"(?:게\s*)?생길\s*것\s*같"
    r"|(?:은|는|을|할)?\s*경우"
    r"|(?:었으|았으|했으)?면\s*(?:좋|하|해)"
    r"|(?:거나|고)\s*"
    r"(?:비위생적|불친절|맛없|맛있)"
    r"(?:이|하|으)?면"
    r")"
)

# 가능 표현 뒤에 실제 경험에 대한 평가가 연결되는 경우
_V4_ACTUAL_RESULT = re.compile(
    r"\s*(?:을|할|일|ㄹ)?\s*"
    r"수(?:도|가)?\s*있(?:어|어서)"
    r"\s*(?:정말|너무|아주)?\s*"
    r"(?:좋|만족|편했|다행)"
)

# 비교 표현
# '먹어보다'처럼 경험을 나타내는 표현은 제외한다.
_COMPARISON = re.compile(
    r"(?:곳|집|매장|가게|메뉴|지난번|예전|전|때)"
    r"(?:에\s*비해(?:서)?|\s*보다)"
    r"|비교하면|비교해서|비하면"
)


# 실제 평가의 긍정·부정을 유지할 수 있는 비교 표현
# 예: 생각보다 훨씬 맛있어요.
_ACTUAL_COMPARISON = re.compile(
    r"생각보다|예상보다|기대보다"
)


# 같은 문장 안에서 서로 다른 평가를 구분하는 표현
# 예: 맛있지만 양이 부족해요.
_CLAUSE_BOUNDARY = re.compile(
    r"[.!?。！？,;\n]"
    r"|하지만|그런데|그러나|반면|다만"
    r"|지만|했는데|었는데|았는데"
)


# ------------------------------------------------------------
# 3. 감성 표현 검색
# ------------------------------------------------------------


# 속성 이름과 감성 표현 사이에 들어갈 수 있는 조사와 강조어
_FLEXIBLE_HEADS = (
    "가성비", "가격", "식감", "분위기",
    "웨이팅", "대기시간", "대기 시간",
    "응대", "서비스", "양", "맛",
    "공간", "좌석", "재료",
)

_INTENSIFIERS = (
    r"(?:(?:정말|진짜|너무|굉장히|매우|"
    r"아주|엄청|상당히|훨씬|여전히|"
    r"완전|무척|넘|너뮤|되게|꽤)\s*){0,3}"
)


def _flexible_pattern(term: str) -> str | None:
    """속성 이름 뒤의 조사와 강조 표현을 허용한다."""

    for head in _FLEXIBLE_HEADS:

        if not term.startswith(head):
            continue

        tail = term[len(head):]

        # 속성 이름과 평가 표현 사이에 공백이 있는
        # 사전 표현만 확장한다.
        match = re.fullmatch(
            r"(?:이|가|은|는|도)?\s+(.+)",
            tail,
        )

        if not match:
            continue

        predicate = match.group(1)

        # 조사 변경이 의미를 바꿀 가능성이 있는 표현은
        # 기존 사전의 일치 방식으로 처리한다.
        if predicate.startswith((
            "대비", "비해", "때문", "없이",
        )):
            continue

        return (
            re.escape(head)
            + r"(?:이|가|은|는|도)?\s*"
            + _INTENSIFIERS
            + r"\s*".join(
                re.escape(part)
                for part in predicate.split()
            )
        )

    return None


def _find_matches(

    text: str,
    term: str,
) -> Iterator[re.Match[str]]:
    """리뷰에서 감성 표현이 등장하는 위치를 찾는다."""

    # 조사와 강조 표현이 달라져도 검색한다.
    flexible = _flexible_pattern(term)

    if flexible is not None:
        return re.finditer(flexible, text)

    # 짧은 표현도 활용형과 결합하여 검색한다.
    if term in _SHORT_STEMS:
        return re.finditer(re.escape(term), text)

    # 띄어쓰기가 달라도 같은 표현으로 검색한다.
    # 예: 양이 많아요 / 양이많아요
    if " " in term:
        parts = term.split()

        pattern = r"\s*".join(
            re.escape(part)
            for part in parts
        )

        return re.finditer(pattern, text)

    # 나머지 표현은 기존 검색 함수를 재사용한다.
    return review_matches(text, term)


def _is_false_match(
    text: str,
    term: str,
    start: int,
    end: int,
) -> bool:
    """다른 의미로 사용된 표현인지 확인한다."""

    # 입맛이 없다는 표현은 음식의 맛에 대한 평가가 아니다.
    # 조사 및 띄어쓰기 변화와 관계없이 제외한다.
    if term.startswith("맛"):
        if start > 0 and text[start - 1] == "입":
            return True

    # 단어의 중간에서 잘못 검출되는 경우
    if term in _STRICT_LEFT_TERMS:
        if start > 0 and re.match(
            r"[가-힣a-z0-9]", text[start - 1]
        ):
            return True

    # 표현 뒤에 붙는 글자에 따라 의미가 달라지는 경우
    invalid = _INVALID_CONTINUATIONS.get(term)

    if invalid is not None:
        if invalid.match(text[end:]):
            return True

    # 적절하다는 표현을 양이 적다는 평가로 판단하지 않는다.
    if term.startswith("양") and term.endswith("적"):
        if text[end:].startswith("절"):
            return True

    # 음식의 양이 아닌 사람의 식사량을 설명하는 경우
    if term.startswith("양"):
        if re.match(
            r"\s*(?:은|는|은\s*)?\s*"
            r"(?:친구|사람|동행|일행)",
            text[end:],
        ):
            return True

    # 감성 표현과 관계없는 단어 내부의 일치
    if term == "맵":
        if text[end:].startswith("찔"):
            return True

    for excluded in _FALSE_MATCHES.get(term, ()):

        for match in re.finditer(
            r"\s*".join(
                re.escape(part)
                for part in excluded.split()
            ),
            text,
        ):

            # 감성 표현이 제외 대상의 내부에 포함되는 경우
            if match.start() <= start and end <= match.end():
                return True

    return False


def _collect_candidates(
    text: str,
    attributes: dict[str, SentimentAttributeRule],
) -> list[SentimentEvidence]:
    """사전에 등록된 속성별 감성 표현을 찾는다."""

    candidates = []

    sentiment_fields = {
        "positive_terms": "positive",
        "negative_terms": "negative",
        "context_terms": "context_dependent",
    }

    for attribute, rule in attributes.items():

        for field, sentiment in sentiment_fields.items():

            for term in rule[field]:

                # 평가 대상만 나타내는 단어는 제외한다.
                if term in _NEUTRAL_TERMS.get(attribute, set()):
                    continue

                for match in _find_matches(text, term):

                    # 다른 의미로 사용된 표현은 제외한다.
                    if _is_false_match(
                        text,
                        term,
                        match.start(),
                        match.end(),
                    ):
                        continue

                    candidates.append(
                        SentimentEvidence(
                            attribute=attribute,
                            target=rule["target"],
                            sentiment=sentiment,
                            evidence=match.group(),
                            start=match.start(),
                            end=match.end(),
                        )
                    )

    return list(dict.fromkeys(candidates))


# ------------------------------------------------------------
# 4. 중복 표현 및 충돌 처리
# ------------------------------------------------------------

def _overlaps(
    first: SentimentEvidence,
    second: SentimentEvidence,
) -> bool:
    """두 표현이 같은 위치에서 겹치는지 확인한다."""

    return (
        first.start < second.end
        and first.end > second.start
    )


def _resolve_overlaps(
    candidates: list[SentimentEvidence],
) -> list[SentimentEvidence]:
    """같은 위치에서 겹치는 표현 중 긴 표현을 우선한다."""

    ordered = sorted(
        candidates,
        key=lambda item: (
            -(item.end - item.start),
            item.start,
        ),
    )

    selected = []

    for candidate in ordered:

        overlapping = [
            item
            for item in selected
            if _overlaps(candidate, item)
        ]

        if not overlapping:
            selected.append(candidate)
            continue

        # 같은 위치에서 서로 다른 속성이 발견되면
        # 이후 평가 대상 확인 단계에서 처리한다.
        same_span = [
            item
            for item in overlapping
            if item.start == candidate.start
            and item.end == candidate.end
            and item.attribute != candidate.attribute
        ]

        if same_span:

            for item in same_span:

                selected.remove(item)

                selected.append(
                    replace(
                        item,
                        sentiment="context_dependent",
                    )
                )

            selected.append(
                replace(
                    candidate,
                    sentiment="context_dependent",
                )
            )

        # 예: 불친절이 선택되면 친절은 제외한다.
        # 예: 깔끔한 맛이 선택되면 깔끔은 제외한다.

    return sorted(
        selected,
        key=lambda item: (item.start, item.end),
    )


def _merge_repeated(
    text: str,
    candidates: list[SentimentEvidence],
) -> list[SentimentEvidence]:
    """연속해서 반복된 동일 표현을 하나로 합친다."""

    merged = []

    for candidate in candidates:

        if merged:

            previous = merged[-1]

            gap = text[previous.end:candidate.start]

            same_expression = (
                previous.attribute == candidate.attribute
                and previous.sentiment == candidate.sentiment
                and previous.evidence.endswith(candidate.evidence)
                and previous.end <= candidate.start
                and not gap.strip()
            )

            # 예: 바삭 + 바삭 → 바삭바삭
            if same_expression:

                merged[-1] = replace(
                    previous,
                    evidence=text[previous.start:candidate.end],
                    end=candidate.end,
                )

                continue

        merged.append(candidate)

    return merged


# ------------------------------------------------------------
# 5. 평가 대상 및 속성 확인
# ------------------------------------------------------------

def _get_local_context(
    text: str,
    start: int,
    end: int,
    window: int = 35,
) -> tuple[str, int]:
    """감성 표현 주변에서 같은 평가 구간을 가져온다."""

    left = max(0, start - window)
    right = min(len(text), end + window)

    # 감성 표현 앞에서 가장 가까운 구분 지점을 찾는다.
    boundaries = list(
        _CLAUSE_BOUNDARY.finditer(text[left:start])
    )

    if boundaries:
        left += boundaries[-1].end()

    # 감성 표현 뒤에서 가장 가까운 구분 지점을 찾는다.
    boundary = _CLAUSE_BOUNDARY.search(text[end:right])

    if boundary:
        right = end + boundary.start()

    return text[left:right], left


def _attribute_distance(
    context: str,
    context_start: int,
    candidate: SentimentEvidence,
    terms: list[str],
) -> int | None:
    """감성 표현과 속성 식별 표현 사이의 거리를 계산한다."""

    distances = []

    for term in terms:

        for match in re.finditer(
            re.escape(term),
            context,
        ):

            start = context_start + match.start()
            end = context_start + match.end()

            # 감성 표현 자체를 평가 대상의 근거로 사용하지 않는다.
            if (
                start < candidate.end
                and end > candidate.start
            ):
                continue

            distance = max(
                candidate.start - end,
                start - candidate.end,
                0,
            )

            distances.append(distance)

    if not distances:
        return None

    return min(distances)


def _resolve_attribute(
    text: str,
    candidate: SentimentEvidence,
    attributes: dict[str, SentimentAttributeRule],
) -> SentimentEvidence | None:
    """문맥을 확인하여 평가 대상이 명확한 경우 속성을 보완한다."""

    context, context_start = _get_local_context(
        text,
        candidate.start,
        candidate.end,
    )

    expression = candidate.evidence
    possible_attributes = []

    # 신체 상태에 관한 표현은 음식점 공간이나
    # 직원 서비스에 대한 평가가 아니다.
    if expression == "답답":
        if re.search(
            r"(?:가슴|속)(?:이|은|도)?\s*$",
            text[max(0, candidate.start - 15):candidate.start],
        ):
            return None

    # 주변 문맥에 따라 모호한 속성을 변경한다.
    before = text[max(0, candidate.start - 25):candidate.start]

    def change_attribute(attribute):
        return replace(
            candidate,
            attribute=attribute,
            target=attributes[attribute]["target"],
            sentiment="context_dependent",
        )

    # 같은 평가 구간 안에서만 주변 문맥을 확인한다.
    local_before = context[:candidate.start - context_start]
    local_after = context[candidate.end - context_start:]

    # 다른 장소에서 이미 배가 불렀던 경우
    if candidate.attribute == "양":
        if expression.startswith(("배부", "배불")):
            if re.search(
                r"2차로|이차로|먹고\s*와서|먹고\s*왔",
                local_before,
            ):
                return None

    # 바람이나 날씨에 대한 평가는 음식 온도가 아니다.
    if candidate.attribute == "온도":
        if re.search(
            r"(?:바람|날씨|기온|외부\s*공기)"
            r"(?:이|가|도|은|는)?"
            r"\s*(?:(?:너무|정말|매우|아주)\s*)*$",
            local_before,
        ):
            return None

        # 감정적인 따뜻함은 음식 온도가 아니다.
        if expression.startswith(("따뜻", "따스")):
            if re.search(
                r"(?:마음|기분)(?:이|가|도|은|는)?"
                r".{0,15}$",
                local_before,
            ):
                return None

    # 국물의 시원함은 맛에 대한 표현일 수 있다.
    # 차가운 음식의 실제 온도와 혼동하지 않도록
    # 국물과 육수에 직접 연결되는 경우만 변경한다.
    if candidate.attribute == "온도":
        if expression == "시원":
            if re.search(
                r"(?:국물|육수|짬뽕국)"
                r"(?:이|가|도|은|는)?"
                r"\s*(?:(?:너무|정말|아주|매우)\s*)*$",
                local_before,
            ):
                if not re.search(
                    r"냉면|냉국|차갑|얼음|냉장",
                    context,
                ):
                    return change_attribute("맛")

    # 바삭함과 눅눅함은 음식의 식감으로 분류한다.
    if candidate.attribute == "조리 상태":
        if re.search(r"바삭|눅눅", expression):
            return change_attribute("식감")

    # 새로운 맛을 경험했다는 표현은
    # 식재료가 신선하다는 평가와 구분한다.
    if candidate.attribute == "신선도":
        if expression.startswith("신선"):
            if re.search(
                r"처음\s*먹어|처음\s*접해|새로운\s*맛",
                local_before,
            ):
                return change_attribute("맛")

    # 음식 자체의 일반적인 향은 신선도 평가에서 제외한다.
    if expression == "냄새":
        if re.search(
            r"(?:빵|딸기|케이크|커피|태국)"
            r"\s*$",
            local_before,
        ):
            return None

        # 매장 자체에서 발생하는 냄새
        if re.search(
            r"(?:가게|매장|실내|화장실)"
            r"(?:이|가|도|은|는|에서)?\s*$",
            local_before,
        ):
            return change_attribute("청결")

    # 공간의 답답함과 직원 응대의 답답함을 구분한다.
    if expression == "답답":
        if re.search(
            r"(?:공간|매장|좌석|테이블 간격)"
            r".{0,20}(?:넓|여유|좁)",
            local_before,
        ):
            return change_attribute("공간")

    # 음식의 깔끔함을 청결 평가와 구분한다.
    if expression in {"깔끔", "정갈"}:
        if re.search(
            r"(?:음식|국물|육수|고기|나베|소스)"
            r"(?:이|가|도|은|는)?"
            r"\s*.{0,15}"
            r"(?:담백하고|잡내\s*없이)\s*$",
            local_before,
        ):
            return change_attribute("맛")

        if re.match(
            r"(?:한|하고|해서)?\s*"
            r"(?:음식|국물|육수|맛)",
            local_after,
        ):
            return change_attribute("맛")

    # 음식과 매장 인테리어의 깔끔함을 구분한다.
    if expression in {"깔끔", "정갈"}:

        if re.search(
            r"인테리어(?:가|도|는|는)?"
            r"\s*(?:(?:엄청|정말|너무|아주)\s*)?$",
            before,
        ):
            return change_attribute("분위기")

        if re.search(
            r"(?:음식|국물|육수|나베|소스|맛|고기)"
            r"(?:이|가|도|은|는)?"
            r"\s*(?:(?:적당히|정말|너무|담백하고)\s*)*$",
            before,
        ):
            return change_attribute("맛")

    # 식기에 묻은 기름기는 조리 상태가 아닌 청결 문제다.
    if candidate.attribute == "조리 상태":
        if "기름" in expression and re.search(
            r"컵|접시|수저|식기|그릇",
            before,
        ):
            return change_attribute("청결")

    # 음식 냄새와 매장 내부 냄새를 구분한다.
    if expression in {"냄새", "이상한 냄새"}:

        if re.search(
            r"(?:직원|사장님|서빙 직원).{0,12}담배\s*$",
            before,
        ):
            return change_attribute("서비스")

        if re.search(
            r"하수구|화장실|매장 내부|가게 내부",
            before,
        ):
            return change_attribute("청결")

    # 매장에 들어왔을 때 시원하다는 표현은
    # 음식의 온도를 뜻하지 않는다.
    if candidate.attribute == "온도":
        if expression == "시원" and re.search(
            r"들어오자마자|실내|에어컨|매장 내부",
            before,
        ):
            return change_attribute("분위기")

    # 넓은 공간에 대한 답답함은 공간 속성으로 처리한다.
    if expression == "답답":
        if re.search(
            r"넓어서|넓으니|좁아서|좌석|테이블 간격",
            before,
        ):
            return change_attribute("공간")


    # 깔끔하다는 표현은 음식의 맛이나 매장의 청결을
    # 나타낼 수 있다.
    if expression in {"깔끔", "정갈"}:

        possible_attributes = ["맛", "청결", "분위기"]

    # 답답하다는 표현은 직원 응대나 공간을
    # 나타낼 수 있다.
    elif expression == "답답":

        possible_attributes = ["서비스", "공간"]

    # 쾌적하다는 표현은 분위기나 공간을
    # 나타낼 수 있다.
    elif expression == "쾌적":

        possible_attributes = ["분위기", "공간"]

    # 음식의 온도와 매장의 온도를 구분한다.
    elif candidate.attribute == "온도":

        possible_attributes = ["온도", "분위기"]

    # 냄새가 음식에서 나는지 매장에서 나는지 확인한다.
    elif expression in {"냄새", "이상한 냄새"}:

        possible_attributes = ["신선도", "청결", "서비스"]

    if not possible_attributes:
        return candidate

    scores = []

    for attribute in possible_attributes:

        if attribute not in attributes:
            continue

        terms = attributes[attribute]["attribute_terms"]

        # 실내 온도 관련 단어는 음식 온도의 근거가 아니다.
        if attribute == "온도":
            terms = [
                term for term in terms
                if term not in {
                    "실내", "매장 내부", "에어컨", "난방"
                }
            ]

        if attribute == "분위기":
            terms = [
                *terms,
                "실내", "매장 내부", "에어컨", "난방",
            ]

        distance = _attribute_distance(
            context,
            context_start,
            candidate,
            terms,
        )

        if distance is not None:
            scores.append((distance, attribute))

    # 평가 대상이 명확하지 않다면 기존 후보를 유지한다.
    if not scores:
        return candidate

    scores.sort()

    # 두 속성의 거리가 같으면 단정하지 않는다.
    if len(scores) > 1 and scores[0][0] == scores[1][0]:
        return candidate

    distance, attribute = scores[0]

    # 멀리 떨어진 단어를 근거로 속성을 바꾸지 않는다.
    if distance > 12:
        return candidate

    if attribute == candidate.attribute:
        return candidate

    return replace(
        candidate,
        attribute=attribute,
        target=attributes[attribute]["target"],
        sentiment="context_dependent",
    )


# ------------------------------------------------------------
# 6. 부정, 가정, 기대 및 비교 표현 처리
# ------------------------------------------------------------

def _adjust_sentiment(
    text: str,
    candidate: SentimentEvidence,
) -> SentimentEvidence | None:
    """감성 표현 앞뒤 문맥을 확인하여 판단을 보완한다."""

    start = candidate.start
    end = candidate.end
    sentiment = candidate.sentiment

    before = text[:start]
    after = text[end:]

    # 다른 음식점의 평가와 현재 음식점의 평가가
    # 명시적으로 대비되는 경우에만 다른 음식점 평가를 제외한다.
    other_place = re.search(
        r"(?:다른\s*(?:곳|가게|매장|음식점|식당|집)"
        r"|타\s*(?:매장|식당|업체))"
        r"(?:은|는|이|가|에서|의)?"
        r"[^.!?。！？,;\n]{0,60}?"
        r"(?:지만|는데|한데|반면|,)\s*"
        r"(?:여기|이곳|이\s*가게|이\s*매장|본점)",
        text,
    )

    if other_place:
        contrast = re.search(
            r"(?:지만|는데|한데|반면|,)\s*"
            r"(?:여기|이곳|이\s*가게|이\s*매장|본점)",
            other_place.group(),
        )

        if contrast:
            boundary = other_place.start() + contrast.start()

            if (
                other_place.start() <= start
                and end <= boundary
            ):
                return None

    # 대기에 대한 행동 안내와 실제 경험을 구분한다.
    # 예: 기다리세요, 기다려 주세요.
    if candidate.attribute == "대기":

        waiting_expression = (
            candidate.evidence + after[:30]
        )

        if re.match(
            r"기다리(?:세요|십시오)"
            r"|기다려\s*(?:주세요|주십시오)",
            waiting_expression,
        ):
            return None

        # 실제로 기다린 것이 아니라 기다려야 했을
        # 상황을 추측하는 경우는 제외한다.
        if re.match(
            r"(?:한참\s*|오래\s*)?"
            r"기다(?:려|려야|리어야)"
            r"\s*(?:야\s*)?했을\s*듯",
            waiting_expression,
        ):
            return None

    # --------------------------------------------------------
    # 6-1. 실제 경험이 아닌 표현 제외
    # --------------------------------------------------------

    actual_experience = (
        _ACTUAL_EXPERIENCE.match(after) is not None
        or _ACTUAL_PAST.match(after) is not None
        or _V4_ACTUAL_RESULT.match(after) is not None
    )

    if not actual_experience:

        hypothetical = (
            is_hypothetical(text, end)
            or _EXPECTATION.match(after) is not None
            or _ADDITIONAL_EXPECTATION.match(after) is not None
            or _V4_HYPOTHETICAL.match(after) is not None
        )

        if hypothetical:
            return None

    # --------------------------------------------------------
    # 6-2. 복합 부정 표현 확인
    # --------------------------------------------------------

    # 예: 맛없는 메뉴가 없어요.
    # 부정 평가로 집계하지 않고 문맥 판단 대상으로 남긴다.
    if (
        candidate.attribute == "맛"
        and sentiment == "negative"
    ):

        double_negative = re.match(
            r"\s*(?:는|은|던)?\s*"
            r"(?:메뉴|음식|요리|것|게|거)"
            r"(?:이|가|은|는|도)?\s*"
            r"(?:하나도\s*|전혀\s*)?없",
            after,
        )

        if double_negative:

            end += double_negative.end()

            return replace(
                candidate,
                sentiment="context_dependent",
                evidence=text[start:end],
                end=end,
            )

    # --------------------------------------------------------
    # 6-3. 냄새 관련 부정 및 강조 표현
    # --------------------------------------------------------

    # 예: 잡내가 정말 하나도 없었어요.
    if (
        candidate.attribute == "신선도"
        and candidate.evidence in {
            "잡내", "비린내", "비린맛",
            "비린 맛", "누린내", "이상한 냄새",
        }
    ):

        absence = re.match(
            r"\s*(?:이|가|은|는|도)?\s*"
            r"(?:(?:정말|진짜|전혀|하나도|일도|거의)"
            r"\s*)*(?:없|안\s*나|나지\s*않)",
            after,
        )

        if absence:

            end += absence.end()

            return replace(
                candidate,
                sentiment="positive",
                evidence=text[start:end],
                end=end,
            )

    # --------------------------------------------------------
    # 6-4. 일반적인 부정 표현
    # --------------------------------------------------------

    # 끈적임이 없다는 것은 청결에 대한 긍정 평가다.
    if candidate.attribute == "청결":

        # 긴 표현이 선택된 경우도 확인한다.
        # 예: 끈적 / 테이블도 끈적
        if "끈적" in candidate.evidence:

            absence = re.match(
                r"\s*(?:임|거림|거리지|이지|이|가)?"
                r"\s*(?:없이|없|않|안\s*나)",
                after,
            )

            if absence:
                end += absence.end()

                return replace(
                    candidate,
                    sentiment="positive",
                    evidence=text[start:end],
                    end=end,
                )

    # 이미 부정의 의미가 포함된 평가를 다시 부정하는 경우
    if sentiment == "negative":
        complex_negation = re.match(
            r"\s*(?:"
            r"(?:은|는|던|을)?\s*"
            r"(?:것|거)(?:도|은|는|이|가)?\s*아니"
            r"|거나\s*한\s*것(?:은|도|이)?\s*아니"
            r")",
            after,
        )

        if complex_negation:
            end += complex_negation.end()

            return replace(
                candidate,
                sentiment="context_dependent",
                evidence=text[start:end],
                end=end,
            )

    # 추측이 포함된 긍정 평가를 단순 부정으로 반전하지 않는다.
    if sentiment == "positive":
        uncertain = re.match(
            r"\s*(?:하)?지\s*않았을까",
            after,
        )

        if uncertain:
            end += uncertain.end()

            return replace(
                candidate,
                sentiment="context_dependent",
                evidence=text[start:end],
                end=end,
            )

    # 부정 표현을 다시 부정하는 경우에는
    # 긍정으로 단정하지 않고 문맥 판단 대상으로 남긴다.
    if sentiment == "negative":

        double_negative = re.match(
            r"\s*(?:은|는|을|는\s*것|은\s*것|"
            r"것|것도|까지는)?\s*"
            r"(?:도|은|는|이|가)?\s*"
            r"(?:아니|수\s*없)",
            after,
        )

        if double_negative:
            end += double_negative.end()

            return replace(
                candidate,
                sentiment="context_dependent",
                evidence=text[start:end],
                end=end,
            )

    prefix = _PREFIX_NEGATION.search(before)
    suffix = _SUFFIX_NEGATION.match(after)

    prefix_negated = prefix is not None

    suffix_negated = (
        suffix is not None
        or is_negated(text, end)
    )

    if prefix:
        start = prefix.start()

    if suffix:
        end += suffix.end()

    if prefix_negated and suffix_negated:

        sentiment = "context_dependent"

    elif prefix_negated or suffix_negated:

        if sentiment == "positive":
            sentiment = "negative"

        elif sentiment == "negative":
            sentiment = "context_dependent"

    # --------------------------------------------------------
    # 6-5. 비교 표현 처리
    # --------------------------------------------------------

    context, context_start = _get_local_context(
        text,
        start,
        end,
    )

    # 비교 표현은 감성 표현 앞에 있을 때만 고려한다.
    context = context[:start - context_start]

    # 앞의 맛 평가에 사용된 비교 표현이 뒤의 청결이나
    # 서비스 평가까지 영향을 주지 않도록 제한한다.
    context = re.split(
        r"(?:있고|없고|좋고|나쁘고|맛있고|"
        r"맛없고|친절하고|깨끗하고)\s*",
        context,
    )[-1]

    # 생각보다 맛있었다는 실제 긍정 평가를 유지한다.
    # 다른 매장과 비교하는 표현은 문맥 판단 대상으로 남긴다.
    if (
        _COMPARISON.search(context)
        and not _ACTUAL_COMPARISON.search(context)
    ):
        sentiment = "context_dependent"

    return replace(
        candidate,
        sentiment=sentiment,
        evidence=text[start:end],
        start=start,
        end=end,
    )


# ------------------------------------------------------------
# 7. 속성별 감성 분석 실행
# ------------------------------------------------------------

# 서로 반대되는 두 평가를 모두 부정하는 경우
# 긍정 또는 부정으로 따로 집계하지 않는다.
_BALANCED_EXPRESSIONS = {
    "맛": re.compile(
        r"맛있지도\s*"
        r"(?:(?:너무|엄청|정말|아주)\s*)?"
        r"맛\s*없지도\s*않"
        r"|맛\s*없지도\s*"
        r"(?:(?:너무|엄청|정말|아주)\s*)?"
        r"맛있지도\s*않"
    ),
    "양": re.compile(
        r"양(?:이|은|도)?\s*"
        r"(?:(?:너무|엄청|정말|아주)\s*)?"
        r"(?:적지도\s*많지도|많지도\s*적지도)\s*않"
    ),
}


def _resolve_balanced_expressions(
    text: str,
    candidates: list[SentimentEvidence],
    attributes: dict[str, SentimentAttributeRule],
) -> list[SentimentEvidence]:
    """서로 반대되는 평가를 모두 부정하는 표현을 통합한다."""

    results = list(candidates)

    for attribute, pattern in _BALANCED_EXPRESSIONS.items():

        if attribute not in attributes:
            continue

        for match in pattern.finditer(text):

            # 해당 표현 내부의 개별 감성 후보를 제거한다.
            results = [
                item for item in results
                if not (
                    item.attribute == attribute
                    and item.start < match.end()
                    and item.end > match.start()
                )
            ]

            # 중립에 가까운 평가이므로 문맥 판단 대상으로 남긴다.
            results.append(
                SentimentEvidence(
                    attribute=attribute,
                    target=attributes[attribute]["target"],
                    sentiment="context_dependent",
                    evidence=match.group(),
                    start=match.start(),
                    end=match.end(),
                )
            )

    return sorted(
        results,
        key=lambda item: (item.start, item.end),
    )


def analyze_attribute_sentiment(
    sentence: str,
    attributes: dict[str, SentimentAttributeRule] | None = None,
) -> list[SentimentEvidence]:
    """리뷰 문장에서 속성별 감성 근거 후보를 추출한다."""

    # 1. 빈 문장은 분석하지 않는다.
    if not sentence.strip():
        return []

    # 2. 감성 사전을 준비한다.
    if attributes is None:
        attributes = load_sentiment_attributes()

    # 3. 문자 및 공백을 정리한다.
    text = normalize(sentence)

    # 4. 감성 표현을 검색한다.
    candidates = _collect_candidates(
        text,
        attributes,
    )

    # 5. 겹치는 표현 및 반복 표현을 정리한다.
    selected = _resolve_overlaps(candidates)

    selected = _merge_repeated(
        text,
        selected,
    )

    # 6. 평가 대상과 속성을 확인한다.
    resolved = []

    for candidate in selected:

        item = _resolve_attribute(
            text,
            candidate,
            attributes,
        )

        if item is not None:
            resolved.append(item)

    resolved = list(dict.fromkeys(resolved))

    # 7. 부정, 가정, 기대, 비교 표현을 확인한다.
    results = []

    for candidate in resolved:

        adjusted = _adjust_sentiment(
            text,
            candidate,
        )

        if adjusted is not None:
            results.append(adjusted)

    # 8. 서로 반대되는 평가의 동시 부정을 처리한다.
    results = _resolve_balanced_expressions(
        text,
        results,
        attributes,
    )

    # 9. 동일한 분석 결과를 제거하고 반환한다.
    return list(dict.fromkeys(results))