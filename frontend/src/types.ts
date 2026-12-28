export interface HostMetrics {
  hostname: string;
  os_name: string;
  uptime_human: string;
  cpu_percent: number;
  ram_used_gb: number;
  ram_total_gb: number;
  cpu_temp_c: number | null;
  battery_percent: number | null;
  battery_limit_percent: number | null;
}

export interface ContainerInfo {
  name: string;
  image: string;
  state: string;
  status: string;
  health: string;
}

export interface DiskHealth {
  device: string;
  mount: string;
  model: string;
  used_gb: number;
  total_gb: number;
  used_percent: number;
  temp_c: number | null;
  smart_status: string;
}

export interface BackupStatus {
  engine: string;
  last_snapshot_at: string | null;
  status: string;
  retention_policy: string;
  target: string;
}

export interface AdGuardStats {
  reachable: boolean;
  total_queries: number;
  blocked_queries: number;
  blocked_percent: number;
  avg_processing_ms: number;
}

export interface SocAlert {
  rule_id: string;
  severity: string;
  title: string;
  count: number;
  notified_at: string;
}

export interface SocStatus {
  reachable: boolean;
  service_version: string | null;
  active_cooldown_alerts: number;
  monitored_sources: string[];
  alerts?: SocAlert[];
}

export interface GpuStatus {
  name: string;
  state: string;
  loaded_models: string[];
  wol_configured: boolean;
  auto_sleep_policy: string;
}

export interface HistoryPoint {
  timestamp: string;
  cpu_percent: number;
  ram_percent: number;
  adguard_blocked_percent: number;
  disk_percent?: number | null;
}

export interface OverviewResponse {
  mode: "demo" | "live";
  version: string;
  generated_at: string;
  snapshot_age_seconds: number;
  snapshot_stale: boolean;
  host: HostMetrics;
  containers: ContainerInfo[];
  storage: DiskHealth[];
  backup: BackupStatus;
  adguard: AdGuardStats;
  soc: SocStatus;
  gpu: GpuStatus;
  history: HistoryPoint[];
}

export interface WakeResponse {
  accepted: boolean;
  mode: string;
  message: string;
  gpu: GpuStatus;
  history: HistoryPoint[];
}