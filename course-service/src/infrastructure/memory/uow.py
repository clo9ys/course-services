import asyncio
import copy

from src.application.ports import UnitOfWork
from src.infrastructure.memory.repositories import (
    InMemoryArtifactRepository,
    InMemoryAssignmentRepository,
    InMemoryCourseRepository,
    InMemoryEnrollmentRepository,
    InMemoryInboxRepository,
    InMemoryOutboxRepository,
    InMemoryReviewRepository,
    InMemoryStudentRepository,
    InMemorySubmissionRepository,
)
from src.infrastructure.memory.state import InMemoryState


class InMemoryStorage:
    def __init__(self) -> None:
        self.state = InMemoryState()
        self.lock = asyncio.Lock()


class InMemoryUnitOfWork(UnitOfWork):
    def __init__(self, storage: InMemoryStorage) -> None:
        self._storage = storage
        self._working: InMemoryState | None = None

    async def _begin(self) -> None:
        await self._storage.lock.acquire()
        self._working = copy.deepcopy(self._storage.state)
        self.students = InMemoryStudentRepository(self._working)
        self.courses = InMemoryCourseRepository(self._working)
        self.enrollments = InMemoryEnrollmentRepository(self._working)
        self.assignments = InMemoryAssignmentRepository(self._working)
        self.submissions = InMemorySubmissionRepository(self._working)
        self.artifacts = InMemoryArtifactRepository(self._working)
        self.reviews = InMemoryReviewRepository(self._working)
        self.outbox = InMemoryOutboxRepository(self._working)
        self.inbox = InMemoryInboxRepository(self._working)

    async def _commit(self) -> None:
        assert self._working is not None
        self._storage.state = self._working
        self._finish()

    async def _rollback(self) -> None:
        self._finish()

    def _finish(self) -> None:
        self._working = None
        self._storage.lock.release()
