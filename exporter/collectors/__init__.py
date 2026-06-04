"""Collector protocol definition for all homelab metric collectors."""

from typing import Protocol


class Collector(Protocol):
    """Protocol that all metric collectors must satisfy."""

    def collect(self) -> None:
        """Read system state and update Prometheus metrics."""
        ...
