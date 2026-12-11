"""리뷰 문장 분리 모듈 (WBS 1.3 / 1.4).

담당: 검색·RAG
"""

from __future__ import annotations

import hashlib
import re
from pydantic import BaseModel, Field

# 1) 소수점(4.5)이 아닌 문장 종결 부호(.!?) 뒤 공백/끝
# 2) 줄바꿈(\r?\n+)
# 3) 종결 어미(다/요/죠/네/군/음/함/어요/아요/습니다 등) 뒤에 물결(~), ㅋㅋ/ㅎㅎ, 또는 이모지/기호가 붙고 공백이 이어지는 경계
_SENTENCE_SPLIT_RE = re.compile(
    r"(?:(?<!\d)[.!?]+(?=\s|$)"
    r"|\r?\n+"
    r"|(?<=[다요죠네군음함])(?:~+|[ㅋㅎ]+|[^\w\s가-힣,.!?\"'()\[\]/-]+)+(?=\s+))"
)

# 완성형 한글, 영문, 숫자 중 최소 1자 이상 포함되어야 유효한 문장으로 간주
# (단독 '.', '..', 'ㅋㅋㅋ', 'ㅎㅎ', '👍' 등 노이즈 제외, '굿', '굳', '강추' 등 단문은 유지)
_MEANINGFUL_CHAR_RE = re.compile(r"[가-힣a-zA-Z0-9]")


class ReviewSentence(BaseModel):
    """naver.review_sentences 테이블 1행에 대응하는 문장 모델."""

    review_key: str
    sentence_idx: int = Field(..., ge=1)
    place_id: str
    sentence_text: str
    char_start: int | None = None
    char_end: int | None = None
    text_hash: str


def compute_text_hash(text: str) -> str:
    """문장 원문의 SHA-256 해시(앞 16자리)를 반환합니다."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def is_meaningful_sentence(text: str) -> bool:
    """이모지·구두점·자음/모음만 남은 노이즈 조각이 아닌지 판별합니다."""
    return bool(_MEANINGFUL_CHAR_RE.search(text))


def clean_review_text(review_text: str | None) -> str | None:
    """리뷰 본문에서 NULL·공백·무의미 기호 단독 텍스트를 제외하고 정규화합니다."""
    if not review_text:
        return None
    normalized = re.sub(r"\s+", " ", review_text).strip()
    if not normalized or not is_meaningful_sentence(normalized):
        return None
    return normalized


def split_review_sentences(
    review_text: str | None,
    *,
    review_key: str,
    place_id: str,
) -> list[ReviewSentence]:
    """리뷰 본문을 문장 단위로 분리하고 원문 내 위치(char_start, char_end)를 함께 반환합니다."""
    if not review_text or not review_text.strip():
        return []

    sentences: list[ReviewSentence] = []
    cursor = 0
    idx = 1

    def _append_if_valid(raw_chunk: str, search_from: int) -> None:
        nonlocal idx
        sent = raw_chunk.strip()
        if not sent or not is_meaningful_sentence(sent):
            return
        start = review_text.find(sent, search_from)
        end = start + len(sent) if start != -1 else None
        sentences.append(
            ReviewSentence(
                review_key=review_key,
                sentence_idx=idx,
                place_id=place_id,
                sentence_text=sent,
                char_start=start if start != -1 else None,
                char_end=end,
                text_hash=compute_text_hash(sent),
            )
        )
        idx += 1

    for match in _SENTENCE_SPLIT_RE.finditer(review_text):
        end_delim = match.end()
        if match.group(0).startswith(("\r", "\n")):
            raw_chunk = review_text[cursor : match.start()]
        else:
            raw_chunk = review_text[cursor:end_delim]

        _append_if_valid(raw_chunk, cursor)
        cursor = end_delim

    if cursor < len(review_text):
        _append_if_valid(review_text[cursor:], cursor)

    return sentences
