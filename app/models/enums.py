from sqlalchemy.dialects.postgresql import ENUM


def pg_enum(name: str, *values: str) -> ENUM:
    return ENUM(*values, name=name, create_type=False)


AdminRole = pg_enum("AdminRole", "SUPER_ADMIN", "EDITOR", "VIEWER")
AuditAction = pg_enum(
    "AuditAction",
    "LOGIN_SUCCESS",
    "LOGIN_FAILED",
    "CREATE",
    "UPDATE",
    "SOFT_DELETE",
    "RESTORE",
    "BULK_IMPORT",
    "PERMISSION_CHANGED",
    "CACHE_PURGE",
)
SectionRuleType = pg_enum("SectionRuleType", "MANDATORY", "ELECTIVE_PICK_N")
PaperStatus = pg_enum("PaperStatus", "DRAFT", "PUBLISHED", "ARCHIVED")
ImportBatchStatus = pg_enum(
    "ImportBatchStatus", "PENDING", "UPLOADING_ASSETS", "PROCESSING", "COMPLETED", "FAILED"
)
MediaAssetStatus = pg_enum("MediaAssetStatus", "PENDING", "ATTACHED", "PURGED")
ExamCategory = pg_enum("ExamCategory", "ADMISSION", "HSC")
InstitutionType = pg_enum(
    "InstitutionType", "UNIVERSITY", "CLUSTER", "EDUCATION_BOARD", "NATIONAL_AUTHORITY"
)
SolutionMethodType = pg_enum(
    "SolutionMethodType", "STANDARD", "SHORTCUT", "ALTERNATIVE", "CONCEPTUAL"
)
ReportIssueType = pg_enum(
    "ReportIssueType", "WRONG_ANSWER", "TYPO", "BROKEN_IMAGE", "WRONG_CHAPTER"
)
ReportStatus = pg_enum("ReportStatus", "OPEN", "RESOLVED", "DISMISSED")
AcademicGroup = pg_enum("AcademicGroup", "SCIENCE", "HUMANITIES", "BUSINESS_STUDIES", "INTERDISCIPLINARY")
QuestionLanguage = pg_enum("QuestionLanguage", "BN", "EN")
