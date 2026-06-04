"""Docker container statistics collector using the Docker SDK."""

import logging

import docker
import docker.errors
from prometheus_client import Gauge

logger = logging.getLogger(__name__)

_running_gauge = Gauge(
    "homelab_docker_running_containers",
    "Number of currently running Docker containers",
)
_stopped_gauge = Gauge(
    "homelab_docker_stopped_containers",
    "Number of currently stopped (exited/created) Docker containers",
)
_restarts_gauge = Gauge(
    "homelab_docker_total_restarts",
    "Total restart count across all Docker containers",
)


class DockerStatsCollector:
    """Collects Docker container metrics via the Docker SDK unix socket."""

    def __init__(self) -> None:
        self._client: docker.DockerClient | None = None
        self._connect()

    def _connect(self) -> None:
        try:
            self._client = docker.from_env()
            self._client.ping()
            logger.info("DockerStatsCollector connected to Docker daemon")
        except Exception as exc:
            logger.warning(
                "DockerStatsCollector cannot connect to Docker daemon: %s. "
                "Docker metrics will be unavailable until next cycle.",
                exc,
            )
            self._client = None

    def collect(self) -> None:
        if self._client is None:
            self._connect()
            if self._client is None:
                return

        try:
            containers = self._client.containers.list(all=True)
            running = sum(1 for c in containers if c.status == "running")
            stopped = sum(1 for c in containers if c.status != "running")
            restarts = sum(c.attrs.get("RestartCount", 0) for c in containers)
            _running_gauge.set(running)
            _stopped_gauge.set(stopped)
            _restarts_gauge.set(restarts)
            logger.debug(
                "Docker: %d running, %d stopped, %d total restarts",
                running,
                stopped,
                restarts,
            )
        except docker.errors.DockerException as exc:
            logger.error(
                "DockerStatsCollector.collect failed (will retry next cycle): %s",
                exc,
            )
            # Force reconnect on next cycle in case the socket was re-created
            self._client = None
