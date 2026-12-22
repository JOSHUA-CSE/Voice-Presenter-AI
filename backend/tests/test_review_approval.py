from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.test import APIClient

from consent.models import VoiceConsentRecord
from content.models import Narration, ResearchSource, Slide
from content.services import persist_generated_presentation, require_approved_presentation_draft
from content.schemas import LLMGeneratedPresentationSchema
from content.research_adapter import ResearchResultItem
from projects.models import Project
from uploads.models import VoiceProfile

User = get_user_model()


def _seed_project_with_draft(user, *, with_voice=False) -> Project:
    project = Project.objects.create(
        user=user,
        title="Edge AI Systems",
        topic="Edge AI Inference Optimization",
        style="technical",
        target_duration_seconds=180,
        output_format="PPT",
    )
    sources = [
        ResearchResultItem(
            source_key="src_01",
            title="NIST Edge AI Benchmarks",
            url="https://www.nist.gov/edge-ai",
            publisher="nist.gov",
            snippet="Quantization reduces edge latency.",
            accessed_at=timezone.now(),
        )
    ]
    generated = LLMGeneratedPresentationSchema.model_validate(
        {
            "title": "Edge AI Systems",
            "learning_objectives": ["Understand quantization", "Compare edge accelerators"],
            "slides": [
                {
                    "slide_order": 1,
                    "slide_id": "s01",
                    "layout": "title",
                    "title": "Edge AI Systems",
                    "key_points": ["Overview", "Scope"],
                    "explanation": "Introduces edge AI concepts.",
                    "narration_text": "Welcome to Edge AI Systems.",
                    "visual_brief": "Title slide",
                    "source_ids": [],
                },
                {
                    "slide_order": 2,
                    "slide_id": "s02",
                    "layout": "bullets",
                    "title": "Quantization",
                    "key_points": ["INT8 compression", "Lower memory footprint"],
                    "explanation": "Explains post-training quantization.",
                    "narration_text": "Quantization shrinks model weights for faster edge execution.",
                    "visual_brief": "Comparison diagram",
                    "source_ids": ["src_01"],
                },
                {
                    "slide_order": 3,
                    "slide_id": "s03",
                    "layout": "summary",
                    "title": "Conclusion",
                    "key_points": ["Key takeaways"],
                    "explanation": "Wraps up edge AI benefits.",
                    "narration_text": "Thank you for watching this presentation.",
                    "visual_brief": "Summary card",
                    "source_ids": ["src_01"],
                },
            ],
        }
    )
    persist_generated_presentation(
        project=project,
        generated=generated,
        sources=sources,
        target_version=1,
    )
    if with_voice:
        consent = VoiceConsentRecord.objects.create(
            user=user,
            project=project,
            consent_confirmed=True,
            authorization_type=VoiceConsentRecord.AuthorizationType.SELF_OWNED,
        )
        VoiceProfile.objects.create(
            user=user,
            project=project,
            consent_record=consent,
            audio_file=f"voice_references/{user.id}/{project.id}/sample.wav",
            mime_type="audio/wav",
            file_size_bytes=2048,
            duration_seconds="20.00",
            sha256_checksum="a" * 64,
            expires_at=timezone.now() + timedelta(hours=24),
        )
    return project


