import { useMemo, useState, type ReactElement } from "react";

import type { StockoutRiskItem } from "../api/types";
import { ForecastChart } from "../components/ForecastChart";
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
import { useStockoutRisksQuery } from "../hooks/useMediSyncQueries";

type SortKey = "days_until_stockout" | "usable_stock" | "forecast_daily_demand" | "facility_code";

export default function StockoutPage(): ReactElement {
  const { session } = useAuth();
  const [facilityInput, setFacilityInput] = useState<string>("");
  const [medicineInput, setMedicineInput] = useState<string>("");
  const [riskLevel, setRiskLevel] = useState<string>("");
  const [page, setPage] = useState<number>(1);
  const [sortBy, setSortBy] = useState<SortKey>("days_until_stockout");
  const [sortAsc, setSortAsc] = useState<boolean>(true);
  const [selectedItem, setSelectedItem] = useState<StockoutRiskItem | null>(null);

  const debouncedFacility = useDebouncedValue(facilityInput);
  const debouncedMedicine = useDebouncedValue(medicineInput);

  const query = useStockoutRisksQuery({
    facility: debouncedFacility || undefined,
    medicine: debouncedMedicine || undefined,
    risk_level: riskLevel || undefined,
    page,
    page_size: 20,
  });

  const sortedItems = useMemo(() => {
    const raw = [...(query.data?.items ?? [])];
    raw.sort((a, b) => {
      let cmp = 0;
      if (sortBy === "facility_code") {
        cmp = a.facility_code.localeCompare(b.facility_code);
      } else if (sortBy === "days_until_stockout") {
        const av = a.days_until_stockout ?? Number.POSITIVE_INFINITY;
        const bv = b.days_until_stockout ?? Number.POSITIVE_INFINITY;
        cmp = av - bv;
      } else {
        cmp = a[sortBy] - b[sortBy];
      }
      return sortAsc ? cmp : -cmp;
    });
    return raw;
  }, [query.data?.items, sortBy, sortAsc]);

  if (!session) {
    return <AuthRequiredState />;
  }

  const toggleSort = (key: SortKey): void => {
    if (sortBy === key) {
      setSortAsc((prev) => !prev);
    } else {
      setSortBy(key);
      setSortAsc(true);
    }
  };

  const chartTarget = selectedItem ?? sortedItems[0] ?? null;
  const ariaSortFor = (key: SortKey): "ascending" | "descending" | "none" => {
    if (sortBy !== key) {
      return "none";
    }
    return sortAsc ? "ascending" : "descending";
  };

  return (
    <div>
      <section className="card" aria-labelledby="stockout-heading">
        <h2 id="stockout-heading">Predictive Stockout Risks</h2>

        <div className="filters-row">
          <div className="field">
            <label htmlFor="stockout-fac-filter">Facility Code</label>
            <input
              id="stockout-fac-filter"
              type="text"
              value={facilityInput}
              onChange={(e) => {
                setFacilityInput(e.target.value);
                setPage(1);
              }}
              placeholder="e.g., FAC-A"
            />
          </div>
          <div className="field">
            <label htmlFor="stockout-med-filter">Medicine SKU</label>
            <input
              id="stockout-med-filter"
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
            <label htmlFor="stockout-risk-filter">Risk Level</label>
            <select
              id="stockout-risk-filter"
              value={riskLevel}
              onChange={(e) => {
                setRiskLevel(e.target.value);
                setPage(1);
              }}
            >
              <option value="">All Tiers</option>
              <option value="CRITICAL">CRITICAL (&lt; 7d)</option>
              <option value="HIGH">HIGH (&lt; 14d)</option>
              <option value="MEDIUM">MEDIUM (&lt; 30d)</option>
              <option value="LOW">LOW (&ge; 30d)</option>
            </select>
          </div>
        </div>

        {query.isLoading && (
          <LoadingState message="Forecasting daily demand and stockout dates..." />
        )}
        {query.isError && (
          <ErrorState
            message={query.error instanceof Error ? query.error.message : "Failed to load risks."}
            onRetry={() => {
              void query.refetch();
            }}
          />
        )}
        {!query.isLoading && !query.isError && sortedItems.length === 0 && (
          <EmptyState
            title="No Matching Stockout Risks"
            description="Adjust facility, medicine, or risk-level filters to view forecasts."
          />
        )}

        {!query.isLoading && !query.isError && sortedItems.length > 0 && (
          <>
            <p className="live-summary" aria-live="polite">
              Showing {sortedItems.length} of {query.data?.total ?? sortedItems.length} stockout
              risk records.
            </p>
            {chartTarget && <ForecastChart item={chartTarget} />}

            <div className="table-scroll">
              <table className="data-table">
                <thead>
                  <tr>
                    <th scope="col" aria-sort={ariaSortFor("facility_code")}>
                      <button
                        type="button"
                        className="btn btn--secondary"
                        onClick={() => {
                          toggleSort("facility_code");
                        }}
                      >
                        Facility / Medicine
                      </button>
                    </th>
                    <th scope="col" aria-sort={ariaSortFor("usable_stock")}>
                      <button
                        type="button"
                        className="btn btn--secondary"
                        onClick={() => {
                          toggleSort("usable_stock");
                        }}
                      >
                        Usable Stock
                      </button>
                    </th>
                    <th scope="col" aria-sort={ariaSortFor("forecast_daily_demand")}>
                      <button
                        type="button"
                        className="btn btn--secondary"
                        onClick={() => {
                          toggleSort("forecast_daily_demand");
                        }}
                      >
                        Forecast (P10–P90)
                      </button>
                    </th>
                    <th scope="col" aria-sort={ariaSortFor("days_until_stockout")}>
                      <button
                        type="button"
                        className="btn btn--secondary"
                        onClick={() => {
                          toggleSort("days_until_stockout");
                        }}
                      >
                        Days to Stockout
                      </button>
                    </th>
                    <th scope="col">Risk &amp; Chart</th>
                    <th scope="col">AI Explanation</th>
                  </tr>
                </thead>
                <tbody>
                  {sortedItems.map((item) => {
                    const riskId = `${item.facility_code}:${item.medicine_sku}`;
                    return (
                      <tr key={riskId}>
                        <td>
                          <strong>{item.facility_code}</strong> — {item.medicine_sku}
                          <div style={{ fontSize: "0.75rem" }}>{item.medicine_name}</div>
                        </td>
                        <td>
                          {item.usable_stock}
                          {item.expired_stock > 0 && (
                            <div style={{ fontSize: "0.75rem" }}>
                              ({item.expired_stock} expired excluded)
                            </div>
                          )}
                        </td>
                        <td>
                          {item.forecast_daily_demand.toFixed(2)}/d
                          <div style={{ fontSize: "0.75rem" }}>
                            ({item.demand_p10.toFixed(2)}–{item.demand_p90.toFixed(2)})
                          </div>
                        </td>
                        <td>
                          {item.days_until_stockout !== null
                            ? `${item.days_until_stockout.toFixed(1)}d (${item.stockout_date ?? ""})`
                            : "No depletion"}
                        </td>
                        <td>
                          <div style={{ display: "flex", flexDirection: "column", gap: "0.35rem" }}>
                            <StatusBadge
                              tone={mapRiskTone(item.risk_level)}
                              label={item.risk_level}
                            />
                            <button
                              type="button"
                              className="btn btn--secondary"
                              onClick={() => {
                                setSelectedItem(item);
                              }}
                            >
                              Plot Chart
                            </button>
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
    </div>
  );
}
