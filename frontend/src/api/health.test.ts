import { afterEach, describe, expect, it, vi } from "vitest";

import { ApiRequestError } from "./client";
import { fetchHealth } from "./health";

describe("fetchHealth", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("returns parsed health status when backend responds 200", async () => {
    const mockPayload = {
      status: "ok",
      app_name: "MediSync",
      environment: "test",
      database: "ok",
      simulated_data_only: true,
      timestamp_utc: "2026-12-06T00:00:00Z",
    };

    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(JSON.stringify(mockPayload), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );

    const result = await fetchHealth();
    expect(result.status).toBe("ok");
    expect(result.simulated_data_only).toBe(true);
  });

  it("throws ApiRequestError on non-OK HTTP response", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response("Service Unavailable", { status: 503 }),
    );

    await expect(fetchHealth()).rejects.toBeInstanceOf(ApiRequestError);
  });
});
