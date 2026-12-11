"""Regression tests for the price-only MVP parser."""

import unittest
from unittest.mock import patch

from app.rag.query.constraints import extract_mvp_price_bounds


class MvpPriceTests(unittest.TestCase):
    def test_explicit_upper_and_lower_bounds(self):
        for query, expected in (
            ("2만 원 이하", (None, 20000)),
            ("15,000원 이하", (None, 15000)),
            ("9천 원 이하", (None, 9000)),
            ("1만 원 이상", (10000, None)),
            ("초밥 만원 이내", (None, 10000)),
            ("초밥은 오천 원 이하", (None, 5000)),
            ("2만 3천 500원 이하", (None, 23500)),
        ):
            with self.subTest(query=query):
                self.assertEqual(extract_mvp_price_bounds(query), expected)

    def test_ranges_and_multiple_bounds(self):
        for query, expected in (
            ("1만 원에서 2만 원 사이", (10000, 20000)),
            ("5천원~1만원 미만", (5000, 9999)),
            ("1만원 이상, 2만원 미만", (10000, 19999)),
            ("2만원 이하, 1만5천원 이하", (None, 15000)),
        ):
            with self.subTest(query=query):
                self.assertEqual(extract_mvp_price_bounds(query), expected)

    def test_whole_won_inclusive_contract_preserves_strict_operators(self):
        for query, expected in (
            ("1만원 이하", (None, 10000)),
            ("1만원 미만", (None, 9999)),
            ("1만원 이상", (10000, None)),
            ("1만원 초과", (10001, None)),
            ("1.5만원 초과", (15001, None)),
            ("1000.5원 미만", (None, 1000)),
        ):
            with self.subTest(query=query):
                self.assertEqual(extract_mvp_price_bounds(query), expected)

    def test_empty_unsupported_or_contradictory_conditions(self):
        for query in (
            "", "조용한 초밥집", "2만원 정도", "1만2천5백20원 이하", "- 2만원 이하",
            "2만원에서 1만원 사이", "2만원에서 1만원 이하", "1만원~2만원 초과",
            "1만원 이상, 1만원 미만", "1만원 이하 또는 3만원 이상",
            "1만원 미만은 제외", "0원 미만",
        ):
            with self.subTest(query=query):
                self.assertEqual(extract_mvp_price_bounds(query), (None, None))

    def test_distance_people_and_time_are_ignored(self):
        query = "신촌역에서 500m 이내, 3명 이상, 대기 10분 이하, 2만 원 이하"
        with patch("app.rag.query.constraints._uses_campus_origin",
                   side_effect=AssertionError("MVP must not evaluate distance")):
            self.assertEqual(extract_mvp_price_bounds(query), (None, 20000))
            self.assertEqual(extract_mvp_price_bounds(query.rsplit(",", 1)[0]), (None, None))
