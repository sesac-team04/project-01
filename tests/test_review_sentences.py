"""리뷰 문장 분리 모듈(app/rag/sentences.py) 단위 테스트."""

import sys
import unittest
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from app.rag.sentences import split_review_sentences


class ReviewSentenceSplitTests(unittest.TestCase):
    def test_splits_multiple_sentences_with_exact_spans(self) -> None:
        text = "라멘 국물이 진하고 맛있어요. 다만 웨이팅이 좀 길어요!\n재방문 의사 있습니다?"
        rows = split_review_sentences(text, review_key="R1", place_id="P1")

        self.assertEqual(len(rows), 3)
        self.assertEqual([r.sentence_idx for r in rows], [1, 2, 3])
        self.assertEqual(
            [r.sentence_text for r in rows],
            [
                "라멘 국물이 진하고 맛있어요.",
                "다만 웨이팅이 좀 길어요!",
                "재방문 의사 있습니다?",
            ],
        )
        for row in rows:
            self.assertEqual(row.review_key, "R1")
            self.assertEqual(row.place_id, "P1")
            self.assertIsNotNone(row.char_start)
            self.assertIsNotNone(row.char_end)
            self.assertEqual(text[row.char_start : row.char_end], row.sentence_text)
            self.assertEqual(len(row.text_hash), 16)

    def test_preserves_decimal_numbers_without_splitting(self) -> None:
        text = "별점 4.5점 정도예요. 1.5인분처럼 양이 많아요."
        rows = split_review_sentences(text, review_key="R2", place_id="P2")

        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0].sentence_text, "별점 4.5점 정도예요.")
        self.assertEqual(rows[1].sentence_text, "1.5인분처럼 양이 많아요.")

    def test_filters_noise_only_chunks_and_keeps_short_meaningful_words(self) -> None:
        text = "굿\n.\nㅋㅋㅋ\n👍\n맛있어요.\n.."
        rows = split_review_sentences(text, review_key="R3", place_id="P3")

        self.assertEqual([r.sentence_text for r in rows], ["굿", "맛있어요."])
        self.assertEqual([r.sentence_idx for r in rows], [1, 2])

    def test_splits_on_emoji_tilde_or_jamo_after_sentence_ending(self) -> None:
        text = "미리 주문해두면 편리했습니다😆 라멘이라 빨리 나와요~~ 면이랑 국물도 좋아요ㅋㅋㅋ 재방문할게요"
        rows = split_review_sentences(text, review_key="R4", place_id="P4")

        self.assertEqual(
            [r.sentence_text for r in rows],
            [
                "미리 주문해두면 편리했습니다😆",
                "라멘이라 빨리 나와요~~",
                "면이랑 국물도 좋아요ㅋㅋㅋ",
                "재방문할게요",
            ],
        )
        for row in rows:
            self.assertEqual(text[row.char_start : row.char_end], row.sentence_text)

    def test_empty_or_whitespace_returns_empty_list(self) -> None:
        self.assertEqual(split_review_sentences("", review_key="R5", place_id="P5"), [])
        self.assertEqual(split_review_sentences("   \n\t ", review_key="R5", place_id="P5"), [])
        self.assertEqual(split_review_sentences(None, review_key="R5", place_id="P5"), [])


if __name__ == "__main__":
    unittest.main()
