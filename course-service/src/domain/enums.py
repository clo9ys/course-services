from enum import StrEnum


class Role(StrEnum):
    ADMIN = "admin"
    PROFESSOR = "professor"
    STUDENT = "student"


class CourseStatus(StrEnum):
    DRAFT = "DRAFT"
    ACTIVE = "ACTIVE"
    CLOSED = "CLOSED"


class SubmissionStatus(StrEnum):
    SUBMITTED = "SUBMITTED"
    PROCESSING = "PROCESSING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


class ReviewType(StrEnum):
    AUTO = "AUTO"
    MANUAL = "MANUAL"


class ReviewStatus(StrEnum):
    PASSED = "PASSED"
    FAILED = "FAILED"
