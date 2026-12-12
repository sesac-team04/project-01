"""Regression cases that do not need a restaurant database."""

from decimal import Decimal
import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from app.rag.query import (
    ReviewConditionAssessment, build_search_query, extract_excluded_menus, extract_query_limits,
    load_query_dictionaries, preprocess_query,
)
from app.rag.query.candidate_filters import eligible_place_ids
from app.rag.query.constraints import inspect_query_limits
from app.rag.query.dictionaries import build_menu_groups
from app.rag.query.menus import analyze_menu_query
from app.rag.query.search_adapter import _menu_conditions, _preference_reviews, _review_assessments


def _legacy_menu_groups(names):
    fixture = Path(__file__).with_name("fixtures") / "legacy_menu_groups.json"
    return build_menu_groups(json.loads(fixture.read_text(encoding="utf-8")), names, {})


class QueryPreprocessingTests(unittest.TestCase):
    def test_preference_review_distinguishes_an_experience_from_an_expectation(self):
        reviews = [
            SimpleNamespace(review_key="expectation", normalized_text="조용한 분위기를 생각하고 방문했어요."),
            SimpleNamespace(review_key="negated", normalized_text="대화하기 좋지 않았어요."),
            SimpleNamespace(review_key="denial", normalized_text="조용한 분위기는 아니었어요."),
            SimpleNamespace(review_key="direct", normalized_text="음악이 잔잔하고 대화하기 좋았어요."),
        ]
        engine = SimpleNamespace(search_evidence_reviews=lambda place_id, request: reviews)
        selected = _preference_reviews(
            engine, "place", build_search_query("조용한 분위기의 식당"),
            [("조용한 분위기", "대화하기 좋")],
        )
        self.assertEqual([review.review_key for review in selected], ["direct"])

    def test_catalog_spelling_aliases_are_derived_across_menu_types(self):
        names = (
            "참치 김밥", "참치김밥", "참치 포케", "참치", "김밥",
            "해물 순두부찌개", "해물순두부찌개", "순두부찌개",
            "고르곤졸라 피자", "고르곤졸라피자", "불고기피자", "자몽 에이드", "자몽에이드", "에이드",
            "레몬에이드", "치킨 가라아게(소)", "치킨가라아게(대)",
            "김치우동", "김치 우동", "어묵우동",
        )
        settings = load_query_dictionaries(names)
        for query, other in (
            ("참치 김밥을 파는 곳", "참치김밥"),
            ("해물순두부찌개 먹을 곳", "해물 순두부찌개"),
            ("고르곤졸라 피자 먹을 곳", "고르곤졸라피자"),
            ("자몽 에이드 마실 곳", "자몽에이드"),
        ):
            with self.subTest(query=query):
                result = preprocess_query(query, menu_names=names, **settings)
                self.assertEqual(len(result["expanded_keywords"]), 2)
                self.assertIn(other, result["expanded_keywords"])

        specific = preprocess_query("김치 우동 먹을 곳", menu_names=names, **settings)
        self.assertEqual(set(specific["expanded_keywords"]), {"김치우동", "김치 우동"})
        broad = preprocess_query("우동 먹을 곳", menu_names=names, **settings)
        self.assertEqual(set(broad["expanded_keywords"]), {"김치우동", "김치 우동", "어묵우동"})
        sized = preprocess_query("치킨 가라아게(소) 먹을 곳", menu_names=names, **settings)
        self.assertEqual(sized["expanded_keywords"], ["치킨 가라아게(소)"])

    def test_catalog_dictionary_keeps_temperature_and_menu_specificity(self):

        # 커피 메뉴의 온도 조건이 유지되는지 검증
        coffee_names = (
            "아메리카노",
            "아메리카노 (HOT)",
            "복숭아아이스티",
        )

        coffee_settings = load_query_dictionaries(coffee_names)

        coffee = preprocess_query(
            "아아 마실 곳",
            menu_names=coffee_names,
            **coffee_settings,
        )

        self.assertIn(
            "아이스 아메리카노",
            coffee["expanded_keywords"],
        )

        self.assertTrue(
            {
                "아메리카노",
                "아메리카노 (hot)",
                "복숭아아이스티",
            }.isdisjoint(coffee["expanded_keywords"])
        )

        # 실제 등록 메뉴를 기준으로 메뉴군 구성
        sushi_names = (
            "초밥",
            "연어초밥",
            "광어초밥 10p",
        )

        sushi_settings = load_query_dictionaries(sushi_names)

        menus = {
            "menu_names": sushi_names,
            **sushi_settings,
        }

        # 상위 메뉴군 검색
        broad = preprocess_query("초밥 먹을 곳", **menus)

        self.assertEqual(
            set(broad["expanded_keywords"]),
            {"초밥", "연어초밥", "광어초밥 10p"},
        )

        # 구체적인 메뉴 검색
        narrow = preprocess_query("연어초밥 먹을 곳", **menus)

        self.assertEqual(
            narrow["expanded_keywords"],
            ["연어초밥"],
        )

    def test_reviewed_expansion_distinguishes_preferences_and_facilities(self):

        from app.rag.query.purposes import analyze_purposes

        settings = load_query_dictionaries()

        def analyze(query):
            return analyze_purposes(
                query,
                settings["purpose_terms"],
                settings["direct_purpose_terms"],
                settings["preference_terms"],
                settings["facility_terms"],
            )

        # 단체 모임과 회식을 별도로 분류한다.
        party = analyze("단체 모임 할 곳")

        self.assertEqual(party.tags, ["단체 모임"])
        self.assertIn("넓은 공간", party.inferred_preferences)
        self.assertEqual(party.required_evidence, ())

        company = analyze("회식할 곳")

        self.assertEqual(company.tags, ["회식"])
        self.assertEqual(company.required_evidence, ())

        # 직접 요청한 시설만 필수 조건으로 설정한다.
        room = analyze("단체석 말고 룸이 있는 곳")

        self.assertEqual(room.tags, [])
        self.assertIn("룸", room.required_evidence)
        self.assertNotIn("단체석", room.required_evidence)

        # 기념일에 적합한 분위기를 선호 조건으로 추론한다.
        anniversary = analyze("기념일 식사할 곳")

        self.assertEqual(anniversary.tags, ["기념일"])
        self.assertIn(
            "좋은 분위기",
            anniversary.inferred_preferences,
        )
        self.assertEqual(anniversary.required_evidence, ())

        # 사용자가 직접 요청한 선호 조건을 구분한다.
        quiet = analyze("조용한 분위기의 식당")

        self.assertEqual(quiet.tags, [])
        self.assertIn(
            "조용한 분위기",
            quiet.direct_preferences,
        )
        self.assertEqual(quiet.required_evidence, ())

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
            "냉면 또는 돈까스 말고 온면",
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

        result = preprocess_query(
            "혼자 먹기 싫어서 단체 모임 할 곳"
        )

        self.assertEqual(
            result["purpose_tags"],
            ["단체 모임"],
        )

        self.assertNotIn(
            "혼밥",
            result["expanded_keywords"],
        )

        self.assertNotIn(
            "회식",
            result["purpose_tags"],
        )

    def test_room_keyword_requires_a_direct_request_in_default_purposes(self):

        for query in (
            "단체 모임 할 곳",
            "룸 말고 단체 모임",
        ):

            with self.subTest(query=query):

                result = preprocess_query(query)

                self.assertEqual(
                    result["purpose_tags"],
                    ["단체 모임"],
                )

                self.assertIn(
                    "단체 모임",
                    result["expanded_keywords"],
                )

                # 요청하지 않은 시설을 자동으로 추가하지 않는다.
                self.assertNotIn(
                    "룸",
                    result["expanded_keywords"],
                )

                self.assertNotIn(
                    "단체석",
                    result["expanded_keywords"],
                )

        # 시설을 직접 요청한 경우
        direct = preprocess_query("룸 있는 곳")

        self.assertEqual(direct["purpose_tags"], [])
        self.assertIn("룸", direct["expanded_keywords"])

        # 상호명 내부의 표현은 시설로 판단하지 않는다.
        self.assertEqual(
            preprocess_query("라거룸 가고 싶어요")["expanded_keywords"],
            [],
        )

        # 기존 사용자 정의 사전과의 호환성 유지
        custom = preprocess_query(
            "단체 모임 할 곳",
            purpose_terms={
                "회식": ("단체 모임", "룸"),
            },
        )

        self.assertIn("룸", custom["expanded_keywords"])

    def test_excluded_purpose_terms_do_not_reappear_in_expansion(self):
        self.assertEqual(preprocess_query("단체석 말고 룸이 있는 곳")["expanded_keywords"], ["룸"])
        result = preprocess_query("단체석은 필요 없어, 단체 모임 할 곳")
        self.assertEqual(result["purpose_tags"], ["단체 모임"])
        self.assertNotIn("단체석", result["expanded_keywords"])
        self.assertEqual(preprocess_query("가성비 좋은 곳")["purpose_tags"], [])
        self.assertEqual(preprocess_query("단체석 있는 곳")["purpose_tags"], [])
        self.assertEqual(
            preprocess_query("김밥은 먹고 싶지 않아, 우동 먹을래", menu_names=("김밥", "우동"))["expanded_keywords"],
            ["우동"],
        )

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
            preprocess_query("돈까스를 파는 곳은 빼고 우동", menu_names=("돈까스", "파", "우동"))["expanded_keywords"],
            ["우동"],
        )
        self.assertEqual(preprocess_query("파도 먹고 싶어요", menu_names=("파",))["expanded_keywords"], ["파"])

    def test_general_price_and_independent_menu_price_bounds(self):
        menus = {
            "a": [("칼국수", "10,000원"), ("만두", "5,000원")],
            "b": [("칼국수", "8,000원"), ("만두", "7,000원"), ("밥", "3,000원")],
            "c": [("만두", "가격 변동")],
            "d": [("밥", "8,000원")],
        }
        for query, expected in (
            ("만원 이내인 식당", {"a", "b", "d"}),
            ("칼국수는 1만원 이하, 만두는 5천원 이하인 곳", {"a"}),
            ("칼국수와 만두를 파는 식당", {"a", "b"}),
            ("5천원~1만원인 식당", {"a", "b", "d"}),
        ):
            with self.subTest(query=query):
                located, issues = inspect_query_limits(query)
                menu = analyze_menu_query(query, ("칼국수", "만두", "밥"), None)
                conditions, scope_issues = _menu_conditions(menu, located, query)
                self.assertEqual(issues + scope_issues, [])
                self.assertEqual(
                    eligible_place_ids(menus, limits=(), campus_distances={}, menus_by_place=menus,
                                       menu_conditions=conditions),
                    expected,
                )

    def test_unsupported_numeric_conditions_are_distinct_from_no_conditions(self):
        for query in ("신촌역에서 500m 이내인 곳", "9500원", "걸어서 10분 이내"):
            with self.subTest(query=query):
                located, issues = inspect_query_limits(query)
                self.assertEqual(located, [])
                self.assertTrue(issues)
        self.assertEqual(inspect_query_limits("가족 식사할 곳"), ([], []))

    def test_review_condition_requires_a_returned_evidence_key(self):
        candidate = SimpleNamespace(evidence_reviews=[SimpleNamespace(review_key="r1")])
        self.assertEqual(_review_assessments(candidate, ("아기 의자",), None)["아기 의자"].status, "확인 불가")
        missing = lambda *_: ReviewConditionAssessment("충족", ("unrelated",))
        self.assertEqual(_review_assessments(candidate, ("아기 의자",), missing)["아기 의자"].status, "확인 불가")
        provided = lambda *_: ReviewConditionAssessment("미충족", ("r1",))
        self.assertEqual(_review_assessments(candidate, ("아기 의자",), provided)["아기 의자"],
                         ReviewConditionAssessment("미충족", ("r1",)))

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
            ("만원 이내", [("price_krw", 10000, "le")]),
            ("오천원 이하", [("price_krw", 5000, "le")]),
            ("5천원~1만원인 식당", [("price_krw", 5000, "ge"), ("price_krw", 10000, "le")]),
            ("5천원~1만원 미만", [("price_krw", 5000, "ge"), ("price_krw", 10000, "lt")]),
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


