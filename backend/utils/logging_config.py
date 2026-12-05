"""Logging setup shared by the API and the command-line scripts."""

from __future__ import annotations

import logging.config

_FORMAT = "%(asctime)s %(levelname)-8s %(name)s: %(message)s"


def configure_logging(level: str = "INFO") -> None:
    """Configure the ``fusionml`` logger hierarchy. Safe to call more than once."""
    logging.config.dictConfig(
        {
            "version": 1,
            "disable_existing_loggers": False,
            "formatters": {"standard": {"format": _FORMAT}},
            "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "standard"}},
            "loggers": {"fusionml": {"handlers": ["console"], "level": level, "propagate": False}},
        }
    )


def get_logger(name: str) -> logging.Logger:
    """Return a child of the ``fusionml`` logger, e.g. ``get_logger("api")`` -> ``fusionml.api``."""
    return logging.getLogger(f"fusionml.{name}")
