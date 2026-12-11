"""Regression tests for purpose expansion in the MVP preprocessing path."""

import unittest
from unittest.mock import patch

from app.rag.query.constraints import extract_mvp_price_bounds
from app.rag.query.dictionaries import load_query_dictionaries
from app.rag.query.purposes import expand_mvp_visit_purpose


class MvpPurposeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        settings = load_query_dictionaries()
        cls.purpose_settings = {
            name: settings[name]
            for name in ("purpose_terms", "direct_purpose_terms", "preference_terms")
        }

    def test_date_and_team_dinner_use_existing_dictionary(self):
        self.assertEqual(
            expand_mvp_visit_purpose("데이트할 곳", **self.purpose_settings),
            ["데이트", "커플", "연인과", "아늑한 분위기", "좋은 분위기"],
        )
        self.assertEqual(
            expand_mvp_visit_purpose("회식할 곳", **self.purpose_settings),
            ["회식", "직장 동료", "회사 사람들"],
        )

    def test_explicit_and_inferred_terms_are_unique(self):
        query = "데이트할 곳, 데이트용, 아늑한 분위기"
        self.assertEqual(
            expand_mvp_visit_purpose(query, **self.purpose_settings),
            ["데이트", "커플", "연인과", "아늑한 분위기", "좋은 분위기"],
        )

    def test_no_purpose_returns_empty_even_when_preferences_exist(self):
        for query in ("", "조용한 초밥집", "룸이 있는 곳", "데이트 말고 초밥"):
            with self.subTest(query=query):
                self.assertEqual(expand_mvp_visit_purpose(query, **self.purpose_settings), [])

    def test_mvp_purpose_and_price_are_independent_of_distance_and_attributes(self):
        query = "신촌역에서 500m 이내, 2만 원 이하 조용한 초밥집, 데이트용, 룸이 있는 곳"
        with patch("app.rag.query.sentiment.analyze_attribute_sentiment",
                   side_effect=AssertionError("MVP must not analyze review attributes")):
            self.assertEqual(extract_mvp_price_bounds(query), (None, 20000))
            self.assertEqual(
                expand_mvp_visit_purpose(query, **self.purpose_settings),
                ["데이트", "커플", "연인과", "조용한 분위기", "아늑한 분위기", "좋은 분위기"],
            )

    def test_failed_price_does_not_interrupt_purpose(self):
        query = "2만원 정도, 회식용"
        self.assertEqual(extract_mvp_price_bounds(query), (None, None))
        self.assertEqual(
            expand_mvp_visit_purpose(query, **self.purpose_settings),
            ["회식", "직장 동료", "회사 사람들"],
        )