class ExpandedQueryTests(unittest.TestCase):

    # --------------------------------------------------------
    # 1. 메뉴 별칭 및 공통 표기 검증
    # --------------------------------------------------------

    def test_common_spelling_variants(self):

        names = (
            "모둠카츠",
            "모듬카츠",
            "계란말이",
            "달걀말이",
            "오리지널버거",
            "오리지날버거",
        )

        settings = load_query_dictionaries(names)

        cases = (
            ("모둠카츠", {"모둠카츠", "모듬카츠"}),
            ("계란말이", {"계란말이", "달걀말이"}),
            ("오리지널버거", {"오리지널버거", "오리지날버거"}),
        )

        for query, expected in cases:

            with self.subTest(query=query):

                analysis = analyze_menu_query(
                    query,
                    names,
                    settings["menu_aliases"],
                    settings["menu_groups"],
                )

                actual = {
                    name
                    for mention in analysis.mentions
                    for name in mention.names
                }

                self.assertEqual(actual, expected)


    def test_aliases_do_not_create_unregistered_menus(self):

        analysis = analyze_menu_query(
            "돈까스",
            ("돈가스",),
            {
                "돈가스": ("돈까스", "돈카츠"),
                "돈까스": ("돈가스",),
            },
        )

        self.assertEqual(
            analysis.mentions[0].names,
            frozenset({"돈가스"}),
        )


    def test_coffee_temperature_is_preserved(self):

        names = (
            "아이스 아메리카노",
            "아메리카노",
            "아메리카노 (HOT)",
            "복숭아아이스티",
        )

        settings = load_query_dictionaries(names)

        analysis = analyze_menu_query(
            "아아 마실 곳",
            names,
            settings["menu_aliases"],
            settings["menu_groups"],
        )

        self.assertEqual(
            analysis.mentions[0].names,
            frozenset({"아이스 아메리카노"}),
        )


    # --------------------------------------------------------
    # 2. 메뉴군 포함·제외 규칙 검증
    # --------------------------------------------------------

    def test_menu_group_include_and_exclude_rules(self):

        names = (
            "연어초밥",
            "광어초밥 10p",
            "초밥소스",
            "초밥 추가",
            "우동",
        )

        settings = load_query_dictionaries(names)

        self.assertEqual(
            set(settings["menu_groups"]["초밥"]),
            {"연어초밥", "광어초밥 10p"},
        )


    def test_specific_menu_does_not_expand_to_parent_group(self):

        names = (
            "연어초밥",
            "광어초밥",
            "참치초밥",
        )

        settings = load_query_dictionaries(names)

        analysis = analyze_menu_query(
            "연어초밥 먹을 곳",
            names,
            settings["menu_aliases"],
            settings["menu_groups"],
        )

        self.assertEqual(
            analysis.mentions[0].names,
            frozenset({"연어초밥"}),
        )


    def test_group_excludes_unwanted_member(self):

        names = (
            "연어초밥",
            "광어초밥",
            "참치초밥",
        )

        settings = load_query_dictionaries(names)

        analysis = analyze_menu_query(
            "초밥 중 연어초밥 빼고",
            names,
            settings["menu_aliases"],
            settings["menu_groups"],
        )

        self.assertEqual(
            analysis.mentions[0].names,
            frozenset({"광어초밥", "참치초밥"}),
        )


    def test_set_menu_can_belong_to_multiple_groups(self):

        names = (
            "돈까스 + 우동 세트",
            "돈까스",
            "우동",
            "우동사리",
        )

        settings = load_query_dictionaries(names)

        self.assertIn(
            "돈까스 + 우동 세트",
            settings["menu_groups"]["돈가스"],
        )

        self.assertIn(
            "돈까스 + 우동 세트",
            settings["menu_groups"]["우동"],
        )

        self.assertNotIn(
            "우동사리",
            settings["menu_groups"]["우동"],
        )


    # --------------------------------------------------------
    # 3. 방문 목적 및 선호 조건 검증
    # --------------------------------------------------------

    def _analyze_purpose(self, query):

        from app.rag.query.purposes import analyze_purposes

        settings = load_query_dictionaries()

        return analyze_purposes(
            query,
            settings["purpose_terms"],
            settings["direct_purpose_terms"],
            settings["preference_terms"],
            settings["facility_terms"],
        )


    def test_visit_purpose(self):

        cases = (
            ("혼밥하기 좋은 곳", "혼밥"),
            ("데이트할 곳", "데이트"),
            ("가족 식사할 곳", "가족 식사"),
            ("회식할 곳", "회식"),
            ("단체 모임 할 곳", "단체 모임"),
        )

        for query, expected in cases:

            with self.subTest(query=query):

                analysis = self._analyze_purpose(query)

                self.assertEqual(
                    analysis.tags,
                    [expected],
                )


    def test_direct_and_inferred_preferences(self):

        analysis = self._analyze_purpose(
            "조용한 데이트 장소"
        )

        self.assertIn(
            "데이트",
            analysis.tags,
        )

        self.assertIn(
            "조용한 분위기",
            analysis.direct_preferences,
        )

        self.assertIn(
            "아늑한 분위기",
            analysis.inferred_preferences,
        )

        self.assertNotIn(
            "조용한 분위기",
            analysis.inferred_preferences,
        )


    def test_purpose_does_not_infer_required_facilities(self):

        for query in ("데이트할 곳", "회식할 곳", "가족 식사"):

            with self.subTest(query=query):

                analysis = self._analyze_purpose(query)

                self.assertEqual(
                    analysis.required_evidence,
                    (),
                )


    def test_excluded_purpose(self):

        analysis = self._analyze_purpose(
            "데이트 말고 혼밥"
        )

        self.assertEqual(
            analysis.tags,
            ["혼밥"],
        )


    # --------------------------------------------------------
    # 4. 필수 시설 및 조건 해제 검증
    # --------------------------------------------------------

    def test_explicit_facility_requirements(self):

        cases = (
            ("주차 가능한 곳", "주차"),
            ("예약 가능한 곳", "예약"),
            ("단체석 있는 곳", "단체석"),
            ("개별 룸 있는 곳", "룸"),
            ("유아 의자 있는 곳", "아기 의자"),
            ("유모차 출입 가능한 곳", "유모차 출입"),
            ("무단차 출입 가능한 곳", "계단 없는 출입"),
        )

        for query, expected in cases:

            with self.subTest(query=query):

                analysis = self._analyze_purpose(query)

                self.assertIn(
                    expected,
                    analysis.required_evidence,
                )


    def test_optional_facilities(self):

        cases = (
            "주차 없어도 괜찮아",
            "룸이 없어도 괜찮아",
            "단체석은 필요 없어",
        )

        for query in cases:

            with self.subTest(query=query):

                analysis = self._analyze_purpose(query)

                self.assertEqual(
                    analysis.required_evidence,
                    (),
                )


    def test_excluding_places_without_parking(self):

        analysis = self._analyze_purpose(
            "주차 안 되는 곳 제외"
        )

        self.assertIn(
            "주차",
            analysis.required_evidence,
        )

        self.assertNotIn(
            "주차 없음",
            analysis.required_evidence,
        )


    def test_negative_facility_requirement(self):

        analysis = self._analyze_purpose(
            "주차장이 없는 곳"
        )

        self.assertIn(
            "주차 없음",
            analysis.required_evidence,
        )


    # --------------------------------------------------------
    # 5. 긍정·부정 리뷰 근거 검증
    # --------------------------------------------------------

    def test_positive_and_negative_review_evidence(self):

        from app.rag.query.matching import find_review_evidence

        positive_terms = (
            "조용한",
            "대화하기 좋",
        )

        negative_terms = (
            "시끄러웠",
            "대화하기 어려",
            "대화하기 좋지 않",
        )

        cases = (
            ("조용한 매장이었어요.", True, False),
            ("대화하기 좋았어요.", True, False),
            ("매장이 너무 시끄러웠어요.", False, True),
            ("대화하기 좋지 않았어요.", False, True),
            ("음식이 맛있었어요.", False, False),
            ("조용한 편인데 저녁에는 시끄러웠어요.", True, True),
        )

        for text, positive, negative in cases:

            with self.subTest(text=text):

                result = find_review_evidence(
                    text,
                    positive_terms,
                    negative_terms,
                )

                self.assertEqual(
                    bool(result["positive"]),
                    positive,
                )

                self.assertEqual(
                    bool(result["negative"]),
                    negative,
                )


    def test_review_expectation_is_not_actual_evidence(self):

        from app.rag.query.matching import find_review_evidence

        for text in (
            "조용한 분위기를 생각하고 방문했어요.",
            "조용할 줄 알았어요.",
            "조용한 분위기는 아니었어요.",
        ):

            with self.subTest(text=text):

                result = find_review_evidence(
                    text,
                    ("조용한 분위기", "조용할"),
                    (),
                )

                self.assertFalse(result["positive"])


    # --------------------------------------------------------
    # 6. 필수 조건의 최종 판단 검증
    # --------------------------------------------------------

    def test_dictionary_condition_assessment(self):

        from app.rag.query.search_adapter import (
            _assess_dictionary_condition,
        )

        positive = [
            SimpleNamespace(review_key="positive-1")
        ]

        negative = [
            SimpleNamespace(review_key="negative-1")
        ]

        cases = (
            (positive, [], "충족"),
            ([], negative, "미충족"),
            (positive, negative, "확인 불가"),
            ([], [], "확인 불가"),
        )

        for positive_reviews, negative_reviews, expected in cases:

            with self.subTest(expected=expected):

                result = _assess_dictionary_condition(
                    positive_reviews,
                    negative_reviews,
                )

                self.assertEqual(
                    result.status,
                    expected,
                )

        result = _assess_dictionary_condition(
            positive,
            [],
        )

        self.assertEqual(
            result.review_keys,
            ("positive-1",),
        )




