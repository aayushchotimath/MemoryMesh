"""Boundary models for ingestion and results."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from .clock import to_date_str, to_timestamp_str
from .ids import norm_predicate

SourceKind = Literal[
    "code",
    "doc",
    "paper",
    "commit",
    "pull_request",
    "issue",
    "conversation",
    "human",
    "inference",
    "import",
    "other",
]
TrustLevel = Literal["untrusted", "reviewed", "trusted"]
ChangeMode = Literal["auto", "assert", "supersede"]
ObjectKind = Literal["entity", "literal"]


class EvidenceIn(BaseModel):
    source_kind: SourceKind = "doc"
    source_uri: str = Field(min_length=1, description="Path, URL, commit, or human reference")
    source_location: str | None = None
    source_date: str | None = None
    excerpt: str | None = None
    trust_level: TrustLevel = "untrusted"
    captured_at: str | None = None
    actor: str | None = None
    extractor: str | None = None
    content_hash: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("source_uri")
    @classmethod
    def _strip_uri(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("source_uri must not be empty")
        return value

    @field_validator("source_date", mode="before")
    @classmethod
    def _normalize_source_date(cls, value: Any) -> str | None:
        if value in (None, ""):
            return None
        return to_date_str(value)

    @field_validator("captured_at")
    @classmethod
    def _normalize_captured(cls, value: str | None) -> str | None:
        return to_timestamp_str(value) if value else None


class CandidateFact(BaseModel):
    subject: str = Field(min_length=1)
    subject_type: str = "service"
    predicate: str = Field(min_length=1)
    object: str = Field(min_length=1)
    object_kind: ObjectKind = "entity"
    object_type: str = "technology"
    scope: dict[str, str] = Field(default_factory=lambda: {"env": "production"})
    valid_from: str
    valid_to: str | None = None
    confidence: float = Field(default=0.8, ge=0.0, le=1.0)
    authority: float = Field(default=0.5, ge=0.0, le=1.0)
    change: ChangeMode = "auto"
    statement: str | None = None
    evidence: list[EvidenceIn] = Field(default_factory=list)
    recorded_at: str | None = None
    actor: str = "human:memorymesh"

    @field_validator("subject", "object")
    @classmethod
    def _strip_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("value must not be empty")
        return value

    @field_validator("subject_type", "object_type")
    @classmethod
    def _normalize_type(cls, value: str) -> str:
        return value.strip().lower().replace(" ", "_") or "concept"

    @field_validator("predicate")
    @classmethod
    def _normalize_predicate(cls, value: str) -> str:
        value = norm_predicate(value)
        if not value:
            raise ValueError("predicate must contain letters or digits")
        return value

    @field_validator("valid_from", mode="before")
    @classmethod
    def _normalize_valid_from(cls, value: Any) -> str:
        if isinstance(value, (date, datetime)):
            return value.isoformat()[:10]
        return to_date_str(value)

    @field_validator("valid_to", mode="before")
    @classmethod
    def _normalize_valid_to(cls, value: Any) -> str | None:
        if value in (None, ""):
            return None
        if isinstance(value, (date, datetime)):
            return value.isoformat()[:10]
        return to_date_str(value)

    @field_validator("recorded_at", mode="before")
    @classmethod
    def _normalize_recorded(cls, value: Any) -> str | None:
        if value in (None, ""):
            return None
        return to_timestamp_str(value)

    @model_validator(mode="after")
    def _check_interval(self) -> "CandidateFact":
        if self.valid_to is not None and self.valid_to <= self.valid_from:
            raise ValueError("valid_to must be later than valid_from")
        if not self.evidence and self.object_kind == "entity":
            # Evidence is checked in the store so a friendly REJECT result is returned.
            pass
        return self

    def display_statement(self) -> str:
        if self.statement:
            return self.statement.strip()
        env = self.scope.get("env") if self.scope else None
        where = f" in {env}" if env else ""
        return f"{self.subject}{where} {self.predicate.replace('_', ' ')} {self.object}"


class IngestResult(BaseModel):
    outcome: Literal["ADD", "SUPERSEDE", "COEXIST", "CONFLICT", "REJECT", "DUPLICATE"]
    reason: str
    fact_id: str | None = None
    conflict_id: str | None = None
    evidence_count: int = 0
    entities_created: list[str] = Field(default_factory=list)
    superseded_fact_ids: list[str] = Field(default_factory=list)
    contested_fact_ids: list[str] = Field(default_factory=list)
    suggested_winner: str | None = None
    suggestion_reason: str | None = None
    duplicate: bool = False


class ResolveResult(BaseModel):
    conflict_id: str
    winner_fact_id: str
    loser_fact_ids: list[str] = Field(default_factory=list)
    status: str = "resolved"
