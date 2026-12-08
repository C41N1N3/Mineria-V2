"""
Mineria Structured Logging Subsystem
Governed by MINERIA_MASTER_DEVELOPMENT_PROMPT_LOSSLESS.md (CORE-005)
"""

import logging
import sys
from pathlib import Path

DEFAULT_LOG_FORMAT = "[%(asctime)s] [%(levelname)s] [%(name)s]: %(message)s"
DATE_FORMAT = "%Y-%m-%d %H:%M:%S"

_initialized = False

def setup_logging(log_file: str = None, level: int = logging.INFO) -> None:
    """Configures the root Mineria logger with console and optional file handlers."""
    global _initialized
    logger = logging.getLogger("mineria")
    logger.setLevel(level)
    logger.propagate = False

    formatter = logging.Formatter(DEFAULT_LOG_FORMAT, datefmt=DATE_FORMAT)

    if not _initialized:
        # Console Handler
        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setFormatter(formatter)
        console_handler.setLevel(level)
        logger.addHandler(console_handler)
        _initialized = True

    # File Handler (can be attached even after default console initialization)
    if log_file:
        log_path = Path(log_file).resolve()
        existing_paths = {
            Path(h.baseFilename).resolve()
            for h in logger.handlers
            if isinstance(h, logging.FileHandler)
        }
        if log_path not in existing_paths:
            log_path.parent.mkdir(parents=True, exist_ok=True)
            file_handler = logging.FileHandler(str(log_path), mode='a', encoding='utf-8')
            file_handler.setFormatter(formatter)
            file_handler.setLevel(level)
            logger.addHandler(file_handler)

def get_logger(name: str = "mineria") -> logging.Logger:
    """Returns a namespaced child logger under 'mineria'."""
    if not _initialized:
        setup_logging()
    if name == "mineria":
        return logging.getLogger("mineria")
    return logging.getLogger(f"mineria.{name}")

if __name__ == "__main__":
    setup_logging()
    log = get_logger("test")
    log.info("Mineria structured logging initialized successfully.")
