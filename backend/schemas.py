"""Pydantic schemas, data contracts, and custom exceptions for NIRDESH AI."""

from __future__ import annotations

from typing import Any, Literal, Optional
from pydantic import BaseModel, Field

PROFILE_KEYS: tuple[str, ...] = ("college", "course", "branch", "academic_year")

VerificationStatus = Literal["verified", "needs_check", "neutral"]
AppliesToStudent = Literal["yes", "no", "unknown"]
NoticeType = Literal[
    "scholarship", "examination", "fee", "admission", "placement", "event",
    "holiday", "academic", "hostel", "disciplinary", "general",
]
TaskCategory = Literal["apply", "submit", "pay", "attend", "register", "prepare", "contact", "other"]


class NotConnectedError(Exception):
    """Compatibility exception raised when backend adapter is not connected."""


class AnalysisError(Exception):
    """User-safe exception raised when notice analysis cannot be completed."""


class StudentProfile(BaseModel):
    """Fixed 4-field student profile contract."""

    college: str = ""
    course: str = ""
    branch: str = ""
    academic_year: str = ""


def normalize_profile(profile: dict[str, Any] | None) -> dict[str, str]:
    """Normalize a student profile into the fixed 4-key dictionary.

    Missing or None values become empty strings. Extra keys are ignored so the
    backend never invents or persists unagreed profile fields.
    """
    if profile is None:
        return {key: "" for key in PROFILE_KEYS}
    if not isinstance(profile, dict):
        raise ValueError("Student profile must be a dictionary.")

    normalized: dict[str, str] = {}
    for key in PROFILE_KEYS:
        raw_val = profile.get(key, "")
        if raw_val is None:
            normalized[key] = ""
        else:
            normalized[key] = str(raw_val).strip()
    return normalized


class GeminiExtractedItem(BaseModel):
    """Base extracted item schema requested from Gemini."""

    text: str = Field(..., description="Concise extracted fact or requirement.")
    source_page: Optional[int] = Field(
        default=None,
        description="1-indexed page number where supporting text appears, or null.",
    )
    excerpt: str = Field(
        default="",
        description="Exact verbatim supporting quote from the cited page.",
    )
    status: VerificationStatus = Field(
        default="needs_check",
        description="Use 'needs_check' if uncertain or ambiguous, 'verified' only if directly supported, or 'neutral' for general context.",
    )


class GeminiDeadlineItem(GeminiExtractedItem):
    """Deadline item extracted by Gemini."""

    date: Optional[str] = Field(
        default=None,
        description="Unambiguous ISO date YYYY-MM-DD if year, month, and day are all explicit; otherwise null.",
    )


class GeminiEligibilityItem(GeminiExtractedItem):
    """Eligibility requirement item extracted by Gemini."""

    applies_to_student: AppliesToStudent = Field(
        default="unknown",
        description="'yes' if profile matches, 'no' if profile clearly mismatches, 'unknown' if insufficient info.",
    )


class GeminiTaskItem(BaseModel):
    """Actionable task item extracted by Gemini."""

    text: str = Field(..., description="Specific actionable task grounded in the notice, starting with a verb.")
    category: TaskCategory = Field(
        default="other",
        description="Kind of action: apply, submit, pay, attend, register, prepare, contact or other.",
    )
    deadline: Optional[str] = Field(
        default=None,
        description="Validated ISO date YYYY-MM-DD corresponding to a notice deadline, or null.",
    )
    source_page: Optional[int] = Field(
        default=None,
        description="1-indexed page number supporting this task, or null.",
    )
    excerpt: str = Field(
        default="",
        description="Exact verbatim supporting quote from the cited page.",
    )
    status: VerificationStatus = Field(
        default="needs_check",
        description="Verification status of the task evidence.",
    )


class GeminiNoticeAnalysis(BaseModel):
    """Structured notice analysis output expected from Gemini."""

    title: str = Field(..., description="Official or clear title of the notice.")
    notice_type: NoticeType = Field(default="general", description="Best-fitting category of the notice.")
    issuing_authority: str = Field(
        default="",
        description="Issuing office, department, or institution if stated, else empty string.",
    )
    summary: str = Field(..., description="Simple, concise, student-friendly summary.")
    key_points: list[str] = Field(
        default_factory=list, description="3-5 very short plain-language bullet points a student must know."
    )
    deadlines: list[GeminiDeadlineItem] = Field(default_factory=list)
    eligibility: list[GeminiEligibilityItem] = Field(default_factory=list)
    required_documents: list[GeminiExtractedItem] = Field(default_factory=list)
    instructions: list[GeminiExtractedItem] = Field(default_factory=list)
    tasks: list[GeminiTaskItem] = Field(default_factory=list)


class ExtractedItem(BaseModel):
    """Final validated extracted item."""

    text: str
    source_page: Optional[int] = None
    excerpt: str = ""
    status: VerificationStatus = "needs_check"
    match_type: str = ""  # exact | fuzzy | relocated | not_found | ...
    match_score: Optional[float] = None


class DeadlineItem(ExtractedItem):
    """Final validated deadline item."""

    date: Optional[str] = None


class EligibilityItem(ExtractedItem):
    """Final validated eligibility item."""

    applies_to_student: AppliesToStudent = "unknown"
    reason: str = ""


class TaskItem(BaseModel):
    """Final validated actionable task item."""

    id: str
    text: str
    deadline: Optional[str] = None
    source_page: Optional[int] = None
    excerpt: str = ""
    status: VerificationStatus = "needs_check"
    completed: bool = False
    category: str = "other"
    match_type: str = ""
    match_score: Optional[float] = None


class NoticeOutput(BaseModel):
    """Final notice analysis output matching the shared frontend-backend contract."""

    id: str
    title: str
    notice_type: str = "general"
    issuing_authority: str = ""
    summary: str
    key_points: list[str] = Field(default_factory=list)
    overall_applicability: AppliesToStudent = "unknown"
    deadlines: list[DeadlineItem] = Field(default_factory=list)
    eligibility: list[EligibilityItem] = Field(default_factory=list)
    required_documents: list[ExtractedItem] = Field(default_factory=list)
    instructions: list[ExtractedItem] = Field(default_factory=list)
    tasks: list[TaskItem] = Field(default_factory=list)
    meta: dict[str, Any] = Field(default_factory=dict)


# ---------------------------------------------------------------------------
# Follow-up schemas (repair pass and Q&A)
# ---------------------------------------------------------------------------
class GeminiRepairItem(BaseModel):
    """A corrected citation for an item whose excerpt failed validation."""

    ref: str = Field(..., description="The reference id given in the request, copied exactly.")
    source_page: Optional[int] = Field(default=None, description="1-indexed page holding the evidence, or null.")
    excerpt: str = Field(default="", description="Exact verbatim quote from that page, or empty if none exists.")


class GeminiRepairResult(BaseModel):
    items: list[GeminiRepairItem] = Field(default_factory=list)


class GeminiAnswer(BaseModel):
    """Grounded answer to a student's question about one notice."""

    answer: str = Field(..., description="Short, friendly answer based only on the notice.")
    found_in_notice: bool = Field(..., description="False if the notice does not contain the answer.")
    source_page: Optional[int] = Field(default=None)
    excerpt: str = Field(default="", description="Exact verbatim supporting quote, or empty.")
