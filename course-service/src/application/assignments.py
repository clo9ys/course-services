from dataclasses import dataclass
from datetime import date
from uuid import UUID

from src.application.access import (
    ensure_can_view_course,
    ensure_teacher,
    get_assignment,
    get_course,
    visible_course_ids,
)
from src.application.cache import EntityCache, NoCache
from src.application.ports import Clock, UnitOfWork
from src.application.principal import Principal
from src.application.queries import AssignmentFilter, Page, PageQuery
from src.domain.models import Assignment, Course, utcnow


@dataclass(frozen=True)
class NewAssignment:
    course_id: UUID
    title: str
    attempts_limit: int
    date_start: date
    date_end: date
    description: str = ""
    materials_url: str | None = None


@dataclass(frozen=True)
class AssignmentChanges:
    title: str | None = None
    description: str | None = None
    attempts_limit: int | None = None
    date_start: date | None = None
    date_end: date | None = None
    materials_url: str | None = None


class AssignmentService:
    def __init__(
        self,
        uow: UnitOfWork,
        clock: Clock = utcnow,
        cache: EntityCache[Assignment] | None = None,
        courses: EntityCache[Course] | None = None,
    ) -> None:
        self._uow = uow
        self._clock = clock
        self._cache = cache or NoCache[Assignment]()
        self._courses = courses or NoCache[Course]()

    async def list_assignments(
        self, principal: Principal, course_id: UUID | None, query: PageQuery
    ) -> Page[Assignment]:
        async with self._uow as uow:
            course_ids = await visible_course_ids(uow, principal)
            filter_ = AssignmentFilter(course_id=course_id, course_ids=course_ids)
            return await uow.assignments.get_page(filter_, query)

    async def create(self, principal: Principal, data: NewAssignment) -> Assignment:
        now = self._clock()
        assignment = Assignment(
            course_id=data.course_id,
            title=data.title,
            attempts_limit=data.attempts_limit,
            date_start=data.date_start,
            date_end=data.date_end,
            description=data.description,
            materials_url=data.materials_url,
            created_at=now,
            updated_at=now,
        )
        assignment.check_dates()
        async with self._uow as uow:
            course = await get_course(uow, data.course_id)
            ensure_teacher(principal, course)
            await uow.assignments.add(assignment)
        return assignment

    async def get(self, principal: Principal, assignment_id: UUID) -> Assignment:
        cached = await self._cache.get(assignment_id)
        async with self._uow as uow:
            assignment = cached or await get_assignment(uow, assignment_id)
            cached_course = await self._courses.get(assignment.course_id)
            course = cached_course or await get_course(uow, assignment.course_id)
            await ensure_can_view_course(uow, principal, course)
        if cached is None:
            await self._cache.put(assignment)
        if cached_course is None:
            await self._courses.put(course)
        return assignment

    async def update(
        self, principal: Principal, assignment_id: UUID, changes: AssignmentChanges
    ) -> Assignment:
        async with self._uow as uow:
            assignment = await get_assignment(uow, assignment_id)
            ensure_teacher(principal, await get_course(uow, assignment.course_id))
            if changes.title is not None:
                assignment.title = changes.title
            if changes.description is not None:
                assignment.description = changes.description
            if changes.attempts_limit is not None:
                assignment.attempts_limit = changes.attempts_limit
            if changes.date_start is not None:
                assignment.date_start = changes.date_start
            if changes.date_end is not None:
                assignment.date_end = changes.date_end
            if changes.materials_url is not None:
                assignment.materials_url = changes.materials_url
            assignment.check_dates()
            assignment.updated_at = self._clock()
            await uow.assignments.update(assignment)
        await self._cache.evict(assignment_id)
        return assignment

    async def delete(self, principal: Principal, assignment_id: UUID) -> None:
        async with self._uow as uow:
            assignment = await get_assignment(uow, assignment_id)
            ensure_teacher(principal, await get_course(uow, assignment.course_id))
            await uow.assignments.delete(assignment_id)
        await self._cache.evict(assignment_id)