class SearchRankingRegressionTests(unittest.TestCase):

    # --------------------------------------------------------
    # 1. 테스트용 매장 및 리뷰 생성
    # --------------------------------------------------------

    def _search(self, review_data, query, required=()):

        from app.rag.csv_repository import (
            InMemoryHybridSearchRepository,
        )
        from app.rag.documents import (
            PlaceSearchDocument,
            RawReviewRow,
            NormalizedReview,
        )
        from app.rag.query.search_adapter import (
            search_csv_with_report,
        )

        docs = []
        reviews_by_place = {}
        menus_by_place = {}

        for place_id, sentences in review_data.items():

            # 모든 매장의 초기 검색 조건을 동일하게 설정한다.
            docs.append(
                PlaceSearchDocument(
                    place_id=place_id,
                    place_name="테스트 식당",
                    search_keywords=["조용한 분위기"],
                    non_empty_review_count=2,
                )
            )

            menus_by_place[place_id] = [
                ("우동", "8,000원"),
            ]

            reviews_by_place[place_id] = []

            for index, sentence in enumerate(sentences):

                raw = RawReviewRow(
                    place_id=place_id,
                    review_key=f"{place_id}-{index}",
                    review_text=sentence,
                    collected_at="2026-12-09T12:00:00+09:00",
                )

                review = NormalizedReview.from_raw_row(raw)

                if review is not None:
                    reviews_by_place[place_id].append(review)

        engine = InMemoryHybridSearchRepository(
            docs,
            reviews_by_place,
        )

        settings = load_query_dictionaries(("우동",))

        # 실제 검색 함수를 호출한다.
        return search_csv_with_report(
            engine,
            query,
            campus_distances={},
            menus_by_place=menus_by_place,
            required_review_conditions=required,
            **settings,
        )

    def _ids(self, report):
        return [
            candidate.place.place_id
            for candidate in report.candidates
        ]

    # --------------------------------------------------------
    # 2. 선호 조건 감점에 따른 후보 누락 방지
    # --------------------------------------------------------

    def test_negative_preference_keeps_single_candidate(self):

        report = self._search(
            {
                "negative": ["매장이 너무 시끄러웠어요."],
            },
            "조용한 분위기의 식당",
        )

        self.assertEqual(self._ids(report), ["negative"])
        self.assertEqual(report.issues, ())

        # 답변 생성용 자료에도 매장이 남아 있어야 한다.
        self.assertEqual(
            [card.place_id for card in report.context.cards],
            ["negative"],
        )

    # --------------------------------------------------------
    # 3. 긍정·부정 근거에 따른 순위 조정
    # --------------------------------------------------------

    def test_preference_changes_order_without_removing_places(self):

        report = self._search(
            {
                "negative": ["매장이 너무 시끄러웠어요."],
                "neutral": ["음식이 맛있었어요."],
                "positive": ["조용한 분위기라 대화하기 좋았어요."],
            },
            "조용한 분위기의 식당",
        )

        self.assertEqual(
            self._ids(report),
            ["positive", "neutral", "negative"],
        )

    # --------------------------------------------------------
    # 4. 긍정·부정 근거가 함께 존재하는 경우
    # --------------------------------------------------------

    def test_conflicting_reviews_do_not_change_order(self):

        report = self._search(
            {
                "mixed": [
                    "조용한 분위기라 대화하기 좋았어요.",
                    "매장이 너무 시끄러웠어요.",
                ],
                "neutral": ["음식이 맛있었어요."],
            },
            "조용한 분위기의 식당",
        )

        self.assertEqual(
            self._ids(report),
            ["mixed", "neutral"],
        )

    # --------------------------------------------------------
    # 5. 관련 리뷰가 없는 경우
    # --------------------------------------------------------

    def test_missing_preference_evidence_keeps_candidates(self):

        report = self._search(
            {
                "first": [],
                "second": ["음식이 맛있었어요."],
            },
            "조용한 분위기의 식당",
        )

        self.assertEqual(
            self._ids(report),
            ["first", "second"],
        )

    # --------------------------------------------------------
    # 6. 필수 조건을 확인할 수 없는 경우
    # --------------------------------------------------------

    def test_unverified_required_condition_excludes_candidate(self):

        report = self._search(
            {
                "unknown": ["음식이 맛있었어요."],
            },
            "조용한 분위기의 식당",
            required=("주차",),
        )

        self.assertEqual(self._ids(report), [])
        self.assertTrue(report.issues)

        self.assertEqual(
            report.review_assessments["unknown"]["주차"].status,
            "확인 불가",
        )




