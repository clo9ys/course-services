from typing import Protocol
from uuid import UUID


class EntityCache[T](Protocol):
    async def get(self, entity_id: UUID, /) -> T | None: ...

    async def put(self, entity: T, /) -> None: ...

    async def evict(self, entity_id: UUID, /) -> None: ...


class NoCache[T]:
    async def get(self, _entity_id: UUID, /) -> T | None:
        return None

    async def put(self, _entity: T, /) -> None:
        return None

    async def evict(self, _entity_id: UUID, /) -> None:
        return None
