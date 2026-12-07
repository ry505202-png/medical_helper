import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

const ROUTES: readonly { path: string; heading: string }[] = [
  { path: "/", heading: "Supply Intelligence Overview" },
  { path: "/stockouts", heading: "Predictive Stockout Risks" },
  { path: "/expiry", heading: "FEFO Expiry Intelligence" },
  { path: "/redistribution", heading: "Smart Redistribution Proposals" },
  { path: "/procurement", heading: "Procurement Planning (Residual Shortages)" },
  { path: "/assistant", heading: "AI Decision Intelligence Assistant" },
];

async function mockApiAndSession(page: Page): Promise<void> {
  await page.addInitScript(() => {
    window.sessionStorage.setItem(
      "medisync_auth_session",
      JSON.stringify({
        token: "e2e-demo-token",
        username: "demo_approver",
        role: "approver",
      }),
    );
  });

  await page.route("**/api/v1/**", async (route) => {
    const url = route.request().url();
    if (url.includes("/stockout-risks")) {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          items: [
            {
              facility_id: 1,
              facility_code: "FAC-A",
              facility_name: "District Hospital A",
              medicine_id: 1,
              medicine_sku: "MED-X",
              medicine_name: "Amoxicillin 500mg",
              usable_stock: 5,
              expired_stock: 1,
              forecast_daily_demand: 1.25,
              demand_p10: 0.9,
              demand_p90: 1.6,
              days_until_stockout: 4.0,
              days_until_stockout_p10: 3.1,
              days_until_stockout_p90: 5.5,
              stockout_date: "2026-12-10",
              risk_level: "CRITICAL",
              forecast_method: "holt_winters",
              history_days: 365,
            },
          ],
          total: 1,
          page: 1,
          page_size: 20,
          total_pages: 1,
          as_of_date: "2026-12-06",
          simulated_data_only: true,
        }),
      });
      return;
    }

    if (url.includes("/expiry-risks")) {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          items: [
            {
              batch_id: 10,
              batch_number: "BATCH-BX1",
              facility_id: 2,
              facility_code: "FAC-B",
              facility_name: "Central Depot B",
              medicine_id: 1,
              medicine_sku: "MED-X",
              medicine_name: "Amoxicillin 500mg",
              unit_cost: 2.5,
              quantity_on_hand: 60,
              expiry_date: "2026-12-20",
              days_to_expiry: 14,
              fefo_rank: 1,
              forecast_daily_demand: 1.0,
              projected_consumed_before_expiry: 14,
              expected_wastage_units: 46,
              expected_wastage_value: 115.0,
              expiry_status: "AT_RISK",
              recommended_action: "TRANSFER_TO_HIGHER_DEMAND_FACILITY",
              action_summary: "Transfer surplus before expiry",
            },
          ],
          total: 1,
          page: 1,
          page_size: 20,
          total_pages: 1,
          total_expected_wastage_units: 46,
          total_expected_wastage_value: 115.0,
          as_of_date: "2026-12-06",
          simulated_data_only: true,
        }),
      });
      return;
    }

    if (url.includes("/transfer-proposals")) {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          items: [
            {
              id: 42,
              source_facility_id: 2,
              source_facility_code: "FAC-B",
              source_facility_name: "Central Depot B",
              target_facility_id: 1,
              target_facility_code: "FAC-A",
              target_facility_name: "District Hospital A",
              medicine_id: 1,
              medicine_sku: "MED-X",
              medicine_name: "Amoxicillin 500mg",
              batch_id: 10,
              batch_number: "BATCH-BX1",
              batch_expiry_date: "2026-12-20",
              quantity: 20,
              transit_hours: 1.5,
              distance_km: 45.0,
              risk_reduced: 16.0,
              wastage_avoided: 20,
              priority_score: 92.4,
              status: "PENDING",
              rationale: "FAC-B holds expiring surplus while FAC-A stocks out in 4 days.",
              reviewed_by: null,
              reviewed_at: null,
              review_note: null,
              created_at: "2026-12-06T12:00:00Z",
            },
          ],
          total: 1,
          page: 1,
          page_size: 50,
          total_pages: 1,
          pending_count: 1,
          approved_count: 0,
          rejected_count: 0,
          simulated_data_only: true,
          auto_execution_disabled: true,
        }),
      });
      return;
    }

    if (url.includes("/audit-logs")) {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          items: [
            {
              id: 99,
              proposal_id: 42,
              action: "APPROVED",
              actor_id: "demo_approver",
              actor_role: "approver",
              previous_status: "PENDING",
              new_status: "APPROVED",
              note: "Verified safety stock",
              created_at: "2026-12-06T12:05:00Z",
            },
          ],
          total: 1,
          page: 1,
          page_size: 20,
          total_pages: 1,
          simulated_data_only: true,
        }),
      });
      return;
    }

    if (url.includes("/procurement-recommendations")) {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          items: [
            {
              facility_id: 1,
              facility_code: "FAC-A",
              facility_name: "District Hospital A",
              medicine_id: 1,
              medicine_sku: "MED-X",
              medicine_name: "Amoxicillin 500mg",
              unit: "box",
              unit_cost: 2.5,
              effective_lead_time_days: 7,
              service_level: 0.95,
              forecast_daily_demand: 1.25,
              lead_time_demand: 8.75,
              safety_stock_units: 3,
              reorder_point: 12,
              usable_stock: 5,
              redistributed_inbound_units: 20,
              redistributed_outbound_units: 0,
              open_ordered_units: 0,
              net_available_stock: 25,
              shortage_remaining: 15,
              recommended_order_quantity: 15,
              estimated_cost: 37.5,
              suggested_order_date: "2026-12-06",
              urgency: "HIGH",
              reason_code: "RESIDUAL_BELOW_ROP",
              rationale: "Residual demand exceeds safety stock after inbound transfer.",
            },
          ],
          total: 1,
          page: 1,
          page_size: 50,
          total_pages: 1,
          total_recommended_units: 15,
          total_estimated_cost: 37.5,
          service_level: 0.95,
          as_of_date: "2026-12-06",
          simulated_data_only: true,
        }),
      });
      return;
    }

    await route.fulfill({ status: 200, contentType: "application/json", body: "{}" });
  });
}

