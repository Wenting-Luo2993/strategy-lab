"""Logging configuration for structured JSON logging."""

import logging.config
import json
from typing import TYPE_CHECKING, Any, Callable, Dict
from pathlib import Path

if TYPE_CHECKING:
    from vibe.trading_bot.core.owned_logging import LoggingRecoveryBinding, OwnedLoggingSource


class JSONFormatter(logging.Formatter):
    """Custom formatter that outputs JSON format."""

    def format(self, record: logging.LogRecord) -> str:
        """Format log record as JSON."""
        log_data = {
            "timestamp": self.formatTime(record),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }

        # Add extra fields if present
        if hasattr(record, "meta") and record.meta:
            log_data["meta"] = record.meta

        # Add exception info if present
        if record.exc_info:
            log_data["exception"] = self.formatException(record.exc_info)

        return json.dumps(log_data)


def get_logging_config(
    log_level: str = "INFO",
    log_dir: str = "./logs",
    *,
    file_handler_factory: Callable[[], logging.FileHandler] | None = None,
) -> Dict[str, Any]:
    """Get logging configuration dictionary.

    Args:
        log_level: Logging level (DEBUG, INFO, WARNING, ERROR, CRITICAL)
        log_dir: Directory for log files
        file_handler_factory: Explicit selected file-handler factory, otherwise legacy rotation

    Returns:
        Logging configuration dictionary for logging.config.dictConfig
    """
    # Create log directory if it doesn't exist
    if file_handler_factory is None:
        Path(log_dir).mkdir(parents=True, exist_ok=True)

    config = {
        "version": 1,
        "disable_existing_loggers": False,
        "formatters": {
            "standard": {
                "format": "%(asctime)s - %(name)s - %(levelname)s - %(message)s"
            },
            "json": {
                "()": JSONFormatter,
            },
        },
        "handlers": {
            "console": {
                "class": "logging.StreamHandler",
                "level": log_level,
                "formatter": "standard",
                "stream": "ext://sys.stdout",
            },
            "file": {
                "class": "logging.handlers.RotatingFileHandler",
                "level": "DEBUG",
                "formatter": "json",
                "filename": f"{log_dir}/trading_bot.log",
                "maxBytes": 10 * 1024 * 1024,  # 10 MB
                "backupCount": 5,
            },
        },
        "loggers": {
            "vibe": {
                "level": log_level,
                "handlers": ["console", "file"],
                "propagate": False,
            },
        },
        "root": {
            "level": log_level,
            "handlers": ["console", "file"],
        },
    }
    if file_handler_factory is not None:
        config["handlers"]["file"] = {
            "()": file_handler_factory, "level": "DEBUG", "formatter": "json",
        }
    return config


def configure_logging(
    log_level: str = "INFO", log_dir: str = "./logs", *,
    file_handler_factory: Callable[[], logging.FileHandler] | None = None,
) -> None:
    """Configure logging system.

    Args:
        log_level: Logging level (DEBUG, INFO, WARNING, ERROR, CRITICAL)
        log_dir: Directory for log files
        file_handler_factory: Explicit selected file-handler factory, otherwise legacy rotation
    """
    config = get_logging_config(log_level, log_dir, file_handler_factory=file_handler_factory)
    logging.config.dictConfig(config)


def get_log_directory(environment: str) -> Path:
    return Path("./logs" if environment == "development" else f"./logs/{environment}")


# Alias for backward compatibility
def setup_logging(level: str = "INFO", environment: str = "development") -> None:
    """Setup logging (alias for configure_logging).

    Args:
        level: Logging level (DEBUG, INFO, WARNING, ERROR, CRITICAL)
        environment: Environment name (for log directory organization)
    """
    configure_logging(log_level=level, log_dir=str(get_log_directory(environment)))


def setup_owned_logging(
    level: str = "INFO", environment: str = "development", *,
    recovery: "LoggingRecoveryBinding | None" = None,
) -> "OwnedLoggingSource":
    from vibe.trading_bot.core.owned_logging import OwnedLoggingSource, OwnedRotatingFileHandler

    log_dir = get_log_directory(environment)
    created: list[OwnedRotatingFileHandler] = []

    def create_handler() -> OwnedRotatingFileHandler:
        if recovery is None:
            log_dir.mkdir(parents=True, exist_ok=True)
        handler = OwnedRotatingFileHandler(
            str(log_dir / "trading_bot.log"), maxBytes=10 * 1024 * 1024, backupCount=5,
            recovery=recovery,
        )
        created.append(handler)
        return handler

    try:
        configure_logging(level, str(log_dir), file_handler_factory=create_handler)
        return OwnedLoggingSource(created[0])
    except BaseException:
        for handler in created:
            handler.close()
        raise
