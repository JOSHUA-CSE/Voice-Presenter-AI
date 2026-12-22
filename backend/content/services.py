import logging

from django.db import transaction
from django.db.models import Max
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from audit.services import log_audit_event
from jobs.models import GenerationJob
from projects.models import Project
from .llm_adapter import ContentGenerationError, ContentGenerationInput, get_llm_adapter
from .models import Narration, ResearchSource, Slide
from .research_adapter import ResearchProviderError, ResearchResultItem, get_research_adapter
from .schemas import (
    LLMGeneratedPresentationSchema,
    PresentationDocumentSchema,
    QualityCheckSchema,
    estimate_narration_seconds,
)

logger = logging.getLogger(__name__)


def _build_quality_checks(
    generated: LLMGeneratedPresentationSchema,
    sources: list[ResearchResultItem],
    target_duration_seconds: int,
) -> list[dict]:
    checks: list[QualityCheckSchema] = []
    valid_source_keys = {s.source_key for s in sources}

    total_est = sum(s.estimated_duration_seconds for s in generated.slides)
    if target_duration_seconds > 0:
        ratio = abs(total_est - target_duration_seconds) / target_duration_seconds
        if ratio > 0.3:
            checks.append(
                QualityCheckSchema(
                    check_type="duration",
                    status="warning",
                    message=(
                        f"Estimated narration ({int(total_est)}s) differs from target "
                        f"({target_duration_seconds}s); you can adjust slide scripts before approval."
                    ),
                )
            )
        else:
            checks.append(
                QualityCheckSchema(
                    check_type="duration",
                    status="pass",
                    message=f"Estimated narration ({int(total_est)}s) aligns well with target duration.",
                )
            )

    if sources:
        cited_any = any(
            any(sid in valid_source_keys for sid in slide.source_ids)
            for slide in generated.slides
        )
        checks.append(
            QualityCheckSchema(
                check_type="citation",
                status="pass" if cited_any else "warning",
                message=(
                    f"{len(sources)} verified Tavily research sources linked to slides."
                    if cited_any
                    else "Research sources retrieved, though individual slides have minimal citations."
                ),
            )
        )
    else:
        checks.append(
            QualityCheckSchema(
                check_type="citation",
                status="warning",
                message="No external web sources matched; review factual claims carefully.",
            )
        )

    return [c.model_dump() for c in checks]


def _next_draft_version(project: Project) -> int:
    max_slide_ver = project.slides.aggregate(m=Max("draft_version")).get("m") or 0
    max_source_ver = project.research_sources.aggregate(m=Max("draft_version")).get("m") or 0
    return max(max_slide_ver, max_source_ver) + 1


def _invalidate_project_approval(project: Project) -> None:
    """Any edit to slides or narration invalidates prior approval."""
    project.approval_status = Project.ApprovalStatus.DRAFT
    project.approved_version = None
    project.draft_approved_at = None


def _clone_version_into_new_version(project: Project, source_version: int) -> tuple[int, list[Slide]]:
    """Copy a version's slides, narrations, and research sources into a brand-new draft_version.

    Never mutates earlier versions (preserving approved snapshots and full history).
    """
    source_slides = list(
        Slide.objects.select_related("narration")
        .filter(project=project, draft_version=source_version)
        .order_by("slide_order")
    )
    if not source_slides:
        raise ValidationError({"draft": f"Draft version v{source_version} does not exist."})

    new_version = _next_draft_version(project)
    source_research = list(
        ResearchSource.objects.filter(project=project, draft_version=source_version).order_by("source_key")
    )
    for src in source_research:
        ResearchSource.objects.create(
            project=project,
            draft_version=new_version,
            source_key=src.source_key,
            title=src.title,
            url=src.url,
            publisher=src.publisher,
            snippet=src.snippet,
            accessed_at=src.accessed_at,
            supports_claim_ids_json=src.supports_claim_ids_json,
        )

    new_slides: list[Slide] = []
    for idx, src_slide in enumerate(source_slides, start=1):
        cloned_slide = Slide.objects.create(
            project=project,
            draft_version=new_version,
            slide_order=idx,
            slide_key=src_slide.slide_key,
            layout=src_slide.layout,
            title=src_slide.title,
            key_points_json=list(src_slide.key_points_json or []),
            explanation=src_slide.explanation,
            visual_brief=src_slide.visual_brief,
            source_keys_json=list(src_slide.source_keys_json or []),
        )
        src_narration = getattr(src_slide, "narration", None)
        narration_text = src_narration.narration_text if src_narration else ""
        Narration.objects.create(
            project=project,
            slide=cloned_slide,
            narration_text=narration_text,
            estimated_duration_seconds=estimate_narration_seconds(narration_text),
            is_approved=False,
        )
        new_slides.append(cloned_slide)

    return new_version, new_slides


