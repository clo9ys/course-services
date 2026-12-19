from collections.abc import Callable

from taskiq import (
    AsyncBroker,
    InMemoryBroker,
    SmartRetryMiddleware,
    TaskiqEvents,
    TaskiqState,
)
from taskiq_redis import RedisAsyncResultBackend, RedisStreamBroker

from src.core.config import Settings
from src.worker.resources import WorkerResources, build_resources
from src.worker.tasks import cleanup_journals, deliver_outbox, fail_stuck_checks

RESULT_TTL_SECONDS = 3600
STREAM_LENGTH = 10_000


def _build_transport(settings: Settings) -> AsyncBroker:
    if not settings.redis.url:
        return InMemoryBroker(await_inplace=True)
    return RedisStreamBroker(
        settings.redis.url,
        queue_name="course-service",
        consumer_group_name="course-service-workers",
        maxlen=STREAM_LENGTH,
    ).with_result_backend(
        RedisAsyncResultBackend(settings.redis.url, result_ex_time=RESULT_TTL_SECONDS)
    )


def create_broker(
    settings: Settings,
    resources_factory: Callable[[Settings], WorkerResources] = build_resources,
) -> AsyncBroker:
    worker = settings.worker
    broker = _build_transport(settings).with_middlewares(
        SmartRetryMiddleware(
            default_retry_count=worker.retry_count,
            default_retry_label=True,
            default_delay=worker.retry_delay_seconds,
            use_delay_exponent=True,
            use_jitter=True,
        )
    )

    async def startup(state: TaskiqState) -> None:
        state.resources = resources_factory(settings)

    async def shutdown(state: TaskiqState) -> None:
        await state.resources.close()

    broker.add_event_handler(TaskiqEvents.WORKER_STARTUP, startup)
    broker.add_event_handler(TaskiqEvents.WORKER_SHUTDOWN, shutdown)

    broker.register_task(
        deliver_outbox,
        task_name="deliver_outbox",
        schedule=[{"interval": worker.outbox_interval_seconds}],
    )
    broker.register_task(
        fail_stuck_checks,
        task_name="fail_stuck_checks",
        schedule=[{"interval": worker.stuck_interval_seconds}],
    )
    broker.register_task(
        cleanup_journals,
        task_name="cleanup_journals",
        schedule=[{"cron": worker.cleanup_cron}],
    )
    return broker
