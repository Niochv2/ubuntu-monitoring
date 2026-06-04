"""CPU usage collector using psutil."""

import logging

import psutil
from prometheus_client import Gauge

logger = logging.getLogger(__name__)

_cpu_gauge = Gauge(
    "homelab_cpu_usage_percent",
    "Current CPU utilization as a percentage (1-second blocking sample)",
)


class CpuCollector:
    def collect(self) -> None:
        usage: float = psutil.cpu_percent(interval=1)
        _cpu_gauge.set(usage)
        logger.debug("CPU usage: %.1f%%", usage)
