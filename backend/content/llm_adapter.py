from abc import ABC, abstractmethod
from dataclasses import dataclass
import json
import logging
import re
import time

from django.conf import settings
from google import genai
from google.genai import errors as genai_errors
from google.genai import types
import httpx
from pydantic import ValidationError

from .research_adapter import ResearchResultItem
from .schemas import LLMGeneratedPresentationSchema

logger = logging.getLogger(__name__)

_JSON_CONTRACT_INSTRUCTIONS = """Return ONLY a single valid JSON object matching this exact schema:
{
  "title": "string (3-255 chars)",
  "learning_objectives": ["string (1-6 items)"],
  "slides": [
    {
      "slide_order": 1,
      "slide_id": "s01",
      "layout": "title | objectives | bullets | comparison | process | chart | summary | references",
      "title": "string",
      "key_points": ["concise bullet point 1", "concise bullet point 2"],
      "explanation": "detailed educational explanation",
      "narration_text": "natural spoken presenter script",
      "visual_brief": "clear slide visual/layout description",
      "source_ids": ["src_01"],
      "estimated_duration_seconds": 30.0
    }
  ]
}
Requirements:
- slide_order must start at 1 and increment sequentially without duplicates.
- slide_id must be unique per slide (e.g., "s01", "s02", ...).
- layout MUST be one of: "title", "objectives", "bullets", "comparison", "process", "chart", "summary", "references".
- Every slide must have non-empty key_points (at least 1), explanation, narration_text, and visual_brief.
- Output raw JSON only with no markdown fences or extra commentary."""


class ContentGenerationError(Exception):
    """User-safe error raised when LLM structured generation fails."""

    def __init__(self, code: str, message: str):
        self.code = code
        self.message = message
        super().__init__(message)


@dataclass(frozen=True)
class ContentGenerationInput:
    """Topic-only input contract for content generation. Never contains audio or voice metadata."""

    topic: str
    language: str
    audience: str
    style: str
    target_duration_seconds: int
    requested_slide_count: int | None
    additional_instructions: str
    sources: list[ResearchResultItem]


class LLMContentAdapter(ABC):
    """Provider-independent interface for structured presentation generation."""

    @abstractmethod
    def generate_presentation(self, inp: ContentGenerationInput) -> LLMGeneratedPresentationSchema:
        """Generate a schema-validated presentation from topic, settings, and research."""


def _recommended_slide_count(inp: ContentGenerationInput) -> int:
    if inp.requested_slide_count:
        return inp.requested_slide_count
    minutes = max(1.0, inp.target_duration_seconds / 60.0)
    return max(5, min(14, round(minutes * 1.6) + 1))


def _build_prompt(inp: ContentGenerationInput, *, include_json_contract: bool = False) -> str:
    slide_target = _recommended_slide_count(inp)
    sources_block = (
        "\n".join(
            f"- [{s.source_key}] {s.title} ({s.publisher}) | URL: {s.url}\n  Snippet: {s.snippet}"
            for s in inp.sources
        )
        if inp.sources
        else "No external web sources returned. Stick strictly to well-established foundational concepts and avoid unverified statistics."
    )

    prompt = (
        "You are an expert educational presentation architect for VoicePresenter AI.\n"
        "Generate a structured presentation ONLY from the user's topic, settings, and retrieved sources below.\n\n"
        f"Topic: {inp.topic}\n"
        f"Language: {inp.language}\n"
        f"Target Audience: {inp.audience}\n"
        f"Presentation Style: {inp.style}\n"
        f"Target Spoken Duration: {inp.target_duration_seconds} seconds (~{round(inp.target_duration_seconds / 60, 1)} minutes)\n"
        f"Target Slide Count: approximately {slide_target} slides\n"
        f"Additional Instructions: {inp.additional_instructions or 'None'}\n\n"
        "Required Presentation Structure:\n"
        "1. Slide 1 (layout='title'): Presentation title & concise introduction.\n"
        "2. Slide 2 (layout='objectives'): Learning objectives / agenda.\n"
        "3. Middle slides (layout in ['bullets', 'process', 'comparison', 'chart']): One clear main idea per slide, concise bullet points (no paragraphs on slides), detailed explanation, engaging spoken narration_text, and visual_brief.\n"
        "4. Penultimate slide (layout='summary'): Conclusion & key takeaways.\n"
        "5. Final slide (layout='references'): References citing the provided source_ids.\n\n"
        "Strict Grounding Rules:\n"
        "- NEVER fabricate URLs, statistics, or source_ids.\n"
        "- In slide source_ids, ONLY reference source_keys listed below (e.g. 'src_01').\n"
        "- Narration text must match the slide content and pace cleanly toward the target duration (~140 words/minute).\n\n"
        f"Retrieved Research Sources:\n{sources_block}\n"
    )
    if include_json_contract:
        prompt = f"{prompt}\n{_JSON_CONTRACT_INSTRUCTIONS}\n"
    return prompt


