from typing import Literal

from pydantic import BaseModel, Field, model_validator


class EvaluationSample(BaseModel):
    schema_version: Literal["1.0"]
    id: str = Field(pattern=r"^v11-[0-9]{3}$")
    category: Literal[
        "lookup",
        "multi_page",
        "ocr_noise",
        "out_of_project",
        "refusal",
        "multi_turn",
    ]
    project_ref: str = Field(min_length=1, max_length=100)
    question: str = Field(min_length=1, max_length=10000)
    prior_turns: list[str] = Field(default_factory=list, max_length=10)
    expected_document: str | None = None
    expected_pages: list[int] = Field(default_factory=list)
    expected_refusal: bool = False
    answer_points: list[str] = Field(default_factory=list)
    provenance: Literal["real", "desensitized"]

    @model_validator(mode="after")
    def validate_expectation(self) -> "EvaluationSample":
        if self.expected_refusal and (self.expected_document or self.expected_pages):
            raise ValueError("refusal samples cannot require document citations")
        if not self.expected_refusal and not self.expected_document:
            raise ValueError("answerable samples require expected_document")
        if any(page < 1 for page in self.expected_pages):
            raise ValueError("expected_pages must be positive")
        return self


class EvaluationResult(BaseModel):
    sample_id: str
    retrieved_documents: list[str] = Field(default_factory=list)
    citations: list[dict[str, object]] = Field(default_factory=list)
    refused: bool
    latency_ms: float = Field(ge=0)
    estimated_cost: float = Field(default=0, ge=0)
