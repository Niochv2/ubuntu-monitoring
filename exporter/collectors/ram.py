"""RAM usage collector using psutil."""

import logging

import psutil
from prometheus_client import Gauge

logger = logging.getLogger(__name__)

_ram_gauge = Gauge(
    "homelab_memory_usage_percent",
    "Current RAM utilization as a percentage",
)


class RamCollector:
    def collect(self) -> None:
        mem = psutil.virtual_memory()
        _ram_gauge.set(mem.percent)
        logger.debug("RAM usage: %.1f%%", mem.percent)