def persist_generated_presentation(
    *,
    project: Project,
    generated: LLMGeneratedPresentationSchema,
    sources: list[ResearchResultItem],
    target_version: int,
) -> int:
    """Persist validated ResearchSource, Slide, and Narration rows atomically without duplication."""
    valid_source_keys = {s.source_key for s in sources}
    quality_checks = _build_quality_checks(generated, sources, project.target_duration_seconds)

    with transaction.atomic():
        Slide.objects.filter(project=project, draft_version=target_version).delete()
        ResearchSource.objects.filter(project=project, draft_version=target_version).delete()

        for src in sources:
            ResearchSource.objects.create(
                project=project,
                draft_version=target_version,
                source_key=src.source_key,
                title=src.title,
                url=src.url,
                publisher=src.publisher,
                snippet=src.snippet,
                accessed_at=src.accessed_at,
                supports_claim_ids_json=src.supports_claim_ids,
            )

        for idx, slide_data in enumerate(generated.slides, start=1):
            filtered_source_ids = [sid for sid in slide_data.source_ids if sid in valid_source_keys]
            slide_obj = Slide.objects.create(
                project=project,
                draft_version=target_version,
                slide_order=idx,
                slide_key=slide_data.slide_id,
                layout=slide_data.layout,
                title=slide_data.title,
                key_points_json=slide_data.key_points,
                explanation=slide_data.explanation,
                visual_brief=slide_data.visual_brief,
                source_keys_json=filtered_source_ids,
            )
            Narration.objects.create(
                project=project,
                slide=slide_obj,
                narration_text=slide_data.narration_text,
                estimated_duration_seconds=estimate_narration_seconds(slide_data.narration_text),
                is_approved=False,
            )

        project.title = generated.title[:255]
        project.active_draft_version = target_version
        _invalidate_project_approval(project)
        project.learning_objectives_json = generated.learning_objectives
        project.quality_checks_json = quality_checks
        project.status = Project.Status.AWAITING_USER_REVIEW
        project.save(
            update_fields=[
                "title",
                "active_draft_version",
                "approval_status",
                "approved_version",
                "draft_approved_at",
                "learning_objectives_json",
                "quality_checks_json",
                "status",
                "updated_at",
            ]
        )

    return target_version


