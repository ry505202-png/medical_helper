import { useState, type ReactElement } from "react";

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
import { useExpiryRisksQuery } from "../hooks/useMediSyncQueries";

export default function ExpiryPage(): ReactElement {
  const { session } = useAuth();
  const [facilityInput, setFacilityInput] = useState<string>("");
  const [medicineInput, setMedicineInput] = useState<string>("");
  const [expiryStatus, setExpiryStatus] = useState<string>("");
  const [page, setPage] = useState<number>(1);

  const debouncedFacility = useDebouncedValue(facilityInput);
  const debouncedMedicine = useDebouncedValue(medicineInput);

  const query = useExpiryRisksQuery({
    facility: debouncedFacility || undefined,
    medicine: debouncedMedicine || undefined,
    expiry_status: expiryStatus || undefined,
    page,
    page_size: 20,
  });

  if (!session) {
    return <AuthRequiredState />;
  }

  const items = query.data?.items ?? [];

  return (
    <section className="card" aria-labelledby="expiry-heading">
      <h2 id="expiry-heading">FEFO Expiry Intelligence</h2>

      <div className="filters-row">
        <div className="field">
          <label htmlFor="expiry-fac-filter">Facility Code</label>
          <input
            id="expiry-fac-filter"
            type="text"
            value={facilityInput}
            onChange={(e) => {
              setFacilityInput(e.target.value);
              setPage(1);
            }}
            placeholder="e.g., FAC-B"
          />
        </div>
        <div className="field">
          <label htmlFor="expiry-med-filter">Medicine SKU</label>
          <input
            id="expiry-med-filter"
            type="text"
            value={medicineInput}
            onChange={(e) => {
              setMedicineInput(e.target.value);
              setPage(1);
            }}
            placeholder="e.g., MED-X"
          />
        </div>
        <div className="field">
          <label htmlFor="expiry-status-filter">Batch Status</label>
          <select
            id="expiry-status-filter"
            value={expiryStatus}
            onChange={(e) => {
              setExpiryStatus(e.target.value);
              setPage(1);
            }}
          >
            <option value="">All Statuses</option>
            <option value="EXPIRED">EXPIRED</option>
            <option value="AT_RISK">AT_RISK (Wastage &gt; 0)</option>
            <option value="EXPIRING_30D">EXPIRING_30D</option>
            <option value="SAFE">SAFE</option>
          </select>
        </div>
      </div>

      {query.data && (
        <p aria-live="polite">
          <strong>Filtered Expected Wastage:</strong> {query.data.total_expected_wastage_units}{" "}
          units (${query.data.total_expected_wastage_value.toFixed(2)}) across {query.data.total}{" "}
          batches
        </p>
      )}

      {query.isLoading && <LoadingState message="Evaluating FEFO batch expiry risks..." />}
      {query.isError && (
        <ErrorState
          message={
            query.error instanceof Error ? query.error.message : "Failed to load expiry data."
          }
          onRetry={() => {
            void query.refetch();
          }}
        />
      )}
      {!query.isLoading && !query.isError && items.length === 0 && (
        <EmptyState
          title="No Matching Batches"
          description="Try broadening facility, medicine, or expiry status filters."
        />
      )}

      {!query.isLoading && !query.isError && items.length > 0 && (
        <>
          <div className="table-scroll">
            <table className="data-table">
              <thead>
                <tr>
                  <th scope="col">Batch / Facility</th>
                  <th scope="col">FEFO Rank</th>
                  <th scope="col">Expiry (Days)</th>
                  <th scope="col">Expected Wastage</th>
                  <th scope="col">Status &amp; Action</th>
                  <th scope="col">AI Explanation</th>
                </tr>
              </thead>
              <tbody>
                {items.map((b) => {
                  const riskId = `${b.facility_code}:${b.medicine_sku}`;
                  return (
                    <tr key={b.batch_id}>
                      <td>
                        <strong>{b.batch_number}</strong>
                        <div>
                          {b.facility_code} / {b.medicine_sku}
                        </div>
                        <div style={{ fontSize: "0.75rem" }}>On hand: {b.quantity_on_hand}</div>
                      </td>
                      <td>{b.fefo_rank > 0 ? `#${String(b.fefo_rank)}` : "Expired"}</td>
                      <td>
                        {b.expiry_date} ({b.days_to_expiry}d)
                      </td>
                      <td>
                        {b.expected_wastage_units} units (${b.expected_wastage_value.toFixed(2)})
                      </td>
                      <td>
                        <StatusBadge tone={mapRiskTone(b.expiry_status)} label={b.expiry_status} />
                        <div style={{ fontSize: "0.75rem", marginTop: "0.25rem" }}>
                          {b.action_summary}
                        </div>
                      </td>
                      <td>
                        <InlineExplanationPanel riskId={riskId} />
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          <div className="pagination-bar">
            <span>
              Page {query.data?.page ?? 1} of {Math.max(1, query.data?.total_pages ?? 1)} (
              {query.data?.total ?? 0} total)
            </span>
            <div style={{ display: "flex", gap: "0.5rem" }}>
              <button
                type="button"
                className="btn btn--secondary"
                disabled={page <= 1}
                onClick={() => {
                  setPage((p) => Math.max(1, p - 1));
                }}
              >
                Previous
              </button>
              <button
                type="button"
                className="btn btn--secondary"
                disabled={page >= (query.data?.total_pages ?? 1)}
                onClick={() => {
                  setPage((p) => p + 1);
                }}
              >
                Next
              </button>
            </div>
          </div>
        </>
      )}
    </section>
  );
}
