import { useState, type ReactElement } from "react";

import type { TransferProposalItem } from "../api/types";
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
import { useDebouncedValue } from "../hooks/useDebouncedValue";
import {
  useReviewTransferMutation,
  useTransferAuditLogsQuery,
  useTransferProposalsQuery,
} from "../hooks/useMediSyncQueries";

export default function RedistributionPage(): ReactElement {
  const { session } = useAuth();
  const [statusFilter, setStatusFilter] = useState<string>("");
  const [medicineInput, setMedicineInput] = useState<string>("");
  const [sourceInput, setSourceInput] = useState<string>("");
  const [targetProposal, setTargetProposal] = useState<TransferProposalItem | null>(null);
  const [decision, setDecision] = useState<"approve" | "reject" | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);

  const debouncedMedicine = useDebouncedValue(medicineInput);
  const debouncedSource = useDebouncedValue(sourceInput);

  const query = useTransferProposalsQuery({
    status: statusFilter || undefined,
    medicine: debouncedMedicine || undefined,
    source_facility: debouncedSource || undefined,
    page: 1,
    page_size: 50,
  });
  const auditQuery = useTransferAuditLogsQuery({ page: 1, page_size: 20 });
  const reviewMutation = useReviewTransferMutation();

  if (!session) {
    return <AuthRequiredState />;
  }

  const isApprover = session.role === "approver";
  const proposals = query.data?.items ?? [];
  const auditEntries = auditQuery.data?.items ?? [];

  const handleConfirmReview = (note: string): void => {
    if (!targetProposal || !decision) {
      return;
    }
    const proposalId = targetProposal.id;
    const chosenDecision = decision;
    reviewMutation.mutate(
      { proposalId, decision: chosenDecision, note },
      {
        onSuccess: (resp) => {
          setFeedback(
            `Proposal #${String(proposalId)} ${resp.proposal.status} (audit #${String(resp.audit_log_id)}, never auto-executed).`,
          );
          setTargetProposal(null);
          setDecision(null);
        },
        onError: (err) => {
          setFeedback(err instanceof Error ? err.message : "Failed to review proposal.");
          setTargetProposal(null);
          setDecision(null);
        },
      },
    );
  };

  return (
    <div>
      <section className="card" aria-labelledby="redistribution-heading">
        <h2 id="redistribution-heading">Smart Redistribution Proposals</h2>
        <p>
          All transfers are <strong>PROPOSALS requiring explicit human approver sign-off</strong>{" "}
          and are never auto-executed.
        </p>

        {!isApprover && (
          <div style={{ marginBottom: "1rem" }}>
            <StatusBadge
              tone="info"
              label={`Signed in as ${session.role}: Approve/Reject buttons require 'approver' role`}
            />
          </div>
        )}

        {feedback && (
          <div role="status" aria-live="polite" style={{ marginBottom: "1rem" }}>
            <StatusBadge tone="ok" label={feedback} />
          </div>
        )}

        <div className="filters-row">
          <div className="field">
            <label htmlFor="redir-status-filter">Status</label>
            <select
              id="redir-status-filter"
              value={statusFilter}
              onChange={(e) => {
                setStatusFilter(e.target.value);
              }}
            >
              <option value="">All Proposals</option>
              <option value="PENDING">PENDING</option>
              <option value="APPROVED">APPROVED</option>
              <option value="REJECTED">REJECTED</option>
            </select>
          </div>
          <div className="field">
            <label htmlFor="redir-src-filter">Source Facility</label>
            <input
              id="redir-src-filter"
              type="text"
              value={sourceInput}
              onChange={(e) => {
                setSourceInput(e.target.value);
              }}
              placeholder="e.g., FAC-B"
            />
          </div>
          <div className="field">
            <label htmlFor="redir-med-filter">Medicine SKU</label>
            <input
              id="redir-med-filter"
              type="text"
              value={medicineInput}
              onChange={(e) => {
                setMedicineInput(e.target.value);
              }}
              placeholder="e.g., MED-X"
            />
          </div>
        </div>

        {query.isLoading && <LoadingState message="Computing redistribution matches..." />}
        {query.isError && (
          <ErrorState
            message={
              query.error instanceof Error ? query.error.message : "Failed to load proposals."
            }
            onRetry={() => {
              void query.refetch();
            }}
          />
        )}
        {!query.isLoading && !query.isError && proposals.length === 0 && (
          <EmptyState
            title="No Transfer Proposals Found"
            description="No redistribution matches fit the current filter criteria."
          />
        )}

        {!query.isLoading && !query.isError && proposals.length > 0 && (
          <>
            <p className="live-summary" aria-live="polite">
              Showing {proposals.length} of {query.data?.total ?? proposals.length} transfer
              proposals.
            </p>
            <div className="proposal-grid">
              {proposals.map((prop) => {
                const isPending = prop.status === "PENDING";
                const riskId = `${prop.target_facility_code}:${prop.medicine_sku}`;
                return (
                  <article key={prop.id} className="proposal-card">
                    <div
                      style={{ display: "flex", justifyContent: "space-between", gap: "0.5rem" }}
                    >
                      <h3 style={{ margin: 0 }}>
                        {prop.source_facility_code} &rarr; {prop.target_facility_code} (
                        {prop.medicine_sku})
                      </h3>
                      <StatusBadge tone={mapRiskTone(prop.status)} label={prop.status} />
                    </div>

                    <dl
                      style={{
                        margin: 0,
                        display: "grid",
                        gridTemplateColumns: "1fr 1fr",
                        gap: "0.25rem 0.75rem",
                        fontSize: "0.875rem",
                      }}
                    >
                      <dt>Quantity</dt>
                      <dd style={{ margin: 0 }}>{prop.quantity} units</dd>
                      <dt>Batch &amp; Expiry</dt>
                      <dd style={{ margin: 0 }}>
                        {prop.batch_number} (exp {prop.batch_expiry_date})
                      </dd>
                      <dt>Transit Time</dt>
                      <dd style={{ margin: 0 }}>
                        {prop.transit_hours.toFixed(2)}h ({prop.distance_km.toFixed(1)} km)
                      </dd>
                      <dt>Impact</dt>
                      <dd style={{ margin: 0 }}>
                        +{prop.risk_reduced.toFixed(1)}d supply | {prop.wastage_avoided} waste
                        avoided
                      </dd>
                    </dl>

                    <p style={{ margin: 0, fontSize: "0.875rem" }}>
                      <strong>Why:</strong> {prop.rationale}
                    </p>

                    <InlineExplanationPanel riskId={riskId} />

                    <div className="proposal-card__actions">
                      <button
                        type="button"
                        className="btn"
                        disabled={!isPending || !isApprover || reviewMutation.isPending}
                        onClick={() => {
                          setTargetProposal(prop);
                          setDecision("approve");
                        }}
                      >
                        Approve Proposal #{prop.id}
                      </button>
                      <button
                        type="button"
                        className="btn btn--danger"
                        disabled={!isPending || !isApprover || reviewMutation.isPending}
                        onClick={() => {
                          setTargetProposal(prop);
                          setDecision("reject");
                        }}
                      >
                        Reject
                      </button>
                    </div>
                  </article>
                );
              })}
            </div>
          </>
        )}

        <ConfirmReviewModal
          proposal={targetProposal}
          decision={decision}
          isSubmitting={reviewMutation.isPending}
          onCancel={() => {
            setTargetProposal(null);
            setDecision(null);
          }}
          onConfirm={handleConfirmReview}
        />
      </section>

      <section className="card" aria-labelledby="audit-log-heading">
        <h2 id="audit-log-heading">Transfer Approval Audit Log</h2>
        <p>Immutable audit entries recorded for every human approval or rejection.</p>

        {auditQuery.isLoading && <LoadingState message="Loading transfer audit trail..." />}
        {auditQuery.isError && (
          <ErrorState
            message={
              auditQuery.error instanceof Error
                ? auditQuery.error.message
                : "Failed to load audit log."
            }
            onRetry={() => {
              void auditQuery.refetch();
            }}
          />
        )}
        {!auditQuery.isLoading && !auditQuery.isError && auditEntries.length === 0 && (
          <EmptyState
            headingLevel="h3"
            title="No Audit Entries Recorded Yet"
            description="Approve or reject a pending transfer proposal above to create an immutable audit log entry."
          />
        )}
        {!auditQuery.isLoading && !auditQuery.isError && auditEntries.length > 0 && (
          <>
            <p className="live-summary" aria-live="polite">
              Showing {auditEntries.length} of {auditQuery.data?.total ?? auditEntries.length} audit
              entries.
            </p>
            <div className="table-scroll">
              <table className="data-table">
                <thead>
                  <tr>
                    <th scope="col">Audit ID</th>
                    <th scope="col">Proposal</th>
                    <th scope="col">Decision</th>
                    <th scope="col">Actor (Role)</th>
                    <th scope="col">Transition</th>
                    <th scope="col">Note</th>
                  </tr>
                </thead>
                <tbody>
                  {auditEntries.map((entry) => (
                    <tr key={entry.id}>
                      <td>#{entry.id}</td>
                      <td>Proposal #{entry.proposal_id}</td>
                      <td>
                        <StatusBadge tone={mapRiskTone(entry.action)} label={entry.action} />
                      </td>
                      <td>
                        {entry.actor_id} ({entry.actor_role})
                      </td>
                      <td>
                        {entry.previous_status} &rarr; {entry.new_status}
                      </td>
                      <td>{entry.note || "No note"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
      </section>
    </div>
  );
}
