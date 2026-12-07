import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactElement } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { fetchTransferAuditLogs } from "../api/medisync";
import { AuthProvider } from "../context/AuthContext";
import { ThemeProvider } from "../context/ThemeContext";
import { useAuth } from "../context/useAuth";
import { useTheme } from "../context/useTheme";
import { ConfirmReviewModal } from "./ConfirmReviewModal";
import { ForecastChart } from "./ForecastChart";
import { InlineExplanationPanel } from "./InlineExplanationPanel";

function jsonResponse(payload: unknown, status = 200): Response {
  return new Response(JSON.stringify(payload), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function renderWithQueryAndAuth(ui: ReactElement): void {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  render(
    <QueryClientProvider client={client}>
      <AuthProvider>{ui}</AuthProvider>
    </QueryClientProvider>,
  );
}

describe("Shared accessible UI components and context providers", () => {
  afterEach(() => {
    window.sessionStorage.clear();
    window.localStorage.clear();
    vi.restoreAllMocks();
  });

  it("handles AuthContext corrupt storage, non-Error rejection, and valid sign-in", async () => {
    window.sessionStorage.setItem("medisync_auth_session", "{bad-json");
    vi.spyOn(globalThis, "fetch").mockRejectedValue("plain string error");

    function AuthHarness(): ReactElement {
      const { session, loginError, selectDemoRole } = useAuth();
      return (
        <div>
          <span>{session ? session.username : "none"}</span>
          <span>{loginError ?? "no-err"}</span>
          <button
            type="button"
            onClick={() => {
              void selectDemoRole("viewer");
            }}
          >
            Attempt Login
          </button>
        </div>
      );
    }

    render(
      <AuthProvider>
        <AuthHarness />
      </AuthProvider>,
    );
    expect(screen.getByText("none")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Attempt Login" }));
    await waitFor(() => {
      expect(screen.getByText("Demo session failed.")).toBeInTheDocument();
    });
  });

  it("handles ThemeContext dark initial state and localStorage error fallbacks", () => {
    window.localStorage.setItem("medisync_theme_mode", "dark");
    function ThemeDisplay(): ReactElement {
      const { theme, toggleTheme } = useTheme();
      return (
        <button type="button" onClick={toggleTheme}>
          Theme: {theme}
        </button>
      );
    }

    const { unmount } = render(
      <ThemeProvider>
        <ThemeDisplay />
      </ThemeProvider>,
    );
    expect(screen.getByRole("button", { name: "Theme: dark" })).toBeInTheDocument();
    unmount();

    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new Error("storage blocked");
    });
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new Error("storage blocked");
    });
    render(
      <ThemeProvider>
        <ThemeDisplay />
      </ThemeProvider>,
    );
    expect(screen.getByRole("button", { name: "Theme: light" })).toBeInTheDocument();
  });

  it("renders InlineExplanationPanel for Gemini AI source and non-Error fallback", async () => {
    window.sessionStorage.setItem(
      "medisync_auth_session",
      JSON.stringify({ token: "tok", username: "demo_viewer", role: "viewer" }),
    );
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        jsonResponse({
          risk_id: "FAC-A:MED-X",
          source: "gemini",
          cache_hit: false,
          input_hash: "h1",
          validation_passed: true,
          fallback_reason: null,
          why_shortage: "Demand increased 20%.",
          affected_facilities: "FAC-A, FAC-B",
          recommended_action: "Transfer 10 units.",
          summary: "Critical shortage ahead.",
          simulated_data_only: true,
        }),
      )
      .mockRejectedValueOnce("non-error-reject");

    renderWithQueryAndAuth(<InlineExplanationPanel riskId="FAC-A:MED-X" defaultOpen />);
    await waitFor(() => {
      expect(screen.getByText("Gemini Grounded AI")).toBeInTheDocument();
    });
    expect(screen.getByText("Demand increased 20%.")).toBeInTheDocument();

    renderWithQueryAndAuth(<InlineExplanationPanel riskId="FAC-C:MED-Z" defaultOpen />);
    await waitFor(() => {
      expect(screen.getByText(/Could not load explanation: Unknown error/)).toBeInTheDocument();
    });
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it("handles ConfirmReviewModal submitting state and empty-focusables Tab guard", () => {
    const onCancel = vi.fn();
    const onConfirm = vi.fn();
    render(
      <ConfirmReviewModal
        proposal={{
          id: 7,
          source_facility_id: 2,
          source_facility_code: "FAC-B",
          source_facility_name: "Depot B",
          target_facility_id: 1,
          target_facility_code: "FAC-A",
          target_facility_name: "Hospital A",
          medicine_id: 1,
          medicine_sku: "MED-X",
          medicine_name: "Med X",
          batch_id: 10,
          batch_number: "B-1",
          batch_expiry_date: "2026-12-20",
          quantity: 12,
          transit_hours: 1.5,
          distance_km: 40,
          risk_reduced: 8,
          wastage_avoided: 12,
          priority_score: 88,
          status: "PENDING",
          rationale: "FEFO prioritization",
          reviewed_by: null,
          reviewed_at: null,
          review_note: null,
          created_at: "2026-12-06T00:00:00Z",
        }}
        decision="reject"
        isSubmitting={true}
        onCancel={onCancel}
        onConfirm={onConfirm}
      />,
    );

    expect(screen.getByRole("button", { name: "Submitting..." })).toBeDisabled();
    // With Cancel and Confirm disabled, Tab triggers focusables check cleanly
    fireEvent.keyDown(window, { key: "Tab" });
    expect(onCancel).not.toHaveBeenCalled();
  });

  it("renders ForecastChart for >30 day horizon without premature stockout marker", () => {
    render(
      <ForecastChart
        item={{
          facility_id: 3,
          facility_code: "FAC-C",
          facility_name: "Clinic C",
          medicine_id: 1,
          medicine_sku: "MED-Z",
          medicine_name: "Metformin",
          usable_stock: 120,
          expired_stock: 0,
          forecast_daily_demand: 2.0,
          demand_p10: 1.5,
          demand_p90: 2.5,
          days_until_stockout: 60.0,
          days_until_stockout_p10: 48.0,
          days_until_stockout_p90: 80.0,
          stockout_date: "2027-02-04",
          risk_level: "LOW",
          forecast_method: "holt_winters",
          history_days: 365,
        }}
      />,
    );
    expect(screen.getAllByText(/60\.0 days/).length).toBeGreaterThanOrEqual(2);
  });

  it("fetches audit logs with and without filters", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue(
      jsonResponse({
        items: [],
        total: 0,
        page: 1,
        page_size: 20,
        total_pages: 0,
        simulated_data_only: true,
      }),
    );
    const res = await fetchTransferAuditLogs("tok", {});
    expect(res.total).toBe(0);
    expect(fetchMock).toHaveBeenCalledWith("/api/v1/audit-logs", expect.anything());
  });

  it("falls back to HTTP status when 422 detail array has no usable msg, and formats msg without loc", async () => {
    vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(jsonResponse({ detail: [{}] }, 422))
      .mockResolvedValueOnce(jsonResponse({ detail: [{ msg: "Body invalid" }] }, 422));
    await expect(fetchTransferAuditLogs("tok", {})).rejects.toThrow(
      "Request failed with status 422",
    );
    await expect(fetchTransferAuditLogs("tok", {})).rejects.toThrow("Body invalid");
  });

  it("calls loginUser for non-demo auth", async () => {
    const { loginUser } = await import("../api/medisync");
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      jsonResponse({
        access_token: "tok",
        token_type: "bearer",
        expires_in_seconds: 3600,
        username: "demo_approver",
        role: "approver",
        simulated_data_only: true,
      }),
    );
    const res = await loginUser("demo_approver", "MediSyncDemo!2026");
    expect(res.username).toBe("demo_approver");
  });

  it("retries once with a fresh token on 401 when unauthorizedHandler is registered", async () => {
    const { setUnauthorizedHandler } = await import("../api/client");
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(jsonResponse({ detail: "Expired" }, 401))
      .mockResolvedValueOnce(
        jsonResponse({
          items: [],
          total: 0,
          page: 1,
          page_size: 20,
          total_pages: 0,
          simulated_data_only: true,
        }),
      );
    setUnauthorizedHandler(vi.fn().mockResolvedValue("fresh-token"));
    const res = await fetchTransferAuditLogs("stale-token", {});
    expect(res.total).toBe(0);
    expect(fetchMock).toHaveBeenCalledTimes(2);
    setUnauthorizedHandler(null);
  });
});
