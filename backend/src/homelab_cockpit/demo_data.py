"""Interactive demo telemetry used when COCKPIT_MODE=demo."""

from __future__ import annotations

from datetime import UTC, datetime

from homelab_cockpit import __version__
from homelab_cockpit.models import (
    AdGuardStats,
    BackupStatus,
    ContainerInfo,
    DiskHealth,
    GpuStatus,
    HistoryPoint,
    HostMetrics,
    OverviewResponse,
    SocStatus,
)


class DemoStore:
    """In-memory state so demo users can trigger simulated RTX GPU Wake actions."""

    def __init__(self) -> None:
        self.gpu_online = False
        self.gpu_models: list[str] = []

    def wake_gpu(self) -> GpuStatus:
        self.gpu_online = True
        self.gpu_models = ["llama3.1:8b (4.9 GB)"]
        return self.get_gpu_status()

    def get_gpu_status(self) -> GpuStatus:
        return GpuStatus(
            name="RTX 3080 Worker (Demo)",
            state="online" if self.gpu_online else "sleeping",
            loaded_models=list(self.gpu_models),
            wol_configured=True,
        )

    def get_overview(self) -> OverviewResponse:
        now_iso = datetime.now(UTC).isoformat()
        return OverviewResponse(
            mode="demo",
            version=__version__,
            generated_at=now_iso,
            host=HostMetrics(
                hostname="homelab-core",
                os_name="Ubuntu 26.04.1 LTS",
                uptime_human="14d 06h 22m",
                cpu_percent=11.4,
                ram_used_gb=5.2,
                ram_total_gb=15.4,
                cpu_temp_c=47.0,
                battery_percent=58,
                battery_limit_percent=60,
            ),
            containers=[
                ContainerInfo(
                    name="caddy",
                    image="caddy-duckdns:2",
                    state="running",
                    status="Up 14 days",
                    health="healthy",
                ),
                ContainerInfo(
                    name="log-sentinel",
                    image="ghcr.io/dev-profectus/log-sentinel:0.2.0",
                    state="running",
                    status="Up 3 days",
                    health="healthy",
                ),
                ContainerInfo(
                    name="uptime-kuma",
                    image="louislam/uptime-kuma:2",
                    state="running",
                    status="Up 14 days",
                    health="healthy",
                ),
                ContainerInfo(
                    name="beszel",
                    image="henrygd/beszel:latest",
                    state="running",
                    status="Up 14 days",
                    health="healthy",
                ),
                ContainerInfo(
                    name="beszel-agent",
                    image="henrygd/beszel-agent:latest",
                    state="running",
                    status="Up 14 days",
                    health="none",
                ),
                ContainerInfo(
                    name="adguardhome",
                    image="adguard/adguardhome:latest",
                    state="running",
                    status="Up 14 days",
                    health="none",
                ),
                ContainerInfo(
                    name="open-webui",
                    image="ghcr.io/open-webui/open-webui:main",
                    state="running",
                    status="Up 12 days",
                    health="healthy",
                ),
                ContainerInfo(
                    name="nextcloud-app",
                    image="nextcloud:latest",
                    state="running",
                    status="Up 14 days",
                    health="none",
                ),
                ContainerInfo(
                    name="nextcloud-db",
                    image="mariadb:10.11",
                    state="running",
                    status="Up 14 days",
                    health="none",
                ),
                ContainerInfo(
                    name="jellyfin",
                    image="jellyfin/jellyfin:latest",
                    state="running",
                    status="Up 14 days",
                    health="healthy",
                ),
                ContainerInfo(
                    name="portainer",
                    image="portainer/portainer-ce:latest",
                    state="running",
                    status="Up 14 days",
                    health="none",
                ),
                ContainerInfo(
                    name="minecraft",
                    image="itzg/minecraft-server:latest",
                    state="running",
                    status="Up 9 days",
                    health="healthy",
                ),
            ],
            storage=[
                DiskHealth(
                    device="/dev/sdb",
                    mount="/",
                    model="SATA SSD 256 GB (OS)",
                    used_gb=33.2,
                    total_gb=98.0,
                    used_percent=33.9,
                    temp_c=25,
                    smart_status="PASSED",
                ),
                DiskHealth(
                    device="/dev/sda",
                    mount="/data",
                    model="SATA HDD 1 TB (Data)",
                    used_gb=218.5,
                    total_gb=915.8,
                    used_percent=23.9,
                    temp_c=26,
                    smart_status="PASSED",
                ),
            ],
            backup=BackupStatus(
                last_snapshot_at=now_iso,
                status="healthy",
            ),
            adguard=AdGuardStats(
                reachable=True,
                total_queries=42815,
                blocked_queries=9632,
                blocked_percent=22.5,
                avg_processing_ms=14.2,
            ),
            soc=SocStatus(
                reachable=True,
                service_version="0.2.0",
                active_cooldown_alerts=0,
                monitored_sources=["/var/log/auth.log", "/var/log/ufw.log"],
            ),
            gpu=self.get_gpu_status(),
            history=[
                HistoryPoint(
                    timestamp=now_iso,
                    cpu_percent=c,
                    ram_percent=r,
                    adguard_blocked_percent=a,
                    disk_percent=d,
                )
                for c, r, a, d in (
                    (8.2, 32.1, 20.8, 33.4),
                    (9.5, 32.4, 21.1, 33.4),
                    (12.1, 33.0, 21.5, 33.5),
                    (10.4, 33.2, 21.8, 33.6),
                    (14.8, 33.6, 22.0, 33.6),
                    (11.9, 33.5, 22.2, 33.7),
                    (9.8, 33.4, 22.1, 33.8),
                    (11.4, 33.8, 22.5, 33.9),
                )
            ],
        )


DEMO_STORE = DemoStore()
