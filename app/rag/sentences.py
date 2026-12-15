"""리뷰 텍스트 정리·해시 헬퍼 (WBS 1.3 / 1.4).

리뷰 단위 임베딩 스크립트가 원문을 정리하고 재임베딩 여부를 판별할 때 쓴다.

담당: 검색·RAG
"""

from __future__ import annotations

import hashlib
import re

# 완성형 한글, 영문, 숫자 중 최소 1자 이상 포함되어야 유효한 문장으로 간주
# (단독 '.', '..', 'ㅋㅋㅋ', 'ㅎㅎ', '👍' 등 노이즈 제외, '굿', '굳', '강추' 등 단문은 유지)
_MEANINGFUL_CHAR_RE = re.compile(r"[가-힣a-zA-Z0-9]")


def compute_text_hash(text: str) -> str:
    """원문의 SHA-256 해시(앞 16자리)를 반환합니다."""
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