def _extract_json_text(raw_text: str) -> str:
    text = (raw_text or "").strip()
    fence_match = re.match(r"^```(?:json)?\s*(.*?)\s*```$", text, flags=re.DOTALL | re.IGNORECASE)
    if fence_match:
        return fence_match.group(1).strip()
    return text


def _parse_retry_after_seconds(response: httpx.Response, default_delay: float) -> float:
    raw = (response.headers.get("Retry-After") or "").strip()
    if raw:
        try:
            parsed = float(raw)
            if parsed > 0:
                return min(parsed, 30.0)
        except ValueError:
            pass
    return min(default_delay, 30.0)


def _extract_provider_error_details(response: httpx.Response) -> tuple[str, str]:
    try:
        payload = response.json()
    except ValueError:
        return "", ""
    if not isinstance(payload, dict):
        return "", ""
    err = payload.get("error")
    if isinstance(err, dict):
        return str(err.get("code") or "").lower(), str(err.get("message") or "").lower()
    return "", ""


class GroqContentAdapter(LLMContentAdapter):
    """Groq OpenAI-compatible Chat Completions adapter with model check, bounded retries, and Pydantic validation."""

    def __init__(
        self,
        api_key: str | None = None,
        model_name: str | None = None,
        base_url: str | None = None,
        timeout_seconds: float | None = None,
        max_retries: int | None = None,
        verify_model: bool | None = None,
    ):
        self.api_key = (api_key if api_key is not None else getattr(settings, "GROQ_API_KEY", "")) or ""
        self.model_name = (model_name or getattr(settings, "GROQ_MODEL", "openai/gpt-oss-120b") or "").strip()
        self.base_url = (
            base_url or getattr(settings, "GROQ_BASE_URL", "https://api.groq.com/openai/v1")
        ).strip().rstrip("/")
        raw_timeout = (
            timeout_seconds if timeout_seconds is not None else getattr(settings, "GROQ_TIMEOUT_SECONDS", 45.0)
        )
        self.timeout_seconds = max(1.0, float(raw_timeout))
        raw_retries = max_retries if max_retries is not None else getattr(settings, "GROQ_MAX_RETRIES", 2)
        self.max_retries = max(0, min(int(raw_retries), 5))
        self.verify_model = (
            bool(verify_model)
            if verify_model is not None
            else bool(getattr(settings, "GROQ_VERIFY_MODEL", True))
        )

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

    def _request_with_retries(
        self,
        client: httpx.Client,
        method: str,
        path: str,
        *,
        json_payload: dict | None = None,
    ) -> httpx.Response:
        last_exc: Exception | None = None
        for attempt in range(self.max_retries + 1):
            backoff = min(10.0, 0.5 * (2**attempt))
            try:
                response = client.request(
                    method,
                    path,
                    headers=self._headers(),
                    json=json_payload,
                )
            except httpx.TimeoutException as exc:
                last_exc = exc
                logger.warning("Groq API timeout on %s %s (attempt %d)", method, path, attempt + 1)
                if attempt < self.max_retries:
                    time.sleep(backoff)
                    continue
                raise ContentGenerationError(
                    "LLM_TIMEOUT",
                    "Groq content generation request timed out. Please retry.",
                ) from exc
            except httpx.HTTPError as exc:
                last_exc = exc
                logger.warning("Groq transport error (%s) on attempt %d", type(exc).__name__, attempt + 1)
                if attempt < self.max_retries:
                    time.sleep(backoff)
                    continue
                raise ContentGenerationError(
                    "LLM_UNAVAILABLE",
                    "Could not reach Groq content generation service. Please try again.",
                ) from exc

            status_code = response.status_code

            # Never retry authentication/permission failures.
            if status_code in {401, 403}:
                logger.warning("Groq API authentication failure (status=%s)", status_code)
                raise ContentGenerationError(
                    "LLM_AUTH_ERROR",
                    "Groq API authentication failed. Please check GROQ_API_KEY in backend/.env.",
                )

            if status_code == 429:
                logger.warning("Groq API rate limited (429) on attempt %d", attempt + 1)
                if attempt < self.max_retries:
                    delay = _parse_retry_after_seconds(response, backoff)
                    time.sleep(delay)
                    continue
                raise ContentGenerationError(
                    "LLM_QUOTA_EXCEEDED",
                    "Groq API rate limit or quota exceeded. Please wait and retry.",
                )

            if status_code >= 500:
                logger.warning("Groq upstream server error (status=%s) on attempt %d", status_code, attempt + 1)
                if attempt < self.max_retries:
                    time.sleep(backoff)
                    continue
                raise ContentGenerationError(
                    "LLM_PROVIDER_ERROR",
                    "Groq content generation failed due to an upstream provider error.",
                )

            if status_code >= 400:
                err_code, err_msg = _extract_provider_error_details(response)
                logger.warning("Groq API client error (status=%s, code=%s)", status_code, err_code or "unknown")
                if (
                    status_code == 404
                    or "model_not_found" in err_code
                    or "model_decommissioned" in err_code
                    or ("model" in err_msg and ("not found" in err_msg or "decommissioned" in err_msg or "does not exist" in err_msg))
                ):
                    raise ContentGenerationError(
                        "LLM_MODEL_UNAVAILABLE",
                        f"Configured Groq model '{self.model_name}' is unavailable or deprecated. Please update GROQ_MODEL in backend/.env.",
                    )
                raise ContentGenerationError(
                    "LLM_PROVIDER_ERROR",
                    "Groq rejected the content generation request. Please check your model settings and retry.",
                )

            return response

        raise ContentGenerationError(
            "LLM_UNAVAILABLE",
            "Groq content generation failed after bounded retries.",
        ) from last_exc

    def verify_model_available(self, client: httpx.Client) -> None:
        response = self._request_with_retries(client, "GET", "/models")
        try:
            payload = response.json()
        except ValueError as exc:
            raise ContentGenerationError(
                "LLM_PROVIDER_ERROR",
                "Groq model verification returned an unexpected response.",
            ) from exc

        models = payload.get("data") if isinstance(payload, dict) else None
        if not isinstance(models, list):
            raise ContentGenerationError(
                "LLM_PROVIDER_ERROR",
                "Groq model verification returned an invalid model catalog.",
            )

        matched = [
            m
            for m in models
            if isinstance(m, dict) and str(m.get("id") or "").strip() == self.model_name
        ]
        if not matched or matched[0].get("active") is False:
            raise ContentGenerationError(
                "LLM_MODEL_UNAVAILABLE",
                f"Configured Groq model '{self.model_name}' is not available on Groq. Please update GROQ_MODEL in backend/.env.",
            )

    def generate_presentation(self, inp: ContentGenerationInput) -> LLMGeneratedPresentationSchema:
        if not self.api_key:
            raise ContentGenerationError(
                "LLM_NOT_CONFIGURED",
                "Groq API key is not configured on the backend.",
            )
        if not self.model_name:
            raise ContentGenerationError(
                "LLM_NOT_CONFIGURED",
                "Groq model name is not configured on the backend.",
            )

        timeout = httpx.Timeout(self.timeout_seconds, connect=min(10.0, self.timeout_seconds))
        prompt = _build_prompt(inp, include_json_contract=True)

        with httpx.Client(base_url=self.base_url, timeout=timeout) as client:
            if self.verify_model:
                self.verify_model_available(client)

            last_validation_error: Exception | None = None
            for attempt in range(2):
                attempt_prompt = prompt
                if last_validation_error is not None:
                    attempt_prompt = (
                        f"{prompt}\nPrevious output failed schema validation ({last_validation_error}). "
                        "Return ONLY valid raw JSON strictly matching the schema."
                    )

                request_body = {
                    "model": self.model_name,
                    "temperature": 0.35,
                    "response_format": {"type": "json_object"},
                    "messages": [
                        {
                            "role": "system",
                            "content": (
                                "You are VoicePresenter AI's structured presentation generator. "
                                "Always respond with a single valid JSON object matching the requested schema."
                            ),
                        },
                        {
                            "role": "user",
                            "content": attempt_prompt,
                        },
                    ],
                }
                response = self._request_with_retries(
                    client,
                    "POST",
                    "/chat/completions",
                    json_payload=request_body,
                )

                try:
                    payload = response.json()
                    choices = payload.get("choices") or []
                    message = choices[0].get("message") if choices and isinstance(choices[0], dict) else {}
                    raw_text = _extract_json_text(str((message or {}).get("content") or ""))
                except (ValueError, IndexError, AttributeError, TypeError) as exc:
                    last_validation_error = exc
                    logger.warning("Groq response envelope malformed on attempt %d: %s", attempt + 1, type(exc).__name__)
                    continue

                if not raw_text:
                    last_validation_error = ValueError("Empty JSON content from Groq.")
                    continue

                try:
                    data = json.loads(raw_text)
                    return LLMGeneratedPresentationSchema.model_validate(data)
                except (json.JSONDecodeError, ValidationError) as exc:
                    last_validation_error = exc
                    logger.warning("Groq output validation failed on attempt %d: %s", attempt + 1, exc)

        raise ContentGenerationError(
            "INVALID_AI_RESPONSE",
            "The AI model returned an invalid presentation structure. Please regenerate.",
        )


