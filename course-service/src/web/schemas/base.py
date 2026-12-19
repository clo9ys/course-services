from typing import Any, Self

from pydantic import BaseModel, ConfigDict, model_validator

from src.application.queries import Page


class BaseSchemaModel(BaseModel):
    model_config = ConfigDict(
        from_attributes=True,
        validate_assignment=True,
        populate_by_name=True,
    )


class InputModel(BaseSchemaModel):
    model_config = ConfigDict(extra="forbid")


class PatchModel(InputModel):
    @model_validator(mode="after")
    def check_fields(self) -> Self:
        if not self.model_fields_set:
            raise ValueError("Нужно передать хотя бы одно поле")
        nulls = [name for name in self.model_fields_set if getattr(self, name) is None]
        if nulls:
            raise ValueError(f"Поля не могут быть null: {', '.join(sorted(nulls))}")
        return self


class ServiceInfo(BaseSchemaModel):
    healthy: bool = True


class Pagination(BaseSchemaModel):
    offset: int
    limit: int
    total: int


class Error(BaseSchemaModel):
    code: str
    message: str
    status: int
    path: str
    request_id: str


def page_payload(page: Page[Any]) -> dict[str, Any]:
    return {
        "data": page.items,
        "pagination": {
            "offset": page.offset,
            "limit": page.limit,
            "total": page.total,
        },
    }