async function runAxeAudit(page: Page): Promise<void> {
  const results = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"])
    .analyze();
  expect(results.violations).toEqual([]);
}

test.describe("MediSync WCAG 2.2 AA Accessibility Audit", () => {
  for (const theme of ["light", "dark"] as const) {
    test(`has zero axe-core violations across all routes in ${theme} mode`, async ({ page }) => {
      await mockApiAndSession(page);
      await page.goto("/");

      if (theme === "dark") {
        await page.getByRole("button", { name: "Switch to Dark Mode" }).click();
        await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
      }

      for (const route of ROUTES) {
        await page.getByRole("link", { name: routeLinkName(route.path) }).click();
        await expect(page.getByRole("heading", { name: route.heading })).toBeVisible();
        await runAxeAudit(page);
      }
    });
  }

  test("enforces skip-link, >=44px touch targets, chart table toggle, and modal focus trap", async ({
    page,
  }) => {
    await mockApiAndSession(page);
    await page.goto("/");
    await expect(page.getByRole("heading", { name: "Supply Intelligence Overview" })).toBeVisible();

    // Skip link keyboard activation
    await page.keyboard.press("Tab");
    const skipLink = page.getByRole("link", { name: "Skip to main content" });
    await expect(skipLink).toBeFocused();
    await page.keyboard.press("Enter");
    await expect(page.locator("#main-content")).toBeFocused();

    // Verify interactive buttons, nav links, and form controls meet 44px minimum target size
    const targetViolations = await page.evaluate(() => {
      const elements = Array.from(
        document.querySelectorAll<HTMLElement>(
          "header nav a, main a, button:not(.skip-link), input, select, textarea",
        ),
      );
      return elements
        .filter((el) => el.offsetParent !== null)
        .map((el) => {
          const rect = el.getBoundingClientRect();
          return {
            tag: el.tagName,
            text: (el.textContent || el.getAttribute("aria-label") || el.id).trim(),
            width: Math.round(rect.width),
            height: Math.round(rect.height),
          };
        })
        .filter((item) => item.height < 44 || item.width < 44);
    });
    expect(targetViolations).toEqual([]);

    // Chart data-table toggle on Stockout Risks
    await page.getByRole("link", { name: "Stockout Risks" }).click();
    await expect(page.getByRole("heading", { name: "Predictive Stockout Risks" })).toBeVisible();
    await page.getByRole("button", { name: "Show Forecast Data Table" }).click();
    await expect(page.getByText(/30-Day Stock Runway Table for FAC-A \/ MED-X/)).toBeVisible();
    await runAxeAudit(page);

    // Focus-trapped confirmation dialog on Redistribution
    await page.getByRole("link", { name: "Redistribution" }).click();
    const approveBtn = page.getByRole("button", { name: "Approve Proposal #42" });
    await approveBtn.click();
    await expect(page.getByRole("dialog")).toBeVisible();
    await runAxeAudit(page);

    // Tab cycles strictly inside dialog
    await expect(page.getByRole("button", { name: "Cancel" })).toBeFocused();
    await page.keyboard.press("Tab");
    await expect(page.getByRole("button", { name: "Confirm Approval" })).toBeFocused();
    await page.keyboard.press("Tab");
    await expect(page.getByLabel("Decision Rationale (optional)")).toBeFocused();
    await page.keyboard.press("Shift+Tab");
    await expect(page.getByRole("button", { name: "Confirm Approval" })).toBeFocused();

    // Escape closes dialog and restores focus to trigger button
    await page.keyboard.press("Escape");
    await expect(page.getByRole("dialog")).not.toBeVisible();
    await expect(approveBtn).toBeFocused();
  });

  test("unauthenticated sign-in gate passes axe-core audit", async ({ page }) => {
    await page.goto("/");
    await expect(page.getByRole("heading", { name: "Sign In Required" })).toBeVisible();
    await runAxeAudit(page);
  });
});

function routeLinkName(path: string): string {
  switch (path) {
    case "/":
      return "Overview";
    case "/stockouts":
      return "Stockout Risks";
    case "/expiry":
      return "Expiry";
    case "/redistribution":
      return "Redistribution";
    case "/procurement":
      return "Procurement";
    case "/assistant":
      return "AI Assistant";
    default:
      return "Overview";
  }
}
