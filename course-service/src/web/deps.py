from collections.abc import Awaitable, Callable
from typing import Annotated, cast
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import Depends, Header, Path, Query, Request, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from src.application.assignments import AssignmentService
from src.application.check_reports import CheckReportService
from src.application.courses import CourseService
from src.application.ports import UnitOfWork
from src.application.principal import Principal
from src.application.queries import PageQuery
from src.application.reviews import ReviewService
from src.application.students import StudentService
from src.application.submissions import SubmissionService
from src.core.config import Settings
from src.domain.enums import Role
from src.domain.errors import AccessDeniedError, InvalidDataError
from src.infrastructure.db.database import DatabaseManager
from src.infrastructure.db.uow import SqlAlchemyUnitOfWork
from src.infrastructure.rate_limit import RateLimiter
from src.web.errors import RateLimitExceededError
from src.web.security import AuthenticationError, decode_token

bearer = HTTPBearer(auto_error=False, bearerFormat="JWT")


def get_app_settings(request: Request) -> Settings:
    return cast(Settings, request.app.state.settings)


SettingsDep = Annotated[Settings, Depends(get_app_settings)]


def get_uow(request: Request) -> UnitOfWork:
    db = cast(DatabaseManager, request.app.state.db)
    return SqlAlchemyUnitOfWork(db.session_factory)


UowDep = Annotated[UnitOfWork, Depends(get_uow)]


def get_principal(
    settings: SettingsDep,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> Principal:
    if credentials is None:
        raise AuthenticationError("TOKEN_MISSING", "Токен отсутствует")
    return decode_token(credentials.credentials, settings.auth)


CurrentUser = Annotated[Principal, Depends(get_principal)]


def require_roles(*roles: Role) -> Callable[[Principal], Principal]:
    def dependency(principal: CurrentUser) -> Principal:
        if principal.role not in roles:
            raise AccessDeniedError(
                "ACCESS_FORBIDDEN", "Недостаточно прав для выполнения операции"
            )
        return principal

    return dependency


AdminUser = Annotated[Principal, Depends(require_roles(Role.ADMIN))]
StaffUser = Annotated[Principal, Depends(require_roles(Role.ADMIN, Role.PROFESSOR))]
StudentUser = Annotated[Principal, Depends(require_roles(Role.STUDENT))]


def rate_limit(scope: str) -> Callable[..., Awaitable[None]]:
    async def dependency(
        request: Request,
        response: Response,
        principal: CurrentUser,
        settings: SettingsDep,
    ) -> None:
        limits = settings.rate_limit
        if not limits.enabled:
            return
        limiter = cast(RateLimiter, request.app.state.rate_limiter)
        limit = limits.submissions if scope == "submissions" else limits.requests
        result = await limiter.hit(
            f"{scope}:{principal.user_id}", limit, limits.window_seconds
        )
        if not result.allowed:
            raise RateLimitExceededError(result)
        response.headers["X-RateLimit-Limit"] = str(result.limit)
        response.headers["X-RateLimit-Remaining"] = str(result.remaining)

    return dependency


def require_idempotency_key(
    key: Annotated[
        str | None,
        Header(
            alias="Idempotency-Key",
            description="Обязательный UUID, свой для каждого нового запроса",
        ),
    ] = None,
) -> UUID:
    if key is None:
        raise InvalidDataError(
            "IDEMPOTENCY_KEY_MISSING", "Заголовок Idempotency-Key обязателен"
        )
    try:
        return UUID(key)
    except ValueError as exc:
        raise InvalidDataError(
            "IDEMPOTENCY_KEY_INVALID", "Idempotency-Key должен быть UUID"
        ) from exc


IdempotencyKey = Annotated[UUID, Depends(require_idempotency_key)]


def page_query(fields: tuple[str, ...], default: str) -> Callable[..., PageQuery]:
    pattern = rf"^({'|'.join(fields)}):(asc|desc)$"

    def dependency(
        offset: Annotated[int, Query(ge=0, description="Смещение от начала")] = 0,
        limit: Annotated[
            int, Query(ge=1, le=100, description="Количество элементов")
        ] = 10,
        sort: Annotated[
            str, Query(pattern=pattern, description="Сортировка поле:направление")
        ] = default,
    ) -> PageQuery:
        field, direction = sort.split(":")
        return PageQuery(
            offset=offset, limit=limit, sort_by=field, descending=direction == "desc"
        )

    return dependency


def get_student_service(uow: UowDep) -> StudentService:
    return StudentService(uow)


def get_course_service(request: Request, uow: UowDep) -> CourseService:
    return CourseService(uow, cache=request.app.state.course_cache)


def get_assignment_service(request: Request, uow: UowDep) -> AssignmentService:
    return AssignmentService(
        uow,
        cache=request.app.state.assignment_cache,
        courses=request.app.state.course_cache,
    )


def get_submission_service(uow: UowDep, settings: SettingsDep) -> SubmissionService:
    return SubmissionService(uow, ZoneInfo(settings.rules.timezone))


def get_review_service(uow: UowDep, settings: SettingsDep) -> ReviewService:
    return ReviewService(uow, ZoneInfo(settings.rules.timezone))


def get_check_report_service(uow: UowDep) -> CheckReportService:
    return CheckReportService(uow)


StudentServiceDep = Annotated[StudentService, Depends(get_student_service)]
CourseServiceDep = Annotated[CourseService, Depends(get_course_service)]
AssignmentServiceDep = Annotated[AssignmentService, Depends(get_assignment_service)]
SubmissionServiceDep = Annotated[SubmissionService, Depends(get_submission_service)]
ReviewServiceDep = Annotated[ReviewService, Depends(get_review_service)]
CheckReportServiceDep = Annotated[CheckReportService, Depends(get_check_report_service)]


ResourceId = Annotated[UUID, Path(alias="id")]
