import logging

from src.worker.resources import ResourcesDep

logger = logging.getLogger(__name__)


async def deliver_outbox(resources: ResourcesDep) -> int:
    delivered = await resources.outbox().process_due()
    if delivered:
        logger.info("Outbox messages processed: %d", delivered)
    return delivered


async def fail_stuck_checks(resources: ResourcesDep) -> int:
    failed = await resources.maintenance().fail_stuck_checks(resources.check_timeout)
    if failed:
        logger.warning("Checks without a result marked as failed: %d", failed)
    return failed


async def cleanup_journals(resources: ResourcesDep) -> int:
    deleted = await resources.maintenance().cleanup(resources.retention)
    logger.info("Old outbox and inbox records deleted: %d", deleted)
    return deleted
