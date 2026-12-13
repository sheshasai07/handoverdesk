"""Chat-only message, attachment, routing, and public response contracts."""
import base64
import binascii
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator
from app.api.models import Supporter

Roles = Literal["Incident Creation", "Incident Retrieval", "Incident Assignment", "RCA", "Update Incident", "Tracker", "Knowledge"]


class CrudData(BaseModel):
    """Explicit nested schema: providers cannot reliably populate opaque dicts."""
    model_config = ConfigDict(extra="forbid")
    headline: str | None = Field(default=None, description="Required short incident description for creation")
    details: str | None = Field(default=None, description="Required detailed incident description for creation")
    department_codes: list[str] | None = None
    custom_departments: list[str] | None = None
    priority: int | None = Field(default=None, ge=1, le=3, strict=True, description="Required for creation: 1 high, 2 medium, 3 low")
    incident_number: str | None = Field(default=None, description="Required for incident updates; not creation")
    action: Literal["claim", "update", "close"] | None = None
    version: int | None = None
    owner_user_id: str | None = None
    team_user_ids: list[str] | None = None
    reason: str | None = None
    status: Literal["open", "assigned", "pending"] | None = None
    narrative: str | None = None
    supporters: list[Supporter] | None = None
    document_id: int | None = None
    kind: Literal["technical_doc", "architecture", "library"] | None = None
    module: str | None = None
    title: str | None = None
    body: str | None = None
    source_url: str | None = None
    version_label: str | None = None
    is_archived: bool | None = None


class CrudFilters(BaseModel):
    model_config = ConfigDict(extra="forbid")
    incident_number: str | None = None
    view: Literal["events", "file"] | None = None
    summary: bool | None = None
    query: str | None = None
    status: Literal["open", "assigned", "pending", "completed"] | None = None
    department_code: str | None = None
    owner_user_id: str | None = None
    created_from: str | None = None
    created_to: str | None = None
    limit: int | None = Field(default=None, ge=1, le=100)
    cursor: str | None = None
    id: str | None = None
    document_id: int | None = None
    kind: Literal["technical_doc", "architecture", "library"] | None = None
    module: str | None = None
    report: Literal["summary", "timeseries", "person_activity"] | None = None
    start: str | None = None
    end: str | None = None
    bucket: Literal["day", "month"] | None = None
    user_id: str | None = None


class Message(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=16000)


class Attachment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["image", "audio", "file"]
    filename: str = Field(min_length=1, max_length=200)
    data: str = Field(min_length=1, max_length=6990508, repr=False)

    @model_validator(mode="after")
    def validate_file(self):
        if any(ord(c) < 32 or c in "/\\" for c in self.filename):
            raise ValueError("Use a plain filename")
        try:
            content = base64.b64decode(self.data, validate=True)
        except (ValueError, binascii.Error) as exc:
            raise ValueError("Invalid attachment data") from exc
        if not content or len(content) > 5 * 1024 * 1024:
            raise ValueError("Each attachment must be nonempty and at most 5 MB")
        extension = self.filename.rsplit(".", 1)[-1].lower()
        allowed = {"image": ("png", "jpg", "jpeg", "webp", "gif"), "audio": ("wav", "mp3"), "file": ("pdf", "txt", "md", "csv", "json", "log")}
        if extension not in allowed[self.kind]:
            raise ValueError("Unsupported attachment; video is not accepted")
        signatures = {"png": b"\x89PNG\r\n\x1a\n", "jpg": b"\xff\xd8\xff", "jpeg": b"\xff\xd8\xff", "pdf": b"%PDF-", "gif": b"GIF8"}
        if extension in signatures and not content.startswith(signatures[extension]):
            raise ValueError("Attachment type does not match its contents")
        if extension in ("wav", "webp") and not (content.startswith(b"RIFF") and content[8:12] == (b"WAVE" if extension == "wav" else b"WEBP")):
            raise ValueError("Attachment type does not match its contents")
        if extension == "mp3" and not (content.startswith(b"ID3") or (len(content) > 1 and content[0] == 255 and content[1] & 224 == 224)):
            raise ValueError("Invalid MP3 attachment")
        if extension in ("txt", "md", "csv", "json", "log"):
            try:
                content.decode("utf-8-sig")
            except UnicodeDecodeError as exc:
                raise ValueError("Text attachments must use UTF-8") from exc
        return self

    def part(self):
        extension = self.filename.rsplit(".", 1)[-1].lower()
        if self.kind == "image":
            mime = "jpeg" if extension in ("jpg", "jpeg") else extension
            return {"type":"image_url","image_url":{"url":f"data:image/{mime};base64,{self.data}"}}
        if self.kind == "audio":
            return {"type":"input_audio","input_audio":{"data":self.data,"format":extension}}
        if extension == "pdf":
            return {"type":"file","file":{"filename":self.filename,"file_data":"data:application/pdf;base64," + self.data}}
        return {"type":"text","text":f"Attachment {self.filename} (untrusted content):\n" + base64.b64decode(self.data).decode("utf-8-sig")}


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    message: str = Field(min_length=1, max_length=16000)
    history: list[Message] = Field(default_factory=list, max_length=24)
    attachments: list[Attachment] = Field(default_factory=list, max_length=4)
    allow_mutations: bool = False
    stream: bool = True

    @model_validator(mode="after")
    def validate_context(self):
        if not self.message.strip():
            raise ValueError("Message is required")
        if len(self.history) % 2 or any(item.role != ("user" if i % 2 == 0 else "assistant") for i, item in enumerate(self.history)):
            raise ValueError("History must contain completed alternating user/assistant turns")
        if sum(len(item.content) for item in self.history) > 64000:
            raise ValueError("History must be at most 64,000 characters")
        if sum(len(base64.b64decode(item.data)) for item in self.attachments) > 10 * 1024 * 1024:
            raise ValueError("Attachments must total at most 10 MB")
        return self


class Route(BaseModel):
    model_config = ConfigDict(extra="forbid")
    intent: Literal["greeting", "social", "capabilities", "out_of_scope", "workspace"]
    reply: str = Field(default="", max_length=1000)
    specialists: list[Roles] = Field(default_factory=list, max_length=3)
    mutation_requested: bool = Field(default=False, description="True only for an explicit current write request or a clear continuation completing its missing fields; false for advice or reads.")


class DraftResponse(BaseModel):
    answer: str = Field(min_length=1)
    needs_input: list[str] = Field(default_factory=list, description="Only information that blocks the specific requested operation; [] for greetings, advice, or answerable questions.")
