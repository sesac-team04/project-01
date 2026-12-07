"""Regression cases that do not need a restaurant database."""

from decimal import Decimal
import unittest

from src.query_preprocessing import extract_excluded_menus, extract_query_limits, preprocess_query
from src.query_preprocessing.candidate_filters import eligible_place_ids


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

    def test_exclusion_applies_to_a_list_of_menu_mentions(self):
        menus = ("냉면", "돈까스", "온면", "우동")
        for query in (
            "냉면과 돈까스 말고 온면집",
            "냉면, 돈까스, 우동은 빼고 온면",
            "냉면이랑 돈까스 대신 온면",
        ):
            with self.subTest(query=query):
                result = preprocess_query(query, menu_names=menus)
                self.assertEqual(result["raw_query"], query)
                self.assertEqual(result["expanded_keywords"], ["온면"])
        result = preprocess_query("냉면은 먹고 싶고, 돈까스 말고 온면도 좋아요", menu_names=menus)
        self.assertEqual(result["expanded_keywords"], ["냉면", "온면"])

    def test_catalog_variant_expands_only_when_configured(self):
        menus = ("칼국수", "얼큰칼국수", "얼큰칼국수세트", "면추가(칼국수/샤브사리)", "야채죽")
        self.assertEqual(
            preprocess_query("칼국수 먹을 곳", menu_names=menus)["expanded_keywords"],
            ["칼국수"],
        )
        aliases = {"얼큰칼국수": ("칼국수",)}
        self.assertEqual(
            preprocess_query("칼국수 먹을 곳", menu_names=menus, menu_aliases=aliases)["expanded_keywords"],
            ["칼국수", "얼큰칼국수"],
        )
        self.assertEqual(
            preprocess_query("칼국수 말고 야채죽", menu_names=menus, menu_aliases=aliases)["expanded_keywords"],
            ["야채죽"],
        )

    def test_extract_excluded_menus_returns_catalog_names(self):
        options = {"menu_names": ("냉면", "돈가스", "우동"), "menu_aliases": {"돈가스": ("돈까스",)}}
        self.assertEqual(extract_excluded_menus("냉면과 돈까스 말고 우동집", **options), ["냉면", "돈가스"])
        self.assertEqual(extract_excluded_menus("냉면 빼고 우동", **options), ["냉면"])
        self.assertEqual(extract_excluded_menus("우동 먹을 곳", **options), [])
        self.assertEqual(extract_excluded_menus("등록되지 않은 메뉴는 빼고 우동", **options), [])
        self.assertEqual(
            extract_excluded_menus("돈까스 말고 우동, 아니 돈가스도 먹을래", **options), []
        )

    def test_menu_groups_expand_only_from_standalone_parent_to_registered_members(self):
        options = {
            "menu_names": ("연어 초밥", "광어초밥", "우동"),
            "menu_groups": {"초밥": ("연어 초밥", "광어초밥", "참치초밥")},
        }
        for query, expected in (
            ("초밥 먹을 곳", ["연어 초밥", "광어초밥"]),
            ("연어 초밥 먹을 곳", ["연어 초밥"]),
            ("광어초밥집", ["광어초밥"]),
            ("연어 초밥 말고 초밥", ["광어초밥"]),
            ("초밥 빼고 우동", ["우동"]),
        ):
            with self.subTest(query=query):
                self.assertEqual(preprocess_query(query, **options)["expanded_keywords"], expected)
        self.assertEqual(extract_excluded_menus("초밥 빼고 우동", **options), ["연어 초밥", "광어초밥"])
        self.assertEqual(extract_excluded_menus("연어 초밥 빼고 우동", **options), ["연어 초밥"])
        self.assertEqual(
            preprocess_query(
                "봉골레 파스타 먹을 곳",
                menu_names=("봉골레", "봉골레 파스타", "토마토 파스타"),
                menu_groups={"파스타": ("봉골레 파스타", "토마토 파스타")},
            )["expanded_keywords"],
            ["봉골레 파스타"],
        )

    def test_disliked_purpose_does_not_create_tag(self):
        result = preprocess_query("혼자 먹기 싫어서 단체 모임 할 곳")
        self.assertEqual(result["purpose_tags"], ["회식"])
        self.assertNotIn("혼밥", result["expanded_keywords"])

    def test_room_keyword_requires_a_direct_request_in_default_purposes(self):
        for query in ("단체 모임 할 곳", "룸 말고 단체 모임"):
            with self.subTest(query=query):
                result = preprocess_query(query)
                self.assertEqual(result["purpose_tags"], ["회식"])
                self.assertEqual(result["expanded_keywords"], ["회식", "단체 모임", "단체석"])
        direct = preprocess_query("룸 있는 곳")
        self.assertEqual(direct["purpose_tags"], ["회식"])
        self.assertIn("룸", direct["expanded_keywords"])
        self.assertEqual(preprocess_query("라거룸 가고 싶어요")["expanded_keywords"], [])
        custom = preprocess_query("단체 모임 할 곳", purpose_terms={"회식": ("단체 모임", "룸")})
        self.assertIn("룸", custom["expanded_keywords"])

    def test_custom_purpose_terms(self):
        result = preprocess_query(
            "유모차로 갈 수 있는 곳", purpose_terms={"아이 동반": ("유모차", "아기 의자")}
        )
        self.assertEqual(result["purpose_tags"], ["아이 동반"])
        self.assertIn("아기 의자", result["expanded_keywords"])

    def test_direct_purpose_terms_can_be_configured_for_other_requests(self):
        settings = {
            "purpose_terms": {"아이 동반": ("가족 식사", "유모차")},
            "direct_purpose_terms": {"아이 동반": ("유모차", "아기 의자")},
        }
        for query, expected in (
            ("가족 식사할 곳", ["아이 동반", "가족 식사"]),
            ("유모차를 가져갈 곳", ["아이 동반", "가족 식사", "유모차"]),
            ("가족 식사, 아기 의자 있는 곳", ["아이 동반", "가족 식사", "아기 의자"]),
            ("유모차 말고 가족 식사", ["아이 동반", "가족 식사"]),
        ):
            with self.subTest(query=query):
                result = preprocess_query(query, **settings)
                self.assertEqual(result["expanded_keywords"], expected)
                self.assertEqual(result["purpose_tags"], ["아이 동반"])

    def test_unknown_expressions_preserve_original_query(self):
        query = "자연광이 잘 들어오는 곳"
        self.assertEqual(
            preprocess_query(query),
            {"raw_query": query, "expanded_keywords": [], "purpose_tags": []},
        )

    def test_candidate_price_uses_the_requested_menu_and_distance_boundary(self):
        distances = {"a": "750", "b": "750", "c": "751", "d": "750", "e": "750", "f": "750"}
        menus = {
            "a": [("우동", "9,000원")],
            "b": [("우동", "10,000원"), ("밥", "8,000원")],
            "c": [("우동", "9,000원")],
            "d": [("우동", "25%8,000원10,000원")],
            "e": [("우동", "7,000원"), ("우동", "10,000원")],
            "f": [("우동", "9,500원")],
            "g": [("우동", "9,000원")],
        }
        self.assertEqual(
            eligible_place_ids(
                menus, limits=extract_query_limits("우동 8천원 이상이고 9,500원 미만, 750m 이내"),
                campus_distances=distances, menus_by_place=menus, requested_menus=("우동",)
            ),
            {"a"},
        )

    def test_explicit_store_exclusion_is_distinct_from_menu_exclusion(self):
        menus = {"a": [("돈까스", "8,000원"), ("우동", "7,000원")], "b": [("우동", "8,000원")]}
        options = {"limits": (), "campus_distances": {}, "menus_by_place": menus}
        self.assertEqual(eligible_place_ids(menus, **options), {"a", "b"})
        self.assertEqual(eligible_place_ids(menus, excluded_place_menus=("돈까스",), **options), {"b"})
        self.assertEqual(
            preprocess_query("돈까스를 파는 곳은 빼고 우동", menu_names=("돈까스", "우동"))["expanded_keywords"],
            ["우동"],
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

    def test_distance_limits_use_the_campus_as_the_only_origin(self):
        for query in (
            "750m 이내",
            "캠퍼스에서 750m 이내",
            "서대문캠퍼스에서 750m 이내",
            "서대문 캠퍼스에서 750m 이내",
            "청년취업사관학교 서대문캠퍼스 기준 0.75km 이내",
        ):
            with self.subTest(query=query):
                self.assertEqual(
                    [(limit.kind, limit.value) for limit in extract_query_limits(query)],
                    [("distance_m", 750)],
                )
        for query in (
            "홍대입구역에서 750m 이내",
            "신촌역 기준 750m 이내",
            "집으로부터 0.75km 이내",
            "홍대입구역 반경 750m 이내",
            "홍대 캠퍼스에서 750m 이내",
            "750m 이내(홍대입구역 기준)",
            "홍대입구역에서 250m 초과이고 750m 이내",
        ):
            with self.subTest(query=query):
                self.assertEqual(extract_query_limits(query), [])
        limits = extract_query_limits("홍대입구역에서 750m 이내, 1만원 이하")
        self.assertEqual([(limit.kind, limit.value) for limit in limits], [("price_krw", 10000)])


if __name__ == "__main__":
    unittest.main()
