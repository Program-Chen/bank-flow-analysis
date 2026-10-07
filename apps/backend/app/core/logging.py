import logging
from logging.handlers import RotatingFileHandler

from app.core.config import settings, ensure_data_dirs


def configure_logging() -> None:
    ensure_data_dirs()
    log_path = settings.logs_dir / "backend.log"
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
        handlers=[
            RotatingFileHandler(log_path, maxBytes=5_000_000, backupCount=5, encoding="utf-8"),
            logging.StreamHandler(),
        ],
    )

