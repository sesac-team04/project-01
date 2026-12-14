"""역할: 라벨 순서, 8개 필드, 빈 본문, 집계 분모와 정수 비율 보정을 검증한다."""

import unittest

from app.analysis.hf_sentiment import LABELS, analyze_review
from app.services.hf_sentiment_service import aggregate_place, largest_remainder


class FakeClassifier:
    def predict_batch(self, texts):
        return [{"sentiment_label": "Positive", "negative_probability": 0.01,
                 "positive_probability": 0.96, "neutral_probability": 0.03}
                for _ in texts]


class SentimentDesignTests(unittest.TestCase):
    def test_label_order_matches_model_card(self):
        self.assertEqual(LABELS, ("Negative", "Positive", "Neutral"))

    def test_single_result_has_exact_eight_fields(self):
        review = {"place_id": "p", "place_name": "식당", "review_key": "r", "review_text": "맛있어요"}
        result = analyze_review(review, FakeClassifier())
        self.assertEqual(set(result), {"place_id", "place_name", "review_key", "review_text",
                                      "sentiment_label", "negative_probability",
                                      "positive_probability", "neutral_probability"})

    def test_empty_review_is_skipped(self):
        self.assertIsNone(analyze_review({"review_text": "  "}, FakeClassifier()))

    def test_largest_remainder_example_and_zero(self):
        self.assertEqual(largest_remainder({"positive": 374, "neutral": 65, "negative": 31}),
                         {"positive": 79, "neutral": 14, "negative": 7})
        self.assertIsNone(largest_remainder({"positive": 0, "neutral": 0, "negative": 0}))

    def test_tied_remainders_have_stable_order(self):
        percentages = largest_remainder({"positive": 1, "neutral": 1, "negative": 1})
        self.assertEqual(percentages, {"positive": 34, "neutral": 33, "negative": 33})
        self.assertEqual(sum(percentages.values()), 100)

    def test_place_denominator_uses_completed_reviews(self):
        response = aggregate_place({"place_id": "p", "place_name": "식당", "total_review_count": 5,
                                    "analyzed_review_count": 3, "positive_count": 1, "neutral_count": 1,
                                    "negative_count": 1, "failed_review_count": 1, "empty_review_count": 1})
        self.assertEqual(response["total_review_count"], 5)
        self.assertEqual(response["positive_percentage"], 100 / 3)
        self.assertEqual(sum(response["display_percentages"].values()), 100)


if __name__ == "__main__":
    unittest.main()
