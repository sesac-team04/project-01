"""POST /api/v1/search 라우터.

- 요청 검증은 schemas/search.py, 처리는 services/search_service.py에 맡긴다.
"""


from fastapi import APIRouter
from app.schemas.search import SearchRequest, SearchResponse
from app.services.search_service import search_places

router = APIRouter(prefix="/api/v1")


@router.post("/search", response_model=SearchResponse)
def search(request: SearchRequest):
    return search_places(request.query)

