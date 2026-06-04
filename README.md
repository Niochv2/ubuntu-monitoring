# homelab-monitoring

A lightweight, self-contained monitoring stack for an Ubuntu homelab server. Built around a custom Prometheus exporter written in Python, with Grafana for visualization — deployed entirely via Docker Compose.

The goal was to build something production-quality at a small scale: clean separation of concerns, security-conscious defaults, and every design decision made deliberately rather than by cargo-culting a tutorial.

---

## Architecture

```mermaid
flowchart LR
    subgraph exp["prometheus-exporter :8000"]
        cpu[CpuCollector]
        ram[RamCollector]
        disk[DiskCollector]
        docker[DockerCollector]
        sec[SecurityCollector]
    end

    prom["Prometheus :9090"]
    graf["Grafana :3000"]

    exp -->|"/metrics scrape"| prom
    prom -->|"PromQL query"| graf

    hostfs["/ (host fs)"] --> cpu & ram & disk
    sock["docker.sock"] --> docker
    log["auth.log"] --> sec
```

All three services share an isolated `monitoring` bridge network. All host mounts are read-only. Nothing is exposed to the wider network except via explicit port bindings.

---

## Collected Metrics

| Metric | Type | Description |
|---|---|---|
| `homelab_cpu_usage_percent` | Gauge | CPU utilization (1-second sample) |
| `homelab_memory_usage_percent` | Gauge | RAM utilization |
| `homelab_disk_usage_percent{mountpoint="/"}` | Gauge | Root filesystem usage |
| `homelab_docker_running_containers` | Gauge | Currently running containers |
| `homelab_docker_stopped_containers` | Gauge | Stopped / exited containers |
| `homelab_docker_total_restarts` | Gauge | Cumulative restart count across all containers |
| `homelab_failed_ssh_logins_total` | Counter | Failed SSH login attempts since exporter start |
| `homelab_successful_ssh_logins_total` | Counter | Successful SSH logins since exporter start |

---

## Tech Stack

| Component | Choice | Why |
|---|---|---|
| Metrics collection | Custom Python exporter | See *Design Decisions* below |
| Metrics storage | Prometheus | Industry standard; pull model fits the single-host setup well |
| Visualization | Grafana | Best-in-class dashboarding; provisioning via YAML keeps it reproducible |
| Orchestration | Docker Compose | Appropriate complexity for a single-host homelab |
| Base image | `python:3.11-slim` | Small footprint, no Alpine glibc surprises with psutil |

---

## Design Decisions

### Custom exporter instead of `node_exporter`

The standard approach for Linux host metrics is Prometheus's own `node_exporter`, which is battle-tested and comprehensive. Here, a custom Python exporter was chosen deliberately — not because it is better, but because writing it is the point.

Building a custom exporter required understanding the Prometheus data model (gauges vs. counters, label cardinality), the pull scrape cycle, and how to write a safe, long-running Python daemon. `node_exporter` abstracts all of that away.

**Trade-off:** `node_exporter` exposes ~1000 metrics out of the box and has years of production hardening. This exporter exposes 8 hand-picked metrics and requires maintenance. For a real production environment, the answer is `node_exporter`. For learning and a portfolio, the answer is this.

---

### Collector protocol + single responsibility per file

Each metric domain lives in its own file and satisfies a `Collector` protocol — a single `collect() -> None` method. The main loop in `app.py` iterates over a list of collectors without knowing what any of them do.

```python
class Collector(Protocol):
    def collect(self) -> None: ...
```

This makes adding a new metric source trivial (create a file, register it in `app.py`), and makes each collector independently testable. A crash in one collector never kills the others — `_run_collectors` catches and logs each failure in isolation.

---

### Seek-based log tailing for SSH events

`SecurityCollector` doesn't spawn a subprocess or use `tail -f`. Instead:

1. On startup, seek to the **end** of `auth.log` — avoids replaying historical events
2. Each cycle, `stat()` the file and read only the **new bytes** since last position
3. Detect log rotation by comparing inodes and detecting file shrinkage

No external dependencies, no leaked subprocesses, and `logrotate` is handled correctly. More code than a subprocess approach, but also more predictable.

---

### Host file access without hardcoding GIDs

The exporter needs read access to two restricted host resources: `/var/run/docker.sock` (owned by the `docker` group) and `/var/log/auth.log` (mode `640`, owned by `syslog:adm`). Running as root or loosening permissions on either file are the easy options — both are security anti-patterns.

