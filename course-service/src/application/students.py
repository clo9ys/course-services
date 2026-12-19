from dataclasses import dataclass
from uuid import UUID

from src.application.access import ensure_role
from src.application.ports import Clock, UnitOfWork
from src.application.principal import Principal
from src.application.queries import Page, PageQuery
from src.domain.errors import ConflictError, NotFoundError
from src.domain.models import Student, utcnow


@dataclass(frozen=True)
class NewStudent:
    full_name: str
    email: str


class StudentService:
    def __init__(self, uow: UnitOfWork, clock: Clock = utcnow) -> None:
        self._uow = uow
        self._clock = clock

    async def create(self, principal: Principal, data: NewStudent) -> Student:
        ensure_role(principal.is_admin)
        student = Student(
            full_name=data.full_name,
            email=data.email.lower(),
            created_at=self._clock(),
        )
        async with self._uow as uow:
            if await uow.students.email_exists(student.email):
                raise ConflictError(
                    "STUDENT_EMAIL_TAKEN", "Студент с такой почтой уже существует"
                )
            await uow.students.add(student)
        return student

    async def list_students(
        self, principal: Principal, query: PageQuery
    ) -> Page[Student]:
        ensure_role(principal.is_admin)
        async with self._uow as uow:
            return await uow.students.get_page(query)

    async def get(self, principal: Principal, student_id: UUID) -> Student:
        ensure_role(principal.is_admin)
        async with self._uow as uow:
            student = await uow.students.get(student_id)
        if student is None:
            raise NotFoundError("STUDENT_NOT_FOUND", "Студент не существует")
        return student
