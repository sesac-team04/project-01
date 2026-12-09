"""Tests for attribute-level sentiment extraction."""

import unittest

from app.rag.query.dictionaries import (
    load_query_dictionaries,
    load_sentiment_attributes,
)

from app.rag.query.matching import normalize

from app.rag.query.sentiment import (
    analyze_attribute_sentiment,
)


class TestSentiment(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        """전체 테스트에서 사용할 감성 사전을 한 번만 읽는다."""

        cls.attributes = load_sentiment_attributes()

    def analyze(self, sentence):
        """문장을 분석하여 속성과 감성의 조합을 반환한다."""

        results = analyze_attribute_sentiment(
            sentence,
            self.attributes,
        )

        return [
            (item.attribute, item.sentiment)
            for item in results
        ]

    # --------------------------------------------------------
    # 4차 개선: 신규 감성 표현
    # --------------------------------------------------------

    def test_v4_new_expressions(self):

        cases = [
            ("너무 마싯어요.",
             [("맛", "positive")]),
            ("풍미가 일품이에요.",
             [("맛", "positive")]),
            ("국물이 슴슴해요.",
             [("맛", "context_dependent")]),
            ("가성비 미침.",
             [("가격", "positive")]),
            ("가성비 짱이에요.",
             [("가격", "positive")]),
            ("가성비가 떨어져요.",
             [("가격", "negative")]),
            ("위생도 별로예요.",
             [("청결", "negative")]),
            ("서비스태도 엉망이에요.",
             [("서비스", "negative")]),
            ("인테리어도 짱예쁨.",
             [("분위기", "positive")]),
            ("자리도 널찍하네요.",
             [("공간", "context_dependent")]),
        ]

        self.check_cases(cases)

    # --------------------------------------------------------
    # 4차 개선: 잘못된 부분 일치 방지
    # --------------------------------------------------------

    def test_v4_false_matches(self):

        cases = [
            ("저는 맵찔이예요.", []),
            ("맵찔이 친구와 방문했어요.", []),
            ("딱딱 맞춰서 준비해요.", []),
            ("양이 적은 친구와 방문했어요.", []),
            ("2차로 방문해서 배불렀어요.", []),
            ("빵이 딱딱해요.",
             [("식감", "context_dependent")]),
        ]

        self.check_cases(cases)

    # --------------------------------------------------------
    # 4차 개선: 평가 대상 및 속성 구분
    # --------------------------------------------------------

    def test_v4_attribute_resolution(self):

        cases = [
            ("국물이 아주 시원해요.",
             [("맛", "context_dependent")]),
            ("육수가 정말 시원해요.",
             [("맛", "context_dependent")]),
            ("튀김이 바삭해요.",
             [("식감", "context_dependent")]),
            ("튀김이 눅눅해요.",
             [("식감", "context_dependent")]),
            ("바람이 너무 차가워요.", []),
            ("마음이 따뜻해요.", []),
            ("빵 냄새가 나요.", []),
            ("매장에서 냄새가 나요.",
             [("청결", "context_dependent")]),
            ("고기도 잡내 없이 깔끔해요.",
             [("신선도", "positive"),
              ("맛", "context_dependent")]),
            ("공간이 여유롭게 구성되어 있어 답답하지 않아요.",
             [("공간", "positive"),
              ("공간", "context_dependent")]),
        ]

        self.check_cases(cases)

    # --------------------------------------------------------
    # 4차 개선: 복합 부정 표현
    # --------------------------------------------------------

    def test_v4_complex_negation(self):

        cases = [
            ("맛있지도 맛없지도 않아요.",
             [("맛", "context_dependent")]),
            ("맛없지도 맛있지도 않아요.",
             [("맛", "context_dependent")]),
            ("엄청 맛있지도 엄청 맛없지도 않아요.",
             [("맛", "context_dependent")]),
            ("양이 너무 적지도 많지도 않아요.",
             [("양", "context_dependent")]),
            ("양이 많지도 적지도 않아요.",
             [("양", "context_dependent")]),
            ("신선하지 않은 것도 아니에요.",
             [("신선도", "context_dependent")]),
        ]

        self.check_cases(cases)

    # --------------------------------------------------------
    # 4차 개선: 가정과 실제 경험 구분
    # --------------------------------------------------------

    def test_v4_hypothetical_and_actual(self):

        cases = [
            ("웨이팅이 길게 생길 것 같아요.", []),
            ("맛없거나 비위생적이면 방문하지 않아요.", []),
            ("양이 부족할 경우 추가하세요.", []),
            ("바로 입장할 수 있어 좋았어요.",
             [("대기", "positive")]),
            ("바로 입장할수 있어서 만족했어요.",
             [("대기", "positive")]),
            ("웨이팅이 길었어요.",
             [("대기", "negative")]),
        ]

        self.check_cases(cases)

    # --------------------------------------------------------
    # 4차 개선: 다른 음식점 평가 구분
    # --------------------------------------------------------

    def test_v4_other_restaurant(self):

        cases = [
            ("다른 가게는 맛없는데 여기는 맛있어요.",
             [("맛", "positive")]),
            ("다른 곳은 불친절하지만 여기는 친절해요.",
             [("서비스", "positive")]),
            ("다른 매장은 양이 부족한데 여기는 푸짐해요.",
             [("양", "positive")]),
            ("다른 가게보다 맛있어요.",
             [("맛", "context_dependent")]),
        ]

        self.check_cases(cases)

    # --------------------------------------------------------
    # 3차 개선: 잘못된 부분 일치 방지
    # --------------------------------------------------------

    def test_v3_false_matches(self):

        cases = [
            ("시간이 안 맞아서 방문하지 못했어요.", []),
            ("시간이안맞아서 못 갔어요.", []),
            ("주차가 가능해요.", []),
            ("보리차가 나왔어요.", []),
            ("헛개차가 나왔어요.", []),
            ("대기실이 있어요.", []),
            ("다대기를 넣었어요.", []),
            ("가슴이 답답해요.", []),
            ("입맛이 정말 없었어요.", []),
            ("양도 너무 적절해요.",
             [("양", "positive")]),
        ]

        self.check_cases(cases)

    # --------------------------------------------------------
    # 3차 개선: 조사, 강조 표현 및 띄어쓰기
    # --------------------------------------------------------

    def test_v3_flexible_expressions(self):

        cases = [
            ("가성비가 정말 좋아요.",
             [("가격", "positive")]),
            ("가성비도 굉장히 좋아요.",
             [("가격", "positive")]),
            ("가성비너무좋아요.",
             [("가격", "positive")]),
            ("가성비도 최고예요.",
             [("가격", "positive")]),
            ("가성비 제로예요.",
             [("가격", "negative")]),
            ("가격도 굉장히 착해요.",
             [("가격", "positive")]),
            ("식감이 정말 예술이에요.",
             [("식감", "positive")]),
            ("맛이있어요.",
             [("맛", "positive")]),
            ("웨이팅도 없었어요.",
             [("대기", "positive")]),
            ("웨이팅은 길었어요.",
             [("대기", "negative")]),
        ]

        self.check_cases(cases)

    # --------------------------------------------------------
    # 3차 개선: 평가 대상에 따른 속성 구분
    # --------------------------------------------------------

    def test_v3_attribute_resolution(self):

        cases = [
            ("음식도 깔끔해요.",
             [("맛", "context_dependent")]),
            ("나베는 적당히 깔끔해요.",
             [("맛", "context_dependent")]),
            ("국물이 정말 깔끔해요.",
             [("맛", "context_dependent")]),
            ("인테리어가 깔끔해요.",
             [("분위기", "context_dependent")]),
            ("인테리어도 엄청 깔끔해요.",
             [("분위기", "context_dependent")]),
            ("컵에 기름기가 있어요.",
             [("청결", "context_dependent")]),
            ("하수구 냄새가 나요.",
             [("청결", "context_dependent")]),
            ("직원에게서 담배 냄새가 나요.",
             [("서비스", "context_dependent")]),
            ("들어오자마자 시원해요.",
             [("분위기", "context_dependent")]),
            ("공간도 넓어요.",
             [("공간", "context_dependent")]),
        ]

        self.check_cases(cases)

    # --------------------------------------------------------
    # 3차 개선: 복합 부정 표현
    # --------------------------------------------------------

    def test_v3_complex_negation(self):

        cases = [
            ("잡내도 안 나요.",
             [("신선도", "positive")]),
            ("비린내가 전혀 안 나요.",
             [("신선도", "positive")]),
            ("잡내가 하나도 나지 않아요.",
             [("신선도", "positive")]),
            ("이상한 냄새 일도 없어요.",
             [("신선도", "positive")]),
            ("테이블도 끈적임 없이 깨끗해요.",
             [("청결", "positive"),
              ("청결", "context_dependent")]),
            ("테이블도 끈적거리지 않아요.",
             [("청결", "positive")]),
            ("불친절까지는 아니에요.",
             [("서비스", "context_dependent")]),
            ("신선하지 않은 것도 아니에요.",
             [("신선도", "context_dependent")]),
        ]

        self.check_cases(cases)

    # --------------------------------------------------------
    # 3차 개선: 실제 경험과 가정 구분
    # --------------------------------------------------------

    def test_v3_actual_experience(self):

        cases = [
            ("바로 입장할 수 있었습니다.",
             [("대기", "positive")]),
            ("바로 입장할수 있었어요.",
             [("대기", "positive")]),
            ("양이 부족할 수도 있어요.", []),
            ("대기 시간이 길 경우에는 기다리세요.", []),
            ("웨이팅이 길 것 같아요.", []),
            ("한참 기다려야 했을듯요.", []),
        ]

        self.check_cases(cases)

    # --------------------------------------------------------
    # 3차 개선: 비교 표현의 영향 범위
    # --------------------------------------------------------

    def test_v3_comparison_scope(self):

        cases = [
            ("다른 가게보다 맛있어요.",
             [("맛", "context_dependent")]),
            ("생각보다 훨씬 맛있어요.",
             [("맛", "positive")]),
            ("다른 가게보다 맛있고 직원도 친절해요.",
             [("맛", "context_dependent"),
              ("서비스", "positive")]),
            ("다른 가게보다 맛있고 양도 푸짐해요.",
             [("맛", "context_dependent"),
              ("양", "positive")]),
        ]

        self.check_cases(cases)

    def check_cases(self, cases):
        """여러 예문을 각각 분석하고 기대 결과와 비교한다."""

        for sentence, expected in cases:

            with self.subTest(sentence=sentence):

                actual = self.analyze(sentence)

                # 결과의 순서와 관계없이 내용과 개수를 비교한다.
                # 불필요한 결과가 추가되어도 실패로 처리한다.
                self.assertCountEqual(
                    actual,
                    expected,
                )

    # --------------------------------------------------------
    # 1. 감성 사전 구조 검증
    # --------------------------------------------------------

    def test_dictionary_structure(self):

        expected = {
            "맛", "양", "가격", "식감",
            "신선도", "온도", "조리 상태",
            "서비스", "분위기", "청결",
            "대기", "공간",
        }

        self.assertEqual(
            set(self.attributes),
            expected,
        )

        for attribute, rule in self.attributes.items():

            with self.subTest(attribute=attribute):

                self.assertIn(
                    rule["target"],
                    ("menu", "place", "both"),
                )

                for field in (
                    "attribute_terms",
                    "positive_terms",
                    "negative_terms",
                    "context_terms",
                ):

                    self.assertIsInstance(
                        rule[field],
                        list,
                    )

                    self.assertTrue(
                        all(
                            isinstance(term, str)
                            and term.strip()
                            for term in rule[field]
                        )
                    )

    def test_dictionary_conflicts(self):

        for attribute, rule in self.attributes.items():

            with self.subTest(attribute=attribute):

                positive = set(rule["positive_terms"])
                negative = set(rule["negative_terms"])
                context = set(rule["context_terms"])

                self.assertFalse(positive & negative)
                self.assertFalse(positive & context)
                self.assertFalse(negative & context)

    # --------------------------------------------------------
    # 2. 기본 긍정 표현: 12개
    # --------------------------------------------------------

    def test_positive_sentiment(self):

        cases = [
            ("돈가스가 맛있어요.",
             [("맛", "positive")]),

            ("진짜 존맛이에요.",
             [("맛", "positive")]),

            ("양이 푸짐해요.",
             [("양", "positive")]),

            ("양이 넉넉해서 좋았어요.",
             [("양", "positive")]),

            ("가격이 합리적이에요.",
             [("가격", "positive")]),

            ("식감이 좋아요.",
             [("식감", "positive")]),

            ("재료가 신선해요.",
             [("신선도", "positive")]),

            ("고기가 잘 익었어요.",
             [("조리 상태", "positive")]),

            ("직원이 친절해요.",
             [("서비스", "positive")]),

            ("분위기가 좋아요.",
             [("분위기", "positive")]),

            ("매장이 깨끗해요.",
             [("청결", "positive")]),

            ("웨이팅이 없었어요.",
             [("대기", "positive")]),
        ]

        self.check_cases(cases)

    # --------------------------------------------------------
    # 3. 기본 부정 표현: 12개
    # --------------------------------------------------------

    def test_negative_sentiment(self):

        cases = [
            ("음식이 맛없어요.",
             [("맛", "negative")]),

            ("국물 맛이 별로예요.",
             [("맛", "negative")]),

            ("양이 부족해요.",
             [("양", "negative")]),

            ("가성비가 떨어지네요.",
             [("가격", "negative")]),

            ("식감이 별로예요.",
             [("식감", "negative")]),

            ("재료가 상했어요.",
             [("신선도", "negative")]),

            ("고기가 타버렸어요.",
             [("조리 상태", "negative")]),

            ("직원이 불친절해요.",
             [("서비스", "negative")]),

            ("분위기가 아쉽네요.",
             [("분위기", "negative")]),

            ("매장이 지저분해요.",
             [("청결", "negative")]),

            ("웨이팅이 길어요.",
             [("대기", "negative")]),

            ("의자가 불편해요.",
             [("공간", "negative")]),
        ]

        self.check_cases(cases)

    # --------------------------------------------------------
    # 4. 문맥 의존 표현: 12개
    # --------------------------------------------------------

    def test_context_dependent(self):

        cases = [
            ("국물이 매콤해요.",
             [("맛", "context_dependent")]),

            ("소스가 달달해요.",
             [("맛", "context_dependent")]),

            ("양이 많아요.",
             [("양", "context_dependent")]),

            ("가격이 비싸요.",
             [("가격", "context_dependent")]),

            ("면이 쫄깃해요.",
             [("식감", "context_dependent")]),

            ("고기에서 잡내가 나요.",
             [("신선도", "context_dependent")]),

            ("냉면이 차가워요.",
             [("온도", "context_dependent")]),

            ("국물이 미지근해요.",
             [("온도", "context_dependent")]),

            ("고기가 덜 익었어요.",
             [("조리 상태", "context_dependent")]),

            ("매장이 조용해요.",
             [("분위기", "context_dependent")]),

            ("깔끔해요.",
             [("청결", "context_dependent")]),

            ("매장이 좁아요.",
             [("공간", "context_dependent")]),
        ]

        self.check_cases(cases)

    # --------------------------------------------------------
    # 5. 부정 표현: 15개
    # --------------------------------------------------------

    def test_negation(self):

        cases = [
            ("안 맛있어요.",
             [("맛", "negative")]),

            ("안맛있어요.",
             [("맛", "negative")]),

            ("맛있지 않아요.",
             [("맛", "negative")]),

            ("맛있지않아요.",
             [("맛", "negative")]),

            ("맛있지는 않아요.",
             [("맛", "negative")]),

            ("안 친절해요.",
             [("서비스", "negative")]),

            ("안친절해요.",
             [("서비스", "negative")]),

            ("친절하지 않아요.",
             [("서비스", "negative")]),

            ("친절하지않아요.",
             [("서비스", "negative")]),

            ("신선하지 않아요.",
             [("신선도", "negative")]),

            ("안 신선해요.",
             [("신선도", "negative")]),

            ("맛없지는 않아요.",
             [("맛", "context_dependent")]),

            ("불친절하지는 않아요.",
             [("서비스", "context_dependent")]),

            ("안 맛있지 않아요.",
             [("맛", "context_dependent")]),

            ("시끄럽지않아요.",
             [("분위기", "context_dependent")]),
        ]

        self.check_cases(cases)

    # --------------------------------------------------------
    # 6. 복합 평가: 6개
    # --------------------------------------------------------

    def test_multiple_attributes(self):

        cases = [
            (
                "맛있지만 양이 부족해요.",
                [
                    ("맛", "positive"),
                    ("양", "negative"),
                ],
            ),
            (
                "음식은 맛없지만 직원은 친절해요.",
                [
                    ("맛", "negative"),
                    ("서비스", "positive"),
                ],
            ),
            (
                "양이 푸짐하지만 가격은 비싸요.",
                [
                    ("양", "positive"),
                    ("가격", "context_dependent"),
                ],
            ),
            (
                "매장이 깨끗하고 분위기가 좋아요.",
                [
                    ("청결", "positive"),
                    ("분위기", "positive"),
                ],
            ),
            (
                "음식이 맛있고 재료가 신선하지만 "
                "웨이팅이 길어요.",
                [
                    ("맛", "positive"),
                    ("신선도", "positive"),
                    ("대기", "negative"),
                ],
            ),
            (
                "돈가스는 맛있지만 우동은 맛없어요.",
                [
                    ("맛", "positive"),
                    ("맛", "negative"),
                ],
            ),
        ]

        self.check_cases(cases)

    # --------------------------------------------------------
    # 7. 표현 중복 및 충돌: 8개
    # --------------------------------------------------------

    def test_expression_conflicts(self):

        cases = [
            ("불친절해요.",
             [("서비스", "negative")]),

            ("비위생적이에요.",
             [("청결", "negative")]),

            ("가격이 부담 없어요.",
             [("가격", "positive")]),

            ("깔끔한 맛이에요.",
             [("맛", "context_dependent")]),

            ("매장이 깔끔해요.",
             [("청결", "positive")]),

            ("공간이 쾌적해요.",
             [("공간", "positive")]),

            ("잡내가 없어요.",
             [("신선도", "positive")]),

            ("음식이 너무 달라졌어요.",
             []),
        ]

        self.check_cases(cases)

    # --------------------------------------------------------
    # 8. 기대와 실제 경험: 6개
    # --------------------------------------------------------

    def test_expectation(self):

        cases = [
            ("맛있었으면 좋겠어요.",
             []),

            ("맛있기를 기대했어요.",
             []),

            ("맛있을 줄 알았어요.",
             []),

            ("조용한 분위기를 기대했어요.",
             []),

            ("맛있을 줄 몰랐어요.",
             [("맛", "positive")]),

            ("이렇게 맛있을 줄은 몰랐어요.",
             [("맛", "positive")]),
        ]

        self.check_cases(cases)

    # --------------------------------------------------------
    # 9. 비교 표현: 3개
    # --------------------------------------------------------

    def test_comparison(self):

        cases = [
            ("다른 곳보다 맛있지 않아요.",
             [("맛", "context_dependent")]),

            ("지난번보다 맛있어요.",
             [("맛", "context_dependent")]),

            ("다른 매장에 비해서 친절해요.",
             [("서비스", "context_dependent")]),
        ]

        self.check_cases(cases)

    # --------------------------------------------------------
    # 10. 예외 입력: 5개
    # --------------------------------------------------------

    def test_empty_and_neutral(self):

        cases = [
            ("", []),
            ("   ", []),
            ("오늘 방문했어요.", []),
            ("친구와 식사했어요.", []),
            ("룸이 없어요.", []),
        ]

        self.check_cases(cases)

    # --------------------------------------------------------
    # 11. 평가 대상 검증
    # --------------------------------------------------------

    def test_targets(self):

        cases = [
            ("맛있어요.", "menu"),
            ("친절해요.", "place"),
            ("가격이 합리적이에요.", "both"),
            ("매장이 깨끗해요.", "both"),
        ]

        for sentence, target in cases:

            with self.subTest(sentence=sentence):

                results = analyze_attribute_sentiment(
                    sentence,
                    self.attributes,
                )

                self.assertEqual(len(results), 1)
                self.assertEqual(results[0].target, target)

    # --------------------------------------------------------
    # 12. 근거 표현의 위치 검증
    # --------------------------------------------------------

    def test_evidence_positions(self):

        sentences = [
            "음식이 맛있지만 양이 부족해요.",
            "직원은 안 친절해요.",
            "음식이   맛있지 않아요.",
            "매장이 깨끗하고 분위기가 좋아요.",
        ]

        for sentence in sentences:

            with self.subTest(sentence=sentence):

                text = normalize(sentence)

                results = analyze_attribute_sentiment(
                    sentence,
                    self.attributes,
                )

                self.assertTrue(results)

                for item in results:

                    self.assertGreaterEqual(item.start, 0)
                    self.assertGreater(item.end, item.start)
                    self.assertLessEqual(item.end, len(text))

                    self.assertEqual(
                        text[item.start:item.end],
                        item.evidence,
                    )

    # --------------------------------------------------------
    # 13. 기존 검색 사전 보호
    # --------------------------------------------------------

    def test_existing_query_dictionary(self):

        settings = load_query_dictionaries()

        expected_keys = {
            "menu_aliases",
            "menu_groups",
            "purpose_terms",
            "direct_purpose_terms",
            "preference_terms",
            "facility_terms",
        }

        self.assertEqual(
            set(settings),
            expected_keys,
        )


    # --------------------------------------------------------
    # 14. 신규 감성 표현: 15개
    # --------------------------------------------------------

    def test_new_sentiment_expressions(self):

        cases = [
            ("개맛도리예요.",
             [("맛", "positive")]),

            ("진짜 JMT.",
             [("맛", "positive")]),

            ("맛은 있었어요.",
             [("맛", "positive")]),

            ("양많고 좋아요.",
             [("양", "context_dependent")]),

            ("건더기도 실하고 좋아요.",
             [("양", "positive")]),

            ("가격도 착해요.",
             [("가격", "positive")]),

            ("면발이 탱글탱글해요.",
             [("식감", "context_dependent")]),

            ("면발이 졸깃해요.",
             [("식감", "context_dependent")]),

            ("재료가 싱싱해요.",
             [("신선도", "positive")]),

            ("국물이 따끈해요.",
             [("온도", "context_dependent")]),

            ("국물이 밍밍해요.",
             [("맛", "context_dependent")]),

            ("조명도 은은해요.",
             [("분위기", "context_dependent")]),

            ("대기없이 입장했어요.",
             [("대기", "positive")]),

            ("매장이 협소해요.",
             [("공간", "context_dependent")]),

            ("매장이 넓어서 좋아요.",
             [("공간", "context_dependent")]),
        ]

        self.check_cases(cases)

    # --------------------------------------------------------
    # 15. 잘못된 단어 검출 방지: 8개
    # --------------------------------------------------------

    def test_false_matches(self):

        cases = [
            ("입맛이 없었어요.", []),

            ("입맛없을 때 방문했어요.", []),

            ("늘 느끼지만 좋은 곳이에요.", []),

            ("가는 길에 차가 막혔어요.", []),

            ("대기업 근처에 있어요.", []),

            ("음식은 맛있어요.",
             [("맛", "positive")]),

            ("간식은 맛있어요.",
             [("맛", "positive")]),

            ("식은 음식이 나왔어요.",
             [("온도", "context_dependent")]),
        ]

        self.check_cases(cases)

    # --------------------------------------------------------
    # 16. 단순 속성 식별 표현: 6개
    # --------------------------------------------------------

    def test_neutral_attribute_terms(self):

        cases = [
            ("사장님이 주문을 받았어요.", []),

            ("직원이 메뉴를 가져왔어요.", []),

            ("조명이 있어요.", []),

            ("테이블 간격을 확인했어요.", []),

            ("위생 상태를 확인했어요.", []),

            ("서비스 우거지국이 나왔어요.", []),
        ]

        self.check_cases(cases)

    # --------------------------------------------------------
    # 17. 복합 부정 및 강조 표현: 6개
    # --------------------------------------------------------

    def test_complex_negation(self):

        cases = [
            ("맛없는 메뉴가 없어요.",
             [("맛", "context_dependent")]),

            ("맛없는 음식이 하나도 없어요.",
             [("맛", "context_dependent")]),

            ("잡내가 전혀 없었어요.",
             [("신선도", "positive")]),

            ("잡내가 정말 하나도 없었어요.",
             [("신선도", "positive")]),

            ("비린내가 진짜 전혀 없었어요.",
             [("신선도", "positive")]),

            ("비린맛없이 먹었어요.",
             [("신선도", "positive")]),
        ]

        self.check_cases(cases)

    # --------------------------------------------------------
    # 18. 가정 및 예상 표현: 7개
    # --------------------------------------------------------

    def test_hypothetical_expressions(self):

        cases = [
            ("양이 부족할 듯 싶었어요.", []),

            ("양이 부족할듯 싶었어요.", []),

            ("양이 부족할 수도 있어요.", []),

            ("양이 부족하신 분들은 밥을 추가하세요.", []),

            ("양이 부족하면 밥을 추가하세요.", []),

            ("웨이팅 없으면 들어오세요.", []),

            ("다음에 웨이팅이 길어도 방문할게요.", []),
        ]

        self.check_cases(cases)

    # --------------------------------------------------------
    # 19. 평가 대상 및 속성 구분: 8개
    # --------------------------------------------------------

    def test_attribute_disambiguation(self):

        cases = [
            ("음식 맛이 깔끔해요.",
             [("맛", "context_dependent")]),

            ("깔끔한 육수예요.",
             [("맛", "context_dependent")]),

            ("매장이 깔끔해요.",
             [("청결", "positive")]),

            ("분위기가 따뜻해요.",
             [("분위기", "context_dependent")]),

            ("분위기가 따스해요.",
             [("분위기", "context_dependent")]),

            ("음식 온도가 따뜻해요.",
             [("온도", "context_dependent")]),

            ("테이블 간격이 답답하지 않아요.",
             [("공간", "context_dependent")]),

            ("직원 응대가 답답해요.",
             [("서비스", "context_dependent")]),
        ]

        self.check_cases(cases)

    # --------------------------------------------------------
    # 20. 반복 표현 및 중복 처리: 5개
    # --------------------------------------------------------

    def test_repeated_expressions(self):

        cases = [
            ("바삭바삭해요.",
             [("식감", "context_dependent")]),

            ("쫄깃쫄깃해요.",
             [("식감", "context_dependent")]),

            ("탱글탱글해요.",
             [("식감", "context_dependent")]),

            # 서로 다른 메뉴에 대한 평가는 유지한다.
            (
                "돈가스도 맛있고 우동도 맛있어요.",
                [
                    ("맛", "positive"),
                    ("맛", "positive"),
                ],
            ),

            (
                "튀김은 바삭하고 만두도 바삭해요.",
                [
                    ("식감", "context_dependent"),
                    ("식감", "context_dependent"),
                ],
            ),
        ]

        self.check_cases(cases)

    # --------------------------------------------------------
    # 21. 비교 및 실제 경험: 4개
    # --------------------------------------------------------

    def test_actual_comparison(self):

        cases = [
            ("생각보다 훨씬 맛있어요.",
             [("맛", "positive")]),

            ("예상보다 맛있어요.",
             [("맛", "positive")]),

            ("먹어보니 맛있어요.",
             [("맛", "positive")]),

            ("다른 가게보다 맛있어요.",
             [("맛", "context_dependent")]),
        ]

        self.check_cases(cases)

    # --------------------------------------------------------
    # 22. 개선된 근거 표현의 위치 검증: 5개
    # --------------------------------------------------------

    def test_improved_evidence_positions(self):

        sentences = [
            "맛없는 메뉴가 없어요.",
            "잡내가 정말 하나도 없어요.",
            "바삭바삭해요.",
            "양이많아요.",
            "테이블 간격이 답답하지 않아요.",
        ]

        for sentence in sentences:

            with self.subTest(sentence=sentence):

                text = normalize(sentence)

                results = analyze_attribute_sentiment(
                    sentence,
                    self.attributes,
                )

                self.assertTrue(results)

                for item in results:

                    self.assertGreaterEqual(item.start, 0)
                    self.assertGreater(item.end, item.start)
                    self.assertLessEqual(item.end, len(text))

                    self.assertEqual(
                        text[item.start:item.end],
                        item.evidence,
                    )

if __name__ == "__main__":
    unittest.main()