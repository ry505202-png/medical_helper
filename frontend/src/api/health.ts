import { getJson } from "./client";

export interface HealthStatus {
  status: "ok" | "degraded";
  app_name: string;
  environment: "development" | "test" | "production";
  database: "ok" | "unavailable";
  simulated_data_only: boolean;
  timestamp_utc: string;
}

/**
 * Fetch platform health and database readiness from the backend `/health` endpoint.
 */
export async function fetchHealth(signal?: AbortSignal): Promise<HealthStatus> {
  return getJson<HealthStatus>("/health", signal);
}
