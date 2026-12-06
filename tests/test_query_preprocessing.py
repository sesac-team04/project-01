"""Regression cases that do not need a restaurant database."""

from decimal import Decimal
import unittest

from src.query_preprocessing import extract_query_limits, preprocess_query


class QueryPreprocessingTests(unittest.TestCase):
    def test_aliases_expand_to_catalog_name(self):
        result = preprocess_query(
            "그린  커리 먹을 곳", menu_aliases={"태국식 그린 카레": ("그린 커리",)}
        )
        self.assertEqual(result["raw_query"], "그린  커리 먹을 곳")
        self.assertEqual(result["expanded_keywords"], ["태국식 그린 카레", "그린 커리"])

    def test_excluded_menu_does_not_expand(self):
        for query in ("냉면은 빼고 온면집", "냉면 대신 온면집"):
            with self.subTest(query=query):
                result = preprocess_query(query, menu_names=("냉면", "온면"))
                self.assertEqual(result["expanded_keywords"], ["온면"])

    def test_disliked_purpose_does_not_create_tag(self):
        result = preprocess_query("혼자 먹기 싫어서 단체 모임 할 곳")
        self.assertEqual(result["purpose_tags"], ["회식"])
        self.assertNotIn("혼밥", result["expanded_keywords"])

    def test_custom_purpose_terms(self):
        result = preprocess_query(
            "유모차로 갈 수 있는 곳", purpose_terms={"아이 동반": ("유모차", "아기 의자")}
        )
        self.assertEqual(result["purpose_tags"], ["아이 동반"])
        self.assertIn("아기 의자", result["expanded_keywords"])

    def test_unknown_expressions_preserve_original_query(self):
        query = "자연광이 잘 들어오는 곳"
        self.assertEqual(
            preprocess_query(query),
            {"raw_query": query, "expanded_keywords": [], "purpose_tags": []},
        )

    def test_blank_query_is_rejected(self):
        with self.assertRaises(ValueError):
            preprocess_query(" \t ")

    def test_limits_preserve_unit_and_boundary(self):
        cases = (
            ("6천 원 이상이고 9,500원 미만", [
                ("price_krw", 6000, "ge"), ("price_krw", 9500, "lt"),
            ]),
            ("1.25 킬로미터 이내 국밥집", [("distance_m", 1250, "le")]),
            ("250미터 초과", [("distance_m", 250, "gt")]),
            ("２．５ｍ 이하", [("distance_m", Decimal("2.5"), "le")]),
            ("750m 이내", [("distance_m", 750, "le")]),
            ("부담 없는 가격에 버스로 금방 갈 수 있는 곳", []),
            ("500~900m 이내", []),
            ("1만2천원 이하", [("price_krw", 12000, "le")]),
            ("2만 3천 500원 미만", [("price_krw", 23500, "lt")]),
            ("3만 2500원 이하", [("price_krw", 32500, "le")]),
            ("삼만 2천원 이하", []),
            ("1만2천 5백 20원 이하", []),
            ("2천 500원 미만", []),
            ("3억 2500만원 이하", []),
            ("1만2천5백20원 이하, 거리 350m 이내", [("distance_m", 350, "le")]),
            ("김밥 2만 3천 500원 이하", [("price_krw", 23500, "le")]),
            ("2만원 이상, 제외해줘", []),
            ("학원에서 500m 이내, 그런 데는 빼줘", []),
        )
        for query, expected in cases:
            with self.subTest(query=query):
                limits = extract_query_limits(query)
                self.assertEqual(
                    [(limit.kind, limit.value, limit.operator) for limit in limits],
                    expected,
                )


if __name__ == "__main__":
    unittest.main()
