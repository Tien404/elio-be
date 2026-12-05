from typing import Annotated, Literal

from pydantic import Field, JsonValue, StringConstraints, model_validator

from app.api.schemas.assessment import AssignmentRequest
from app.api.schemas.common import Id, Instant, RequestModel, ResponseModel, Version
from app.api.schemas.quiz import Points, QuestionRequest, QuizRequest

ImportKind = Literal["ASSIGNMENT", "QUIZ"]
ImportStatus = Literal["QUEUED", "PROCESSING", "READY", "FAILED", "EXPIRED", "SAVED"]
Fingerprint = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
GroupSize = Annotated[int, Field(ge=1, le=20)]
GroupName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]


class SourceReference(ResponseModel):
    page: Annotated[int, Field(ge=1)]
    excerpt: Annotated[str, Field(max_length=500)]


class PreviewField(ResponseModel):
    value: JsonValue
    origin: Literal["PDF", "TEACHER", "ALGORITHM"]
    source: SourceReference | None = None


class ImportPreview(ResponseModel):
    fields: dict[str, PreviewField]
    questions: list[dict[str, PreviewField]] = []


class ImportIssue(ResponseModel):
    code: Annotated[str, Field(max_length=64)]
    message: Annotated[str, Field(max_length=500)]
    field: str | None = None
    page: Annotated[int, Field(ge=1)] | None = None


class GroupBounds(RequestModel):
    minGroupSize: GroupSize
    maxGroupSize: GroupSize

    @model_validator(mode="after")
    def ordered(self):
        if self.minGroupSize > self.maxGroupSize:
            raise ValueError("Minimum group size exceeds maximum group size.")
        return self


class PlannedGroup(RequestModel):
    name: GroupName
    memberIds: Annotated[list[Id], Field(min_length=1, max_length=20)]


class RosterMember(ResponseModel):
    id: Id
    displayName: str


class GroupPlan(ResponseModel):
    minGroupSize: GroupSize
    maxGroupSize: GroupSize
    rosterFingerprint: Fingerprint
    roster: list[RosterMember]
    groups: list[PlannedGroup]
    feasible: bool
    origin: Literal["ALGORITHM"] = "ALGORITHM"


class ImportReceipt(ResponseModel):
    jobId: Id
    kind: ImportKind
    draftId: Id
    savedAt: Instant


class ImportSource(ResponseModel):
    fileName: str
    sizeBytes: int
    sha256: Fingerprint


class ImportJob(ResponseModel):
    jobId: Id
    kind: ImportKind
    status: ImportStatus
    version: Version
    schemaVersion: Version
    expiresAt: Instant
    attempts: int
    retryable: bool
    failureCode: str | None
    source: ImportSource | None
    preview: ImportPreview | None
    previewHash: Fingerprint | None
    issues: list[ImportIssue]
    groupPlan: GroupPlan | None
    receipt: ImportReceipt | None


class AssignmentDraft(AssignmentRequest):
    status: Literal["DRAFT"] = "DRAFT"
    minGroupSize: GroupSize | None = None


class ConfirmAssignment(RequestModel):
    kind: Literal["ASSIGNMENT"]
    assignment: AssignmentDraft
    rosterFingerprint: Fingerprint | None = None
    groups: list[PlannedGroup] = []


class ScoredQuestion(QuestionRequest):
    points: Points

    @model_validator(mode="after")
    def nonempty_choices(self):
        if not self.text.strip():
            raise ValueError("Question text must not be blank.")
        if self.options is not None:
            choices = [choice.strip().casefold() for choice in self.options]
            if not all(choices) or len(set(choices)) != len(choices):
                raise ValueError("Question choices must be non-empty and distinct.")
        return self


class ConfirmQuiz(RequestModel):
    kind: Literal["QUIZ"]
    quiz: QuizRequest
    questions: Annotated[list[ScoredQuestion], Field(min_length=1)]

    @model_validator(mode="after")
    def confirmed_points(self):
        if self.quiz.questions:
            raise ValueError("Imported questions must be provided inline.")
        return self


ConfirmImport = Annotated[ConfirmAssignment | ConfirmQuiz, Field(discriminator="kind")]
