import asyncio

import pytest

from src.domain.errors import ConflictError
from tests.unit.fakes import World


async def test_rollback_discards_changes() -> None:
    world = World()
    course = await world.course()
    with pytest.raises(ConflictError):
        async with world.uow() as uow:
            stored = await uow.courses.get(course.id)
            assert stored is not None
            stored.title = "Изменённое название курса"
            await uow.courses.update(stored)
            raise ConflictError("TEST", "boom")
    async with world.uow() as uow:
        stored = await uow.courses.get(course.id)
    assert stored is not None and stored.title == course.title


async def test_transactions_are_serialized() -> None:
    world = World()
    course = await world.course()
    order: list[str] = []

    async def transaction(name: str) -> None:
        async with world.uow() as uow:
            order.append(f"{name}:start")
            await asyncio.sleep(0.01)
            await uow.courses.get(course.id)
            order.append(f"{name}:end")

    await asyncio.gather(transaction("a"), transaction("b"))
    assert order == ["a:start", "a:end", "b:start", "b:end"]
