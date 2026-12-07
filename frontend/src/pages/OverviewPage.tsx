import { useState, type ReactElement } from "react";
import { Link } from "react-router-dom";

import type { RiskLevel, StockoutRiskItem, TransferProposalItem } from "../api/types";
import { ConfirmReviewModal } from "../components/ConfirmReviewModal";
import { InlineExplanationPanel } from "../components/InlineExplanationPanel";
import {
  AuthRequiredState,
  EmptyState,
  ErrorState,
  LoadingState,
} from "../components/StateMessage";
import { mapRiskTone } from "../components/riskTone";
import { StatusBadge } from "../components/StatusBadge";
import { useAuth } from "../context/useAuth";
import {
  useExpiryRisksQuery,
  useProcurementQuery,
  useReviewTransferMutation,
  useSeedDemoMutation,
  useStockoutRisksQuery,
  useTransferProposalsQuery,
} from "../hooks/useMediSyncQueries";

function shortTierLabel(level: RiskLevel): string {
  switch (level) {
    case "CRITICAL":
      return "CRIT";
    case "HIGH":
      return "HIGH";
    case "MEDIUM":
      return "MED";
    case "LOW":
      return "LOW";
  }
}

export default function OverviewPage(): ReactElement {
  const { session } = useAuth();
  const [showDemoWalkthrough, setShowDemoWalkthrough] = useState<boolean>(false);
  const [demoModalProposal, setDemoModalProposal] = useState<TransferProposalItem | null>(null);
  const [demoFeedback, setDemoFeedback] = useState<string | null>(null);
  const stockoutQuery = useStockoutRisksQuery({ page: 1, page_size: 100 });
  const expiryQuery = useExpiryRisksQuery({ page: 1, page_size: 100 });
  const transferQuery = useTransferProposalsQuery({ page: 1, page_size: 50 });
  const procurementQuery = useProcurementQuery({ page: 1, page_size: 20 });
  const seedMutation = useSeedDemoMutation();
  const reviewMutation = useReviewTransferMutation();

  if (!session) {
    return <AuthRequiredState />;
  }

  if (
    stockoutQuery.isLoading ||
    expiryQuery.isLoading ||
    transferQuery.isLoading ||
    procurementQuery.isLoading
  ) {
    return <LoadingState message="Loading MediSync intelligence overview..." />;
  }

  if (
    stockoutQuery.isError ||
    expiryQuery.isError ||
    transferQuery.isError ||
    procurementQuery.isError
  ) {
    return (
      <ErrorState
        message="Failed to load overview metrics from MediSync API."
        onRetry={() => {
          void stockoutQuery.refetch();
          void expiryQuery.refetch();
          void transferQuery.refetch();
          void procurementQuery.refetch();
        }}
      />
    );
  }

  const stockouts = stockoutQuery.data?.items ?? [];
  const expiryData = expiryQuery.data;
  const transfers = transferQuery.data?.items ?? [];
  const procurement = procurementQuery.data?.items ?? [];

  if (stockouts.length === 0 && (expiryData?.total ?? 0) === 0) {
    return (
      <EmptyState
        headingLevel="h2"
        title="No Simulated Data Loaded"
        description="Run `make seed` on the backend to populate simulated facilities, medicines, and forecasts."
      />
    );
  }

  const criticalMeds = new Set(
    stockouts.filter((s) => s.risk_level === "CRITICAL").map((s) => s.medicine_sku),
  ).size;
  const expiringValue = expiryData?.total_expected_wastage_value ?? 0;
  const wastageAvoided = transfers.reduce((acc, t) => acc + t.wastage_avoided, 0);
  const shortagesPrevented = transfers.filter((t) => t.risk_reduced > 0).length;

  const facilities = Array.from(new Set(stockouts.map((s) => s.facility_code))).sort();
  const medicines = Array.from(new Set(stockouts.map((s) => s.medicine_sku))).slice(0, 8);
  const cellLookup = new Map<string, StockoutRiskItem>();
  for (const item of stockouts) {
    cellLookup.set(`${item.facility_code}:${item.medicine_sku}`, item);
  }

  const topCriticalRisks = stockouts.filter((s) => s.risk_level === "CRITICAL").slice(0, 3);
  const isApprover = session.role === "approver";
  const goldenFacAX = stockouts.find(
    (s) => s.facility_code === "FAC-A" && s.medicine_sku === "MED-X",
  );
  const goldenFacBXExpiry = (expiryData?.items ?? []).find(
    (b) =>
      b.facility_code === "FAC-B" && b.medicine_sku === "MED-X" && b.expiry_status === "AT_RISK",
  );
  const goldenTransfer = transfers.find(
    (t) =>
      t.source_facility_code === "FAC-B" &&
      t.target_facility_code === "FAC-A" &&
      t.medicine_sku === "MED-X",
  );

  const handleRunDemoScenario = (): void => {
    setDemoFeedback(null);
    seedMutation.mutate(undefined, {
      onSuccess: () => {
        setShowDemoWalkthrough(true);
      },
      onError: (err) => {
        setDemoFeedback(err instanceof Error ? err.message : "Failed to load demo scenario.");
      },
    });
  };

  return (
    <div>
      <section aria-labelledby="kpi-heading">
        <div
          style={{
            display: "flex",
            flexWrap: "wrap",
            justifyContent: "space-between",
            alignItems: "center",
            gap: "0.75rem",
            marginBottom: "0.75rem",
          }}
        >
          <h2 id="kpi-heading" style={{ margin: 0 }}>
            Supply Intelligence Overview
          </h2>
          <button
            type="button"
            className="btn"
            disabled={!isApprover || seedMutation.isPending}
            onClick={handleRunDemoScenario}
          >
            {seedMutation.isPending ? "Loading Demo Scenario..." : "Demo Scenario"}
          </button>
        </div>

        {demoFeedback && (
          <div role="status" aria-live="polite" style={{ marginBottom: "0.75rem" }}>
            <StatusBadge tone="info" label={demoFeedback} />
          </div>
        )}

        {showDemoWalkthrough && (
          <section className="card" aria-labelledby="demo-walkthrough-heading">
            <h3 id="demo-walkthrough-heading">Golden A/B/C Demo Scenario Walkthrough</h3>
            <ol style={{ paddingLeft: "1.25rem", display: "grid", gap: "0.75rem" }}>
              <li>
                <strong>1. Detect Facility A&apos;s Stockout (~4 days):</strong>{" "}
                {goldenFacAX
                  ? `FAC-A holds ${String(goldenFacAX.usable_stock)} units of MED-X (${goldenFacAX.days_until_stockout?.toFixed(1) ?? "0"}d supply, ${goldenFacAX.risk_level}).`
                  : "FAC-A / MED-X risk loading..."}
              </li>
              <li>
                <strong>2. Detect Facility B&apos;s Expiry Risk:</strong>{" "}
                {goldenFacBXExpiry
                  ? `Batch ${goldenFacBXExpiry.batch_number} at FAC-B has ${String(goldenFacBXExpiry.expected_wastage_units)} units at risk ($${goldenFacBXExpiry.expected_wastage_value.toFixed(2)}, ${goldenFacBXExpiry.expiry_status}).`
                  : "FAC-B / MED-X expiry batch loading..."}
              </li>
              <li>
                <strong>3. Propose B &rarr; A Transfer:</strong>{" "}
                {goldenTransfer
                  ? `Proposal #${String(goldenTransfer.id)} moves ${String(goldenTransfer.quantity)} units of MED-X from FAC-B to FAC-A (${goldenTransfer.transit_hours.toFixed(2)}h transit, status ${goldenTransfer.status}).`
                  : "B -> A transfer proposal loading..."}
              </li>
              <li>
                <strong>4. Generate AI Explanation:</strong>
                <InlineExplanationPanel riskId="FAC-A:MED-X" defaultOpen />
              </li>
              <li>
                <strong>5. Approve as Authorized Person:</strong>{" "}
                {goldenTransfer ? (
                  <button
                    type="button"
                    className="btn"
                    disabled={
                      !isApprover || goldenTransfer.status !== "PENDING" || reviewMutation.isPending
                    }
                    onClick={() => {
                      setDemoModalProposal(goldenTransfer);
                    }}
                  >
                    {goldenTransfer.status === "PENDING"
                      ? `Approve Golden Transfer #${String(goldenTransfer.id)}`
                      : `Transfer #${String(goldenTransfer.id)} ${goldenTransfer.status}`}
                  </button>
                ) : (
                  <span>Awaiting proposal...</span>
                )}
              </li>
            </ol>
          </section>
        )}
        <div className="kpi-grid">
          <article className="kpi-card">
            <p className="kpi-card__label">Medicines at Critical Risk</p>
            <p className="kpi-card__value">{criticalMeds}</p>
          </article>
          <article className="kpi-card">
            <p className="kpi-card__label">Expiring Value at Risk</p>
            <p className="kpi-card__value">${expiringValue.toFixed(2)}</p>
          </article>
          <article className="kpi-card">
            <p className="kpi-card__label">Potential Wastage Avoided</p>
            <p className="kpi-card__value">{wastageAvoided} units</p>
          </article>
          <article className="kpi-card">
            <p className="kpi-card__label">Shortages Prevented</p>
            <p className="kpi-card__value">{shortagesPrevented}</p>
          </article>
        </div>
      </section>

      <section className="card" aria-labelledby="heatmap-heading">
        <h2 id="heatmap-heading">Facility &times; Medicine Risk Heatmap</h2>
        <div className="table-scroll">
          <table className="data-table">
            <thead>
              <tr>
                <th scope="col">Facility</th>
                {medicines.map((sku) => (
                  <th key={sku} scope="col">
                    {sku}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {facilities.map((fac) => (
                <tr key={fac}>
                  <th scope="row">{fac}</th>
                  {medicines.map((sku) => {
                    const cell = cellLookup.get(`${fac}:${sku}`);
                    if (!cell) {
                      return <td key={sku}>—</td>;
                    }
                    const tone = mapRiskTone(cell.risk_level);
                    const daysTxt =
                      cell.days_until_stockout !== null
                        ? `${cell.days_until_stockout.toFixed(1)}d`
                        : "0 dem";
                    return (
                      <td key={sku}>
                        <StatusBadge
                          tone={tone}
                          label={`${shortTierLabel(cell.risk_level)} (${daysTxt})`}
                        />
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section className="card" aria-labelledby="top-actions-heading">
        <h2 id="top-actions-heading">Top Recommended Actions</h2>
        {topCriticalRisks.length === 0 && transfers.length === 0 && procurement.length === 0 ? (
          <p>No urgent actions required at this time.</p>
        ) : (
          <ul style={{ paddingLeft: "1.25rem", display: "grid", gap: "0.75rem" }}>
            {transfers.slice(0, 3).map((t) => (
              <li key={`tr-${String(t.id)}`}>
                <strong>
                  Redistribute {t.quantity} {t.medicine_sku}
                </strong>{" "}
                ({t.source_facility_code} &rarr; {t.target_facility_code}, avoids{" "}
                {t.wastage_avoided} expiring units) —{" "}
                <Link to="/redistribution" className="inline-link">
                  Review proposal #{t.id} ({t.status})
                </Link>
              </li>
            ))}
            {procurement.slice(0, 2).map((p) => (
              <li key={`pr-${p.facility_code}-${p.medicine_sku}`}>
                <strong>
                  Procure {p.recommended_order_quantity} {p.medicine_sku}
                </strong>{" "}
                for {p.facility_code} (${p.estimated_cost.toFixed(2)}, {p.urgency}) —{" "}
                <Link to="/procurement" className="inline-link">
                  View procurement plan
                </Link>
              </li>
            ))}
            {topCriticalRisks.map((risk) => (
              <li key={`ex-${risk.facility_code}-${risk.medicine_sku}`}>
                <StatusBadge
                  tone="critical"
                  label={`${risk.facility_code} / ${risk.medicine_sku}`}
                />{" "}
                ({risk.days_until_stockout?.toFixed(1) ?? "0"} days left)
                <InlineExplanationPanel riskId={`${risk.facility_code}:${risk.medicine_sku}`} />
              </li>
            ))}
          </ul>
        )}
      </section>

      <ConfirmReviewModal
        proposal={demoModalProposal}
        decision={demoModalProposal ? "approve" : null}
        isSubmitting={reviewMutation.isPending}
        onCancel={() => {
          setDemoModalProposal(null);
        }}
        onConfirm={(note) => {
          if (!demoModalProposal) {
            return;
          }
          const pid = demoModalProposal.id;
          reviewMutation.mutate(
            { proposalId: pid, decision: "approve", note },
            {
              onSuccess: (resp) => {
                setDemoFeedback(
                  `Golden Proposal #${String(pid)} ${resp.proposal.status} (audit #${String(resp.audit_log_id)}, never auto-executed).`,
                );
                setDemoModalProposal(null);
              },
              onError: (err) => {
                setDemoFeedback(err instanceof Error ? err.message : "Failed to approve transfer.");
                setDemoModalProposal(null);
              },
            },
          );
        }}
      />
    </div>
  );
}
