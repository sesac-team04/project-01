"""검색 요청 입력을 검증하는 API."""

from typing import Annotated

from fastapi import APIRouter
from pydantic import BaseModel, StringConstraints

router = APIRouter()


class SearchRequest(BaseModel):
    query: Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=5, max_length=200),
    ]


@router.post("/api/v1/search")
def search(request: SearchRequest) -> dict[str, str]:
    return {"query": request.query}
