"""Regression tests for purpose expansion in the MVP preprocessing path."""

import unittest
from unittest.mock import patch

from app.rag.query.constraints import extract_mvp_price_bounds
from app.rag.query.dictionaries import load_query_dictionaries
from app.rag.query.purposes import analyze_purposes, expand_mvp_visit_purpose


_DATE_TERMS = [
    "데이트", "커플", "연인과", "여자친구랑", "남자친구랑", "아늑한 분위기", "좋은 분위기",
]
_TEAM_DINNER_TERMS = ["회식", "직장 동료", "회사 사람들", "회사 동료", "넓은 공간"]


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
            {"데이트": _DATE_TERMS},
        )
        self.assertEqual(
            expand_mvp_visit_purpose("회식할 곳", **self.purpose_settings),
            {"회식": _TEAM_DINNER_TERMS},
        )

    def test_explicit_and_inferred_terms_are_unique(self):
        query = "데이트할 곳, 데이트용, 아늑한 분위기"
        self.assertEqual(
            expand_mvp_visit_purpose(query, **self.purpose_settings),
            {"데이트": _DATE_TERMS},
        )

    def test_multiple_purposes_keep_only_their_own_expansions(self):
        self.assertEqual(
            expand_mvp_visit_purpose("연인과 식사할 곳, 회사 모임 할 곳", **self.purpose_settings),
            {
                "데이트": _DATE_TERMS,
                "회식": _TEAM_DINNER_TERMS,
            },
        )

    def test_duplicate_review_and_preference_phrases_keep_first_occurrence(self):
        rules = {
            "데이트": {
                "input_terms": ["연인과 식사"],
                "review_terms": ["좋은 분위기", "커플", "좋은 분위기"],
                "inferred_preferences": ["아늑한 분위기", "좋은 분위기", "아늑한 분위기"],
            },
        }
        result = expand_mvp_visit_purpose(
            "연인과 식사할 곳", purpose_terms=rules,
            preference_terms=self.purpose_settings["preference_terms"],
        )
        self.assertEqual(
            result, {"데이트": ["데이트", "좋은 분위기", "커플", "아늑한 분위기"]},
        )

    def test_explicitly_excluded_preference_is_not_inferred(self):
        self.assertEqual(
            expand_mvp_visit_purpose("아늑한 분위기 말고 데이트할 곳", **self.purpose_settings),
            {"데이트": ["데이트", "커플", "연인과", "여자친구랑", "남자친구랑", "좋은 분위기"]},
        )

    def test_no_purpose_returns_empty_even_when_preferences_exist(self):
        for query in ("", "조용한 초밥집", "룸이 있는 곳", "데이트 말고 초밥"):
            with self.subTest(query=query):
                self.assertEqual(expand_mvp_visit_purpose(query, **self.purpose_settings), {})

    def test_mvp_purpose_and_price_are_independent_of_distance_and_attributes(self):
        query = "신촌역에서 500m 이내, 2만 원 이하 조용한 초밥집, 데이트용, 룸이 있는 곳"
        with patch("app.rag.query.sentiment.analyze_attribute_sentiment",
                   side_effect=AssertionError("MVP must not analyze review attributes")):
            self.assertEqual(extract_mvp_price_bounds(query), (None, 20000))
            self.assertEqual(
                expand_mvp_visit_purpose(query, **self.purpose_settings),
                {"데이트": _DATE_TERMS},
            )

    def test_failed_price_does_not_interrupt_purpose(self):
        query = "2만원 정도, 회식용"
        self.assertEqual(extract_mvp_price_bounds(query), (None, None))
        self.assertEqual(
            expand_mvp_visit_purpose(query, **self.purpose_settings),
            {"회식": _TEAM_DINNER_TERMS},
        )

    def test_particle_ending_and_spacing_variants(self):
        cases = {
            "친구 모임": ("친구랑 밥 먹을 곳", "친구와 밥 먹을 곳", "친구하고 밥 먹을 곳", "친구들이랑 밥 먹을 곳"),
            "혼밥": ("혼자 먹기 좋은 곳", "혼자 먹을 만한 곳", "혼자 먹으러 갈 곳", "혼자먹기 좋은 곳"),
            "단체 모임": ("다 같이 식사할 곳", "다같이 식사할 곳"),
            "아침 식사": ("아침 식사할 곳", "아침식사할 곳"),
            "데이트": ("데이트하려는 곳", "데이트용으로 괜찮은 곳"),
        }
        for label, queries in cases.items():
            for query in queries:
                with self.subTest(query=query):
                    self.assertEqual(set(expand_mvp_visit_purpose(query, **self.purpose_settings)), {label})

    def test_spacing_variants_still_require_word_boundaries(self):
        for query in ("아침식사권 문의", "비혼자먹기권을 찾아줘"):
            with self.subTest(query=query):
                self.assertEqual(expand_mvp_visit_purpose(query, **self.purpose_settings), {})

    def test_meal_context_allows_other_search_conditions(self):
        cases = (
            ("혼자 만 원 이하로 돈가스 먹을 곳", {"혼밥"}),
            ("혼자 홍대에서 파스타 먹을 곳", {"혼밥"}),
            ("부모님 모시고 2만 원대 한식 먹을 곳", {"가족 식사"}),
            ("친구들이랑 홍대에서 저녁 먹을 곳", {"친구 모임", "저녁 식사"}),
            ("혼자 조용한 곳에서 점심 먹을 곳", {"혼밥", "점심 식사"}),
            ("혼자 1.5만 원 이하로 라멘 먹을 곳", {"혼밥"}),
        )
        for query, expected in cases:
            with self.subTest(query=query):
                self.assertEqual(set(expand_mvp_visit_purpose(query, **self.purpose_settings)), expected)

    def test_meal_context_stops_at_another_request_or_activity(self):
        cases = (
            ("혼자 공부할 곳. 친구와 밥 먹을 곳", {"친구 모임", "공부·업무"}),
            ("혼자 갈 카페와 가족이 식사할 식당", {"가족 식사"}),
            ("혼자 기다릴게. 친구들이 밥 먹을 곳", {"친구 모임"}),
            ("혼자 기다릴게\n밥 먹을 곳", set()),
            ("혼자 그리고 밥 먹을 곳", set()),
        )
        for query, expected in cases:
            with self.subTest(query=query):
                self.assertEqual(set(expand_mvp_visit_purpose(query, **self.purpose_settings)), expected)

    def test_shared_analyzer_keeps_legacy_meal_context_behavior(self):
        query = "혼자 만 원 이하로 돈가스 먹을 곳"
        self.assertEqual(analyze_purposes(query, **self.purpose_settings).tags, [])
        self.assertEqual(
            expand_mvp_visit_purpose(query, **self.purpose_settings),
            {"혼밥": ["혼밥", "혼자 먹", "혼자 식사"]},
        )

    def test_exclusion_applies_only_to_its_purpose_mention(self):
        cases = (
            ("회식할 곳 말고 데이트할 곳", {"데이트": _DATE_TERMS}),
            ("회식 빼고 데이트할 곳", {"데이트": _DATE_TERMS}),
            ("회식 제외하고 데이트할 곳", {"데이트": _DATE_TERMS}),
            ("회식이 아니고 데이트할 곳", {"데이트": _DATE_TERMS}),
            ("친구들이랑 가는 건 싫어", {}),
            ("혼자 먹기 싫어서 가족과 갈 곳", {"가족 식사": [
                "가족 식사", "가족끼리", "가족과", "부모님과", "아이와", "가족 모임", "가족 외식", "부모님 모시고",
            ]}),
            ("빨리 먹고 싶지 않아", {}),
            ("회식은 싫지만 데이트는 좋아", {"데이트": _DATE_TERMS}),
            ("회식이 싫지 않아", {"회식": _TEAM_DINNER_TERMS}),
            ("데이트는 좋지만 회식은 싫어", {"데이트": _DATE_TERMS}),
            ("회식할 자리는 원하지 않아", {}),
            ("회식 말고 데이트. 그런데 내일 회식할 곳도 필요해", {
                "데이트": _DATE_TERMS, "회식": _TEAM_DINNER_TERMS,
            }),
            ("회식 말고도 데이트할 곳", {"데이트": _DATE_TERMS, "회식": _TEAM_DINNER_TERMS}),
        )
        for query, expected in cases:
            with self.subTest(query=query):
                self.assertEqual(expand_mvp_visit_purpose(query, **self.purpose_settings), expected)

    def test_overlapping_mentions_use_the_more_specific_purpose(self):
        cases = (
            ("학교 친구들이랑 밥 먹을 곳", {"친구 모임"}),
            ("학원 친구들이랑 밥 먹을 곳", {"교육 동료 모임"}),
            ("부트캠프 동기들이랑 식사할 곳", {"교육 동료 모임"}),
            ("여자친구랑 식사할 곳", {"데이트"}),
            ("남자친구랑 식사할 곳", {"데이트"}),
            ("혼자 맥주 마실 곳", {"혼술"}),
            ("팀원들이랑 회의할 곳", {"팀 프로젝트·회의"}),
            ("아침 겸 점심 먹을 곳", {"브런치"}),
            ("친구랑 이야기할 곳", {"친구 모임", "대화"}),
            ("학원 친구들이랑 가는 건 싫어. 동네 친구랑 밥 먹을 곳", {"친구 모임"}),
            ("혼자 맥주 마실 곳 말고 친구들과 술 마실 곳", {"친구 모임", "술자리"}),
        )
        for query, expected in cases:
            with self.subTest(query=query):
                self.assertEqual(set(expand_mvp_visit_purpose(query, **self.purpose_settings)), expected)

    def test_distinct_companions_and_activities_keep_their_purposes(self):
        cases = (
            ("혼술할 곳이랑 친구들과 술 마실 곳", {"혼술", "친구 모임", "술자리"}),
            ("친구랑 이야기하면서 공부할 곳", {"친구 모임", "대화", "공부·업무"}),
            ("데이트하고 기념일도 챙길 곳", {"데이트", "기념일"}),
            ("혼자 점심 먹고 저녁에는 가족과 식사할 곳", {"혼밥", "점심 식사", "가족 식사", "저녁 식사"}),
            ("팀원들이랑 회의할 곳. 저녁에는 회식할 곳", {"팀 프로젝트·회의", "회식", "저녁 식사"}),
        )
        for query, expected in cases:
            with self.subTest(query=query):
                self.assertEqual(set(expand_mvp_visit_purpose(query, **self.purpose_settings)), expected)

    def test_shared_analyzer_keeps_legacy_negation_and_overlap_behavior(self):
        for query, expected in (
            ("회식할 곳 말고 데이트할 곳", ["데이트", "회식"]),
            ("학교 친구들이랑 밥 먹을 곳", ["친구 모임", "교육 동료 모임"]),
        ):
            with self.subTest(query=query):
                self.assertEqual(analyze_purposes(query, **self.purpose_settings).tags, expected)

    def test_group_size_uses_actual_people_and_the_lower_bound(self):
        group_meals = (
            "6명이서 밥 먹을 곳", "8명이 함께 식사할 곳", "10명이 모일 식당",
            "여섯 명이서 밥 먹을 곳", "열 명이서 식사할 곳", "십이 명이서 모일 곳",
            "6명쯤 밥 먹을 곳", "6명 정도 식사할 곳", "6~8명이서 식사할 곳",
            "6명 이상이서 밥 먹을 곳", "6명에서 8명이서 밥 먹을 곳", "5명 초과로 모일 식당",
        )
        other_numbers = (
            "5명이서 밥 먹을 곳", "3명이서 식사할 곳", "6명 예약 가능한 식당",
            "6인석 있는 식당", "6인분 주문할 곳", "6만 원 이하 식당", "6시에 식사할 곳",
            "5~7명이서 밥 먹을 곳", "최대 6명까지 예약 가능", "6명 수용 가능한 곳에서 밥 먹을 곳",
            "5명에서 7명이서 밥 먹을 곳", "6명 이하로 밥 먹을 곳", "6명이서 먼저 보고 3명이서 밥 먹을 곳",
        )
        for query in (*group_meals, *other_numbers):
            with self.subTest(query=query):
                result = expand_mvp_visit_purpose(query, **self.purpose_settings)
                self.assertEqual(set(result), {"단체 모임"} if query in group_meals else set())

    def test_meal_time_requires_an_unambiguous_time_and_meal_intent(self):
        cases = (
            ("오전 8시에 밥 먹을 곳", {"아침 식사"}), ("오전 11시에 식사할 곳", {"점심 식사"}),
            ("오후 1시에 밥 먹을 곳", {"점심 식사"}), ("오후 6시에 저녁 먹을 곳", {"저녁 식사"}),
            ("밤 10시에 밥 먹을 곳", {"야식"}), ("새벽 2시에 식사할 곳", {"야식"}),
            ("오후 4시에 밥 먹을 곳", set()), ("오후 4시에 점심 먹을 곳", {"점심 식사"}),
            ("아침 겸 점심 먹을 곳", {"브런치"}), ("7시에 밥 먹을 곳", set()),
            ("오후 7시에 밥 먹을 곳", {"저녁 식사"}), ("오전 7시에 밥 먹을 곳", {"아침 식사"}),
            ("18시에 밥 먹을 곳", {"저녁 식사"}), ("오후 6시에 예약 가능한 식당", set()),
            ("오후 8시 59분에 밥 먹을 곳", {"저녁 식사"}), ("오전 12시에 밥 먹을 곳", {"야식"}),
            ("오후 12시에 밥 먹을 곳", {"점심 식사"}), ("오후 8시 75분에 밥 먹을 곳", set()),
            ("저녁 6시에 예약 가능한 식당", set()), ("18시까지 영업하는 곳에서 밥 먹을 곳", set()),
            ("오전 8시에 공부할 카페에서 커피 마실 곳", {"공부·업무"}),
            ("밤 11시에 저녁 식사할 곳", {"저녁 식사"}),
            ("오전 8시에 밥 먹고 오후 6시에 저녁 먹을 곳", {"아침 식사", "저녁 식사"}),
            ("오후 6시에 밥 먹고 싶지 않아. 오전 8시에 밥 먹을 곳", {"아침 식사"}),
            ("오후 7시에 만나고 오후 8시에 밥 먹을 곳", {"저녁 식사"}),
            ("정오에 밥 먹을 곳", {"점심 식사"}),
            ("정오에 만나는데 밥 먹을 곳 있어?", set()),
            ("정오에 예약할 곳", set()),
            ("정오에 아침 식사할 곳", {"아침 식사"}),
        )
        for query, expected in cases:
            with self.subTest(query=query):
                self.assertEqual(set(expand_mvp_visit_purpose(query, **self.purpose_settings)), expected)

    def test_meal_time_boundaries(self):
        cases = (
            ("00:00", "야식"), ("04:59", "야식"), ("05:00", "아침 식사"), ("10:59", "아침 식사"),
            ("11:00", "점심 식사"), ("14:59", "점심 식사"), ("15:00", None), ("16:59", None),
            ("17:00", "저녁 식사"), ("20:59", "저녁 식사"), ("21:00", "야식"), ("23:59", "야식"),
        )
        for time, label in cases:
            with self.subTest(time=time):
                result = expand_mvp_visit_purpose(f"{time}에 밥 먹을 곳", **self.purpose_settings)
                self.assertEqual(set(result), {label} if label else set())

    def test_relationship_mentions_need_a_clear_purpose(self):
        cases = (
            ("오빠랑 밥 먹을 곳", set()), ("남자친구랑 밥 먹을 곳", {"데이트"}),
            ("여자친구랑 밥 먹을 곳", {"데이트"}), ("동기들이랑 식사할 곳", set()),
            ("부트캠프 동기들이랑 식사할 곳", {"교육 동료 모임"}),
            ("학원 친구들이랑 밥 먹을 곳", {"교육 동료 모임"}),
            ("학교 친구들이랑 밥 먹을 곳", {"친구 모임"}),
            ("상사와 식사할 곳", set()), ("처음 만나는 사람이랑 식사할 곳", set()),
            ("생일 기념으로 식사할 곳", {"기념일"}), ("오빠랑 가족 외식할 곳", {"가족 식사"}),
            ("상사와 접대할 곳", {"접대"}),
        )
        for query, expected in cases:
            with self.subTest(query=query):
                self.assertEqual(set(expand_mvp_visit_purpose(query, **self.purpose_settings)), expected)

    def test_meals_drinks_and_other_activities_keep_their_own_purposes(self):
        cases = (
            ("혼자 밥 먹을 곳", {"혼밥"}), ("혼자 맥주 마실 곳", {"혼술"}),
            ("혼자 홍대에서 맥주 마실 곳", {"혼술"}), ("혼자 홍대에서 커피 마실 곳", set()),
            ("혼자 공부할 카페", {"공부·업무"}), ("친구랑 수다 떨 카페", {"친구 모임", "대화"}),
            ("팀원들이랑 회의할 카페", {"팀 프로젝트·회의"}), ("노트북으로 작업할 카페", {"공부·업무"}),
            ("혼자 쉬어갈 카페", {"휴식"}), ("친구랑 밥 먹고 이야기할 곳", {"친구 모임", "대화"}),
            ("혼자 밥 먹고 공부할 곳", {"혼밥", "공부·업무"}),
        )
        for query, expected in cases:
            with self.subTest(query=query):
                self.assertEqual(set(expand_mvp_visit_purpose(query, **self.purpose_settings)), expected)

    def test_meal_pace_uses_explicit_eating_or_service_context(self):
        cases = (
            ("빨리 먹고 갈 곳", {"빠른 식사"}), ("후딱 밥 먹을 곳", {"빠른 식사"}),
            ("시간이 없어서 간단히 먹을 곳", {"빠른 식사"}), ("음식이 빨리 나오는 식당", {"빠른 식사"}),
            ("천천히 식사할 곳", {"여유로운 식사"}), ("여유롭게 밥 먹을 곳", {"여유로운 식사"}),
            ("느긋하게 식사할 곳", {"여유로운 식사"}), ("오래 앉아 있어도 되는 식당", set()),
            ("오래 기다려야 하는 식당", set()), ("빨리 먹고 싶지 않아", set()), ("천천히 먹고 싶지 않아", set()),
            ("시간이 촉박해서 공부할 카페", {"공부·업무"}), ("편하게 먹을 곳", set()),
            ("빨리 먹고 갈 곳. 그리고 천천히 식사할 곳", {"빠른 식사", "여유로운 식사"}),
        )
        for query, expected in cases:
            with self.subTest(query=query):
                self.assertEqual(set(expand_mvp_visit_purpose(query, **self.purpose_settings)), expected)

    def test_shared_analyzer_does_not_use_situational_purpose_rules(self):
        for query, expected in (
            ("6명이서 밥 먹을 곳", []), ("오전 8시에 밥 먹을 곳", []), ("오빠랑 밥 먹을 곳", ["가족 식사"]),
        ):
            with self.subTest(query=query):
                self.assertEqual(analyze_purposes(query, **self.purpose_settings).tags, expected)


    def test_occasion_inflection_does_not_force_unmentioned_purposes(self):
        for query, expected in (
            ("부모님 생신이라 가족끼리 밥 먹으려 해", {"기념일", "가족 식사"}),
            ("부모님 생일이라서 가족끼리 밥 먹으려 해", {"기념일", "가족 식사"}),
            ("오늘 첫 소개팅인데 조용한 곳을 찾고 있어", {"소개팅"}),
            ("생신 자리는 필요 없고 저녁 식사할 곳", {"저녁 식사"}),
            ("기념일은 아니지만 점심 먹을 곳", {"점심 식사"}),
        ):
            with self.subTest(query=query):
                self.assertEqual(set(expand_mvp_visit_purpose(query, **self.purpose_settings)), expected)

    def test_relationship_and_solitude_need_a_visit_activity(self):
        for query, expected in (
            ("동창들하고 저녁에 수다 떨 곳", {"친구 모임", "대화", "저녁 식사"}),
            ("동창 얘기는 나중에 하고 혼자 갈 카페", set()),
            ("친구 얘기를 하다가 혼자 쉬러 갈 곳", {"휴식"}),
            ("사촌들이 모여서 점심 먹으려는 곳", {"가족 식사", "점심 식사"}),
            ("사촌 근황을 찾아보다가 혼자 책 볼 카페", set()),
            ("혼자 들러서 한 끼를 해결하고 싶어", {"혼밥"}),
            ("혼자 카페에 갈 거야", set()),
            ("혼자 방문하지만 식사는 안 해", set()),
        ):
            with self.subTest(query=query):
                self.assertEqual(set(expand_mvp_visit_purpose(query, **self.purpose_settings)), expected)

    def test_group_headcount_and_activity_scope(self):
        for query, expected in (
            ("다섯 분을 모실 저녁 식당", {"저녁 식사"}),
            ("여섯 분을 모실 저녁 식당", {"단체 모임", "저녁 식사"}),
            ("동창 여섯 명이 같이 이야기할 곳", {"친구 모임", "단체 모임", "대화"}),
            ("여섯 분 후에 같이 밥 먹을 곳", set()),
            ("최대 여섯 분까지 예약 가능한 식당", set()),
            ("여섯 분 참석할 수 있는 카페", set()),
            ("여섯 명이 식사할 곳 말고 데이트할 곳", {"데이트"}),
        ):
            with self.subTest(query=query):
                self.assertEqual(set(expand_mvp_visit_purpose(query, **self.purpose_settings)), expected)

    def test_completed_or_negated_activity_does_not_remove_another_purpose(self):
        for query, expected in (
            ("회의를 마치고 직장 동료랑 회식할 곳", {"회식"}),
            ("직장 동료랑 실제로 회의할 카페", {"팀 프로젝트·회의"}),
            ("운동을 마치고 혼자 한 끼 해결하려고 해", {"혼밥"}),
            ("행사가 끝나고 뒤풀이할 식당", {"뒤풀이"}),
            ("친구 6명과 저녁 먹으려 해. 회식은 아니야", {"친구 모임", "단체 모임", "저녁 식사"}),
            ("회의는 안 할래. 친한 친구랑 디저트 먹을 곳", {"친구 모임", "간식·디저트"}),
            ("회식할 계획은 없고 혼자 밥 먹을 곳", {"혼밥"}),
            ("친구랑 말고 혼자 김밥 먹을 곳", {"혼밥"}),
        ):
            with self.subTest(query=query):
                self.assertEqual(set(expand_mvp_visit_purpose(query, **self.purpose_settings)), expected)

    def test_reported_third_party_and_background_events_are_not_current_purposes(self):
        cases = (
            ("친구가 회식 갔다는데 나는 카페에서 일하려고", {"공부·업무"}),
            ("친구가 데이트 갔다고 해서 혼자 점심 먹을 곳을 찾아", {"혼밥", "점심 식사"}),
            ("친구 회식 끝나고 동료들과 실제 회식할 식당", {"회식"}),
            ("친구 생일이지만 오늘은 나 혼자 점심 먹을 곳", {"혼밥", "점심 식사"}),
            ("친구 생일 선물 사러 가는 길에 혼자 밥 먹을 곳", {"혼밥"}),
            ("친구 생일 축하 식사할 식당을 추천해 줘", {"기념일"}),
            ("회의 끝나고 동료들과 저녁 회식할 장소", {"회식", "저녁 식사"}),
            ("친구가 회식 간다는데 우리도 회식할 곳을 찾자", {"회식"}),
        )
        for query, expected in cases:
            with self.subTest(query=query):
                self.assertEqual(set(expand_mvp_visit_purpose(query, **self.purpose_settings)), expected)

    def test_target_place_controls_which_activity_is_returned(self):
        for query, expected in (
            ("가족과 저녁 먹고 나서 혼자 카페에서 과제할 거야. 카페 추천해 줘", {"공부·업무"}),
            ("친구랑 저녁 먹고 카페도 갈 곳 추천해 줘", {"친구 모임", "저녁 식사"}),
            ("친구랑 저녁 먹을 식당과 혼자 공부할 카페를 모두 추천해 줘", {"친구 모임", "저녁 식사", "공부·업무"}),
        ):
            with self.subTest(query=query):
                self.assertEqual(set(expand_mvp_visit_purpose(query, **self.purpose_settings)), expected)
