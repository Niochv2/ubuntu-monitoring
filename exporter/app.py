"""
Homelab Prometheus Exporter — main entrypoint.

Starts an HTTP server on port 8000 and runs all collectors
in a loop every SCRAPE_INTERVAL seconds.
"""

import logging
import os
import signal
import time

from prometheus_client import start_http_server

from .collectors import Collector
from .collectors.cpu import CpuCollector
from .collectors.disk import DiskCollector
from .collectors.docker_stats import DockerStatsCollector
from .collectors.ram import RamCollector
from .collectors.security import SecurityCollector

_PORT: int = int(os.environ.get("EXPORTER_PORT", "8000"))
_SCRAPE_INTERVAL: int = int(os.environ.get("EXPORTER_SCRAPE_INTERVAL", "15"))
_LOG_LEVEL: str = os.environ.get("EXPORTER_LOG_LEVEL", "INFO").upper()


def _configure_logging() -> None:
    """Configure root logger with timestamp, level, and module name."""
    logging.basicConfig(
        level=getattr(logging, _LOG_LEVEL, logging.INFO),
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%dT%H:%M:%S",
    )


def _build_collectors() -> list[Collector]:
    """Instantiate all metric collectors once; reused across all cycles."""
    return [
        CpuCollector(),
        RamCollector(),
        DiskCollector(),
        DockerStatsCollector(),
        SecurityCollector(),
    ]


def _run_collectors(collectors: list[Collector], logger: logging.Logger) -> None:
    """Run all collectors once; a single failure never aborts the others."""
    for collector in collectors:
        try:
            collector.collect()
        except Exception as exc:
            logger.error(
                "Unhandled exception in %s.collect(): %s",
                type(collector).__name__,
                exc,
                exc_info=True,
            )


def main() -> None:
    _configure_logging()
    logger = logging.getLogger(__name__)

    logger.info(
        "Starting homelab Prometheus exporter on port %d "
        "(scrape interval: %ds, log level: %s)",
        _PORT,
        _SCRAPE_INTERVAL,
        _LOG_LEVEL,
    )

    # Non-blocking — prometheus_client starts the HTTP server in a daemon thread
    start_http_server(_PORT)
    logger.info("Prometheus HTTP server listening on :%d/metrics", _PORT)

    collectors = _build_collectors()
    logger.info(
        "Initialized %d collectors: %s",
        len(collectors),
        ", ".join(type(c).__name__ for c in collectors),
    )

    _shutdown = False

    def _handle_signal(signum: int, _frame: object) -> None:
        nonlocal _shutdown
        logger.info("Received signal %d, shutting down after current cycle", signum)
        _shutdown = True

    signal.signal(signal.SIGTERM, _handle_signal)
    signal.signal(signal.SIGINT, _handle_signal)

    while not _shutdown:
        cycle_start = time.monotonic()
        logger.debug("Starting collection cycle")

        _run_collectors(collectors, logger)

        elapsed = time.monotonic() - cycle_start
        sleep_time = max(0.0, _SCRAPE_INTERVAL - elapsed)
        logger.debug(
            "Collection cycle completed in %.2fs, sleeping %.2fs",
            elapsed,
            sleep_time,
        )

        # Sleep in 0.5s increments to stay responsive to SIGTERM within Docker's
        # 10s stop grace period — avoids waiting up to SCRAPE_INTERVAL seconds
        deadline = time.monotonic() + sleep_time
        while not _shutdown and time.monotonic() < deadline:
            time.sleep(0.5)

    logger.info("Exporter shut down cleanly")


if __name__ == "__main__":
    main()