def execute_content_generation_job(job_id) -> GenerationJob:
    """Execute research + LLM presentation generation for a GenerationJob.

    CRITICAL INVARIANT: Never reads VoiceProfile, audio files, or transcripts.
    """
    job = GenerationJob.objects.select_related("project", "project__user").get(id=job_id)
    project = job.project

    def _is_cancelled() -> bool:
        job.refresh_from_db(fields=["state"])
        return job.state == GenerationJob.State.CANCELLED

    def _transition(state: str, stage: str):
        job.state = state
        job.progress_stage = stage
        job.save(update_fields=["state", "progress_stage"])
        project.status = state
        project.save(update_fields=["status", "updated_at"])

    job.started_at = timezone.now()
    job.save(update_fields=["started_at"])

    try:
        _transition(GenerationJob.State.VALIDATING, "Validating presentation topic and settings")
        topic = (project.topic or "").strip()
        if len(topic) < 5:
            raise ResearchProviderError("INVALID_TOPIC", "Presentation topic must be at least 5 characters.")
        if _is_cancelled():
            return job

        _transition(GenerationJob.State.RESEARCHING, "Searching verified sources via Tavily")
        research_adapter = get_research_adapter()
        sources = research_adapter.search(
            topic=topic,
            audience=project.audience,
            style=project.style,
            max_results=6,
        )
        if _is_cancelled():
            return job

        _transition(GenerationJob.State.DRAFTING, "Generating structured slides & narration")
        llm_adapter = get_llm_adapter()
        gen_input = ContentGenerationInput(
            topic=topic,
            language=project.language,
            audience=project.audience,
            style=project.style,
            target_duration_seconds=project.target_duration_seconds,
            requested_slide_count=project.requested_slide_count,
            additional_instructions=project.additional_instructions,
            sources=sources,
        )
        generated = llm_adapter.generate_presentation(gen_input)
        if _is_cancelled():
            return job

        target_version = _next_draft_version(project)
        saved_version = persist_generated_presentation(
            project=project,
            generated=generated,
            sources=sources,
            target_version=target_version,
        )

        job.draft_version = saved_version
        job.state = GenerationJob.State.AWAITING_USER_REVIEW
        job.progress_stage = f"Draft v{saved_version} ready for review"
        job.finished_at = timezone.now()
        job.save(update_fields=["draft_version", "state", "progress_stage", "finished_at"])

        log_audit_event(
            user=project.user,
            project_id=project.id,
            action="CONTENT_GENERATED",
            metadata={
                "draft_version": saved_version,
                "slide_count": len(generated.slides),
                "source_count": len(sources),
            },
        )
        return job

    except (ResearchProviderError, ContentGenerationError) as exc:
        logger.warning("Content generation job %s failed cleanly: %s", job.id, exc.code)
        job.state = GenerationJob.State.FAILED
        job.progress_stage = "Generation failed"
        job.error_code = exc.code
        job.error_message = exc.message[:500]
        job.finished_at = timezone.now()
        job.save(update_fields=["state", "progress_stage", "error_code", "error_message", "finished_at"])
        project.status = Project.Status.FAILED
        project.save(update_fields=["status", "updated_at"])
        return job
    except Exception:
        logger.exception("Unexpected failure in content generation job %s", job.id)
        job.state = GenerationJob.State.FAILED
        job.progress_stage = "Generation failed"
        job.error_code = "INTERNAL_ERROR"
        job.error_message = "An unexpected error occurred during content generation. Please retry."
        job.finished_at = timezone.now()
        job.save(update_fields=["state", "progress_stage", "error_code", "error_message", "finished_at"])
        project.status = Project.Status.FAILED
        project.save(update_fields=["status", "updated_at"])
        return job


