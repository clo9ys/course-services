from uuid import uuid4

from src.application.queries import PageQuery
from src.application.students import NewStudent, StudentService
from tests.unit.fakes import World, error_code


async def test_create_student_and_reject_same_email() -> None:
    world = World()
    service = StudentService(world.uow(), world.clock)
    student = await service.create(
        world.admin, NewStudent("Иван Петров", "Ivan@Example.com")
    )
    assert student.email == "ivan@example.com"
    assert student.created_at == world.clock()
    assert await service.get(world.admin, student.id) == student
    again = service.create(world.admin, NewStudent("Другой Иван", "IVAN@example.com"))
    assert await error_code(again) == "STUDENT_EMAIL_TAKEN"
    page = await service.list_students(world.admin, PageQuery())
    assert page.items == [student]
    missing = service.get(world.admin, uuid4())
    assert await error_code(missing) == "STUDENT_NOT_FOUND"


async def test_only_admin_manages_students() -> None:
    world = World()
    service = StudentService(world.uow(), world.clock)
    for principal in (world.professor, world.student):
        for operation in (
            service.create(principal, NewStudent("Иван Петров", "ivan@example.com")),
            service.list_students(principal, PageQuery()),
            service.get(principal, uuid4()),
        ):
            assert await error_code(operation) == "ACCESS_FORBIDDEN"
