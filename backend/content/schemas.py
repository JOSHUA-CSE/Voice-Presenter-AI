from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

SlideLayout = Literal[
    "title",
    "objectives",
    "bullets",
    "comparison",
    "process",
    "chart",
    "summary",
    "references",
]


def estimate_narration_seconds(text: str, words_per_minute: int = 140) -> float:
    words = len([w for w in (text or "").strip().split() if w])
    return round(max(8.0, (words / words_per_minute) * 60.0), 2)


class LLMSlideSchema(BaseModel):
    slide_order: int = Field(..., ge=1, le=30)
    slide_id: str = Field(..., min_length=2, max_length=32)
    layout: SlideLayout = "bullets"
    title: str = Field(..., min_length=2, max_length=255)
    key_points: list[str] = Field(..., min_length=1, max_length=8)
    explanation: str = Field(..., min_length=5)
    narration_text: str = Field(..., min_length=5)
    visual_brief: str = Field(default="Clean structured slide layout")
    source_ids: list[str] = Field(default_factory=list)
    estimated_duration_seconds: float = Field(default=30.0, ge=5.0, le=600.0)

    @field_validator("title", "explanation", "narration_text", "visual_brief")
    @classmethod
    def strip_required_text(cls, value: str) -> str:
        cleaned = (value or "").strip()
        if not cleaned:
            raise ValueError("Field cannot be blank.")
        return cleaned

    @field_validator("key_points")
    @classmethod
    def clean_key_points(cls, points: list[str]) -> list[str]:
        cleaned = [p.strip() for p in points if p and p.strip()]
        if not cleaned:
            raise ValueError("Each slide must have at least one non-empty bullet point.")
        return cleaned


class LLMGeneratedPresentationSchema(BaseModel):
    """Canonical structured LLM presentation output validated with Pydantic."""

    title: str = Field(..., min_length=3, max_length=255)
    learning_objectives: list[str] = Field(..., min_length=1, max_length=6)
    slides: list[LLMSlideSchema] = Field(..., min_length=3, max_length=25)

    @field_validator("title")
    @classmethod
    def clean_title(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 3:
            raise ValueError("Presentation title is too short.")
        return cleaned

    @model_validator(mode="after")
    def validate_unique_slide_orders_and_ids(self):
        orders = [s.slide_order for s in self.slides]
        if len(orders) != len(set(orders)):
            raise ValueError("Duplicate slide_order detected in generated slides.")
        ids = [s.slide_id for s in self.slides]
        if len(ids) != len(set(ids)):
            raise ValueError("Duplicate slide_id detected in generated slides.")
        self.slides.sort(key=lambda s: s.slide_order)
        for idx, slide in enumerate(self.slides, start=1):
            slide.slide_order = idx
            slide.estimated_duration_seconds = estimate_narration_seconds(slide.narration_text)
        return self


class ResearchSourceSchema(BaseModel):
    source_id: str
    title: str
    url: str
    publisher: str = ""
    snippet: str = ""
    accessed_at: str
    supports_claim_ids: list[str] = Field(default_factory=list)


class QualityCheckSchema(BaseModel):
    check_type: str
    status: Literal["pass", "warning"]
    message: str
    slide_id: str | None = None


class PresentationSlideDocumentSchema(LLMSlideSchema):
    id: str | None = None
    narration_asset_id: str | None = None
    is_approved: bool = False


class PresentationDocumentSchema(BaseModel):
    project_id: str
    version: int = Field(..., ge=1)
    title: str
    topic: str
    language: str
    target_audience: str
    style: str
    target_duration_seconds: int
    learning_objectives: list[str] = Field(default_factory=list)
    sources: list[ResearchSourceSchema] = Field(default_factory=list)
    slides: list[PresentationSlideDocumentSchema] = Field(default_factory=list, min_length=1)
    quality_checks: list[QualityCheckSchema] = Field(default_factory=list)