def get_project_draft_payload(project: Project, version: int | None = None) -> dict | None:
    target_version = version or project.active_draft_version
    slides = list(
        Slide.objects.select_related("narration")
        .filter(project=project, draft_version=target_version)
        .order_by("slide_order")
    )
    if not slides:
        return None

    sources = list(
        ResearchSource.objects.filter(project=project, draft_version=target_version).order_by("source_key")
    )

    slide_items = []
    all_narrations_approved = True
    total_estimated_seconds = 0.0
    for s in slides:
        narration = getattr(s, "narration", None)
        est = float(narration.estimated_duration_seconds) if narration else 0.0
        total_estimated_seconds += est
        if not narration or not narration.is_approved:
            all_narrations_approved = False
        slide_items.append(
            {
                "id": str(s.id),
                "slide_order": s.slide_order,
                "slide_id": s.slide_key,
                "layout": s.layout,
                "title": s.title,
                "key_points": s.key_points_json,
                "explanation": s.explanation,
                "narration_text": narration.narration_text if narration else "",
                "visual_brief": s.visual_brief,
                "source_ids": s.source_keys_json,
                "estimated_duration_seconds": est,
                "narration_asset_id": narration.audio_relative_path if narration else None,
                "is_approved": bool(narration and narration.is_approved),
            }
        )

    source_items = [
        {
            "source_id": src.source_key,
            "title": src.title,
            "url": src.url,
            "publisher": src.publisher,
            "snippet": src.snippet,
            "accessed_at": src.accessed_at.isoformat(),
            "supports_claim_ids": src.supports_claim_ids_json,
        }
        for src in sources
    ]

    doc = PresentationDocumentSchema(
        project_id=str(project.id),
        version=target_version,
        title=project.title,
        topic=project.topic,
        language=project.language,
        target_audience=project.audience,
        style=project.style,
        target_duration_seconds=project.target_duration_seconds,
        learning_objectives=project.learning_objectives_json or [],
        sources=source_items,
        slides=slide_items,
        quality_checks=project.quality_checks_json or [],
    )

    is_version_approved = bool(
        project.approval_status == Project.ApprovalStatus.APPROVED
        and project.approved_version == target_version
        and project.draft_approved_at is not None
        and all_narrations_approved
    )

    return {
        "project_id": str(project.id),
        "version": target_version,
        "active_version": project.active_draft_version,
        "approval_status": project.approval_status if target_version == project.active_draft_version else (
            "APPROVED" if all_narrations_approved else "ARCHIVED"
        ),
        "is_approved": is_version_approved,
        "approved_version": project.approved_version,
        "approved_at": project.draft_approved_at.isoformat() if project.draft_approved_at else None,
        "review_notes": project.review_notes,
        "estimated_total_seconds": round(total_estimated_seconds, 2),
        "content_json": doc.model_dump(),
    }


@transaction.atomic
def update_project_draft_version(
    *,
    project: Project,
    expected_version: int | None,
    content_json: dict,
) -> dict:
    current_version = project.active_draft_version
    if expected_version is not None and expected_version != current_version:
        raise ValidationError(
            {
                "expected_version": (
                    f"Draft version conflict: expected v{expected_version}, current is v{current_version}."
                )
            }
        )

    raw_slides = content_json.get("slides")
    if not isinstance(raw_slides, list) or not raw_slides:
        raise ValidationError({"slides": "At least one slide is required in the presentation draft."})

    next_version = _next_draft_version(project)
    existing_sources = list(
        ResearchSource.objects.filter(project=project, draft_version=current_version).order_by("source_key")
    )
    valid_source_keys = {s.source_key for s in existing_sources}

    for src in existing_sources:
        ResearchSource.objects.create(
            project=project,
            draft_version=next_version,
            source_key=src.source_key,
            title=src.title,
            url=src.url,
            publisher=src.publisher,
            snippet=src.snippet,
            accessed_at=src.accessed_at,
            supports_claim_ids_json=src.supports_claim_ids_json,
        )

    for idx, item in enumerate(raw_slides, start=1):
        title = str(item.get("title") or "").strip()
        narration_text = str(item.get("narration_text") or "").strip()
        key_points = [str(p).strip() for p in (item.get("key_points") or []) if str(p).strip()]
        if not title:
            raise ValidationError({"slides": f"Slide {idx} title cannot be empty."})
        if not narration_text:
            raise ValidationError({"slides": f"Slide {idx} narration script cannot be empty."})
        if not key_points:
            key_points = [title]

        slide_obj = Slide.objects.create(
            project=project,
            draft_version=next_version,
            slide_order=idx,
            slide_key=str(item.get("slide_id") or f"s{idx:02d}")[:32],
            layout=item.get("layout") if item.get("layout") in dict(Slide.Layout.choices) else Slide.Layout.BULLETS,
            title=title[:255],
            key_points_json=key_points,
            explanation=str(item.get("explanation") or "").strip(),
            visual_brief=str(item.get("visual_brief") or "").strip(),
            source_keys_json=[sid for sid in (item.get("source_ids") or []) if sid in valid_source_keys],
        )
        Narration.objects.create(
            project=project,
            slide=slide_obj,
            narration_text=narration_text,
            estimated_duration_seconds=estimate_narration_seconds(narration_text),
            is_approved=False,
        )

    new_title = str(content_json.get("title") or project.title).strip() or project.title
    project.title = new_title[:255]
    project.active_draft_version = next_version
    _invalidate_project_approval(project)
    project.status = Project.Status.AWAITING_USER_REVIEW
    project.save(
        update_fields=[
            "title",
            "active_draft_version",
            "approval_status",
            "approved_version",
            "draft_approved_at",
            "status",
            "updated_at",
        ]
    )

    return get_project_draft_payload(project, version=next_version)


