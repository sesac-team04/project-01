"""Pandas helpers for deriving normalized visit dates from review exports."""

from __future__ import annotations

import pandas as pd

from app.rag.documents import parse_visit_date_lightweight


def add_visit_date_column(reviews: pd.DataFrame) -> pd.DataFrame:
    """Return a copy of a reviews DataFrame with a parsed ``visit_date`` column.

    Expects ``visit_date_raw`` and optionally ``collected_at``. Invalid or
    future dates remain ``NaT``; the source columns are left intact.
    """
    if "visit_date_raw" not in reviews.columns:
        raise ValueError("reviews DataFrame must contain 'visit_date_raw'")

    collected_at = (
        reviews["collected_at"]
        if "collected_at" in reviews.columns
        else pd.Series(None, index=reviews.index, dtype="object")
    )
    parsed = [
        parse_visit_date_lightweight(raw, collected)
        for raw, collected in zip(reviews["visit_date_raw"], collected_at)
    ]

    result = reviews.copy()
    result["visit_date"] = pd.to_datetime(parsed)
    return result
