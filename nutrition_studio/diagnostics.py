"""Application-owned rotating diagnostics, independent of Tk and workbook data."""
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path


def get_logger(module):
    return logging.getLogger("NutritionStudio." + module)


def configure_logging(path):
    """Return an owned handler; failures leave normal stderr logging available."""
    logger = logging.getLogger("NutritionStudio")
    logger.setLevel(logging.INFO)
    try:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(path, maxBytes=1_000_000, backupCount=3, encoding="utf-8")
    except OSError:
        logger.warning("Unable to open the diagnostic log; using stderr", exc_info=True)
        handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logger.addHandler(handler)
    return handler


def close_logging(handler):
    if handler is not None:
        logging.getLogger("NutritionStudio").removeHandler(handler)
        handler.close()
