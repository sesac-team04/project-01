"""Shared text normalization and expression matching."""

import re
import unicodedata
from collections.abc import Iterator, Iterable


_WORD = r"[0-9a-z가-힣]"

PARTICLES = (
    "으로는", "에서는", "에서", "으로", "이나", "라도",
    "하고", "이랑", "까지", "부터", "을", "를", "은",
    "는", "도", "만", "에", "과", "와", "랑", "이",
    "가", "로", "나",
)


# ------------------------------------------------------------
# 1. 부정 표현 및 조건 해제 표현
# ------------------------------------------------------------

_NEGATION = re.compile(
    r"\s*(?:말고|빼고|대신(?:에)?|제외(?:하고)?|"
    r"(?:이|가)?\s*아닌|"
    r"싫(?:어(?:서|요)?|고|은|으니)|"
    r"먹고\s*싶지\s*않(?:아(?:서|요)?|고|은)|"
    r"필요\s*없(?:어(?:서|요)?|고|는)|"
    r"원하지\s*않(?:아(?:서|요)?|고|는))"
    r"(?![a-z가-힣])"
)

# 해당 조건이 없어도 괜찮다는 표현
_OPTIONAL = re.compile(
    r"\s*(?:"
    r"(?:이|가)?\s*없어도\s*(?:괜찮|좋|상관없)|"
    r"(?:이|가)?\s*아니어도\s*(?:괜찮|좋|상관없)|"
    r"(?:하지|하진)\s*않아도\s*(?:괜찮|좋|상관없)|"
    r"필요\s*없|"
    r"상관\s*없"
    r")"
)

# 긍정 표현 뒤에 이어지는 부정 표현
# 예: 대화하기 좋지 않았어요.
# 예: 조용한 분위기는 아니었어요.
_NEGATIVE_CONTINUATION = re.compile(
    r"\s*(?:"
    r"지\s*않|"
    r"지는\s*않|"
    r"진\s*않|"
    r"하지\s*않|"
    r"하진\s*않|"
    r"지\s*못|"
    r"지는\s*못|"
    r"진\s*못|"
    r"(?:은|는|이|가|도)?\s*아니|"
    r"(?:은|는|이|가|도)?\s*아닌"
    r")"
)

# 실제 경험이 아닌 기대, 예상 또는 가정에 해당하는 표현
# 예: 조용한 분위기를 생각하고 방문했어요.
# 예: 조용한 분위기를 기대했어요.
# 예: 조용할 줄 알았어요.
_HYPOTHETICAL = re.compile(
    r"\s*(?:"
    r"을\s*줄\s*알|"
    r"ㄹ\s*줄\s*알|"
    r"줄\s*알|"
    r"것\s*같|"
    r"으면\s*좋|"
    r"면\s*좋|"
    r"(?:을|를)?\s*생각(?:하고|하며|했|했었)|"
    r"(?:을|를)?\s*기대(?:하고|하며|했|했었|하였)|"
    r"(?:을|를)?\s*예상(?:하고|하며|했|하였)|"
    r"(?:이었|였|이었으|였으)면\s*좋"
    r")"
)


# ------------------------------------------------------------
# 2. 텍스트 정규화
# ------------------------------------------------------------

def normalize(text: str) -> str:
    """문자 형식, 영문 대소문자, 연속 공백을 통일한다."""

    return " ".join(
        unicodedata.normalize("NFKC", text)
        .casefold()
        .split()
    )


# ------------------------------------------------------------
# 3. 사용자 입력 표현 검색
# ------------------------------------------------------------

def mention_matches(
    query: str,
    term: str,
    suffixes: tuple[str, ...],
) -> Iterator[re.Match[str]]:
    """독립적인 검색 표현과 뒤에 붙는 조사를 찾는다."""

    if not term:
        return iter(())

    suffix = "|".join(
        map(
            re.escape,
            sorted(set(suffixes), key=len, reverse=True),
        )
    )

    suffix_pattern = (
        rf"(?:{suffix})?" if suffix else ""
    )

    pattern = (
        rf"(?<!{_WORD})"
        rf"(?P<term>{re.escape(term)})"
        rf"{suffix_pattern}"
        rf"(?!{_WORD})"
    )

    return re.finditer(pattern, query)


