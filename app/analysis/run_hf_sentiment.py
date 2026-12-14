"""역할: PostgreSQL의 미분석 리뷰를 재개 가능한 배치 감성 분석 작업으로 실행한다.

Examples:
  python -m app.analysis.run_hf_sentiment --limit 30 --batch-size 16
  python -m app.analysis.run_hf_sentiment --batch-size 32
"""

from __future__ import annotations

import argparse

from app.services.hf_sentiment_service import analyze_pending_reviews


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=None, help="Maximum pending reviews (use 20-30 for a pilot)")
    parser.add_argument("--batch-size", type=int, default=32)
    args = parser.parse_args()
    if args.batch_size < 1 or (args.limit is not None and args.limit < 1):
        parser.error("--batch-size and --limit must be positive")
    print(analyze_pending_reviews(limit=args.limit, batch_size=args.batch_size))


if __name__ == "__main__":
    main()