class GeminiContentAdapter(LLMContentAdapter):
    """Optional Gemini API structured JSON output adapter validated with Pydantic."""

    def __init__(self, api_key: str | None = None, model_name: str | None = None):
        self.api_key = (api_key if api_key is not None else getattr(settings, "GEMINI_API_KEY", "")) or ""
        self.model_name = (model_name or getattr(settings, "GEMINI_MODEL", "gemini-2.5-flash")) or "gemini-2.5-flash"

    def generate_presentation(self, inp: ContentGenerationInput) -> LLMGeneratedPresentationSchema:
        if not self.api_key:
            raise ContentGenerationError(
                "LLM_NOT_CONFIGURED",
                "Gemini API key is not configured on the backend.",
            )

        client = genai.Client(api_key=self.api_key)
        prompt = _build_prompt(inp)

        last_validation_error: Exception | None = None
        for attempt in range(2):
            attempt_prompt = prompt
            if last_validation_error is not None:
                attempt_prompt = (
                    f"{prompt}\nPrevious output failed schema validation ({last_validation_error}). "
                    "Return valid JSON strictly matching the schema."
                )

            try:
                response = client.models.generate_content(
                    model=self.model_name,
                    contents=attempt_prompt,
                    config=types.GenerateContentConfig(
                        response_mime_type="application/json",
                        response_schema=LLMGeneratedPresentationSchema,
                        temperature=0.35,
                    ),
                )
            except genai_errors.APIError as exc:
                status_code = getattr(exc, "code", None)
                logger.warning("Gemini API error (code=%s)", status_code)
                if status_code == 429:
                    raise ContentGenerationError(
                        "LLM_QUOTA_EXCEEDED",
                        "Gemini API rate limit or quota exceeded. Please wait and retry.",
                    ) from exc
                if status_code in {401, 403}:
                    raise ContentGenerationError(
                        "LLM_AUTH_ERROR",
                        "Gemini API authentication failed. Please check GEMINI_API_KEY in backend/.env.",
                    ) from exc
                raise ContentGenerationError(
                    "LLM_PROVIDER_ERROR",
                    "Gemini content generation failed due to an upstream provider error.",
                ) from exc
            except Exception as exc:
                logger.warning("Unexpected Gemini client error: %s", type(exc).__name__)
                raise ContentGenerationError(
                    "LLM_UNAVAILABLE",
                    "Could not reach Gemini content generation service. Please try again.",
                ) from exc

            raw_text = _extract_json_text(getattr(response, "text", None) or "")
            if not raw_text:
                last_validation_error = ValueError("Empty response from Gemini.")
                continue

            try:
                data = json.loads(raw_text)
                return LLMGeneratedPresentationSchema.model_validate(data)
            except (json.JSONDecodeError, ValidationError) as exc:
                last_validation_error = exc
                logger.warning("Gemini output validation failed on attempt %d: %s", attempt + 1, exc)

        raise ContentGenerationError(
            "INVALID_AI_RESPONSE",
            "The AI model returned an invalid presentation structure. Please regenerate.",
        )


def get_llm_adapter(provider: str | None = None) -> LLMContentAdapter:
    selected = (provider or getattr(settings, "LLM_PROVIDER", "groq") or "groq").strip().lower()
    if selected == "groq":
        return GroqContentAdapter()
    if selected == "gemini":
        return GeminiContentAdapter()
    raise ContentGenerationError(
        "LLM_NOT_CONFIGURED",
        f"Unsupported LLM provider '{selected}'. Expected 'groq' or 'gemini'.",
    )