def exclusion_end(query: str, end: int) -> int | None:
    """검색 표현 뒤에 제외 요청이 있는지 확인한다."""

    match = _NEGATION.match(query, end)

    return match.end() if match else None


def optional_end(query: str, end: int) -> int | None:
    """해당 조건이 필수가 아니라는 표현을 확인한다."""

    match = _OPTIONAL.match(query, end)

    return match.end() if match else None


def mentions(
    query: str,
    term: str,
    suffixes: tuple[str, ...],
) -> bool:
    """제외되지 않은 검색 표현이 존재하는지 확인한다."""

    return any(
        exclusion_end(query, match.end()) is None
        for match in mention_matches(query, term, suffixes)
    )


# ------------------------------------------------------------
# 4. 리뷰 검색 표현 확인
# ------------------------------------------------------------

def review_matches(
    text: str,
    term: str,
) -> Iterator[re.Match[str]]:
    """리뷰에서 해당 표현이 등장하는 위치를 찾는다."""

    text = normalize(text)
    term = normalize(term)

    if not term:
        return iter(())

    # 짧은 표현은 다른 단어의 일부로 인식하지 않는다.
    if len(term.replace(" ", "")) <= 2:
        pattern = (
            rf"(?<!{_WORD})"
            rf"{re.escape(term)}"
            rf"(?!{_WORD})"
        )
    else:
        pattern = re.escape(term)

    return re.finditer(pattern, text)


def is_negated(
    text: str,
    end: int,
) -> bool:
    """검색 표현 뒤에 부정 표현이 이어지는지 확인한다."""

    return _NEGATIVE_CONTINUATION.match(text, end) is not None


def is_hypothetical(
    text: str,
    end: int,
) -> bool:
    """실제 경험이 아닌 기대, 예상 또는 가정인지 확인한다."""

    return _HYPOTHETICAL.match(text, end) is not None


# ------------------------------------------------------------
# 5. 긍정·부정 리뷰 근거 구분
# ------------------------------------------------------------

def find_review_evidence(
    text: str,
    positive_terms: Iterable[str],
    negative_terms: Iterable[str],
) -> dict[str, list[str]]:
    """조건별 긍정·부정 표현을 찾아 분리한다."""

    text = normalize(text)

    positive_hits = []
    negative_hits = []
    negative_spans = []

    # --------------------------------------------------------
    # 5-1. 부정 표현 확인
    # --------------------------------------------------------

    for term in negative_terms:
        term = normalize(term)

        for match in review_matches(text, term):

            # 실제 경험이 아닌 기대나 가정은 제외한다.
            if is_hypothetical(text, match.end()):
                continue

            # 부정 표현 자체가 다시 부정된 경우 제외한다.
            if is_negated(text, match.end()):
                continue

            negative_hits.append(term)
            negative_spans.append(match.span())

    # --------------------------------------------------------
    # 5-2. 긍정 표현 확인
    # --------------------------------------------------------

    for term in positive_terms:
        term = normalize(term)

        for match in review_matches(text, term):

            start, end = match.span()

            # 부정 표현과 겹치는 긍정 표현은 제외한다.
            overlaps_negative = any(
                start < negative_end
                and end > negative_start
                for negative_start, negative_end
                in negative_spans
            )

            if overlaps_negative:
                continue

            # 긍정 표현 뒤에 부정 표현이 있으면 제외한다.
            if is_negated(text, end):
                continue

            # 기대, 예상, 가정에 해당하면 제외한다.
            if is_hypothetical(text, end):
                continue

            positive_hits.append(term)

    # --------------------------------------------------------
    # 5-3. 중복을 제거한 긍정·부정 근거 반환
    # --------------------------------------------------------

    return {
        "positive": list(dict.fromkeys(positive_hits)),
        "negative": list(dict.fromkeys(negative_hits)),
    }