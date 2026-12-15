import asyncio
from datetime import datetime, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from src.application.assignments import AssignmentService, NewAssignment
from src.application.courses import CourseService, NewCourse
from src.application.principal import Principal
from src.application.reviews import NewReview, ReviewService
from src.application.submissions import SubmissionService
from src.core.config import get_settings
from src.domain.enums import CourseStatus, ReviewStatus, Role
from src.infrastructure.db.database import DatabaseManager
from src.infrastructure.db.uow import SqlAlchemyUnitOfWork
from src.web.security import issue_token

ADMIN = Principal(UUID("00000000-0000-0000-0000-000000000001"), Role.ADMIN)
PROFESSOR = Principal(UUID("00000000-0000-0000-0000-000000000002"), Role.PROFESSOR)
STUDENT = Principal(UUID("00000000-0000-0000-0000-000000000010"), Role.STUDENT)
OTHER_STUDENT = Principal(UUID("00000000-0000-0000-0000-000000000011"), Role.STUDENT)


async def seed() -> None:
    settings = get_settings()
    tz = ZoneInfo(settings.rules.timezone)
    db = DatabaseManager(settings.db.url)
    uow = SqlAlchemyUnitOfWork(db.session_factory)
    now = datetime.now(tz)
    week_ago = now - timedelta(days=7)

    courses = CourseService(uow)
    backend = await courses.create(
        ADMIN,
        NewCourse(
            title="Backend-разработка на Python",
            description="Архитектура сервисов, FastAPI, ORM и интеграции",
            teacher_id=PROFESSOR.user_id,
            status=CourseStatus.ACTIVE,
        ),
    )
    await courses.create(
        ADMIN,
        NewCourse(
            title="Распределённые системы (черновик)",
            description="Курс готовится и пока не виден студентам",
            teacher_id=PROFESSOR.user_id,
        ),
    )
    for student in (STUDENT, OTHER_STUDENT):
        await courses.enroll(ADMIN, backend.id, student.user_id)

    assignments = AssignmentService(uow)
    open_lab = await assignments.create(
        PROFESSOR,
        NewAssignment(
            course_id=backend.id,
            title="Лабораторная работа 6: интеграции",
            attempts_limit=3,
            date_start=now.date() - timedelta(days=3),
            date_end=now.date() + timedelta(days=7),
            materials_url="https://example.com/lab-06.pdf",
        ),
    )
    closed_lab = await assignments.create(
        PROFESSOR,
        NewAssignment(
            course_id=backend.id,
            title="Лабораторная работа 5: ORM",
            attempts_limit=5,
            date_start=now.date() - timedelta(days=14),
            date_end=now.date() - timedelta(days=2),
        ),
    )

    late = SubmissionService(uow, tz, clock=lambda: week_ago)
    old = await late.create(STUDENT, closed_lab.id, "https://github.com/student/lab5")
    await ReviewService(uow, tz).create(
        PROFESSOR,
        old.id,
        NewReview(mark=9, status=ReviewStatus.PASSED, feedback="Аккуратные миграции"),
    )
    fresh = await SubmissionService(uow, tz).create(
        OTHER_STUDENT, open_lab.id, "https://github.com/student2/lab6"
    )
    await db.dispose()

    print(f"course={backend.id}")
    print(f"open_assignment={open_lab.id}")
    print(f"reviewed_submission={old.id}")
    print(f"pending_submission={fresh.id}")
    for name, principal in (
        ("admin", ADMIN),
        ("professor", PROFESSOR),
        ("student", STUDENT),
        ("other_student", OTHER_STUDENT),
    ):
        token = issue_token(
            principal.user_id, principal.role, settings.auth, timedelta(days=7)
        )
        print(f"{name}_token={token}")


if __name__ == "__main__":
    asyncio.run(seed())
