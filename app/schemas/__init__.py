from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.validation import EMAIL_RE, is_media_url

AcademicGroupT = Literal["SCIENCE", "HUMANITIES", "BUSINESS_STUDIES", "INTERDISCIPLINARY"]
LanguageT = Literal["BN", "EN"]
CandidateTypeT = Literal["FIRST_TIMER", "SECOND_TIMER", "ADMITTED_SECOND_TIMER"]
AdminRoleT = Literal["SUPER_ADMIN", "EDITOR", "VIEWER"]
SolutionMethodT = Literal["STANDARD", "SHORTCUT", "ALTERNATIVE", "CONCEPTUAL"]
ReportIssueT = Literal["WRONG_ANSWER", "TYPO", "BROKEN_IMAGE", "WRONG_CHAPTER"]
ReportStatusT = Literal["OPEN", "RESOLVED", "DISMISSED"]
RuleTypeT = Literal["MANDATORY", "ELECTIVE_PICK_N"]


class Schema(BaseModel):
    model_config = ConfigDict(extra="ignore")


def _check_email(value: str) -> str:
    value = value.strip()
    if not EMAIL_RE.match(value) or len(value) > 254:
        raise ValueError("Invalid email")
    return value


def _check_media_url(value: str | None) -> str | None:
    if value is None:
        return None
    value = value.strip()
    if not value or len(value) > 500 or not is_media_url(value):
        raise ValueError("Must be an absolute http(s) URL or a local /uploads path")
    return value


# --- public ---
class StartAttemptIn(Schema):
    applicantStream: AcademicGroupT | None = None
    candidateType: CandidateTypeT = "FIRST_TIMER"
    selectedSectionIds: list[int] = Field(default_factory=list, max_length=40)

    @field_validator("selectedSectionIds")
    @classmethod
    def positive_ids(cls, value: list[int]) -> list[int]:
        if any(item <= 0 for item in value):
            raise ValueError("Section ids must be positive")
        return value


class AnswerIn(Schema):
    questionId: int
    selectedKey: str | None = Field(default=None, max_length=12)

    @field_validator("questionId")
    @classmethod
    def positive_question(cls, value: int) -> int:
        if value <= 0:
            raise ValueError("questionId must be positive")
        return value


class SubmitAttemptIn(Schema):
    token: str = Field(min_length=10, max_length=6000)
    answers: list[AnswerIn] = Field(default_factory=list, max_length=1000)


class CreateReportIn(Schema):
    questionId: int
    issueType: ReportIssueT
    note: str | None = Field(default=None, max_length=500)

    @field_validator("questionId")
    @classmethod
    def positive_question(cls, value: int) -> int:
        if value <= 0:
            raise ValueError("questionId must be positive")
        return value

    @field_validator("note")
    @classmethod
    def trim_note(cls, value: str | None) -> str | None:
        return value.strip() if isinstance(value, str) else value


class InstitutionsQuery(Schema):
    category: Literal["ADMISSION", "HSC"] | None = None


class TimelineQuery(Schema):
    cursor: str | None = Field(default=None, max_length=500)
    limit: int = Field(default=20, ge=1, le=50)


class PracticeQuery(Schema):
    cursor: str | None = Field(default=None, max_length=500)
    limit: int = Field(default=10, ge=1, le=20)
    sectionId: int | None = Field(default=None, gt=0)


# --- admin auth / team ---
class LoginIn(Schema):
    email: str
    password: str = Field(min_length=8, max_length=200)

    @field_validator("email")
    @classmethod
    def email_ok(cls, value: str) -> str:
        return _check_email(value)


class TeamCreateIn(Schema):
    email: str
    name: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=8, max_length=200)
    role: AdminRoleT = "EDITOR"
    canRead: bool = True
    canWrite: bool = False
    canDelete: bool = False

    @field_validator("email")
    @classmethod
    def email_ok(cls, value: str) -> str:
        return _check_email(value)

    @field_validator("name")
    @classmethod
    def trim_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Name is required")
        return value


class TeamUpdateIn(Schema):
    adminId: int = Field(gt=0)
    role: AdminRoleT | None = None
    canRead: bool | None = None
    canWrite: bool | None = None
    canDelete: bool | None = None
    isSuspended: bool | None = None


class AuditLogQuery(Schema):
    limit: int = Field(default=50, ge=1, le=100)
    adminUserId: int | None = Field(default=None, gt=0)


class OptionMediaIn(Schema):
    key: str = Field(min_length=1, max_length=12)
    text: str = Field(min_length=1, max_length=1000)
    imageUrl: str | None = None

    @field_validator("imageUrl")
    @classmethod
    def media_ok(cls, value: str | None) -> str | None:
        return _check_media_url(value)


