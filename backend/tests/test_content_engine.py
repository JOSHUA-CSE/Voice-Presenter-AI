import json
from types import SimpleNamespace

from google.genai import errors as genai_errors
import httpx
import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from content.llm_adapter import (
    ContentGenerationError,
    GeminiContentAdapter,
    GroqContentAdapter,
    get_llm_adapter,
)
from content.models import Narration, ResearchSource, Slide
from content.research_adapter import TavilyResearchAdapter
from jobs.models import GenerationJob
from projects.models import Project

User = get_user_model()


def _sample_llm_json(title: str = "Solar Microgrids Explained", slide_count: int = 5) -> str:
    layouts = ["title", "objectives", "process", "summary", "references"]
    slides = []
    for idx in range(1, slide_count + 1):
        slides.append(
            {
                "slide_order": idx,
                "slide_id": f"s{idx:02d}",
                "layout": layouts[(idx - 1) % len(layouts)],
                "title": f"Slide {idx}: Core Concept {idx}",
                "key_points": [f"Bullet A for slide {idx}", f"Bullet B for slide {idx}"],
                "explanation": f"Detailed educational explanation for section {idx} grounded in sources.",
                "narration_text": f"Here is the spoken narration script for slide {idx} explaining the topic clearly.",
                "visual_brief": "Clean structured diagram",
                "source_ids": ["src_01"] if idx > 1 else [],
                "estimated_duration_seconds": 30.0,
            }
        )
    return json.dumps(
        {
            "title": title,
            "learning_objectives": [
                "Explain core microgrid components",
                "Evaluate battery storage trade-offs",
            ],
            "slides": slides,
        }
    )


def _mock_httpx_response(status_code: int, json_body: dict | None = None, headers: dict | None = None):
    return httpx.Response(
        status_code=status_code,
        json=json_body,
        headers=headers or {},
        request=httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions"),
    )


@pytest.mark.django_db
def test_tavily_filtering_and_deduplication(monkeypatch):
    class FakeTavilyClient:
        def __init__(self, api_key):
            self.api_key = api_key

        def search(self, **_kwargs):
            return {
                "results": [
                    {
                        "title": "NREL Microgrid Overview",
                        "url": "https://www.nrel.gov/grid/microgrids.html/",
                        "content": "Microgrids integrate distributed solar and battery storage.",
                        "score": 0.92,
                    },
                    {
                        "title": "NREL Microgrid Duplicate",
                        "url": "https://www.nrel.gov/grid/microgrids.html",
                        "content": "Duplicate entry should be dropped.",
                        "score": 0.85,
                    },
                    {
                        "title": "Bad FTP",
                        "url": "ftp://invalid.example.com/file",
                        "content": "Should be ignored",
                        "score": 0.9,
                    },
                    {
                        "title": "Irrelevant Low Score",
                        "url": "https://example.com/low",
                        "content": "Low relevance snippet.",
                        "score": 0.05,
                    },
                ]
            }

    monkeypatch.setattr("content.research_adapter.TavilyClient", FakeTavilyClient)
    adapter = TavilyResearchAdapter(api_key="tvly-test-key")
    results = adapter.search(topic="Solar Microgrids for Rural Energy")
    assert len(results) == 1
    assert results[0].source_key == "src_01"
    assert results[0].publisher == "nrel.gov"


def test_llm_adapter_factory_defaults_to_groq_and_retains_gemini(settings):
    settings.LLM_PROVIDER = "groq"
    assert isinstance(get_llm_adapter(), GroqContentAdapter)

    settings.LLM_PROVIDER = "gemini"
    assert isinstance(get_llm_adapter(), GeminiContentAdapter)

    with pytest.raises(ContentGenerationError) as exc_info:
        get_llm_adapter("unknown-provider")
    assert exc_info.value.code == "LLM_NOT_CONFIGURED"


