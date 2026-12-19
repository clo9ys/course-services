from dataclasses import dataclass
from uuid import UUID

from src.application.access import (
    ensure_can_view_course,
    ensure_role,
    ensure_teacher,
    get_course,
)
from src.application.cache import EntityCache, NoCache
from src.application.ports import Clock, UnitOfWork
from src.application.principal import Principal
from src.application.queries import CourseFilter, Page, PageQuery
from src.domain.enums import CourseStatus
from src.domain.errors import AccessDeniedError, ConflictError, NotFoundError
from src.domain.models import Course, utcnow


@dataclass(frozen=True)
class NewCourse:
    title: str
    description: str
    teacher_id: UUID
    status: CourseStatus = CourseStatus.DRAFT


@dataclass(frozen=True)
class CourseChanges:
    title: str | None = None
    description: str | None = None
    teacher_id: UUID | None = None
    status: CourseStatus | None = None


class CourseService:
    def __init__(
        self,
        uow: UnitOfWork,
        clock: Clock = utcnow,
        cache: EntityCache[Course] | None = None,
    ) -> None:
        self._uow = uow
        self._clock = clock
        self._cache = cache or NoCache[Course]()

    async def list_courses(
        self, principal: Principal, status: CourseStatus | None, query: PageQuery
    ) -> Page[Course]:
        async with self._uow as uow:
            if principal.is_admin:
                filter_ = CourseFilter(status=status)
            elif principal.is_professor:
                filter_ = CourseFilter(teacher_id=principal.user_id, status=status)
            else:
                enrolled = await uow.enrollments.get_course_ids(principal.user_id)
                filter_ = CourseFilter(ids=enrolled, status=status, exclude_draft=True)
            return await uow.courses.get_page(filter_, query)

    async def create(self, principal: Principal, data: NewCourse) -> Course:
        ensure_role(principal.is_admin)
        now = self._clock()
        course = Course(
            title=data.title,
            description=data.description,
            teacher_id=data.teacher_id,
            status=data.status,
            created_at=now,
            updated_at=now,
        )
        async with self._uow as uow:
            await uow.courses.add(course)
        return course

    async def get(self, principal: Principal, course_id: UUID) -> Course:
        cached = await self._cache.get(course_id)
        async with self._uow as uow:
            course = cached or await get_course(uow, course_id)
            await ensure_can_view_course(uow, principal, course)
        if cached is None:
            await self._cache.put(course)
        return course

    async def update(
        self, principal: Principal, course_id: UUID, changes: CourseChanges
    ) -> Course:
        async with self._uow as uow:
            course = await get_course(uow, course_id)
            ensure_teacher(principal, course)
            if (
                changes.teacher_id is not None
                and changes.teacher_id != course.teacher_id
                and not principal.is_admin
            ):
                raise AccessDeniedError(
                    "TEACHER_CHANGE_FORBIDDEN",
                    "Менять преподавателя курса может только администратор",
                )
            if changes.title is not None:
                course.title = changes.title
            if changes.description is not None:
                course.description = changes.description
            if changes.teacher_id is not None:
                course.teacher_id = changes.teacher_id
            if changes.status is not None:
                course.status = changes.status
            course.updated_at = self._clock()
            await uow.courses.update(course)
        await self._cache.evict(course_id)
        return course

    async def delete(self, principal: Principal, course_id: UUID) -> None:
        ensure_role(principal.is_admin)
        async with self._uow as uow:
            if not await uow.courses.delete(course_id):
                raise NotFoundError("COURSE_NOT_FOUND", "Курс не существует")
        await self._cache.evict(course_id)

    async def get_student_ids(
        self, principal: Principal, course_id: UUID
    ) -> list[UUID]:
        ensure_role(not principal.is_student)
        async with self._uow as uow:
            course = await get_course(uow, course_id)
            ensure_teacher(principal, course)
            return await uow.enrollments.get_student_ids(course_id)

    async def enroll(
        self, principal: Principal, course_id: UUID, student_id: UUID
    ) -> list[UUID]:
        ensure_role(principal.is_admin)
        async with self._uow as uow:
            await get_course(uow, course_id)
            if await uow.enrollments.exists(course_id, student_id):
                raise ConflictError(
                    "STUDENT_ALREADY_ENROLLED", "Студент уже записан на этот курс"
                )
            await uow.enrollments.add(course_id, student_id)
            return await uow.enrollments.get_student_ids(course_id)

    async def unenroll(
        self, principal: Principal, course_id: UUID, student_id: UUID
    ) -> None:
        ensure_role(principal.is_admin)
        async with self._uow as uow:
            await get_course(uow, course_id)
            if not await uow.enrollments.delete(course_id, student_id):
                raise NotFoundError(
                    "STUDENT_NOT_ENROLLED", "Студент не записан на этот курс"
                )
