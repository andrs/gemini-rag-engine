from typing import TypedDict

from app.services.llm_service import LLMService
from app.services.retrieval_service import RetrievalService
from app.services.vector_store import SearchResult

NO_CONTEXT_ANSWER = "There is not enough context to answer this question."

PROMPT_TEMPLATE = (
    "You are a helpful assistant that answers questions using only the provided context.\n\n"
    "Rules:\n"
    "- Use only the information in the context.\n"
    "- If the answer is not present in the context, say that you do not know.\n"
    "- Do not invent facts.\n"
    "- Mention the sources used.\n\n"
    "Context:\n{context}\n\n"
    "Question:\n{question}\n\n"
    "Answer:"
)


class RAGAnswer(TypedDict):
    answer: str
    sources: list[SearchResult]


def build_prompt(question: str, sources: list[SearchResult]) -> str:
    context = "\n\n".join(
        f"Source: {source['filename']} chunk {source['chunk_index']}\n{source['text']}" for source in sources
    )
    return PROMPT_TEMPLATE.format(context=context, question=question)


class RAGService:
    def __init__(self, retrieval_service: RetrievalService, llm_service: LLMService):
        self.retrieval_service = retrieval_service
        self.llm_service = llm_service

    async def ask(self, question: str, top_k: int = 5) -> RAGAnswer:
        sources = await self.retrieval_service.search(question, top_k=top_k)
        if not sources:
            # Nothing was retrieved, so there is nothing to ground an answer on.
            return RAGAnswer(answer=NO_CONTEXT_ANSWER, sources=[])

        answer = await self.llm_service.generate(build_prompt(question, sources))
        return RAGAnswer(answer=answer, sources=sources)
