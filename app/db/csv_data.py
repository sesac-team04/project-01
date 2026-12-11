"""Load local CSV inputs and initialize the existing team search engine."""

import csv
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from src.search.csv_repository import (
    InMemoryHybridSearchRepository,
    LocalCsvPlaceSourceRepository,
    build_place_documents_and_reviews,
)


@dataclass
class SearchData:
    engine: InMemoryHybridSearchRepository
    distances: dict[str, str]
    menus: dict[str, list[tuple[str, str]]]
    menu_names: tuple[str, ...]


def missing_csv_files(directory: Path) -> list[str]:
    missing = [name for name in ("restaurants.csv", "menus.csv") if not (directory / name).is_file()]
    if not (directory / "reviews.csv").is_file() and not any(directory.glob("reviews_part_*.csv")):
        missing.append("reviews.csv 또는 reviews_part_*.csv")
    return missing


def _rows(path: Path) -> Iterator[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as source:
        yield from csv.DictReader(source)


def load_search_data(directory: Path) -> SearchData:
    docs, reviews = build_place_documents_and_reviews(LocalCsvPlaceSourceRepository(directory))
    distances = {row["place_id"]: row["distance_m"] for row in _rows(directory / "restaurants.csv")}
    menus = defaultdict(list)
    for row in _rows(directory / "menus.csv"):
        menus[row["place_id"]].append((row["menu_name"], row["price_raw"]))
    names = tuple(dict.fromkeys(name for rows in menus.values() for name, _ in rows))
    return SearchData(InMemoryHybridSearchRepository(docs, reviews), distances, menus, names)
