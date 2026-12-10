from google import genai

from app.services.gemini import call_gemini

EMPTY_ANSWER = "The model did not return an answer."


class LLMService:
    def __init__(self, client: genai.Client, model: str):
        self.client = client
        self.model = model

    async def generate(self, prompt: str) -> str:
        response = await call_gemini(
            self.client.aio.models.generate_content(
                model=self.model,
                contents=prompt,
            )
        )
        # response.text is None when the answer is empty or blocked by safety filters.
        text = (response.text or "").strip()
        return text or EMPTY_ANSWER
