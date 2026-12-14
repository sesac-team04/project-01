"""Integration tests for the MVP query input contract."""

import json
import unittest
from unittest.mock import patch

from app.rag.query import MvpQueryInterpreter


_DATE = {
    "데이트": ["데이트", "커플", "연인과", "여자친구랑", "남자친구랑", "아늑한 분위기", "좋은 분위기"],
}


class MvpQueryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.interpreter = MvpQueryInterpreter((
            "연어초밥", "광어초밥", "모둠초밥", "시오라멘",
            "ICE 아메리카노", "Ice 아메리카노", "ICE 아메리카노",
        ))

    def test_menu_price_and_purpose_contract(self):
        query = "  신촌역 근처  2만 원 이하 조용한 초밥집, 데이트용  "
        self.assertEqual(
            self.interpreter.interpret_query(query),
            {
                "raw_query": query,
                "filters": {
                    "menus": ["연어초밥", "광어초밥", "모둠초밥"],
                    "price_max": 20000,
                    "price_min": None,
                },
                "purpose": _DATE,
                "semantic_query": query,
            },
        )

    def test_price_applies_to_named_menu_and_preserves_purpose(self):
        query = "데이트할 때 연어초밥은 12,400원을 넘지 않는 곳"
        result = self.interpreter.interpret_query(query)
        self.assertEqual(result["filters"], {
            "menus": ["연어초밥"], "price_min": None, "price_max": 12400,
        })
        self.assertEqual(result["purpose"], _DATE)
        self.assertEqual(result["raw_query"], query)
        self.assertEqual(result["semantic_query"], query)

    def test_menu_specific_prices_require_the_same_bounds_for_all_options(self):
        for query, expected in (
            ("연어초밥은 7800원 이내, 시오라멘은 9000원 이내", None),
            ("연어초밥은 7800원 이내, 시오라멘은 7800원 이내", 7800),
            ("연어초밥은 7800원 이내 또는 시오라멘", None),
            ("연어초밥은 7800원 이내 또는 시오라멘은 7800원 이내", 7800),
            ("연어초밥은 7800원 이내 또는 시오라멘은 9100원 이내", None),
            ("연어초밥이나 시오라멘은 7600원 이내", 7600),
            ("7600원 이내인 연어초밥이나 시오라멘", 7600),
            ("6800원 이하인 연어초밥, 8900원 이하인 시오라멘", None),
        ):
            with self.subTest(query=query):
                self.assertEqual(self.interpreter.interpret_query(query)["filters"], {
                    "menus": ["연어초밥", "시오라멘"], "price_min": None, "price_max": expected,
                })

    def test_mixed_fee_and_named_menu_starting_price(self):
        query = "주차 요금 3,500원 이하, 데이트는 아니고 혼자 먹으려는 시오라멘은 칠천오백 원부터"
        self.assertEqual(self.interpreter.interpret_query(query), {
            "raw_query": query,
            "filters": {"menus": ["시오라멘"], "price_min": 7500, "price_max": None},
            "purpose": {"혼밥": ["혼밥", "혼자 먹", "혼자 식사"]},
            "semantic_query": query,
        })

    def test_no_menu_condition(self):
        result = self.interpreter.interpret_query("1만원 이상 데이트할 곳")
        self.assertEqual(result["filters"], {"menus": [], "price_max": None, "price_min": 10000})
        self.assertEqual(result["purpose"], _DATE)

    def test_no_price_condition(self):
        result = self.interpreter.interpret_query("초밥집, 데이트용")
        self.assertEqual(result["filters"], {
            "menus": ["연어초밥", "광어초밥", "모둠초밥"], "price_max": None, "price_min": None,
        })
        self.assertEqual(result["purpose"], _DATE)

    def test_no_purpose(self):
        result = self.interpreter.interpret_query("시오라멘 9천원 이하")
        self.assertEqual(result["filters"]["menus"], ["시오라멘"])
        self.assertEqual(result["purpose"], {})

    def test_multiple_purposes_and_menu_alternatives(self):
        result = self.interpreter.interpret_query("초밥 또는 라멘, 데이트할 곳, 회식할 곳")
        self.assertEqual(result["filters"]["menus"], ["연어초밥", "광어초밥", "모둠초밥", "시오라멘"])
        self.assertEqual(result["purpose"], {
            **_DATE, "회식": ["회식", "직장 동료", "회사 사람들", "회사 동료", "넓은 공간"],
        })

    def test_meal_context_preserves_filters_raw_query_and_expansion_order(self):
        query = "  혼자 조용한 곳에서 만 원 이하로 시오라멘 점심 먹을 곳  "
        self.assertEqual(self.interpreter.interpret_query(query), {
            "raw_query": query,
            "filters": {"menus": ["시오라멘"], "price_min": None, "price_max": 10000},
            "purpose": {
                "혼밥": ["혼밥", "혼자 먹", "혼자 식사"],
                "점심 식사": ["점심 식사", "점심시간", "점심 메뉴", "점심에", "점심 먹으러", "점심으로"],
            },
            "semantic_query": query,
        })

    def test_excluded_purpose_only_removes_its_own_expansion(self):
        filters = {"menus": ["시오라멘"], "price_min": None, "price_max": 10000}
        for query, purpose in (
            ("  회식할 곳 말고 데이트할 곳, 시오라멘 만 원 이하  ", _DATE),
            ("회식할 곳 말고 단체 모임 할 곳, 시오라멘 만 원 이하", {
                "단체 모임": ["단체 모임", "단체로", "여럿이", "단체 식사", "여러 명이서", "넓은 공간"],
            }),
        ):
            with self.subTest(query=query):
                self.assertEqual(self.interpreter.interpret_query(query), {
                    "raw_query": query,
                    "filters": filters,
                    "purpose": purpose,
                    "semantic_query": query,
                })

    def test_inferred_group_and_time_keep_the_query_and_filter_contract(self):
        query = "  여섯 명이서 오후 6시에 만 원 이하 시오라멘 먹을 곳  "
        self.assertEqual(self.interpreter.interpret_query(query), {
            "raw_query": query,
            "filters": {"menus": ["시오라멘"], "price_min": None, "price_max": 10000},
            "purpose": {
                "단체 모임": ["단체 모임", "단체로", "여럿이", "단체 식사", "여러 명이서", "넓은 공간"],
                "저녁 식사": ["저녁 식사", "저녁시간", "저녁 메뉴", "저녁에", "저녁 먹으러", "저녁으로"],
            },
            "semantic_query": query,
        })

    def test_meeting_time_does_not_become_meal_time(self):
        query = "3명이서 오후 7시에 만나는데 2만 원 이하로 먹을 곳 있어?"
        self.assertEqual(self.interpreter.interpret_query(query), {
            "raw_query": query,
            "filters": {"menus": [], "price_min": None, "price_max": 20000},
            "purpose": {},
            "semantic_query": query,
        })

    def test_distance_and_review_attribute_analysis_are_not_called(self):
        query = "신촌역에서 500m 이내 친절한 곳, 연어초밥 2만 원 미만"
        with (
            patch("app.rag.query.constraints._uses_campus_origin", side_effect=AssertionError),
            patch("app.rag.query.sentiment.analyze_attribute_sentiment", side_effect=AssertionError),
        ):
            result = self.interpreter.interpret_query(query)
        self.assertEqual(result["filters"], {"menus": ["연어초밥"], "price_max": 19999, "price_min": None})
        self.assertEqual(result["purpose"], {})
        self.assertEqual(result["semantic_query"], query)

    def test_unparseable_price_does_not_interrupt_other_fields(self):
        result = self.interpreter.interpret_query("2만원 정도, 연어초밥, 데이트용")
        self.assertEqual(result["filters"], {"menus": ["연어초밥"], "price_max": None, "price_min": None})
        self.assertEqual(result["purpose"], _DATE)

    def test_specific_menu_does_not_expand_to_siblings(self):
        result = self.interpreter.interpret_query("연어초밥 먹을 곳")
        self.assertEqual(result["filters"]["menus"], ["연어초밥"])

    def test_unregistered_alias_does_not_become_a_filter(self):
        result = self.interpreter.interpret_query("타코야끼 먹을 곳")
        self.assertEqual(result["filters"]["menus"], [])

    def test_alias_expansion_keeps_actual_menu_spellings_without_duplicates(self):
        result = self.interpreter.interpret_query("아아 마실 곳")
        self.assertEqual(result["filters"]["menus"], ["ICE 아메리카노", "Ice 아메리카노"])

    def test_json_roundtrip_has_the_expected_keys_and_types(self):
        result = self.interpreter.interpret_query("연어초밥 1만원 이상, 데이트용")
        payload = json.loads(json.dumps(result, ensure_ascii=False))
        self.assertEqual(payload, result)
        self.assertEqual(set(payload), {"raw_query", "filters", "purpose", "semantic_query"})
        self.assertEqual(set(payload["filters"]), {"menus", "price_max", "price_min"})
        self.assertIs(type(payload["filters"]["price_min"]), int)
        self.assertIsNone(payload["filters"]["price_max"])
        self.assertEqual(payload["purpose"], _DATE)

    def test_reuses_initialized_dictionaries_across_questions(self):
        with patch("app.rag.query.mvp.load_query_dictionaries", side_effect=AssertionError):
            self.assertEqual(self.interpreter.interpret_query("연어초밥")["filters"]["menus"], ["연어초밥"])
            self.assertEqual(self.interpreter.interpret_query("데이트용")["purpose"], _DATE)

    def test_invalid_input_uses_explicit_errors(self):
        with self.assertRaises(ValueError):
            self.interpreter.interpret_query("  \t ")
        with self.assertRaises(TypeError):
            self.interpreter.interpret_query(None)