@transaction.atomic
def edit_slide_as_new_version(*, project: Project, slide_id, updates: dict) -> dict:
    """Update a single slide's content (and optional narration) by creating a new draft_version."""
    target_slide = Slide.objects.filter(id=slide_id, project=project).first()
    if not target_slide:
        raise ValidationError({"slide": "Slide not found in this project."})

    new_version, cloned_slides = _clone_version_into_new_version(project, project.active_draft_version)
    matched = next((s for s in cloned_slides if s.slide_key == target_slide.slide_key and s.slide_order == target_slide.slide_order), None)
    if not matched:
        matched = next((s for s in cloned_slides if s.slide_order == target_slide.slide_order), None)
    if not matched:
        raise ValidationError({"slide": "Could not locate slide in active draft version."})

    if "title" in updates:
        cleaned_title = str(updates["title"] or "").strip()
        if not cleaned_title:
            raise ValidationError({"title": "Slide title cannot be empty."})
        matched.title = cleaned_title[:255]
    if "key_points" in updates:
        pts = [str(p).strip() for p in (updates["key_points"] or []) if str(p).strip()]
        if not pts:
            raise ValidationError({"key_points": "At least one bullet point is required."})
        matched.key_points_json = pts
    if "explanation" in updates:
        matched.explanation = str(updates["explanation"] or "").strip()
    if "visual_brief" in updates:
        matched.visual_brief = str(updates["visual_brief"] or "").strip()
    if "layout" in updates and updates["layout"] in dict(Slide.Layout.choices):
        matched.layout = updates["layout"]
    if "source_ids" in updates:
        valid_keys = set(
            ResearchSource.objects.filter(project=project, draft_version=new_version).values_list("source_key", flat=True)
        )
        matched.source_keys_json = [k for k in (updates["source_ids"] or []) if k in valid_keys]
    matched.save()

    if "narration_text" in updates:
        text = str(updates["narration_text"] or "").strip()
        if not text:
            raise ValidationError({"narration_text": "Narration script cannot be empty."})
        narration = matched.narration
        narration.narration_text = text
        narration.estimated_duration_seconds = estimate_narration_seconds(text)
        narration.is_approved = False
        narration.save(update_fields=["narration_text", "estimated_duration_seconds", "is_approved", "updated_at"])

    project.active_draft_version = new_version
    _invalidate_project_approval(project)
    project.status = Project.Status.AWAITING_USER_REVIEW
    project.save(
        update_fields=["active_draft_version", "approval_status", "approved_version", "draft_approved_at", "status", "updated_at"]
    )
    return get_project_draft_payload(project, version=new_version)


