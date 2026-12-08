"""Run demo1207 with python -m app.main."""

import argparse
from pathlib import Path

from app.api.http import DemoServer
from app.core.config import PROJECT_ROOT, load_settings
from app.db.csv_data import load_search_data, missing_csv_files
from app.services.search import SearchService


def main() -> None:
    parser = argparse.ArgumentParser(description="신촌 한 끼 맛집 검색 웹 데모")
    parser.add_argument("--data", type=Path, default=PROJECT_ROOT / "data")
    parser.add_argument("--port", type=int, default=8014)
    args = parser.parse_args()
    missing = missing_csv_files(args.data)
    if missing:
        parser.error(f"{args.data}에서 필요한 CSV를 찾지 못했습니다. {', '.join(missing)}")
    service = SearchService(load_search_data(args.data), load_settings())
    with DemoServer(args.port, service) as server:
        print(f"http://127.0.0.1:{server.server_port}", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()
