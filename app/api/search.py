from fastapi import APIRouter, HTTPException, status

from app.api.dependencies import RetrievalServiceDep
from app.schemas.search import SearchRequest, SearchResponse

router = APIRouter(tags=["search"])


@router.post("/search", response_model=SearchResponse)
async def search(request: SearchRequest, retrieval_service: RetrievalServiceDep) -> SearchResponse:
    query = request.query.strip()
    if not query:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Query must not be empty.")

    # Gemini failures are translated to 502/503/504 by app/api/errors.py.
    results = await retrieval_service.search(query, top_k=request.top_k)
    return SearchResponse.model_validate({"query": query, "results": results})
