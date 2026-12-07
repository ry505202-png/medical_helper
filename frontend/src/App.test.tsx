import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { App } from "./App";

function jsonResponse(payload: unknown, status = 200): Response {
  return new Response(JSON.stringify(payload), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("App shell, theme, auth, and navigation", () => {
  beforeEach(() => {
    window.sessionStorage.clear();
    window.localStorage.clear();
    window.history.pushState({}, "", "/");
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders accessible landmarks, simulated notice, theme toggle, and unauthenticated prompt", async () => {
    render(<App />);

    expect(screen.getByRole("link", { name: "Skip to main content" })).toBeInTheDocument();
    expect(screen.getByRole("banner")).toBeInTheDocument();
    expect(screen.getByRole("navigation", { name: "Primary navigation" })).toBeInTheDocument();
    expect(screen.getByRole("main")).toBeInTheDocument();
    expect(screen.getByRole("contentinfo")).toBeInTheDocument();
    expect(screen.getByRole("note")).toHaveTextContent(/Simulated Data Only/i);
    expect(await screen.findByRole("heading", { name: "Sign In Required" })).toBeInTheDocument();

    const themeBtn = screen.getByRole("button", { name: "Switch to Dark Mode" });
    expect(document.documentElement.getAttribute("data-theme")).toBe("light");
    fireEvent.click(themeBtn);
    expect(document.documentElement.getAttribute("data-theme")).toBe("dark");
    expect(screen.getByRole("button", { name: "Switch to Light Mode" })).toBeInTheDocument();
  });

  it("shows login error on failed sign-in and signs in/out with sessionStorage persistence", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation((input) => {
      const url =
        typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url;
      if (url.endsWith("/api/v1/auth/login")) {
        const currentCalls = fetchMock.mock.calls.length;
        if (currentCalls === 1) {
          return Promise.resolve(jsonResponse({ detail: "Invalid credentials" }, 401));
        }
        return Promise.resolve(
          jsonResponse({
            access_token: "test-jwt-token",
            token_type: "bearer",
            expires_in_seconds: 3600,
            username: "demo_approver",
            role: "approver",
            simulated_data_only: true,
          }),
        );
      }
      if (url.includes("/api/v1/stockout-risks")) {
        return Promise.resolve(
          jsonResponse({
            items: [],
            total: 0,
            page: 1,
            page_size: 100,
            total_pages: 1,
            as_of_date: "2026-12-06",
            simulated_data_only: true,
          }),
        );
      }
      if (url.includes("/api/v1/expiry-risks")) {
        return Promise.resolve(
          jsonResponse({
            items: [],
            total: 0,
            page: 1,
            page_size: 100,
            total_pages: 1,
            total_expected_wastage_units: 0,
            total_expected_wastage_value: 0,
            as_of_date: "2026-12-06",
            simulated_data_only: true,
          }),
        );
      }
      if (url.includes("/api/v1/transfer-proposals")) {
        return Promise.resolve(
          jsonResponse({
            items: [],
            total: 0,
            page: 1,
            page_size: 50,
            total_pages: 1,
            pending_count: 0,
            approved_count: 0,
            rejected_count: 0,
            simulated_data_only: true,
            auto_execution_disabled: true,
          }),
        );
      }
      return Promise.resolve(
        jsonResponse({
          items: [],
          total: 0,
          page: 1,
          page_size: 20,
          total_pages: 1,
          total_recommended_units: 0,
          total_estimated_cost: 0,
          service_level: 0.95,
          as_of_date: "2026-12-06",
          simulated_data_only: true,
        }),
      );
    });

    render(<App />);

    fireEvent.change(screen.getByLabelText("User"), { target: { value: "demo_approver" } });
    fireEvent.change(screen.getByLabelText("Password"), { target: { value: "wrongpass" } });
    fireEvent.click(screen.getByRole("button", { name: "Sign In" }));

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent("Invalid credentials");
    });

    fireEvent.change(screen.getByLabelText("Password"), { target: { value: "goodpass123" } });
    fireEvent.click(screen.getByRole("button", { name: "Sign In" }));

    await waitFor(() => {
      expect(screen.getByText("demo_approver (approver)")).toBeInTheDocument();
    });
    expect(window.sessionStorage.getItem("medisync_auth_session")).toContain("demo_approver");

    await waitFor(() => {
      expect(screen.getByText("No Simulated Data Loaded")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: "Sign Out" }));
    expect(screen.getByRole("heading", { name: "Sign In Required" })).toBeInTheDocument();
    expect(window.sessionStorage.getItem("medisync_auth_session")).toBeNull();
  });
});
