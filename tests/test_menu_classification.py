"""Regression tests for the audited menu classifier and its search integration."""

from contextlib import redirect_stdout
from io import StringIO
import unittest
from unittest.mock import patch

from app.rag.query import load_query_dictionaries, preprocess_query
from app.rag.query.menu_classification import (
    build_catalog_menu_groups,
    classify_menu,
    expand_parents,
    load_menu_exceptions,
    load_rules,
    validate_parent_rules,
)
from scripts import audit_menu_frequency, build_menu_audit_rules


class MenuClassificationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rules = load_rules()
        cls.exceptions = load_menu_exceptions()

    def test_service_dictionary_and_exception_counts(self):
        self.assertEqual(len(self.rules), 625)
        self.assertEqual(len(self.exceptions), 335)
        self.assertEqual(sum(len(rule["parents"]) for rule in self.rules.values()), 330)
        self.assertEqual(len({rule["category"] for rule in self.rules.values()}), 13)
        self.assertEqual(len(build_catalog_menu_groups((), self.rules, self.exceptions)), 625)

    def test_rule_generator_produces_published_dictionary(self):
        with (
            patch.object(build_menu_audit_rules, "rules", {}),
            patch.object(build_menu_audit_rules, "save_rules", build_menu_audit_rules.validate_rules),
            redirect_stdout(StringIO()),
        ):
            build_menu_audit_rules.main()
            self.assertEqual(build_menu_audit_rules.rules, self.rules)

    def test_direct_and_parent_classes_are_distinct(self):
        direct = classify_menu("돈까스 + 우동 세트", self.rules)
        self.assertEqual(direct, ["돈가스", "우동"])
        self.assertEqual(expand_parents(direct, self.rules), ["가스류", "돈가스", "우동", "튀김"])

    def test_audit_results_remain_the_service_baseline(self):
        broth = "멸치가득 야채가득 넣어끓이는 육수(국수4 인양)"
        settings = load_query_dictionaries(("튀긴만두", broth))
        self.assertEqual(settings["menu_groups"]["만두"], ["튀긴만두"])
        self.assertNotIn("튀긴만두", settings["menu_groups"]["튀김"])
        self.assertIn(broth, settings["menu_groups"]["국수"])

    def test_exceptions_match_the_full_normalized_menu_name(self):
        name = "(한그릇) 순두부 비빔밥 세트(1.5인분)"
        without = classify_menu(name, self.rules, exceptions={})
        overridden = classify_menu(name, self.rules, exceptions={
            name: {"remove": without, "keep": ["만두"]},
        })
        self.assertEqual(overridden, ["만두"])
        self.assertEqual(classify_menu(name, self.rules), ["비빔밥"])
        self.assertEqual(
            classify_menu(name, self.rules, exceptions={
                name + " 추가 설명": {"remove": without, "keep": ["만두"]},
            }),
            without,
        )

    def test_group_aliases_keep_catalog_spelling_and_specificity(self):
        names = ("연어초밥", "광어초밥", "시오라멘", "아이스 아메리카노")
        settings = load_query_dictionaries(names)
        for query, expected in (
            ("스시 먹을 곳", {"연어초밥", "광어초밥"}),
            ("연어초밥 먹을 곳", {"연어초밥"}),
            ("ramen 먹을 곳", {"시오라멘"}),
            ("아아 마실 곳", {"아이스 아메리카노"}),
        ):
            with self.subTest(query=query):
                result = preprocess_query(query, menu_names=names, **settings)
                self.assertEqual(set(result["expanded_keywords"]), expected)

    def test_legacy_list_and_exact_rules_load_through_service(self):
        raw = {
            "우동": ["김치우동"],
            "국수": {"include_exact": ["잔치국수"]},
        }
        with patch("app.rag.query.dictionaries.load_rules", return_value=raw):
            settings = load_query_dictionaries(("김치우동", "냉우동", "잔치국수", "특선잔치국수"))
        self.assertEqual(
            settings["menu_groups"], {"우동": ["김치우동"], "국수": ["잔치국수"]}
        )

    def test_missing_or_cyclic_parents_and_unknown_exception_groups(self):
        cases = (
            {"A": {"parents": ["B"]}},
            {"A": {"parents": ["B"]}, "B": {"parents": ["A"]}},
        )
        for rules in cases:
            with self.subTest(rules=rules), self.assertRaises(ValueError):
                validate_parent_rules(rules)
        with self.assertRaisesRegex(ValueError, "등록되지 않은 메뉴군"):
            build_catalog_menu_groups((), self.rules, {"우동": {"remove": ["미등록"], "keep": []}})

    def test_audit_counts_direct_overlaps_and_parent_memberships(self):
        rows = [
            {"place_id": "a", "menu_name": "돈까스 + 우동 세트"},
            {"place_id": "b", "menu_name": "우동사리"},
        ]
        statistics, unlinked, overlaps = audit_menu_frequency.collect_statistics(rows, self.rules)
        self.assertEqual(statistics["가스류"]["row_ids"], {0})
        self.assertEqual(unlinked, rows[1:])
        self.assertEqual([item["groups"] for item in overlaps], [["돈가스", "우동"]])
