from fastapi import APIRouter, HTTPException, status

from app.api.dependencies import RAGServiceDep
from app.schemas.ask import AskRequest, AskResponse

router = APIRouter(tags=["ask"])


@router.post("/ask", response_model=AskResponse)
async def ask(request: AskRequest, rag_service: RAGServiceDep) -> AskResponse:
    question = request.question.strip()
    if not question:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Question must not be empty.")

    # Gemini failures are translated to 502/503/504 by app/api/errors.py.
    result = await rag_service.ask(question, top_k=request.top_k)
    return AskResponse.model_validate(result)