@transaction.atomic
def add_slide_as_new_version(*, project: Project, data: dict) -> dict:
    """Add a new slide + narration cleanly as a new draft_version."""
    new_version, cloned_slides = _clone_version_into_new_version(project, project.active_draft_version)
    title = str(data.get("title") or "New Slide").strip()
    narration_text = str(data.get("narration_text") or "").strip()
    if not title:
        raise ValidationError({"title": "Slide title is required."})
    if not narration_text:
        raise ValidationError({"narration_text": "Narration script is required."})

    key_points = [str(p).strip() for p in (data.get("key_points") or []) if str(p).strip()] or [title]
    layout = data.get("layout") if data.get("layout") in dict(Slide.Layout.choices) else Slide.Layout.BULLETS

    insert_at = data.get("insert_at")
    if insert_at is not None:
        insert_pos = max(1, min(len(cloned_slides) + 1, int(insert_at)))
    else:
        insert_pos = len(cloned_slides) + 1

    # Shift slides at or after insert_pos without violating unique constraint
    if insert_pos <= len(cloned_slides):
        for s in reversed(cloned_slides):
            if s.slide_order >= insert_pos:
                s.slide_order = s.slide_order + 1
                s.save(update_fields=["slide_order"])

    existing_keys = {s.slide_key for s in cloned_slides}
    next_idx = len(cloned_slides) + 1
    new_key = f"s{next_idx:02d}"
    while new_key in existing_keys:
        next_idx += 1
        new_key = f"s{next_idx:02d}"

    created_slide = Slide.objects.create(
        project=project,
        draft_version=new_version,
        slide_order=insert_pos,
        slide_key=new_key,
        layout=layout,
        title=title[:255],
        key_points_json=key_points,
        explanation=str(data.get("explanation") or "").strip(),
        visual_brief=str(data.get("visual_brief") or "Clean structured slide layout").strip(),
        source_keys_json=[],
    )
    Narration.objects.create(
        project=project,
        slide=created_slide,
        narration_text=narration_text,
        estimated_duration_seconds=estimate_narration_seconds(narration_text),
        is_approved=False,
    )

    project.active_draft_version = new_version
    _invalidate_project_approval(project)
    project.status = Project.Status.AWAITING_USER_REVIEW
    project.save(
        update_fields=["active_draft_version", "approval_status", "approved_version", "draft_approved_at", "status", "updated_at"]
    )
    return get_project_draft_payload(project, version=new_version)


@transaction.atomic
def delete_slide_as_new_version(*, project: Project, slide_id) -> dict:
    """Delete a slide and renumber remaining slides in a new draft_version."""
    target_slide = Slide.objects.filter(id=slide_id, project=project).first()
    if not target_slide:
        raise ValidationError({"slide": "Slide not found in this project."})

    new_version, cloned_slides = _clone_version_into_new_version(project, project.active_draft_version)
    if len(cloned_slides) <= 1:
        raise ValidationError({"slide": "A presentation must retain at least one slide."})

    remaining = [s for s in cloned_slides if not (s.slide_key == target_slide.slide_key and s.slide_order == target_slide.slide_order)]
    if len(remaining) == len(cloned_slides):
        remaining = [s for s in cloned_slides if s.slide_order != target_slide.slide_order]

    Slide.objects.filter(project=project, draft_version=new_version).exclude(
        id__in=[s.id for s in remaining]
    ).delete()

    # Renumber sequentially without unique constraint collisions
    for temp_idx, s in enumerate(remaining, start=1000):
        s.slide_order = temp_idx
        s.save(update_fields=["slide_order"])
    for final_idx, s in enumerate(remaining, start=1):
        s.slide_order = final_idx
        s.save(update_fields=["slide_order"])

    project.active_draft_version = new_version
    _invalidate_project_approval(project)
    project.status = Project.Status.AWAITING_USER_REVIEW
    project.save(
        update_fields=["active_draft_version", "approval_status", "approved_version", "draft_approved_at", "status", "updated_at"]
    )
    return get_project_draft_payload(project, version=new_version)


@transaction.atomic
def reorder_slides_as_new_version(*, project: Project, ordered_slide_ids: list[str]) -> dict:
    """Reorder slides as a brand-new draft_version while preserving narration links."""
    active_slides = list(
        Slide.objects.filter(project=project, draft_version=project.active_draft_version).order_by("slide_order")
    )
    if not active_slides:
        raise ValidationError({"slides": "No active slides found to reorder."})

    active_id_strs = [str(s.id) for s in active_slides]
    requested_strs = [str(sid) for sid in ordered_slide_ids]
    if len(requested_strs) != len(active_id_strs) or set(requested_strs) != set(active_id_strs):
        raise ValidationError(
            {"ordered_slide_ids": "ordered_slide_ids must contain the exact set of active slide IDs."}
        )

    order_map = {str(s.id): s.slide_order for s in active_slides}
    new_version, cloned_slides = _clone_version_into_new_version(project, project.active_draft_version)
    cloned_by_old_order = {s.slide_order: s for s in cloned_slides}

    # First assign temporary offsets to avoid unique constraint collision
    for temp_idx, s in enumerate(cloned_slides, start=1000):
        s.slide_order = temp_idx
        s.save(update_fields=["slide_order"])

    for new_order, old_id in enumerate(requested_strs, start=1):
        old_order = order_map[old_id]
        cloned_slide = cloned_by_old_order[old_order]
        cloned_slide.slide_order = new_order
        cloned_slide.save(update_fields=["slide_order"])

    project.active_draft_version = new_version
    _invalidate_project_approval(project)
    project.status = Project.Status.AWAITING_USER_REVIEW
    project.save(
        update_fields=["active_draft_version", "approval_status", "approved_version", "draft_approved_at", "status", "updated_at"]
    )
    return get_project_draft_payload(project, version=new_version)


