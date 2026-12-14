"""역할: 사전 학습된 KLUE 리뷰 모델로 배치 감성을 추론하고 확률 3개와 라벨을 반환한다.

RAG의 규칙 기반 감성 신호와 분리된 전체 리뷰 분류기다.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Iterable

MODEL_ID = "likeyellow/klue-review-star"
MAX_LENGTH = 256  # model card tokenizer example
LABELS = ("Negative", "Positive", "Neutral")  # model card anchors [1, 5, 3]


@dataclass
class SentimentClassifier:
    tokenizer: Any
    model: Any
    device: Any

    @classmethod
    def load(cls, model_id: str = MODEL_ID) -> "SentimentClassifier":
        import torch
        from transformers import AutoModelForSequenceClassification, AutoTokenizer

        device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        tokenizer = AutoTokenizer.from_pretrained(model_id)
        model = AutoModelForSequenceClassification.from_pretrained(model_id)
        config = model.config
        if int(config.num_labels) != 3:
            raise ValueError(f"Expected 3 model classes, got {config.num_labels}")
        # The card explicitly maps anchor order [1, 5, 3] to negative/positive/neutral.
        # Check semantic config labels when published; generic LABEL_n names carry no mapping.
        id2label = getattr(config, "id2label", {}) or {}
        meaningful = [str(id2label.get(i, id2label.get(str(i), ""))).lower() for i in range(3)]
        normalized = [label.replace("label_", "") for label in meaningful]
        if all(label in {"negative", "positive", "neutral"} for label in meaningful):
            if tuple(label.title() for label in meaningful) != LABELS:
                raise ValueError(f"Model config label order {meaningful} conflicts with model card {LABELS}")
        model.to(device)
        model.eval()
        return cls(tokenizer, model, device)

    def predict_batch(self, texts: Iterable[str]) -> list[dict[str, Any]]:
        import torch

        values = [str(text).strip() for text in texts]
        if not values:
            return []
        if any(not value for value in values):
            raise ValueError("Empty reviews must be filtered before inference")
        encoded = self.tokenizer(values, truncation=True, max_length=MAX_LENGTH,
                                 padding=True, return_tensors="pt")
        encoded = {key: value.to(self.device) for key, value in encoded.items()}
        with torch.inference_mode():
            probabilities = torch.softmax(self.model(**encoded).logits, dim=-1).cpu()
        if probabilities.shape != (len(values), 3):
            raise ValueError(f"Unexpected model output shape: {tuple(probabilities.shape)}")
        output = []
        for row in probabilities:
            probs = [float(x) for x in row]
            output.append({
                "sentiment_label": LABELS[max(range(3), key=probs.__getitem__)],
                "negative_probability": probs[0],
                "positive_probability": probs[1],
                "neutral_probability": probs[2],
            })
        return output


@lru_cache(maxsize=1)
def get_classifier() -> SentimentClassifier:
    """Load the single shared model once per process."""
    return SentimentClassifier.load()


def analyze_review(review: dict[str, Any], classifier: SentimentClassifier | None = None) -> dict[str, Any] | None:
    text = (review.get("review_text") or "").strip()
    if not text:
        return None
    result = (classifier or get_classifier()).predict_batch([text])[0]
    # Public record intentionally contains exactly the requested eight fields.
    return {key: review.get(key) for key in ("place_id", "place_name", "review_key", "review_text")} | result