class MenuResolutionRegressionTests(unittest.TestCase):

    _search = SearchRankingRegressionTests._search
    _ids = SearchRankingRegressionTests._ids

    # 상위 클래스의 검색 함수만 재사용한다.
    # 기존 테스트는 중복 실행하지 않는다.

    def test_known_menu_with_sales_data(self):
        report = self._search(
            {"store": ["음식이 맛있었어요."]},
            "우동 먹을 곳",
        )

        self.assertEqual(self._ids(report), ["store"])
        self.assertFalse(report.issues)

    def test_known_alias_without_sales_data(self):
        report = self._search(
            {"store": ["음식이 맛있었어요."]},
            "아아 마실 곳",
        )

        self.assertEqual(self._ids(report), [])
        self.assertTrue(report.issues)

    def test_known_group_without_sales_data(self):
        report = self._search(
            {"store": ["음식이 맛있었어요."]},
            "파스타 먹을 곳",
        )

        self.assertEqual(self._ids(report), [])
        self.assertTrue(report.issues)

    def test_excluded_unavailable_menu(self):
        report = self._search(
            {"store": ["음식이 맛있었어요."]},
            "파스타 말고 우동 먹을 곳",
        )

        self.assertEqual(self._ids(report), ["store"])
        self.assertFalse(report.issues)

    def test_partial_required_menu_resolution(self):
        report = self._search(
            {"store": ["음식이 맛있었어요."]},
            "우동과 파스타 먹을 곳",
        )

        self.assertEqual(self._ids(report), [])
        self.assertTrue(report.issues)

    def test_query_without_menu_condition(self):
        report = self._search(
            {"store": ["조용한 분위기였어요."]},
            "조용한 분위기의 식당",
        )

        self.assertEqual(self._ids(report), ["store"])
        self.assertFalse(report.issues)

    def test_partial_or_menu_resolution(self):
        report = self._search(
            {"store": ["음식이 맛있었어요."]},
            "우동 또는 파스타 먹을 곳",
        )

        self.assertEqual(self._ids(report), ["store"])



    # 모든 OR 대안의 판매 정보를 확인할 수 없는 경우
    def test_all_or_menus_unresolved(self):
        report = self._search(
            {"store": ["음식이 맛있었어요."]},
            "아아 또는 파스타 먹을 곳",
        )

        self.assertEqual(self._ids(report), [])
        self.assertTrue(report.issues)
        self.assertFalse(report.context.cards)

    # 일부 OR 대안만 확인할 수 있는 경우
    def test_partial_or_resolution_with_notice(self):
        report = self._search(
            {"store": ["음식이 맛있었어요."]},
            "우동 또는 파스타 먹을 곳",
        )

        self.assertEqual(self._ids(report), ["store"])
        self.assertTrue(report.issues)
        self.assertTrue(
            any("파스타" in issue for issue in report.issues)
        )
        self.assertTrue(report.context.cards)