@pytest.mark.django_db
def test_slide_narration_add_delete_reorder_and_version_preservation():
    user = User.objects.create_user(email="rev1@example.com", password="StrongPassword!2026")
    project = _seed_project_with_draft(user)
    client = APIClient()
    client.force_authenticate(user=user)

    # 1. Edit slide 2 content -> creates v2 while keeping v1 intact
    v1_slides = client.get(f"/api/projects/{project.id}/slides").data["slides"]
    slide2_id = v1_slides[1]["id"]
    patch_slide = client.patch(
        f"/api/projects/{project.id}/slides/{slide2_id}",
        {"title": "INT8 Quantization Deep Dive", "key_points": ["4x memory savings", "Minimal accuracy loss"]},
        format="json",
    )
    assert patch_slide.status_code == 200
    assert patch_slide.data["version"] == 2
    assert patch_slide.data["content_json"]["slides"][1]["title"] == "INT8 Quantization Deep Dive"
    # v1 preserved untouched
    v1_check = client.get(f"/api/projects/{project.id}/draft?version=1")
    assert v1_check.data["content_json"]["slides"][1]["title"] == "Quantization"

    # 2. Update narration script on v2 slide 2 -> creates v3
    v2_slide2_id = patch_slide.data["content_json"]["slides"][1]["id"]
    nar_res = client.patch(
        f"/api/projects/{project.id}/slides/{v2_slide2_id}/narration",
        {"narration_text": "INT8 quantization reduces memory usage by four times while preserving accuracy."},
        format="json",
    )
    assert nar_res.status_code == 200
    assert nar_res.data["version"] == 3
    assert "four times" in nar_res.data["content_json"]["slides"][1]["narration_text"]

    # 3. Add a slide -> creates v4 (4 slides)
    add_res = client.post(
        f"/api/projects/{project.id}/slides",
        {
            "title": "Hardware Accelerators",
            "key_points": ["NPUs", "Low-power DSPs"],
            "explanation": "Specialized silicon accelerates matrix math.",
            "narration_text": "Modern NPUs deliver high throughput per watt.",
            "insert_at": 3,
        },
        format="json",
    )
    assert add_res.status_code == 201
    assert add_res.data["version"] == 4
    v4_slides = add_res.data["content_json"]["slides"]
    assert len(v4_slides) == 4
    assert [s["slide_order"] for s in v4_slides] == [1, 2, 3, 4]
    assert v4_slides[2]["title"] == "Hardware Accelerators"

    # 4. Reorder slides -> swaps slide 2 and 3 in v5 while preserving narration association
    reordered_ids = [v4_slides[0]["id"], v4_slides[2]["id"], v4_slides[1]["id"], v4_slides[3]["id"]]
    reorder_res = client.post(
        f"/api/projects/{project.id}/slides/reorder",
        {"ordered_slide_ids": reordered_ids},
        format="json",
    )
    assert reorder_res.status_code == 200
    assert reorder_res.data["version"] == 5
    v5_slides = reorder_res.data["content_json"]["slides"]
    assert v5_slides[1]["title"] == "Hardware Accelerators"
    assert "Modern NPUs" in v5_slides[1]["narration_text"]
    assert v5_slides[2]["title"] == "INT8 Quantization Deep Dive"

    # 5. Delete slide 2 -> creates v6 (3 slides, contiguous 1..3)
    del_res = client.delete(f"/api/projects/{project.id}/slides/{v5_slides[1]['id']}")
    assert del_res.status_code == 200
    assert del_res.data["version"] == 6
    assert [s["slide_order"] for s in del_res.data["content_json"]["slides"]] == [1, 2, 3]

    # 6. List versions & restore v1 -> creates v7 without overwriting v1..v6
    vers_res = client.get(f"/api/projects/{project.id}/draft/versions")
    assert vers_res.status_code == 200
    assert [v["version"] for v in vers_res.data["versions"]] == [6, 5, 4, 3, 2, 1]

    restore_res = client.post(f"/api/projects/{project.id}/draft/versions/1/restore", {}, format="json")
    assert restore_res.status_code == 200
    assert restore_res.data["version"] == 7
    assert restore_res.data["content_json"]["slides"][1]["title"] == "Quantization"
    assert Slide.objects.filter(project=project, draft_version=6).count() == 3


