"""Find likely misspellings near positive review phrases for human review."""

from __future__ import annotations

import argparse
import re
from collections import Counter, defaultdict
from difflib import SequenceMatcher
from pathlib import Path

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_INPUT = PROJECT_ROOT / "data" / "csv"
DEFAULT_OUTPUT = PROJECT_ROOT / "outputs" / "analysis" / "review_text_candidates.csv"

# Keep this list to expressions whose sentiment is clearly positive.
POSITIVE_PHRASES = (
    "맛있어요", "맛있습니다", "맛있었어요", "맛있네요", "맛있고",
    "친절해요", "친절합니다", "좋아요", "추천해요",
)
# Add known misspellings here when a reviewer confirms them.
KNOWN_TYPO_HINTS = {
    "맛이써요": "맛있어요",
    "맛이써서": "맛있어서",
}
TOKEN_RE = re.compile(r"[가-힣]{3,}")
REVIEW_COLUMNS = ["review_key", "place_id", "place_name", "review_text"]


def _similar_phrase(word: str, min_similarity: float) -> tuple[str, float] | None:
    """Return the closest known positive phrase if the word is a close match."""
    if word in KNOWN_TYPO_HINTS:
        return KNOWN_TYPO_HINTS[word], 1.0
    best_phrase = ""
    best_score = 0.0
    for phrase in POSITIVE_PHRASES:
        score = SequenceMatcher(None, word, phrase).ratio()
        if score > best_score:
            best_phrase, best_score = phrase, score
    if best_score >= min_similarity and word != best_phrase:
        return best_phrase, best_score
    return None


def find_review_text_candidates(
    reviews: pd.DataFrame,
    *,
    min_occurrences: int = 2,
    min_similarity: float = 0.60,
    examples_per_candidate: int = 5,
) -> pd.DataFrame:
    """Rank possible typos and include example reviews for human checking."""
    if min_occurrences < 1:
        raise ValueError("min_occurrences must be at least 1")
    if not 0 <= min_similarity <= 1:
        raise ValueError("min_similarity must be between 0 and 1")
    missing = set(REVIEW_COLUMNS) - set(reviews.columns)
    if missing:
        raise ValueError(f"Missing review columns: {', '.join(sorted(missing))}")

    frame = reviews.dropna(subset=["review_key", "review_text"]).copy()
    frame["review_text"] = frame["review_text"].astype(str)

    word_counts: Counter[str] = Counter()
    word_examples: dict[str, list[dict[str, str]]] = defaultdict(list)
    for row in frame.itertuples(index=False):
        text = getattr(row, "review_text")
        seen_in_review: set[str] = set()
        for word in TOKEN_RE.findall(text):
            word_counts[word] += 1
            if word not in seen_in_review and len(word_examples[word]) < examples_per_candidate:
                word_examples[word].append(
                    {
                        "review_key": str(getattr(row, "review_key")),
                        "place_id": str(getattr(row, "place_id", "")),
                        "place_name": str(getattr(row, "place_name", "")),
                        "review_text": text,
                    }
                )
                seen_in_review.add(word)

    rows: list[dict[str, object]] = []
    for word, occurrence_count in word_counts.items():
        if occurrence_count < min_occurrences:
            continue
        match = _similar_phrase(word, min_similarity)
        if match is None:
            continue
        canonical, similarity = match
        examples = word_examples[word]
        rows.append(
            {
                "candidate": word,
                "suggested_form": canonical,
                "similarity": round(similarity, 3),
                "occurrence_count": occurrence_count,
                "example_review_keys": " | ".join(item["review_key"] for item in examples),
                "example_places": " | ".join(item["place_name"] for item in examples),
                "example_reviews": " || ".join(item["review_text"] for item in examples),
                "approved_correction": "",
            }
        )

    columns = [
        "candidate", "suggested_form", "similarity", "occurrence_count",
        "example_review_keys", "example_places", "example_reviews", "approved_correction",
    ]
    result = pd.DataFrame(rows, columns=columns)
    if not result.empty:
        result = result.sort_values(
            ["occurrence_count", "similarity", "candidate"],
            ascending=[False, False, True],
        ).reset_index(drop=True)
    return result


def load_review_csvs(input_dir: Path) -> pd.DataFrame:
    """Load review CSV parts without changing the source files."""
    files = sorted(input_dir.glob("reviews_part_*.csv"))
    if not files:
        raise FileNotFoundError(f"No reviews_part_*.csv files in {input_dir}")

    frames = [
        pd.read_csv(path, usecols=lambda column: column in REVIEW_COLUMNS, dtype=str, encoding="utf-8-sig")
        for path in files
    ]
    return pd.concat(frames, ignore_index=True).drop_duplicates("review_key", keep="first")


def main() -> None:
    parser = argparse.ArgumentParser(description="Build a CSV of likely review typos to inspect.")
    parser.add_argument("--input-dir", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--min-occurrences", type=int, default=2)
    parser.add_argument("--min-similarity", type=float, default=0.60)
    args = parser.parse_args()

    reviews = load_review_csvs(args.input_dir)
    candidates = find_review_text_candidates(
        reviews,
        min_occurrences=args.min_occurrences,
        min_similarity=args.min_similarity,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    candidates.to_csv(args.output, index=False, encoding="utf-8-sig")
    print(f"Loaded reviews: {len(reviews):,}")
    print(f"Candidate phrases: {len(candidates):,}")
    print(f"Review file: {args.output}")


if __name__ == "__main__":
    main()