class SolutionIn(Schema):
    methodType: SolutionMethodT = "STANDARD"
    titleBn: str = Field(min_length=1, max_length=120)
    contentText: str = Field(min_length=1, max_length=5000)
    imageUrl: str | None = None
    isPrimary: bool | None = None

    @field_validator("titleBn")
    @classmethod
    def trim_title(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Title is required")
        return value

    @field_validator("imageUrl")
    @classmethod
    def media_ok(cls, value: str | None) -> str | None:
        return _check_media_url(value)


class QuestionUpdateIn(Schema):
    bodyText: str = Field(min_length=1, max_length=5000)
    imageUrl: str | None = None
    options: list[OptionMediaIn] = Field(min_length=2, max_length=6)
    correctKey: str = Field(min_length=1, max_length=12)
    chapterId: int | None = None
    editReason: str | None = Field(default=None, max_length=300)
    solutions: list[SolutionIn] | None = Field(default=None, max_length=8)

    @field_validator("imageUrl")
    @classmethod
    def media_ok(cls, value: str | None) -> str | None:
        return _check_media_url(value)

    @field_validator("chapterId")
    @classmethod
    def positive_chapter(cls, value: int | None) -> int | None:
        if value is not None and value <= 0:
            raise ValueError("chapterId must be positive")
        return value

    @field_validator("editReason")
    @classmethod
    def trim_reason(cls, value: str | None) -> str | None:
        return value.strip() if isinstance(value, str) else value


class ReportUpdateIn(Schema):
    status: ReportStatusT


class ReportsQuery(Schema):
    status: ReportStatusT | None = None


# --- imports ---
class ImportOptionIn(Schema):
    key: str = Field(min_length=1, max_length=12)
    text: str = Field(min_length=1, max_length=1000)
    imageUrl: str | None = None

    @field_validator("key")
    @classmethod
    def trim_key(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Key is required")
        return value

    @field_validator("imageUrl")
    @classmethod
    def media_ok(cls, value: str | None) -> str | None:
        return _check_media_url(value)


class ImportSolutionIn(Schema):
    methodType: SolutionMethodT = "STANDARD"
    titleBn: str = Field(min_length=1, max_length=120)
    contentText: str = Field(min_length=1, max_length=5000)
    imageUrl: str | None = None
    isPrimary: bool | None = None

    @field_validator("titleBn")
    @classmethod
    def trim_title(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Title is required")
        return value

    @field_validator("imageUrl")
    @classmethod
    def media_ok(cls, value: str | None) -> str | None:
        return _check_media_url(value)


class ImportQuestionIn(Schema):
    questionNo: int = Field(gt=0)
    bodyText: str = Field(min_length=1, max_length=5000)
    imageUrl: str | None = None
    options: list[ImportOptionIn] = Field(min_length=2, max_length=6)
    correctKey: str = Field(min_length=1, max_length=12)
    chapterNameBn: str | None = None
    solutions: list[ImportSolutionIn] = Field(default_factory=list, max_length=8)

    @field_validator("imageUrl")
    @classmethod
    def media_ok(cls, value: str | None) -> str | None:
        return _check_media_url(value)


class ImportSectionIn(Schema):
    subjectSlug: str = Field(min_length=1)
    titleBn: str = Field(min_length=1, max_length=120)
    questionCount: int | None = Field(default=None, gt=0)
    maxAnswerableCount: int | None = Field(default=None, gt=0)
    marksPerQuestion: float = Field(default=1, gt=0, le=1000)
    negativeMark: float = Field(default=0.25, ge=0, le=1000)
    passMark: float | None = None
    questions: list[ImportQuestionIn] = Field(min_length=1)

    @field_validator("titleBn")
    @classmethod
    def trim_title(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Title is required")
        return value


class ImportGroupIn(Schema):
    titleBn: str = Field(min_length=1, max_length=120)
    applicantStream: AcademicGroupT | None = None
    ruleType: RuleTypeT = "MANDATORY"
    pickCount: int | None = Field(default=None, gt=0)
    sections: list[ImportSectionIn] = Field(min_length=1)

    @field_validator("titleBn")
    @classmethod
    def trim_title(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Title is required")
        return value


class ImportPaperIn(Schema):
    idempotencyKey: str = Field(min_length=8, max_length=120)
    institutionSlug: str = Field(min_length=1)
    unitOrGroup: str = Field(min_length=1, max_length=60)
    sessionLabel: str = Field(min_length=1, max_length=30)
    shiftLabel: str = Field(default="Main", min_length=1, max_length=40)
    examStage: str = Field(default="MAIN_MCQ", min_length=1, max_length=40)
    targetGroups: list[AcademicGroupT] = Field(default_factory=lambda: ["SCIENCE"], min_length=1)
    language: LanguageT = "BN"
    mcqDurationMinutes: int = Field(gt=0, le=300)
    totalPrintedQuestions: int = Field(gt=0)
    maxAnswerableQuestions: int = Field(gt=0)
    totalMcqMarks: float = Field(gt=0)
    overallPassMark: float | None = Field(default=None, ge=0)
    secondTimerPenalty: float | None = Field(default=None, ge=0)
    admittedSecondTimerPenalty: float | None = Field(default=None, ge=0)
    hasWrittenPartSkipped: bool = False
    sourceNoteBn: str | None = Field(default=None, max_length=500)
    sectionGroups: list[ImportGroupIn] = Field(min_length=1)

    @field_validator("idempotencyKey", "unitOrGroup", "sessionLabel", "shiftLabel", "examStage", "sourceNoteBn")
    @classmethod
    def trim_strings(cls, value: str | None) -> str | None:
        return value.strip() if isinstance(value, str) else value


class LoginResponse(Schema):
    pass
