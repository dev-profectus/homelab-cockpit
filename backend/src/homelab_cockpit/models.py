"""Typed API schemas for Homelab Cockpit."""

from __future__ import annotations

from pydantic import BaseModel, Field


class HostMetrics(BaseModel):
    hostname: str
    os_name: str
    uptime_human: str
    cpu_percent: float = Field(ge=0.0, le=100.0)
    ram_used_gb: float = Field(ge=0.0)
    ram_total_gb: float = Field(gt=0.0)
    cpu_temp_c: float | None = None
    battery_percent: int | None = None
    battery_limit_percent: int | None = None


class ContainerInfo(BaseModel):
    name: str
    image: str
    state: str
    status: str
    health: str = "none"


class DiskHealth(BaseModel):
    device: str
    mount: str
    model: str
    used_gb: float
    total_gb: float
    used_percent: float
    temp_c: int | None = None
    smart_status: str = "UNKNOWN"


class BackupStatus(BaseModel):
    engine: str = "Restic + Rclone (AES-256)"
    last_snapshot_at: str | None = None
    status: str = "unknown"
    retention_policy: str = "14d / 4w / 6m"
    target: str = "Encrypted Offsite Cloud"


class AdGuardStats(BaseModel):
    reachable: bool
    total_queries: int = 0
    blocked_queries: int = 0
    blocked_percent: float = 0.0
    avg_processing_ms: float = 0.0


class SocAlert(BaseModel):
    """Active Mini-SOC alerts of one rule; no addresses, users or log content."""

    rule_id: str
    severity: str  # "CRITICAL" | "HIGH" | "MEDIUM" | "UNKNOWN"
    title: str
    count: int
    notified_at: str


class SocStatus(BaseModel):
    reachable: bool
    service_version: str | None = None
    active_cooldown_alerts: int = 0
    monitored_sources: list[str] = Field(default_factory=list)
    alerts: list[SocAlert] = Field(default_factory=list)


class GpuStatus(BaseModel):
    name: str = "RTX 3080 (10 GB VRAM)"
    state: str
    loaded_models: list[str] = Field(default_factory=list)
    wol_configured: bool = False
    auto_sleep_policy: str = "S3 Sleep after 10 min idle (no active desktop session)"


class HistoryPoint(BaseModel):
    timestamp: str
    cpu_percent: float
    ram_percent: float
    adguard_blocked_percent: float
    disk_percent: float | None = None  # fullest disk; None when no disk was reported


class HistoryResponse(BaseModel):
    mode: str
    max_samples: int
    count: int
    points: list[HistoryPoint]


class Alert(BaseModel):
    id: str
    severity: str  # "critical" | "warning"
    message: str


class AlertsResponse(BaseModel):
    mode: str
    generated_at: str
    snapshot_stale: bool
    count: int
    critical: int
    alerts: list[Alert]


class OverviewResponse(BaseModel):
    mode: str
    version: str
    generated_at: str
    snapshot_age_seconds: int = 0
    snapshot_stale: bool = False
    host: HostMetrics
    containers: list[ContainerInfo]
    storage: list[DiskHealth]
    backup: BackupStatus
    adguard: AdGuardStats
    soc: SocStatus
    gpu: GpuStatus
    history: list[HistoryPoint] = Field(default_factory=list)


class WakeResponse(BaseModel):
    accepted: bool
    mode: str
    message: str
    gpu: GpuStatus
    history: list[HistoryPoint] = Field(default_factory=list)