class MenuRecognitionRegressionTests(unittest.TestCase):

    def _analyze(self, query):
        from app.rag.query.menus import analyze_menu_query

        return analyze_menu_query(
            query,
            ("타코야끼", "파", "우동", "판매"),
            {},
            {},
        )

    def _names(self, analysis):
        return {
            name
            for mention in analysis.mentions
            for name in mention.names
        }

    def test_sale_verb_not_menu(self):
        result = self._analyze("타코야끼를 파는 곳")

        self.assertEqual(
            self._names(result),
            {"타코야끼"},
        )

    def test_sale_expression_not_menu(self):
        result = self._analyze("우동을 판매하는 식당")

        self.assertEqual(
            self._names(result),
            {"우동"},
        )

    def test_actual_menu_preserved(self):
        result = self._analyze("파를 먹을 수 있는 곳")

        self.assertEqual(
            self._names(result),
            {"파"},
        )

    def test_menu_exclusion_preserved(self):
        result = self._analyze("파는 빼고 우동 먹을 곳")

        self.assertEqual(
            self._names(result),
            {"우동"},
        )




class MenuGroupMatchingRegressionTests(unittest.TestCase):

    def _groups(self, names):
        from app.rag.query.dictionaries import load_query_dictionaries

        return load_query_dictionaries(names)["menu_groups"]

    def test_substring_matching_preserved(self):
        groups = self._groups(
            ("연어초밥", "광어초밥", "김치우동", "어묵우동")
        )

        self.assertEqual(
            set(groups["초밥"]),
            {"연어초밥", "광어초밥"},
        )
        self.assertEqual(
            set(groups["우동"]),
            {"김치우동", "어묵우동"},
        )

    def test_independent_word_matching(self):
        groups = self._groups(
            ("포가", "베트남 포가", "포보", "소고기쌀국수")
        )

        self.assertEqual(
            set(groups["쌀국수"]),
            {"포가", "베트남 포가", "포보", "소고기쌀국수"},
        )

    def test_embedded_word_rejected(self):
        groups = self._groups(
            ("아포가토", "매생이연포보쌈", "포가")
        )

        self.assertEqual(
            set(groups["쌀국수"]),
            {"포가"},
        )

    def test_exact_matching(self):
        from app.rag.query.dictionaries import matches_group

        self.assertTrue(
            matches_group(
                "테스트메뉴",
                set(),
                set(),
                exact_terms={"테스트메뉴"},
            )
        )

        self.assertFalse(
            matches_group(
                "특선테스트메뉴",
                set(),
                set(),
                exact_terms={"테스트메뉴"},
            )
        )

    def test_exclusion_still_applied(self):
        groups = self._groups(
            ("쌀국수", "쌀국수사리", "쌀국수육수", "포가")
        )

        self.assertEqual(
            set(groups["쌀국수"]),
            {"쌀국수", "포가"},
        )




