"""Structured assistant output, separate from database mutation receipts."""

from pydantic import BaseModel, ConfigDict, Field


class IncidentToolResult(BaseModel):
    model_config = ConfigDict(extra="allow")
    incident_number: str
    status: str
    version: int


class IncidentSearchResult(BaseModel):
    items: list[dict]
    next_cursor: str | None


class KnowledgeToolResult(BaseModel):
    model_config = ConfigDict(extra="allow")
    id: int
    title: str


class KnowledgeSearchResult(BaseModel):
    items: list[dict]
    next_cursor: str | None


class SummaryResult(BaseModel):
    created: int
    completed: int
    by_status: dict[str, int]


class TimeseriesResult(BaseModel):
    items: list[dict]


class PersonActivityResult(BaseModel):
    model_config = ConfigDict(extra="allow")
    user_id: str
    assigned: int
    helped: int
    resolved: int


class DraftResponse(BaseModel):
    answer: str = Field(min_length=1)
    needs_input: list[str] = Field(default_factory=list)


class AssistantResponse(BaseModel):
    answer: str = Field(min_length=1)
    actions: list[dict] = Field(default_factory=list)
    references: list[dict] = Field(default_factory=list)
    needs_input: list[str] = Field(default_factory=list)
