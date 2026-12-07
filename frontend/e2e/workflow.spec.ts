import { expect, test } from "@playwright/test";

const DEMO_PASSWORD = process.env.MEDISYNC_DEMO_PASSWORD ?? "E2eSimulatedPass!2026";

test("full MediSync workflow: login -> critical risk -> AI explanation -> approve transfer -> audit entry", async ({
  page,
}) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Sign In Required" })).toBeVisible();

  // 1. Login via real POST /api/v1/auth/login
  await page.getByLabel("User").fill("demo_approver");
  await page.getByLabel("Password").fill(DEMO_PASSWORD);
  await page.getByRole("button", { name: "Sign In" }).click();

  await expect(page.getByText("demo_approver (approver)")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Supply Intelligence Overview" })).toBeVisible();

  // 2. See critical risk (FAC-A / MED-X)
  const criticalItem = page.locator("li").filter({ hasText: "FAC-A / MED-X" }).first();
  await expect(criticalItem).toBeVisible();

  // 3. Read the AI explanation inline
  await criticalItem.getByRole("button", { name: "Show AI Explanation" }).click();
  await expect(criticalItem.getByText(/Why risk occurs:/)).toBeVisible();
  await expect(criticalItem.getByText(/FAC-A holds/)).toBeVisible();

  // 4. Navigate to Redistribution and approve a pending transfer proposal with confirmation dialog
  await page.getByRole("link", { name: "Redistribution" }).click();
  await expect(page.getByRole("heading", { name: "Smart Redistribution Proposals" })).toBeVisible();

  const medXCard = page
    .locator("article.proposal-card")
    .filter({ hasText: "FAC-B → FAC-A (MED-X)" })
    .first();
  await expect(medXCard).toBeVisible();

  const approveBtn = medXCard.getByRole("button", { name: /Approve Proposal #/ });
  await expect(approveBtn).toBeEnabled();
  await approveBtn.click();

  const dialog = page.getByRole("dialog");
  await expect(dialog).toBeVisible();
  await dialog
    .getByLabel("Decision Rationale (optional)")
    .fill("E2E workflow verification approval");
  await dialog.getByRole("button", { name: "Confirm Approval" }).click();

  // 5. Verify immutable audit entry appears in the Transfer Approval Audit Log and persists across reload
  await expect(page.getByText(/APPROVED \(audit #\d+, never auto-executed\)/)).toBeVisible();
  const auditSection = page.getByRole("region", { name: "Transfer Approval Audit Log" });
  await expect(auditSection.getByText("E2E workflow verification approval")).toBeVisible();
  await expect(auditSection.getByText("demo_approver (approver)").first()).toBeVisible();

  await page.reload();
  const reloadedAudit = page.getByRole("region", { name: "Transfer Approval Audit Log" });
  await expect(reloadedAudit.getByText("E2E workflow verification approval")).toBeVisible();
});