class MenuComponentRegressionTests(unittest.TestCase):

    def _split(self, name):
        from app.rag.query.dictionaries import split_menu_components

        return split_menu_components(name)

    def test_existing_separators(self):
        self.assertEqual(
            self._split("돈까스+우동&만두"),
            ["돈까스", "우동", "만두"],
        )

    def test_comma_separator(self):
        self.assertEqual(
            self._split("우동, 모밀"),
            ["우동", "모밀"],
        )

    def test_slash_separator(self):
        self.assertEqual(
            self._split("냉면/만두"),
            ["냉면", "만두"],
        )

    def test_english_choice_separator(self):
        self.assertEqual(
            self._split("보쌈or족발"),
            ["보쌈", "족발"],
        )

    def test_korean_choice_separator(self):
        self.assertEqual(
            self._split("우동 또는 라멘"),
            ["우동", "라멘"],
        )

    def test_single_compound_menu_preserved(self):
        self.assertEqual(
            self._split("스테이크초밥"),
            ["스테이크초밥"],
        )

    def test_english_word_preserved(self):
        self.assertEqual(
            self._split("Original Coffee"),
            ["Original Coffee"],
        )

    def test_group_exclusion_applied_per_component(self):
        from app.rag.query.dictionaries import load_query_dictionaries

        groups = load_query_dictionaries(
            ("돈까스, 우동", "돈까스/우동", "돈까스or우동")
        )["menu_groups"]

        expected = {
            "돈까스, 우동",
            "돈까스/우동",
            "돈까스or우동",
        }

        self.assertEqual(set(groups["돈가스"]), expected)
        self.assertEqual(set(groups["우동"]), expected)