@pytest.mark.django_db
def test_end_to_end_groq_content_generation_regeneration_edit_and_delete(settings, monkeypatch):
    settings.BACKGROUND_EXECUTION_MODE = "sync"
    settings.LLM_PROVIDER = "groq"
    settings.GROQ_API_KEY = "gsk_test_secret"
    settings.GROQ_MODEL = "llama-3.3-70b-versatile"
    settings.GROQ_VERIFY_MODEL = True
    settings.TAVILY_API_KEY = "tvly-test"

    class FakeTavilyClient:
        def __init__(self, api_key):
            pass

        def search(self, **_kwargs):
            return {
                "results": [
                    {
                        "title": "DOE Solar Storage Guide",
                        "url": "https://www.energy.gov/solar-storage",
                        "content": "Battery storage stabilizes intermittent solar generation.",
                        "score": 0.95,
                    }
                ]
            }

    call_counter = {"completions": 0, "models": 0}
    captured_requests = []

    class FakeHttpxClient:
        def __init__(self, **_kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def request(self, method, path, headers=None, json=None):
            if method == "GET" and path == "/models":
                call_counter["models"] += 1
                assert headers["Authorization"] == "Bearer gsk_test_secret"
                return _mock_httpx_response(200, {"data": [{"id": "llama-3.3-70b-versatile", "active": True}]})
            if method == "POST" and path == "/chat/completions":
                call_counter["completions"] += 1
                captured_requests.append(json)
                title = f"Solar Microgrids Deck Run {call_counter['completions']}"
                return _mock_httpx_response(
                    200,
                    {
                        "choices": [
                            {
                                "message": {
                                    "content": _sample_llm_json(title=title, slide_count=5),
                                }
                            }
                        ]
                    },
                )
            raise AssertionError(f"Unexpected Groq request: {method} {path}")

    monkeypatch.setattr("content.research_adapter.TavilyClient", FakeTavilyClient)
    monkeypatch.setattr("content.llm_adapter.httpx.Client", FakeHttpxClient)

    user = User.objects.create_user(email="creator4@example.com", password="StrongPassword!2026")
    project = Project.objects.create(
        user=user,
        title="Solar Microgrids",
        topic="Solar Microgrids and Battery Storage Resilience",
        style="technical",
        requested_slide_count=5,
        additional_instructions="Include grid islanding basics",
        output_format="PPT",
    )
    client = APIClient()
    client.force_authenticate(user=user)

    # 1. Generate v1
    gen_res = client.post(
        f"/api/projects/{project.id}/generate-content",
        {"idempotency_key": "idem-v1"},
        format="json",
    )
    assert gen_res.status_code == 202
    job_id = gen_res.data["job_id"]

    job_res = client.get(f"/api/jobs/{job_id}")
    assert job_res.status_code == 200
    assert job_res.data["state"] == "AWAITING_USER_REVIEW"
    assert job_res.data["draft_version"] == 1
    assert call_counter["models"] == 1
    assert call_counter["completions"] == 1
    assert captured_requests[0]["model"] == "llama-3.3-70b-versatile"
    assert captured_requests[0]["response_format"] == {"type": "json_object"}

    # Retrieve draft & slides
    draft_res = client.get(f"/api/projects/{project.id}/draft")
    assert draft_res.status_code == 200
    assert draft_res.data["version"] == 1
    assert len(draft_res.data["content_json"]["slides"]) == 5
    assert len(draft_res.data["content_json"]["sources"]) == 1
    assert ResearchSource.objects.filter(project=project, draft_version=1).count() == 1
    assert Slide.objects.filter(project=project, draft_version=1).count() == 5
    assert Narration.objects.filter(project=project, slide__draft_version=1).count() == 5

    slides_res = client.get(f"/api/projects/{project.id}/slides")
    assert slides_res.status_code == 200
    assert len(slides_res.data["slides"]) == 5

    # Idempotency check returns same job without calling Groq again
    dup_res = client.post(
        f"/api/projects/{project.id}/generate-content",
        {"idempotency_key": "idem-v1"},
        format="json",
    )
    assert dup_res.data["job_id"] == job_id
    assert call_counter["completions"] == 1

    # 2. Regenerate -> creates v2 cleanly without duplicating v1 or v2 slides
    regen_res = client.post(f"/api/projects/{project.id}/regenerate-content", {}, format="json")
    assert regen_res.status_code == 202
    assert Slide.objects.filter(project=project, draft_version=1).count() == 5
    assert Slide.objects.filter(project=project, draft_version=2).count() == 5
    draft_v2 = client.get(f"/api/projects/{project.id}/draft")
    assert draft_v2.data["version"] == 2
    assert draft_v2.data["content_json"]["title"] == "Solar Microgrids Deck Run 2"

    # 3. Edit draft -> creates v3
    edited_doc = draft_v2.data["content_json"]
    edited_doc["slides"][0]["title"] = "Edited Title Slide"
    patch_res = client.patch(
        f"/api/projects/{project.id}/draft",
        {"expected_version": 2, "content_json": edited_doc},
        format="json",
    )
    assert patch_res.status_code == 200
    assert patch_res.data["version"] == 3
    assert patch_res.data["content_json"]["slides"][0]["title"] == "Edited Title Slide"

    # 4. Delete draft resets project to DRAFT
    del_res = client.delete(f"/api/projects/{project.id}/draft")
    assert del_res.status_code == 204
    assert Slide.objects.filter(project=project).count() == 0
    project.refresh_from_db()
    assert project.status == Project.Status.DRAFT


@pytest.mark.django_db
def test_groq_validation_retry_model_check_auth_rate_limit_and_timeout(settings, monkeypatch):
    settings.BACKGROUND_EXECUTION_MODE = "sync"
    settings.LLM_PROVIDER = "groq"
    settings.GROQ_API_KEY = "gsk_secret_do_not_leak"
    settings.GROQ_MODEL = "llama-3.3-70b-versatile"
    settings.GROQ_MAX_RETRIES = 2
    settings.GROQ_VERIFY_MODEL = True
    settings.TAVILY_API_KEY = "tvly-test"

    user = User.objects.create_user(email="fail4@example.com", password="StrongPassword!2026")
    project = Project.objects.create(
        user=user,
        title="Failure Handling",
        topic="Valid Topic For Error Tests",
        output_format="PPT",
    )
    client = APIClient()
    client.force_authenticate(user=user)

    class OkTavily:
        def __init__(self, api_key):
            pass

        def search(self, **_kwargs):
            return {"results": []}

    monkeypatch.setattr("content.research_adapter.TavilyClient", OkTavily)

    # 1. Invalid short topic rejected 400
    bad_topic = client.post(f"/api/projects/{project.id}/generate-content", {"topic": "abc"}, format="json")
    assert bad_topic.status_code == 400

    # 2. Invalid JSON on all attempts -> INVALID_AI_RESPONSE
    class BadJsonClient:
        def __init__(self, **_kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def request(self, method, path, **_kwargs):
            if method == "GET" and path == "/models":
                return _mock_httpx_response(200, {"data": [{"id": "llama-3.3-70b-versatile"}]})
            return _mock_httpx_response(200, {"choices": [{"message": {"content": "{not-valid-json"}}]})

    monkeypatch.setattr("content.llm_adapter.httpx.Client", BadJsonClient)
    res_bad_json = client.post(f"/api/projects/{project.id}/generate-content", {}, format="json")
    job_bad_json = GenerationJob.objects.get(id=res_bad_json.data["job_id"])
    assert job_bad_json.state == GenerationJob.State.FAILED
    assert job_bad_json.error_code == "INVALID_AI_RESPONSE"

    # 3. Deprecated / unavailable Groq model -> LLM_MODEL_UNAVAILABLE before calling /chat/completions
    completions_called = {"count": 0}

    class MissingModelClient:
        def __init__(self, **_kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def request(self, method, path, **_kwargs):
            if method == "GET" and path == "/models":
                return _mock_httpx_response(200, {"data": [{"id": "llama-3.1-8b-instant"}]})
            completions_called["count"] += 1
            return _mock_httpx_response(200, {})

    monkeypatch.setattr("content.llm_adapter.httpx.Client", MissingModelClient)
    res_missing_model = client.post(f"/api/projects/{project.id}/generate-content", {}, format="json")
    job_missing_model = GenerationJob.objects.get(id=res_missing_model.data["job_id"])
    assert job_missing_model.state == GenerationJob.State.FAILED
    assert job_missing_model.error_code == "LLM_MODEL_UNAVAILABLE"
    assert completions_called["count"] == 0

    # 4. 401 Authentication failure -> NEVER retried -> LLM_AUTH_ERROR
    auth_attempts = {"count": 0}

    class AuthErrorClient:
        def __init__(self, **_kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def request(self, method, path, **_kwargs):
            auth_attempts["count"] += 1
            return _mock_httpx_response(401, {"error": {"code": "invalid_api_key"}})

    monkeypatch.setattr("content.llm_adapter.httpx.Client", AuthErrorClient)
    res_auth = client.post(f"/api/projects/{project.id}/generate-content", {}, format="json")
    job_auth = GenerationJob.objects.get(id=res_auth.data["job_id"])
    assert auth_attempts["count"] == 1
    assert job_auth.state == GenerationJob.State.FAILED
    assert job_auth.error_code == "LLM_AUTH_ERROR"
    assert "gsk_secret_do_not_leak" not in job_auth.error_message

    # 5. 429 Rate limit -> bounded retries honoring Retry-After & exponential backoff
    recorded_sleeps = []
    monkeypatch.setattr("content.llm_adapter.time.sleep", lambda s: recorded_sleeps.append(s))
    rate_attempts = {"count": 0}

    class RateLimitExhaustedClient:
        def __init__(self, **_kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def request(self, method, path, **_kwargs):
            if method == "GET" and path == "/models":
                return _mock_httpx_response(200, {"data": [{"id": "llama-3.3-70b-versatile"}]})
            rate_attempts["count"] += 1
            headers = {"Retry-After": "3"} if rate_attempts["count"] == 1 else {}
            return _mock_httpx_response(429, {"error": {"code": "rate_limit_exceeded"}}, headers=headers)

    monkeypatch.setattr("content.llm_adapter.httpx.Client", RateLimitExhaustedClient)
    res_429 = client.post(f"/api/projects/{project.id}/generate-content", {}, format="json")
    job_429 = GenerationJob.objects.get(id=res_429.data["job_id"])
    assert rate_attempts["count"] == 3  # 1 initial + 2 retries
    assert recorded_sleeps == [3.0, 1.0]
    assert job_429.state == GenerationJob.State.FAILED
    assert job_429.error_code == "LLM_QUOTA_EXCEEDED"
    assert "gsk_secret_do_not_leak" not in job_429.error_message

    # 6. Timeout -> bounded retries -> LLM_TIMEOUT
    recorded_sleeps.clear()
    timeout_attempts = {"count": 0}

    class TimeoutClient:
        def __init__(self, **_kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def request(self, method, path, **_kwargs):
            if method == "GET" and path == "/models":
                return _mock_httpx_response(200, {"data": [{"id": "llama-3.3-70b-versatile"}]})
            timeout_attempts["count"] += 1
            raise httpx.ReadTimeout("Timed out waiting for Groq")

    monkeypatch.setattr("content.llm_adapter.httpx.Client", TimeoutClient)
    res_timeout = client.post(f"/api/projects/{project.id}/generate-content", {}, format="json")
    job_timeout = GenerationJob.objects.get(id=res_timeout.data["job_id"])
    assert timeout_attempts["count"] == 3
    assert recorded_sleeps == [0.5, 1.0]
    assert job_timeout.state == GenerationJob.State.FAILED
    assert job_timeout.error_code == "LLM_TIMEOUT"

    # 7. Tavily 429 failure -> RESEARCH_QUOTA_EXCEEDED
    class QuotaTavily:
        def __init__(self, api_key):
            pass

        def search(self, **_kwargs):
            raise RuntimeError("429 Too Many Requests: rate limit exceeded")

    monkeypatch.setattr("content.research_adapter.TavilyClient", QuotaTavily)
    res_tav = client.post(f"/api/projects/{project.id}/generate-content", {}, format="json")
    job_tav = GenerationJob.objects.get(id=res_tav.data["job_id"])
    assert job_tav.state == GenerationJob.State.FAILED
    assert job_tav.error_code == "RESEARCH_QUOTA_EXCEEDED"
    assert "tvly-test" not in job_tav.error_message


@pytest.mark.django_db
def test_optional_gemini_provider_remains_configurable(settings, monkeypatch):
    settings.BACKGROUND_EXECUTION_MODE = "sync"
    settings.LLM_PROVIDER = "gemini"
    settings.GEMINI_API_KEY = "gem-test"
    settings.TAVILY_API_KEY = "tvly-test"

    class OkTavily:
        def __init__(self, api_key):
            pass

        def search(self, **_kwargs):
            return {"results": []}

    class QuotaModels:
        def generate_content(self, **_kwargs):
            raise genai_errors.APIError(429, {"error": {"message": "Quota exceeded"}})

    class QuotaGenAIClient:
        def __init__(self, api_key):
            self.models = QuotaModels()

    monkeypatch.setattr("content.research_adapter.TavilyClient", OkTavily)
    monkeypatch.setattr("content.llm_adapter.genai.Client", QuotaGenAIClient)

    user = User.objects.create_user(email="gemopt@example.com", password="StrongPassword!2026")
    project = Project.objects.create(
        user=user,
        title="Gemini Config Test",
        topic="Optional Gemini Adapter Verification",
        output_format="PPT",
    )
    client = APIClient()
    client.force_authenticate(user=user)
    res = client.post(f"/api/projects/{project.id}/generate-content", {}, format="json")
    job = GenerationJob.objects.get(id=res.data["job_id"])
    assert job.state == GenerationJob.State.FAILED
    assert job.error_code == "LLM_QUOTA_EXCEEDED"
    assert "gem-test" not in job.error_message


@pytest.mark.django_db
def test_cross_user_protection_for_content_and_jobs(settings):
    settings.BACKGROUND_EXECUTION_MODE = "sync"
    owner = User.objects.create_user(email="own4@example.com", password="StrongPassword!2026")
    other = User.objects.create_user(email="oth4@example.com", password="StrongPassword!2026")
    project = Project.objects.create(
        user=owner,
        title="Private Draft",
        topic="Confidential Enterprise Roadmap",
        output_format="PPT",
    )
    job = GenerationJob.objects.create(
        project=project,
        task_type=GenerationJob.TaskType.CONTENT_GENERATION,
        state=GenerationJob.State.QUEUED,
    )

    other_client = APIClient()
    other_client.force_authenticate(user=other)

    assert other_client.post(f"/api/projects/{project.id}/generate-content", {}, format="json").status_code == 404
    assert other_client.post(f"/api/projects/{project.id}/regenerate-content", {}, format="json").status_code == 404
    assert other_client.get(f"/api/projects/{project.id}/draft").status_code == 404
    assert other_client.patch(f"/api/projects/{project.id}/draft", {"content_json": {}}, format="json").status_code == 404
    assert other_client.delete(f"/api/projects/{project.id}/draft").status_code == 404
    assert other_client.get(f"/api/projects/{project.id}/slides").status_code == 404
    assert other_client.get(f"/api/jobs/{job.id}").status_code == 404
    assert other_client.post(f"/api/jobs/{job.id}/cancel").status_code == 404
