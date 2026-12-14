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


    def test_independent_price_evaluation(self):
        cases = (
            ("분식 예산 12,300원 이내", (None, 12300)),
            ("1만 5천 700원 이하였으면 하는 정식", (None, 15700)),
            ("오천 원 이상인 에스프레소", (5000, None)),
            ("칠천 원보다 저렴한 샌드위치", (None, 6999)),
            ("고로케는 8,500원이 채 안 되는 걸로", (None, 8499)),
            ("14,500원을 초과하는 오믈렛", (14501, None)),
            ("13,000원을 초과하지 않는 카레", (None, 13000)),
            ("치아바타에 최대 9천 원만 쓸래", (None, 9000)),
            ("와플에 쓸 돈은 6천 원 안쪽", (None, None)),
            ("수프 가격이 7천 원부터 1만 3천 원까지인 곳", (7000, 13000)),
            ("정식 예산은 1만~3만2천원", (10000, 32000)),
            ("포케 가격이 8천 원에서 1만 4천 원 사이의 선택지", (8000, 14000)),
            ("9천 원 이상이면서 1만 4천 원 이하인 덮밥", (9000, 14000)),
            ("6천 원 초과이고 12,000원 미만인 수프", (6001, 11999)),
            ("지불액 1,500.5원 초과, 1,502.2원 미만", (1501, 1502)),
            ("최소 8천 원, 최대 8천 원인 도시락", (8000, 8000)),
            ("8천 원 초과인데 8,001원 미만인 빵", (None, None)),
            ("빵값은 7천 원 이하 혹은 1만4천원 이상", (None, None)),
            ("수프는 7천 원 이하, 주스는 4천 원 이하", (None, None)),
            ("리조또는 1만3천원 이상, 라테는 6천원 이하", (None, None)),
            ("메뉴가 1만2천원대였으면 해", (None, None)),
            ("적당한 가격에 양 많은 덮밥", (None, None)),
            ("할인액 2천 원 이상인 도시락", (None, None)),
            ("배달료 3천 원 이하인 샐러드", (None, None)),
            ("둘이 합쳐 3만 원 이내로 먹을 곳", (None, None)),
            ("4명, 오후 8시, 250m 이내, 리뷰 80개 이상", (None, None)),
            ("리뷰 80개 이상이고 샐러드는 8,800원 이내", (None, 8800)),
            ("가격은 12,00원 이하", (None, None)),
            ("파니니는 8천 원 이하인 곳은 제외", (None, None)),
            ("브리오슈 가격은 1만2천원쯤", (None, None)),
        )
        for query, expected in cases:
            with self.subTest(query=query):
                self.assertEqual(extract_mvp_price_bounds(query), expected)

    def test_price_scope_and_failed_range_regressions(self):
        cases = (
            ("토스트는 4200원 이하, 오믈렛은 4200원 이하", (None, 4200)),
            ("두부덮밥은 7200원 이하, 차는 4900원 이내", (None, None)),
            ("예약번호 " + "1234567890" * 16 + "인 곳, 우동은 6300원 이내", (None, 6300)),
            ("콩국수는 4500원 이상, 7000원 이하", (4500, 7000)),
            ("6천 원 이내가 아닌 호박죽", (6001, None)),
            ("2,000.25원 미만인 크래커", (None, 2000)),
            ("배송비는 2500원 이하, 소바는 9300원이 넘지 않는 걸로", (None, 9300)),
            ("모밀 1만2천5백 원~1만7천 원 이하", (None, None)),
            ("육개장 32,00원부터 1만2천원까지", (None, None)),
            ("메밀국수 - 1만~2만원", (None, None)),
            ("가격은 7만 원대, 메뉴는 전골", (None, None)),
            ("최대 1만원대였으면", (None, None)),
            ("1만~2만원 정도 하는 샌드위치", (None, None)),
            ("7천 원 미만 또는 무료인 곳", (None, None)),
            ("5천 원 이내 혹은 1만 원 정도인 주먹밥", (None, None)),
            ("세 명이서 전체 식사 비용 5만 원 이하", (None, None)),
            ("최대 1만 원 할인되는 메뉴", (None, None)),
            ("배달료 3천 원 이하에 메뉴 1만원 이하", (None, 10000)),
            ("푸딩 6400원 이내는 빼고, 마들렌 5900원 이하", (None, 5900)),
            ("팥빙수 9400원 이내, 그런 곳은 제외", (None, None)),
        )
        for query, expected in cases:
            with self.subTest(query=query):
                self.assertEqual(extract_mvp_price_bounds(query), expected)
