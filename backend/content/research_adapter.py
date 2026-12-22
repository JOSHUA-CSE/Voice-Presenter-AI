from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timezone
import logging
from urllib.parse import urlparse, urlunparse

from django.conf import settings
from tavily import TavilyClient

logger = logging.getLogger(__name__)


class ResearchProviderError(Exception):
    """User-safe error raised when web research fails."""

    def __init__(self, code: str, message: str):
        self.code = code
        self.message = message
        super().__init__(message)


@dataclass(frozen=True)
class ResearchResultItem:
    source_key: str
    title: str
    url: str
    publisher: str
    snippet: str
    accessed_at: datetime
    supports_claim_ids: list[str] = field(default_factory=list)


def _normalize_url(raw_url: str) -> str:
    parsed = urlparse((raw_url or "").strip())
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return ""
    clean_path = parsed.path.rstrip("/") or "/"
    return urlunparse((parsed.scheme.lower(), parsed.netloc.lower(), clean_path, "", "", ""))


def _extract_publisher(url: str) -> str:
    host = urlparse(url).netloc.lower()
    if host.startswith("www."):
        host = host[4:]
    return host


class ResearchProviderAdapter(ABC):
    """Provider-independent interface for topic research. Never accepts voice audio."""

    @abstractmethod
    def search(
        self,
        *,
        topic: str,
        audience: str = "general",
        style: str = "educational",
        max_results: int = 6,
    ) -> list[ResearchResultItem]:
        """Search reliable sources for the typed topic only."""


class TavilyResearchAdapter(ResearchProviderAdapter):
    """Tavily search integration with URL validation, relevance filtering, and deduplication."""

    def __init__(self, api_key: str | None = None):
        self.api_key = (api_key if api_key is not None else getattr(settings, "TAVILY_API_KEY", "")) or ""

    def search(
        self,
        *,
        topic: str,
        audience: str = "general",
        style: str = "educational",
        max_results: int = 6,
    ) -> list[ResearchResultItem]:
        cleaned_topic = (topic or "").strip()
        if len(cleaned_topic) < 5:
            raise ResearchProviderError("INVALID_TOPIC", "Presentation topic must be at least 5 characters.")
        if not self.api_key:
            raise ResearchProviderError(
                "RESEARCH_NOT_CONFIGURED",
                "Tavily research API key is not configured on the backend.",
            )

        query = f"{cleaned_topic} authoritative overview facts standards"
        try:
            client = TavilyClient(api_key=self.api_key)
            response = client.search(
                query=query,
                search_depth="advanced",
                max_results=max(max_results + 2, 8),
                include_answer=False,
                include_raw_content=False,
            )
        except Exception as exc:
            err_text = str(exc).lower()
            logger.warning("Tavily search error: %s", type(exc).__name__)
            if "429" in err_text or "rate limit" in err_text or "quota" in err_text or "usage limit" in err_text:
                raise ResearchProviderError(
                    "RESEARCH_QUOTA_EXCEEDED",
                    "Tavily search quota or rate limit was exceeded. Please try again later.",
                ) from exc
            if "401" in err_text or "403" in err_text or "invalid api key" in err_text or "unauthorized" in err_text:
                raise ResearchProviderError(
                    "RESEARCH_AUTH_ERROR",
                    "Tavily API authentication failed. Please verify TAVILY_API_KEY in backend/.env.",
                ) from exc
            raise ResearchProviderError(
                "RESEARCH_UNAVAILABLE",
                "Could not retrieve web research sources right now. Please try again.",
            ) from exc

        raw_results = response.get("results") if isinstance(response, dict) else []
        if not isinstance(raw_results, list):
            raw_results = []

        seen_urls: set[str] = set()
        seen_titles: set[str] = set()
        filtered: list[ResearchResultItem] = []
        now = datetime.now(timezone.utc)

        for item in raw_results:
            if not isinstance(item, dict):
                continue
            raw_url = str(item.get("url") or "").strip()
            norm_url = _normalize_url(raw_url)
            title = str(item.get("title") or "").strip()
            snippet = str(item.get("content") or "").strip()
            score = item.get("score")

            if not norm_url or not title or not snippet:
                continue
            if isinstance(score, (int, float)) and score < 0.2:
                continue

            norm_title = " ".join(title.lower().split())
            if norm_url in seen_urls or norm_title in seen_titles:
                continue

            seen_urls.add(norm_url)
            seen_titles.add(norm_title)
            idx = len(filtered) + 1
            filtered.append(
                ResearchResultItem(
                    source_key=f"src_{idx:02d}",
                    title=title[:500],
                    url=raw_url,
                    publisher=_extract_publisher(raw_url),
                    snippet=snippet[:1200],
                    accessed_at=now,
                    supports_claim_ids=[],
                )
            )
            if len(filtered) >= max_results:
                break

        return filtered


def get_research_adapter() -> ResearchProviderAdapter:
    return TavilyResearchAdapter()
