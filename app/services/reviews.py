"""Prepare review excerpts and word-cloud counts for the selected restaurant."""

import re
from collections import Counter
from collections.abc import Iterable
from typing import TYPE_CHECKING

from app.schemas.search import ReviewExcerpt, WordCount

if TYPE_CHECKING:
    from src.search.schemas import EvidenceReview, NormalizedReview, PlaceSearchDocument

REVIEW_WORD = re.compile(r"[가-힣a-z0-9]{2,}")


def review_excerpts(reviews: "Iterable[EvidenceReview]") -> list[ReviewExcerpt]:
    return [
        {"id": f"R{index}", "text": review.review_text[:1000],
         "date": str(review.visit_date) if review.visit_date else None, "photo": review.has_photo}
        for index, review in enumerate(reviews, 1)
    ]


def review_word_cloud(place: "PlaceSearchDocument", reviews: "Iterable[NormalizedReview]") -> list[WordCount]:
    """Count how many reviews mention each of the team's search keywords."""
    counts = Counter(place.purpose_signals)
    words = set(place.search_keywords).difference(counts)
    for review in reviews:
        if not review.is_noise_only:
            counts.update(words.intersection(REVIEW_WORD.findall(review.review_text.lower())))
    ranked = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    return [{"word": word, "count": count} for word, count in ranked[:15] if count >= 2]
