from uuid import UUID

from src.application.ports import UnitOfWork
from src.application.principal import Principal
from src.application.queries import CourseFilter
from src.domain.enums import CourseStatus
from src.domain.errors import AccessDeniedError, NotFoundError
from src.domain.models import Assignment, Course, Submission


async def get_course(uow: UnitOfWork, course_id: UUID) -> Course:
    course = await uow.courses.get(course_id)
    if course is None:
        raise NotFoundError("COURSE_NOT_FOUND", "Курс не существует")
    return course


async def get_assignment(uow: UnitOfWork, assignment_id: UUID) -> Assignment:
    assignment = await uow.assignments.get(assignment_id)
    if assignment is None:
        raise NotFoundError("ASSIGNMENT_NOT_FOUND", "Задание не существует")
    return assignment


async def get_submission(uow: UnitOfWork, submission_id: UUID) -> Submission:
    submission = await uow.submissions.get(submission_id)
    if submission is None:
        raise NotFoundError("SUBMISSION_NOT_FOUND", "Сдача не существует")
    return submission


def ensure_role(allowed: bool) -> None:
    if not allowed:
        raise AccessDeniedError(
            "ACCESS_FORBIDDEN", "Недостаточно прав для выполнения операции"
        )


def ensure_teacher(principal: Principal, course: Course) -> None:
    if principal.is_admin:
        return
    if principal.is_professor and course.teacher_id == principal.user_id:
        return
    raise AccessDeniedError(
        "COURSE_ACCESS_FORBIDDEN", "Преподаватель не назначен на этот курс"
    )


async def ensure_can_view_course(
    uow: UnitOfWork, principal: Principal, course: Course
) -> None:
    if principal.is_student:
        if not await uow.enrollments.exists(course.id, principal.user_id):
            raise AccessDeniedError(
                "COURSE_NOT_ENROLLED", "Студент не записан на этот курс"
            )
        if course.status is CourseStatus.DRAFT:
            raise AccessDeniedError(
                "COURSE_ACCESS_FORBIDDEN", "Курс ещё не опубликован"
            )
        return
    ensure_teacher(principal, course)


async def visible_course_ids(
    uow: UnitOfWork, principal: Principal
) -> frozenset[UUID] | None:
    if principal.is_admin:
        return None
    if principal.is_professor:
        return await uow.courses.get_ids(CourseFilter(teacher_id=principal.user_id))
    enrolled = await uow.enrollments.get_course_ids(principal.user_id)
    return await uow.courses.get_ids(CourseFilter(ids=enrolled, exclude_draft=True))


async def ensure_can_view_submission(
    uow: UnitOfWork, principal: Principal, submission: Submission
) -> tuple[Assignment, Course]:
    assignment = await get_assignment(uow, submission.assignment_id)
    course = await get_course(uow, assignment.course_id)
    if principal.is_student:
        if submission.student_id != principal.user_id:
            raise AccessDeniedError("SUBMISSION_ACCESS_FORBIDDEN", "Это чужая сдача")
        return assignment, course
    ensure_teacher(principal, course)
    return assignment, course