def list_draft_versions(project: Project) -> list[dict]:
    """Return summary metadata for every preserved draft_version of a project."""
    versions = sorted(
        set(Slide.objects.filter(project=project).values_list("draft_version", flat=True)),
        reverse=True,
    )
    items = []
    for ver in versions:
        slides = list(
            Slide.objects.select_related("narration")
            .filter(project=project, draft_version=ver)
            .order_by("slide_order")
        )
        est_total = sum(float(s.narration.estimated_duration_seconds) for s in slides if hasattr(s, "narration"))
        all_approved = bool(slides) and all(hasattr(s, "narration") and s.narration.is_approved for s in slides)
        items.append(
            {
                "version": ver,
                "is_active": ver == project.active_draft_version,
                "is_approved_snapshot": bool(all_approved and project.approved_version == ver),
                "slide_count": len(slides),
                "estimated_total_seconds": round(est_total, 2),
                "created_at": slides[0].created_at.isoformat() if slides else None,
            }
        )
    return items


@transaction.atomic
def restore_draft_version(*, project: Project, version: int) -> dict:
    """Restore an earlier draft_version as a new active draft_version without overwriting history."""
    new_version, _ = _clone_version_into_new_version(project, version)
    project.active_draft_version = new_version
    _invalidate_project_approval(project)
    project.status = Project.Status.AWAITING_USER_REVIEW
    project.save(
        update_fields=["active_draft_version", "approval_status", "approved_version", "draft_approved_at", "status", "updated_at"]
    )
    log_audit_event(
        user=project.user,
        project_id=project.id,
        action="DRAFT_VERSION_RESTORED",
        metadata={"restored_from": version, "new_version": new_version},
    )
    return get_project_draft_payload(project, version=new_version)


@transaction.atomic
def submit_draft_for_review(project: Project) -> dict:
    slides = list(
        Slide.objects.select_related("narration").filter(
            project=project, draft_version=project.active_draft_version
        )
    )
    if not slides:
        raise ValidationError({"draft": "Generate or add slides before submitting for review."})

    for s in slides:
        narration = getattr(s, "narration", None)
        if not narration or not narration.narration_text.strip():
            raise ValidationError({"narration": f"Slide {s.slide_order} narration script cannot be empty."})

    project.approval_status = Project.ApprovalStatus.UNDER_REVIEW
    project.status = Project.Status.AWAITING_USER_REVIEW
    project.save(update_fields=["approval_status", "status", "updated_at"])
    log_audit_event(
        user=project.user,
        project_id=project.id,
        action="DRAFT_SUBMITTED_FOR_REVIEW",
        metadata={"version": project.active_draft_version},
    )
    return get_project_draft_payload(project)


