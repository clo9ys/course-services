from taskiq import TaskiqScheduler
from taskiq.schedule_sources import LabelScheduleSource

from src.core.config import get_settings
from src.core.logging import configure_logging
from src.worker.broker import create_broker

configure_logging()
broker = create_broker(get_settings())
scheduler = TaskiqScheduler(broker, sources=[LabelScheduleSource(broker)])
