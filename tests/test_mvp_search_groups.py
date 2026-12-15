"""MVP 상위 검색어 검증. 실제 등록명과 혼동하기 쉬운 비교용 메뉴를 함께 사용한다."""
import unittest

from app.rag.query.mvp import MvpQueryInterpreter


class SearchGroupTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = (
            "국내산 삼겹살", "목살(180g)", "국내산 돼지갈비", "닭목살", "돼지불고기",
            "와규갈비살", "차돌박이150g", "국내산 한우 꽃등심", "부채살 스테이크",
            "生연어 스테이크", "메로구이", "왕새우버터치즈구이", "매콤해물볶음우동",
            "삼겹김치찌개+갈치구이", "육회연어물회", "명동칼국수", "비빔밥", "우동국물",
            "아포가토", "닭갈비", "콩고기", "스테이크", "해물라면", "공기밥",
        )
        cls.mvp = MvpQueryInterpreter(cls.catalog)

    def menus(self, query):
        result = self.mvp.interpret_query(query)["filters"]["menus"]
        self.assertEqual(len(set(result)), len(result))
        self.assertTrue(set(result) <= set(self.catalog))
        return set(result)

    def test_meat_hierarchy(self):
        pork = self.menus("돼지고기 요리 추천해 줘.")
        beef = self.menus("소고기 먹을 만한 곳.")
        self.assertTrue({"국내산 삼겹살", "목살(180g)", "국내산 돼지갈비", "돼지불고기"} <= pork)
        self.assertTrue({"와규갈비살", "차돌박이150g", "국내산 한우 꽃등심", "부채살 스테이크"} <= beef)
        self.assertNotIn("닭목살", pork)
        self.assertTrue(beef.isdisjoint({"돼지불고기", "生연어 스테이크", "스테이크"}))
        meat = self.menus("고기 먹고 싶어.")
        self.assertTrue(pork | beef | {"닭갈비"} <= meat)
        self.assertTrue(meat.isdisjoint({"콩고기", "아포가토", "메로구이"}))
        self.assertEqual(beef, self.menus("쇠고기"))

    def test_specific_dishes(self):
        self.assertEqual(self.menus("삼겹살 먹고 싶어."), {"국내산 삼겹살"})
        self.assertEqual(self.menus("목살"), {"목살(180g)"})
        self.assertEqual(self.menus("돼지갈비"), {"국내산 돼지갈비"})

    def test_multiple_categories(self):
        seafood = self.menus("해산물 먹고 싶어.")
        noodles = self.menus("면 요리 추천해 줘.")
        self.assertTrue({"메로구이", "왕새우버터치즈구이", "生연어 스테이크"} <= seafood)
        self.assertTrue({"매콤해물볶음우동", "해물라면"} <= noodles & seafood)
        self.assertIn("명동칼국수", noodles - seafood)
        self.assertNotIn("우동국물", noodles)
        self.assertEqual(self.menus("밥 종류 먹고 싶어."), {"비빔밥"})
        self.assertEqual(self.menus("혼자 밥 먹을 곳"), set())

    def test_exclusions(self):
        self.assertEqual(self.menus("돼지고기는 싫고 소고기가 좋아."), self.menus("소고기"))
        for query in ("고기는 싫고 생선 요리를 먹고 싶어.", "고기는 안 먹고 생선", "고기 요리 말고 생선"):
            fish = self.menus(query)
            self.assertIn("메로구이", fish)
            self.assertTrue(fish.isdisjoint(self.menus("고기")))
            self.assertFalse({"삼겹김치찌개+갈치구이", "육회연어물회"} & fish)

    def test_contract(self):
        query = "혼밥 2만원 이하 면요리"
        result = self.mvp.interpret_query(query)
        self.assertEqual(result["raw_query"], query)
        self.assertIn("혼밥", result["purpose"])
        self.assertEqual(result["filters"]["price_max"], 20000)
        self.assertEqual(self.menus(query), self.menus("면류"))
