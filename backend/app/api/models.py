"""Validated inputs for direct database workflows and agent tools."""
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator


class StrictBody(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LoginBody(StrictBody):
    username: str = Field(min_length=1, max_length=254)
    password: str = Field(min_length=1, max_length=1024, repr=False)


class IncidentCreate(StrictBody):
    headline: str = Field(min_length=1, max_length=300)
    details: str = Field(min_length=1, max_length=30000)
    department_codes: list[str] = Field(default_factory=list, max_length=20)
    custom_departments: list[str] = Field(default_factory=list, max_length=10)
    priority: int = Field(ge=1, le=3, strict=True)
    request_id: str | None = Field(default=None, min_length=36, max_length=36)

    @model_validator(mode="after")
    def require_department(self):
        if not self.department_codes and not self.custom_departments:
            raise ValueError("Select at least one responsible department")
        return self


class IncidentClaim(StrictBody):
    owner_user_id: str = Field(min_length=1)
    team_user_ids: list[str] = Field(min_length=1)
    version: int


class IncidentUpdate(StrictBody):
    version: int
    reason: str
    headline: str | None = None
    details: str | None = None
    department_codes: list[str] | None = None
    owner_user_id: str | None = None
    team_user_ids: list[str] | None = None
    priority: int | None = Field(default=None, ge=1, le=3, strict=True)
    status: Literal["open", "assigned", "pending"] | None = None


class Supporter(StrictBody):
    user_id: str | None = None
    external_name: str | None = None
    organization: str | None = None
    contribution: str | None = None

    @model_validator(mode="after")
    def check_identity(self):
        internal = self.user_id is not None and bool(self.user_id.strip())
        external = self.external_name is not None and bool(self.external_name.strip())
        if internal == external or (self.user_id is not None and not internal) or (self.external_name is not None and not external):
            raise ValueError("Provide exactly one nonblank user_id or external_name")
        return self


class IncidentClose(StrictBody):
    version: int
    narrative: str
    supporters: list[Supporter]


class KnowledgeCreate(StrictBody):
    kind: Literal["technical_doc", "architecture", "library"]
    module: str
    title: str
    body: str
    department_codes: list[str]
    source_url: str | None = None
    version_label: str | None = None


class KnowledgeUpdate(StrictBody):
    kind: Literal["technical_doc", "architecture", "library"] | None = None
    module: str | None = None
    title: str | None = None
    body: str | None = None
    department_codes: list[str] | None = None
    source_url: str | None = None
    version_label: str | None = None
    is_archived: bool | None = None


class KnowledgeRequest(StrictBody):
    document_id: int | None = Field(default=None, ge=1)
    title: str | None = Field(default=None, min_length=1, max_length=500)


class KnowledgeUpload(StrictBody):
    kb_name: str = Field(min_length=1, max_length=300)
    written_by: str = Field(min_length=1, max_length=200)
    department_codes: list[str] = Field(min_length=1, max_length=20)
    filename: str = Field(min_length=1, max_length=200)
    data: str = Field(min_length=1, max_length=6990508, repr=False)