Instead, the container runs as a non-root user (`appuser`, UID 1001) and the relevant group GIDs are injected at runtime via `.env`:

```bash
DOCKER_GID=$(stat -c '%g' /var/run/docker.sock)
ADM_GID=$(stat -c '%g' /var/log/auth.log)
```

```yaml
# docker-compose.yml
group_add:
  - "${DOCKER_GID}"
  - "${ADM_GID}"
```

The container gets exactly the permissions it needs, nothing more. Reading GIDs at setup time rather than hardcoding them means the configuration survives across different host distributions where group IDs may differ.

---

### Read-only volume mounts

All host mounts use `:ro`:

```yaml
- /:/host_fs:ro,rslave
- /var/log/auth.log:/host_logs/auth.log:ro
- /var/run/docker.sock:/var/run/docker.sock:ro
```

The exporter has no reason to write to the host. Read-only mounts enforce this at the kernel level rather than relying on application discipline. The `rslave` propagation flag on `/host_fs` prevents new host bind mounts from appearing inside the container automatically.

---

### Graceful shutdown with sub-second responsiveness

Docker sends `SIGTERM` before forcefully killing a container (default grace period: 10 seconds). A naive `time.sleep(SCRAPE_INTERVAL)` would leave the process unresponsive to `SIGTERM` for up to 15 seconds.

Instead, the sleep is broken into 0.5-second increments:

```python
deadline = time.monotonic() + sleep_time
while not _shutdown and time.monotonic() < deadline:
    time.sleep(0.5)
```

The exporter responds to `SIGTERM` within 0.5 seconds — well inside Docker's grace window — and always finishes the current collection cycle before exiting cleanly.

---

## Limitations

- **Single host only.** No federation, no remote write, no agent model. Scaling to multiple servers requires redesign around a central Prometheus instance.

- **No alerting.** Grafana is read-only visualization. No Alertmanager rules, no Slack/PagerDuty notifications, no thresholds. The most significant gap for any production use.

- **Unauthenticated endpoints.** Ports 8000 and 9090 are bound on all interfaces with no TLS or basic auth. Acceptable on a trusted LAN; not acceptable for anything internet-facing.

- **CPU metric blocks for 1 second.** `psutil.cpu_percent(interval=1)` sleeps to produce an accurate sample. This adds 1 second to every 15-second cycle. A non-blocking approach or a background thread would eliminate the delay.

- **SSH detection is OpenSSH-specific.** The regex patterns match standard OpenSSH log format. They won't work with a different SSH daemon and won't catch attempts dropped at the firewall before reaching the daemon.

---

## Getting Started

### Prerequisites

- Docker + Docker Compose v2
- Ubuntu host with `/var/log/auth.log`

### Setup

```bash
# 1. Clone the repository
git clone <repo-url>
cd homelab/ubuntu-monitoring

# 2. Create .env from the template
cp .env.example .env

# 3. Set required GIDs and Grafana password
echo "DOCKER_GID=$(stat -c '%g' /var/run/docker.sock)" >> .env
echo "ADM_GID=$(stat -c '%g' /var/log/auth.log)" >> .env
echo "GF_ADMIN_PASSWORD=your_password_here" >> .env

# 4. Start the stack
docker compose up -d

# 5. Open Grafana at http://localhost:3000
#    Login: admin / <your GF_ADMIN_PASSWORD>
```

### Reloading after changes

| What changed | Command |
|---|---|
| Python source (`exporter/`) | `docker compose up -d --build prometheus-exporter` |
| `prometheus.yml` | `curl -X POST http://localhost:9090/-/reload` |
| Grafana provisioning | `docker compose restart grafana` |
| `docker-compose.yml` | `docker compose up -d` |

---

## Possible Extensions

- **Alerting** — Alertmanager with rules for disk > 85%, failed SSH logins above a threshold per hour
- **Multi-host** — run the exporter on each machine, aggregate in a central Prometheus
- **Additional collectors** — network I/O (`psutil.net_io_counters`), CPU temperature (`psutil.sensors_temperatures`), systemd unit health
- **TLS + basic auth** — Nginx reverse proxy in front of Prometheus and Grafana
- **Loki + Promtail** — replace the custom `auth.log` tailing with proper log aggregation