@pytest.mark.django_db
def test_approval_workflow_invalidation_and_voice_gate(settings, tmp_path, monkeypatch):
    settings.MEDIA_ROOT = tmp_path / "media"
    settings.MEDIA_ROOT.mkdir(parents=True, exist_ok=True)
    user = User.objects.create_user(email="app@example.com", password="StrongPassword!2026")
    project = _seed_project_with_draft(user, with_voice=True)
    # Stage physical voice reference + transcript so output gate passes all prerequisites
    profile = project.voice_profiles.first()
    ref_path = settings.MEDIA_ROOT / profile.audio_file.name
    ref_path.parent.mkdir(parents=True, exist_ok=True)
    ref_path.write_bytes(b"RIFF\x24\x00\x00\x00WAVEfmt \x10\x00\x00\x00" + b"\x00" * 32)
    profile.reference_text = "Sample voice reference transcript"
    profile.save(update_fields=["reference_text"])
    monkeypatch.setattr("jobs.views.submit_background_task", lambda *_a, **_kw: None)

    client = APIClient()
    client.force_authenticate(user=user)

    # Voice/output generation blocked before approval
    gate_before = client.post(f"/api/projects/{project.id}/generate-output", {}, format="json")
    assert gate_before.status_code == 400
    assert gate_before.data["error"]["code"] == "VALIDATION_ERROR"

    # Submit for review -> UNDER_REVIEW
    sub_res = client.post(f"/api/projects/{project.id}/draft/submit-review", {}, format="json")
    assert sub_res.status_code == 200
    assert sub_res.data["approval_status"] == "UNDER_REVIEW"

    # Request changes -> CHANGES_REQUESTED
    req_res = client.post(
        f"/api/projects/{project.id}/draft/request-changes",
        {"review_notes": "Clarify slide 2 bullet points."},
        format="json",
    )
    assert req_res.status_code == 200
    assert req_res.data["approval_status"] == "CHANGES_REQUESTED"
    assert req_res.data["review_notes"] == "Clarify slide 2 bullet points."

    # Approve -> APPROVED
    app_res = client.post(f"/api/projects/{project.id}/approve-draft", {"version": 1}, format="json")
    assert app_res.status_code == 200
    assert app_res.data["approval_status"] == "APPROVED"
    assert app_res.data["is_approved"] is True
    assert app_res.data["approved_version"] == 1
    assert app_res.data["approved_at"] is not None
    project.refresh_from_db()
    assert require_approved_presentation_draft(project) == 1

    # Gate now passes approval + consent + voice checks and queues video rendering (202)
    gate_after = client.post(f"/api/projects/{project.id}/generate-output", {}, format="json")
    assert gate_after.status_code == 202

    # Editing approved presentation invalidates approval and preserves v1 snapshot
    slide_id = app_res.data["content_json"]["slides"][0]["id"]
    edit_res = client.patch(
        f"/api/projects/{project.id}/slides/{slide_id}",
        {"title": "Updated Approved Title"},
        format="json",
    )
    assert edit_res.status_code == 200
    assert edit_res.data["version"] == 2
    assert edit_res.data["approval_status"] == "DRAFT"
    assert edit_res.data["is_approved"] is False
    assert edit_res.data["approved_version"] is None

    # Voice/output generation is blocked again after edit until v2 is approved
    gate_invalidated = client.post(f"/api/projects/{project.id}/generate-output", {}, format="json")
    assert gate_invalidated.status_code == 400


@pytest.mark.django_db
def test_cross_user_access_protection_on_review_endpoints():
    owner = User.objects.create_user(email="own5@example.com", password="StrongPassword!2026")
    attacker = User.objects.create_user(email="atk5@example.com", password="StrongPassword!2026")
    project = _seed_project_with_draft(owner)
    slide = Slide.objects.filter(project=project, draft_version=1).first()

    atk_client = APIClient()
    atk_client.force_authenticate(user=attacker)

    assert atk_client.get(f"/api/projects/{project.id}/draft/versions").status_code == 404
    assert atk_client.post(f"/api/projects/{project.id}/draft/versions/1/restore", {}, format="json").status_code == 404
    assert atk_client.post(f"/api/projects/{project.id}/draft/submit-review", {}, format="json").status_code == 404
    assert atk_client.post(f"/api/projects/{project.id}/approve-draft", {}, format="json").status_code == 404
    assert atk_client.post(f"/api/projects/{project.id}/draft/request-changes", {}, format="json").status_code == 404
    assert atk_client.post(f"/api/projects/{project.id}/slides", {}, format="json").status_code == 404
    assert atk_client.patch(f"/api/projects/{project.id}/slides/{slide.id}", {"title": "Hack"}, format="json").status_code == 404
    assert atk_client.patch(f"/api/projects/{project.id}/slides/{slide.id}/narration", {"narration_text": "Hack"}, format="json").status_code == 404
    assert atk_client.delete(f"/api/projects/{project.id}/slides/{slide.id}").status_code == 404
    assert atk_client.post(f"/api/projects/{project.id}/slides/reorder", {"ordered_slide_ids": []}, format="json").status_code == 404
    assert atk_client.post(f"/api/projects/{project.id}/generate-output", {}, format="json").status_code == 404
