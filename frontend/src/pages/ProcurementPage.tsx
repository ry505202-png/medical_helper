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
import { useProcurementQuery } from "../hooks/useMediSyncQueries";

export default function ProcurementPage(): ReactElement {
  const { session } = useAuth();
  const [facilityInput, setFacilityInput] = useState<string>("");
  const [medicineInput, setMedicineInput] = useState<string>("");
  const [urgency, setUrgency] = useState<string>("");

  const debouncedFacility = useDebouncedValue(facilityInput);
  const debouncedMedicine = useDebouncedValue(medicineInput);

  const query = useProcurementQuery({
    facility: debouncedFacility || undefined,
    medicine: debouncedMedicine || undefined,
    urgency: urgency || undefined,
    page: 1,
    page_size: 50,
  });

  if (!session) {
    return <AuthRequiredState />;
  }

  const items = query.data?.items ?? [];

  return (
    <section className="card" aria-labelledby="procurement-heading">
      <h2 id="procurement-heading">Procurement Planning (Residual Shortages)</h2>

      <div className="filters-row">
        <div className="field">
          <label htmlFor="proc-fac-filter">Facility Code</label>
          <input
            id="proc-fac-filter"
            type="text"
            value={facilityInput}
            onChange={(e) => {
              setFacilityInput(e.target.value);
            }}
            placeholder="e.g., FAC-D"
          />
        </div>
        <div className="field">
          <label htmlFor="proc-med-filter">Medicine SKU</label>
          <input
            id="proc-med-filter"
            type="text"
            value={medicineInput}
            onChange={(e) => {
              setMedicineInput(e.target.value);
            }}
            placeholder="e.g., MED-04"
          />
        </div>
        <div className="field">
          <label htmlFor="proc-urg-filter">Urgency</label>
          <select
            id="proc-urg-filter"
            value={urgency}
            onChange={(e) => {
              setUrgency(e.target.value);
            }}
          >
            <option value="">All Urgencies</option>
            <option value="CRITICAL">CRITICAL</option>
            <option value="HIGH">HIGH</option>
            <option value="MEDIUM">MEDIUM</option>
            <option value="LOW">LOW</option>
          </select>
        </div>
      </div>

      {query.data && (
        <div className="kpi-grid">
          <article className="kpi-card">
            <p className="kpi-card__label">Recommended Order Units</p>
            <p className="kpi-card__value">{query.data.total_recommended_units}</p>
          </article>
          <article className="kpi-card">
            <p className="kpi-card__label">Total Estimated Cost</p>
            <p className="kpi-card__value">${query.data.total_estimated_cost.toFixed(2)}</p>
          </article>
        </div>
      )}

      {query.isLoading && <LoadingState message="Calculating reorder points and safety stock..." />}
      {query.isError && (
        <ErrorState
          message={query.error instanceof Error ? query.error.message : "Failed to load orders."}
          onRetry={() => {
            void query.refetch();
          }}
        />
      )}
      {!query.isLoading && !query.isError && items.length === 0 && (
        <EmptyState
          title="No Procurement Orders Required"
          description="All filtered facilities are covered by usable stock or active redistribution."
        />
      )}

      {!query.isLoading && !query.isError && items.length > 0 && (
        <>
          <p className="live-summary" aria-live="polite">
            Showing {items.length} of {query.data?.total ?? items.length} residual procurement
            items.
          </p>
          <div className="table-scroll">
            <table className="data-table">
              <thead>
                <tr>
                  <th scope="col">Facility / Medicine</th>
                  <th scope="col">ROP &amp; Safety Stock</th>
                  <th scope="col">Net After Transfer</th>
                  <th scope="col">Order Qty &amp; Cost</th>
                  <th scope="col">Urgency &amp; Reason</th>
                  <th scope="col">AI Explanation</th>
                </tr>
              </thead>
              <tbody>
                {items.map((item) => {
                  const riskId = `${item.facility_code}:${item.medicine_sku}`;
                  return (
                    <tr key={riskId}>
                      <td>
                        <strong>{item.facility_code}</strong> / {item.medicine_sku}
                        <div style={{ fontSize: "0.75rem" }}>
                          Order by {item.suggested_order_date}
                        </div>
                      </td>
                      <td>
                        ROP {item.reorder_point} (SS {item.safety_stock_units})
                      </td>
                      <td>
                        {item.net_available_stock} (incl. +{item.redistributed_inbound_units}{" "}
                        transfer)
                      </td>
                      <td>
                        <strong>
                          {item.recommended_order_quantity} {item.unit}
                        </strong>{" "}
                        (${item.estimated_cost.toFixed(2)})
                      </td>
                      <td>
                        <StatusBadge tone={mapRiskTone(item.urgency)} label={item.urgency} />
                        <div style={{ fontSize: "0.75rem", marginTop: "0.25rem" }}>
                          {item.reason_code}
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
        </>
      )}
    </section>
  );
}
