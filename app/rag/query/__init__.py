"""Public entry point for restaurant query preprocessing."""

from .constraints import QueryLimit, extract_query_limits
from .dictionaries import load_query_dictionaries
from .menus import extract_excluded_menus
from .mvp import MvpQueryInterpreter, MvpQueryResult
from .pipeline import SearchQueryFields, preprocess_query
from .search_adapter import (
    CsvSearchReport,
    ReviewConditionAssessment,
    UnsupportedSearchConditions,
    build_search_query,
    search_csv_with_constraints,
    search_csv_with_report,
)

__all__ = [
    "QueryLimit",
    "CsvSearchReport",
    "MvpQueryInterpreter",
    "MvpQueryResult",
    "ReviewConditionAssessment",
    "SearchQueryFields",
    "UnsupportedSearchConditions",
    "build_search_query",
    "extract_excluded_menus",
    "extract_query_limits",
    "load_query_dictionaries",
    "preprocess_query",
    "search_csv_with_constraints",
    "search_csv_with_report",
]