@transaction.atomic
def approve_active_draft(project: Project, expected_version: int | None = None) -> dict:
    version = project.active_draft_version
    if expected_version is not None and expected_version != version:
        raise ValidationError(
            {"version": f"Draft version conflict: expected v{expected_version}, active is v{version}."}
        )

    slides = list(
        Slide.objects.select_related("narration")
        .filter(project=project, draft_version=version)
        .order_by("slide_order")
    )
    if not slides:
        raise ValidationError({"draft": "Cannot approve an empty presentation."})

    for s in slides:
        if not s.title.strip():
            raise ValidationError({"title": f"Slide {s.slide_order} title cannot be empty."})
        narration = getattr(s, "narration", None)
        if not narration or not narration.narration_text.strip():
            raise ValidationError({"narration": f"Slide {s.slide_order} narration script cannot be empty."})
        narration.is_approved = True
        narration.save(update_fields=["is_approved", "updated_at"])

    # Ensure prior versions do not look currently approved
    Narration.objects.filter(project=project).exclude(slide__draft_version=version).update(is_approved=False)

    project.approval_status = Project.ApprovalStatus.APPROVED
    project.approved_version = version
    project.draft_approved_at = timezone.now()
    project.review_notes = ""
    project.save(
        update_fields=["approval_status", "approved_version", "draft_approved_at", "review_notes", "updated_at"]
    )

    log_audit_event(
        user=project.user,
        project_id=project.id,
        action="DRAFT_APPROVED",
        metadata={"approved_version": version, "slide_count": len(slides)},
    )
    return get_project_draft_payload(project, version=version)


@transaction.atomic
def request_draft_changes(project: Project, review_notes: str = "") -> dict:
    version = project.active_draft_version
    if not Slide.objects.filter(project=project, draft_version=version).exists():
        raise ValidationError({"draft": "No active draft exists to request changes on."})

    Narration.objects.filter(project=project, slide__draft_version=version).update(is_approved=False)
    _invalidate_project_approval(project)
    project.approval_status = Project.ApprovalStatus.CHANGES_REQUESTED
    project.review_notes = (review_notes or "").strip()[:1000]
    project.status = Project.Status.AWAITING_USER_REVIEW
    project.save(
        update_fields=[
            "approval_status",
            "approved_version",
            "draft_approved_at",
            "review_notes",
            "status",
            "updated_at",
        ]
    )
    log_audit_event(
        user=project.user,
        project_id=project.id,
        action="DRAFT_CHANGES_REQUESTED",
        metadata={"version": version},
    )
    return get_project_draft_payload(project, version=version)


def require_approved_presentation_draft(project: Project) -> int:
    """Gate helper blocking Phase 6+ voice generation unless the active draft is explicitly approved."""
    if (
        project.approval_status != Project.ApprovalStatus.APPROVED
        or project.approved_version is None
        or project.approved_version != project.active_draft_version
        or project.draft_approved_at is None
    ):
        raise ValidationError(
            {
                "approval": (
                    "Presentation script must be explicitly approved before voice synthesis can begin."
                )
            }
        )
    slides = list(
        Slide.objects.select_related("narration").filter(
            project=project, draft_version=project.approved_version
        )
    )
    if not slides or any(not hasattr(s, "narration") or not s.narration.is_approved for s in slides):
        raise ValidationError(
            {"approval": "All slides in the approved version must have approved narration scripts."}
        )
    return project.approved_version


@transaction.atomic
def delete_project_draft_data(project: Project, version: int | None = None) -> None:
    if version is not None:
        Slide.objects.filter(project=project, draft_version=version).delete()
        ResearchSource.objects.filter(project=project, draft_version=version).delete()
    else:
        Slide.objects.filter(project=project).delete()
        ResearchSource.objects.filter(project=project).delete()

    remaining_max = project.slides.aggregate(m=Max("draft_version")).get("m")
    if remaining_max:
        project.active_draft_version = remaining_max
        project.status = Project.Status.AWAITING_USER_REVIEW
    else:
        project.active_draft_version = 1
        project.learning_objectives_json = []
        project.quality_checks_json = []
        project.status = Project.Status.DRAFT
    _invalidate_project_approval(project)
    project.review_notes = ""
    project.save(
        update_fields=[
            "active_draft_version",
            "learning_objectives_json",
            "quality_checks_json",
            "status",
            "approval_status",
            "approved_version",
            "draft_approved_at",
            "review_notes",
            "updated_at",
        ]
    )
    log_audit_event(
        user=project.user,
        project_id=project.id,
        action="CONTENT_DRAFT_DELETED",
        metadata={"deleted_version": version or "all"},
    )