class MenuOptionRegressionTests(unittest.TestCase):

    def _is_option(self, name):
        from app.rag.query.dictionaries import is_option_menu

        return is_option_menu(name)

    def _groups(self, names):
        from app.rag.query.dictionaries import load_query_dictionaries

        return load_query_dictionaries(names)["menu_groups"]

    def test_addition_with_quantity(self):
        self.assertTrue(self._is_option("삼겹살추가(150g)"))
        self.assertTrue(self._is_option("보쌈고기추가 1인분(170g)"))
        self.assertTrue(self._is_option("샤브 소고기 추가 200g"))

    def test_addition_with_description(self):
        self.assertTrue(self._is_option("곤이(이리) 추가 (인기)"))
        self.assertTrue(
            self._is_option(
                "5찬추가(치커리샐러드+쌈장+새우젓+고추+마늘)"
            )
        )

    def test_explicit_option_label(self):
        self.assertTrue(self._is_option("(추가) 귀리보리백미밥"))
        self.assertTrue(self._is_option("새우튀김(추가메뉴)"))

    def test_standalone_noodle_option(self):
        self.assertTrue(self._is_option("우동사리"))
        self.assertTrue(self._is_option("칼국수면 사리"))
        self.assertTrue(self._is_option("새우 사리 (4마리)"))


    def test_parenthesized_option(self):
        self.assertTrue(self._is_option("체다치즈(토핑추가)"))
        self.assertTrue(self._is_option("우동(사리추가)"))
        self.assertTrue(self._is_option("치즈(재료추가)"))

    def test_parenthesized_description_preserved(self):
        self.assertFalse(
            self._is_option("라면 (치즈,떡,만두추가 가능)")
        )
        self.assertFalse(
            self._is_option("김치찌개(라면사리)")
        )

    def test_standalone_topping(self):
        self.assertTrue(self._is_option("치킨 가라아게 토핑"))
        self.assertTrue(self._is_option("한돈 생돈카츠 토핑"))

    def test_normal_ingredient_preserved(self):
        self.assertFalse(self._is_option("고사리삼겹살"))
        self.assertFalse(self._is_option("고사리 들기름 파스타"))
        self.assertFalse(self._is_option("고추가득 어향순살치킨"))

    def test_optional_addition_description(self):
        self.assertFalse(
            self._is_option("라면 (치즈,떡,만두추가 가능)")
        )

    def test_main_menu_with_included_option(self):
        self.assertFalse(
            self._is_option("생고기듬뿍 김치찌개(라면사리)")
        )

    def test_option_excluded_from_group(self):
        groups = self._groups(
            ("삼겹살", "삼겹살추가(150g)", "우동사리", "우동")
        )

        self.assertEqual(set(groups["삼겹살"]), {"삼겹살"})
        self.assertEqual(set(groups["우동"]), {"우동"})

    def test_main_component_preserved(self):
        name = "한우전골(대) + 칼국수 사리"
        groups = self._groups((name,))

        self.assertIn(name, groups["전골"])
        self.assertNotIn(name, groups["국수"])

    def test_multiple_main_dishes_preserved(self):
        name = "돈까스+우동"
        groups = self._groups((name,))

        self.assertIn(name, groups["돈가스"])
        self.assertIn(name, groups["우동"])



class MenuGroupRelationTests(unittest.TestCase):

    def setUp(self):
        from app.rag.query.dictionaries import load_query_dictionaries

        names = [
            "포보", "포가", "쌀국수", "칼국수",
            "아포가토", "매생이연포보쌈",
            "바닐라라떼", "돌체라떼",
            "디카페인 바닐라빈라떼",
            "딸기라떼", "말차라떼",
            "Chicken Platter", "Shrimp Combo Platter",
            "Cafe Latte", "Matcha Latte",
            "코코넛 카페라떼 버터바",
            "에스프레소 쿠키 크런치 모찌",
            "카레덮밥", "튀긴만두", "찐만두",
        ]

        self.groups = load_query_dictionaries(names)["menu_groups"]

    # 1. 상위 메뉴군에 하위 메뉴 포함
    def test_noodle_hierarchy(self):
        for name in ("포보", "포가", "쌀국수"):
            self.assertIn(name, self.groups["국수"])
            self.assertIn(name, self.groups["쌀국수"])

        self.assertNotIn("칼국수", self.groups["쌀국수"])

    # 2. 짧은 표현의 잘못된 일치 방지
    def test_noodle_false_matches(self):
        for name in ("아포가토", "매생이연포보쌈"):
            self.assertNotIn(name, self.groups["국수"])
            self.assertNotIn(name, self.groups["쌀국수"])

    # 3. 커피 기반 라떼의 중복 분류
    def test_coffee_based_latte(self):
        for name in (
            "바닐라라떼",
            "돌체라떼",
            "디카페인 바닐라빈라떼",
        ):
            self.assertIn(name, self.groups["커피"])
            self.assertIn(name, self.groups["라떼"])

    # 4. 커피가 아닌 라떼의 독립 분류
    def test_non_coffee_latte(self):
        for name in ("딸기라떼", "말차라떼", "Matcha Latte"):
            self.assertIn(name, self.groups["라떼"])
            self.assertNotIn(name, self.groups["커피"])

    # 5. 영어 단어의 부분 일치 방지
    def test_english_latte_boundary(self):
        self.assertIn("Cafe Latte", self.groups["라떼"])

        for name in ("Chicken Platter", "Shrimp Combo Platter"):
            self.assertNotIn(name, self.groups["라떼"])

    # 6. 디저트의 음료 분류 방지
    def test_dessert_exclusion(self):
        for name in (
            "코코넛 카페라떼 버터바",
            "에스프레소 쿠키 크런치 모찌",
        ):
            self.assertNotIn(name, self.groups["커피"])
            self.assertNotIn(name, self.groups["라떼"])

    # 7. 복합 음식의 정상적인 중복 분류
    def test_curry_rice_bowl(self):
        self.assertIn("카레덮밥", self.groups["카레"])
        self.assertIn("카레덮밥", self.groups["덮밥"])

    # 8. 조리 방식에 따른 중복 분류
    def test_fried_dumpling(self):
        # 기존 39개 규칙을 직접 전달하는 호출의 동작을 보존한다.
        groups = _legacy_menu_groups(("튀긴만두", "찐만두"))
        self.assertIn("튀긴만두", groups["만두"])
        self.assertIn("튀긴만두", groups["튀김"])
        self.assertIn("찐만두", groups["만두"])
        self.assertNotIn("찐만두", groups["튀김"])



