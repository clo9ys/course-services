from dataclasses import dataclass
from uuid import UUID

from src.domain.enums import Role


@dataclass(frozen=True)
class Principal:
    user_id: UUID
    role: Role

    @property
    def is_admin(self) -> bool:
        return self.role is Role.ADMIN

    @property
    def is_professor(self) -> bool:
        return self.role is Role.PROFESSOR

    @property
    def is_student(self) -> bool:
        return self.role is Role.STUDENT
