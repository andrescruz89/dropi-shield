"""Configuración de logging estructurado."""

import logging


def setup_logging(level: int = logging.INFO) -> logging.Logger:
    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    logger = logging.getLogger("dropi_copilot")
    logger.setLevel(level)
    return logger


logger = setup_logging()