class MenuIngredientTests(unittest.TestCase):

    def setUp(self):
        from app.rag.query.dictionaries import load_query_dictionaries

        names = [
            "쌀국수면",
            "칼국수면",
            "멸치가득 야채가득 넣어끓이는 육수(국수4 인양)",
            "육수판매(잔치국수4 인분양).뜨겁습니다.주의하세요",
            "쌀국수",
            "칼국수",
            "사골칼국수",
            "잔치국수",
        ]

        self.groups = load_query_dictionaries(names)["menu_groups"]

    # 1. 식재료 제외
    def test_noodle_ingredient_exclusion(self):
        for name in ("쌀국수면", "칼국수면"):
            self.assertNotIn(name, self.groups["국수"])

    # 2. 육수 판매 메뉴 제외
    def test_noodle_broth_exclusion(self):
        names = (
            "멸치가득 야채가득 넣어끓이는 육수(국수4 인양)",
            "육수판매(잔치국수4 인분양).뜨겁습니다.주의하세요",
        )
        # 기존 39개 규칙의 제외 조건을 별도로 검증한다.
        groups = _legacy_menu_groups(names)
        for name in names:
            self.assertNotIn(name, groups["국수"])

    # 3. 정상적인 음식 유지
    def test_normal_noodle_preserved(self):
        for name in (
            "쌀국수", "칼국수", "사골칼국수", "잔치국수"
        ):
            self.assertIn(name, self.groups["국수"])



class MenuMainDishTests(unittest.TestCase):

    def setUp(self):
        from app.rag.query.dictionaries import load_query_dictionaries

        names = [
            "야끼소바빵",
            "메밀면샐러드",
            "대파커리치킨피자",
            "크림카레떡볶이",
            "가지튀김초밥",
            "스테이크초밥",
            "만두칼국수",
            "만두라면",
            "만두탕",
            "카레덮밥",
            "튀김만두",
            "돈까스+우동",
            "새우튀김+초밥",
            "카레+칼국수",
            "만두+칼국수",
            "스테이크+초밥",
        ]

        self.groups = load_query_dictionaries(names)["menu_groups"]

    # 1. 부재료로 사용된 국수 제외
    def test_noodle_as_ingredient(self):
        for name in ("야끼소바빵", "메밀면샐러드"):
            self.assertNotIn(name, self.groups["국수"])

        self.assertIn("메밀면샐러드", self.groups["샐러드"])

    # 2. 부재료로 사용된 카레 제외
    def test_curry_as_ingredient(self):
        self.assertNotIn("대파커리치킨피자", self.groups["카레"])
        self.assertNotIn("크림카레떡볶이", self.groups["카레"])

        self.assertIn("대파커리치킨피자", self.groups["피자"])
        self.assertIn("크림카레떡볶이", self.groups["떡볶이"])

    # 3. 초밥에 사용된 부재료 제외
    def test_sushi_ingredients(self):
        self.assertNotIn("가지튀김초밥", self.groups["튀김"])
        self.assertNotIn("스테이크초밥", self.groups["스테이크"])

        self.assertIn("가지튀김초밥", self.groups["초밥"])
        self.assertIn("스테이크초밥", self.groups["초밥"])

    # 4. 다른 요리에 포함된 만두 제외
    def test_dumpling_as_ingredient(self):
        for name in ("만두칼국수", "만두라면", "만두탕"):
            self.assertNotIn(name, self.groups["만두"])

        self.assertIn("만두칼국수", self.groups["국수"])

    # 5. 정상적인 복합 음식 유지
    def test_combined_dishes_preserved(self):
        self.assertIn("카레덮밥", self.groups["카레"])
        self.assertIn("카레덮밥", self.groups["덮밥"])

        self.assertIn("튀김만두", self.groups["튀김"])
        self.assertIn("튀김만두", self.groups["만두"])

    # 6. 독립 음식으로 구성된 세트 메뉴 유지
    def test_set_menus_preserved(self):
        cases = [
            ("돈까스+우동", "돈가스", "우동"),
            ("새우튀김+초밥", "튀김", "초밥"),
            ("카레+칼국수", "카레", "국수"),
            ("만두+칼국수", "만두", "국수"),
            ("스테이크+초밥", "스테이크", "초밥"),
        ]

        for name, first, second in cases:
            self.assertIn(name, self.groups[first])
            self.assertIn(name, self.groups[second])



class MenuOptionDescriptionTests(unittest.TestCase):

    def setUp(self):
        from app.rag.query.dictionaries import load_query_dictionaries

        names = [
            "라면 (치즈,떡,만두추가 가능)",
            "세트 변경(감자튀김, 탄산음료)",
            "진국부대찌개(2인, 라면사리&밥포함)",
            "가츠동(돈까스덮밥)",
            "아게다시도후(두부튀김)",
            "납작세트(돈까스1, 납작만두5)",
        ]

        self.groups = load_query_dictionaries(names)["menu_groups"]

    # 1. 추가 가능한 음식 제외
    def test_optional_ingredient_excluded(self):
        self.assertNotIn(
            "라면 (치즈,떡,만두추가 가능)",
            self.groups["만두"],
        )

    # 2. 세트 변경 옵션 제외
    def test_set_change_excluded(self):
        self.assertNotIn(
            "세트 변경(감자튀김, 탄산음료)",
            self.groups["튀김"],
        )

    # 3. 사리 설명 제거 후 주요 음식 유지
    def test_main_dish_preserved(self):
        name = "진국부대찌개(2인, 라면사리&밥포함)"

        self.assertIn(name, self.groups["찌개"])
        self.assertNotIn(name, self.groups["라멘"])

    # 4. 정상적인 음식 설명 유지
    def test_normal_description_preserved(self):
        self.assertIn(
            "가츠동(돈까스덮밥)",
            self.groups["덮밥"],
        )
        self.assertIn(
            "아게다시도후(두부튀김)",
            self.groups["튀김"],
        )

    # 5. 괄호 내부의 실제 세트 구성 유지
    def test_parenthesized_set_preserved(self):
        name = "납작세트(돈까스1, 납작만두5)"

        self.assertIn(name, self.groups["돈가스"])
        self.assertIn(name, self.groups["만두"])


if __name__ == "__main__":
    unittest.main()
