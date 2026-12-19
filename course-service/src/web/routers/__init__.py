from src.web.routers.assignments import router as assignments_router
from src.web.routers.courses import enrollment_router
from src.web.routers.courses import router as courses_router
from src.web.routers.reviews import router as reviews_router
from src.web.routers.service import service_router
from src.web.routers.students import router as students_router
from src.web.routers.submissions import router as submissions_router
from src.web.routers.webhooks import router as webhooks_router

api_routers = (
    students_router,
    courses_router,
    enrollment_router,
    assignments_router,
    submissions_router,
    reviews_router,
    webhooks_router,
)

__all__ = ["api_routers", "service_router"]
