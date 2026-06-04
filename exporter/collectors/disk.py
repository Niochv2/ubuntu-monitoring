"""Disk usage collector for the host filesystem mounted at /host_fs."""

import logging

import psutil
from prometheus_client import Gauge

logger = logging.getLogger(__name__)

_HOST_FS_PATH = "/host_fs"

_disk_gauge = Gauge(
    "homelab_disk_usage_percent",
    "Disk utilization as a percentage for the host root filesystem",
    labelnames=["mountpoint"],
)


class DiskCollector:
    def collect(self) -> None:
        try:
            usage = psutil.disk_usage(_HOST_FS_PATH)
        except FileNotFoundError:
            logger.warning(
                "Host filesystem not mounted at %s — is the volume configured?",
                _HOST_FS_PATH,
            )
            return
        _disk_gauge.labels(mountpoint="/").set(usage.percent)
        logger.debug("Disk usage at %s: %.1f%%", _HOST_FS_PATH, usage.percent)
