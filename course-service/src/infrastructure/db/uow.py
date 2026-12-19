from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm.exc import StaleDataError

from src.application.ports import UnitOfWork
from src.domain.errors import ConflictError
from src.infrastructure.db.repositories import (
    SqlArtifactRepository,
    SqlAssignmentRepository,
    SqlCourseRepository,
    SqlEnrollmentRepository,
    SqlInboxRepository,
    SqlOutboxRepository,
    SqlReviewRepository,
    SqlStudentRepository,
    SqlSubmissionRepository,
)


class SqlAlchemyUnitOfWork(UnitOfWork):
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory
        self._session: AsyncSession | None = None

    async def _begin(self) -> None:
        if self._session is not None:
            raise RuntimeError("Unit of work is already active")
        self._session = self._session_factory()
        self.students = SqlStudentRepository(self._session)
        self.courses = SqlCourseRepository(self._session)
        self.enrollments = SqlEnrollmentRepository(self._session)
        self.assignments = SqlAssignmentRepository(self._session)
        self.submissions = SqlSubmissionRepository(self._session)
        self.artifacts = SqlArtifactRepository(self._session)
        self.reviews = SqlReviewRepository(self._session)
        self.outbox = SqlOutboxRepository(self._session)
        self.inbox = SqlInboxRepository(self._session)

    async def _commit(self) -> None:
        session = self._release()
        try:
            await session.commit()
        except StaleDataError as exc:
            await session.rollback()
            raise ConflictError(
                "VERSION_CONFLICT", "Данные изменились параллельно, повторите запрос"
            ) from exc
        except IntegrityError as exc:
            await session.rollback()
            raise ConflictError(
                "INTEGRITY_CONFLICT", "Данные нарушают ограничения целостности"
            ) from exc
        finally:
            await session.close()

    async def _rollback(self) -> None:
        session = self._release()
        try:
            await session.rollback()
        finally:
            await session.close()

    def _release(self) -> AsyncSession:
        if self._session is None:
            raise RuntimeError("Unit of work is not active")
        session, self._session = self._session, None
        return session
