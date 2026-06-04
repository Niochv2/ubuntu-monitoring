"""SSH login event collector — tails /host_logs/auth.log for new lines each cycle."""

import logging
import os
import re

from prometheus_client import Counter

logger = logging.getLogger(__name__)

_LOG_PATH = "/host_logs/auth.log"

# Compiled once at module load — not per-line
_RE_FAILED = re.compile(r"Failed password for")
_RE_SUCCESS = re.compile(r"Accepted (?:password|publickey) for")

_failed_counter = Counter(
    "homelab_failed_ssh_logins_total",
    "Total failed SSH login attempts detected since exporter start",
)
_success_counter = Counter(
    "homelab_successful_ssh_logins_total",
    "Total successful SSH logins detected since exporter start",
)


class SecurityCollector:
    """
    Tails /host_logs/auth.log and counts SSH login events.

    Uses a seek-based mechanism to read only NEW lines each cycle.
    Handles log rotation by detecting inode changes or file size decreases.
    """

    def __init__(self, log_path: str = _LOG_PATH) -> None:
        self._log_path: str = log_path
        self._last_position: int = 0
        self._last_inode: int | None = None
        self._init_position()

    def _init_position(self) -> None:
        """Seek to end of file on startup to avoid replaying historical events."""
        try:
            stat = os.stat(self._log_path)
            self._last_position = stat.st_size
            self._last_inode = stat.st_ino
            logger.info(
                "SecurityCollector initialized: tailing %s from byte %d",
                self._log_path,
                self._last_position,
            )
        except FileNotFoundError:
            logger.warning(
                "SecurityCollector: %s not found at startup — will retry each cycle",
                self._log_path,
            )

    def _check_rotation(self, current_stat: os.stat_result) -> bool:
        """Return True if the log file has been rotated or truncated."""
        if self._last_inode is None:
            return False
        return (
            current_stat.st_ino != self._last_inode
            or current_stat.st_size < self._last_position
        )

    def collect(self) -> None:
        try:
            stat = os.stat(self._log_path)
        except FileNotFoundError:
            logger.warning(
                "SecurityCollector: %s not found — skipping cycle", self._log_path
            )
            return

        if self._check_rotation(stat):
            logger.info(
                "SecurityCollector: log rotation detected (inode %s -> %s), resetting position",
                self._last_inode,
                stat.st_ino,
            )
            self._last_position = 0

        self._last_inode = stat.st_ino

        if stat.st_size == self._last_position:
            logger.debug("SecurityCollector: no new data in %s", self._log_path)
            return

        with open(self._log_path, "r", encoding="utf-8", errors="replace") as f:
            f.seek(self._last_position)
            failed_count = 0
            success_count = 0
            for line in f:
                if _RE_FAILED.search(line):
                    failed_count += 1
                elif _RE_SUCCESS.search(line):
                    success_count += 1
            # Update position only on success — retry same range if read fails
            self._last_position = f.tell()

        if failed_count:
            _failed_counter.inc(failed_count)
        if success_count:
            _success_counter.inc(success_count)

        if failed_count or success_count:
            logger.info(
                "SecurityCollector: +%d failed, +%d successful SSH events",
                failed_count,
                success_count,
            )
