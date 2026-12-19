import logging
import logging.config
from pathlib import Path

import yaml

from src.core.context import request_id_var


class RequestIdFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = request_id_var.get()
        return True


def configure_logging(path: Path = Path("log-config.yaml")) -> None:
    logging.config.dictConfig(yaml.safe_load(path.read_text(encoding="utf-8")))
