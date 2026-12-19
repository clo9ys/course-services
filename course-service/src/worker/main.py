from taskiq import TaskiqScheduler
from taskiq.schedule_sources import LabelScheduleSource

from src.core.config import get_settings
from src.worker.broker import create_broker

broker = create_broker(get_settings())
scheduler = TaskiqScheduler(broker, sources=[LabelScheduleSource(broker)])
