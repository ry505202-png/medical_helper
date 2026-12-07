import { useState, type ReactElement } from "react";

import type { StockoutRiskItem } from "../api/types";

interface ForecastChartProps {
  item: StockoutRiskItem;
}

const CHART_WIDTH = 560;
const CHART_HEIGHT = 210;
const PAD_X = 52;
const PAD_Y = 24;
const HORIZON_DAYS = 30;
const TABLE_DAYS: readonly number[] = [0, 5, 10, 15, 20, 25, 30];

/**
 * Accessible SVG stock-runway forecast chart with P10/P90 confidence band, text summary, and data-table toggle.
 */
export function ForecastChart({ item }: ForecastChartProps): ReactElement {
  const [showTable, setShowTable] = useState<boolean>(false);

  const usable = Math.max(1, item.usable_stock);
  const innerW = CHART_WIDTH - PAD_X * 2;
  const innerH = CHART_HEIGHT - PAD_Y * 2;

  const toX = (day: number): number => PAD_X + (day / HORIZON_DAYS) * innerW;
  const toY = (qty: number): number => {
    const clamped = Math.max(0, Math.min(usable, qty));
    return PAD_Y + innerH - (clamped / usable) * innerH;
  };

  const days = Array.from({ length: HORIZON_DAYS + 1 }, (_, i) => i);
  const pointPoints = days.map(
    (d) =>
      `${toX(d).toFixed(1)},${toY(item.usable_stock - item.forecast_daily_demand * d).toFixed(1)}`,
  );
  const p10Upper = days.map(
    (d) => `${toX(d).toFixed(1)},${toY(item.usable_stock - item.demand_p10 * d).toFixed(1)}`,
  );
  const p90Lower = [...days]
    .reverse()
    .map((d) => `${toX(d).toFixed(1)},${toY(item.usable_stock - item.demand_p90 * d).toFixed(1)}`);

  const bandPolygon = [...p10Upper, ...p90Lower].join(" ");
  const stockoutX =
    item.days_until_stockout !== null && item.days_until_stockout <= HORIZON_DAYS
      ? toX(item.days_until_stockout)
      : null;

  const summaryLabel =
    item.days_until_stockout !== null
      ? `30-day stock projection for ${item.facility_code} ${item.medicine_sku}. Usable stock ${String(item.usable_stock)} units, projected stockout in ${item.days_until_stockout.toFixed(1)} days on ${item.stockout_date ?? "N/A"}.`
      : `30-day stock projection for ${item.facility_code} ${item.medicine_sku}. Zero demand; no stockout projected.`;

  return (
    <section className="card" aria-labelledby="forecast-chart-heading">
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
        <h3 id="forecast-chart-heading" style={{ margin: 0 }}>
          Forecast Trajectory &amp; P10/P90 Confidence Band: {item.facility_code} /{" "}
          {item.medicine_sku}
        </h3>
        <button
          type="button"
          className="btn btn--secondary"
          aria-expanded={showTable}
          aria-controls="forecast-data-table"
          onClick={() => {
            setShowTable((prev) => !prev);
          }}
        >
          {showTable ? "Hide Forecast Data Table" : "Show Forecast Data Table"}
        </button>
      </div>

      <svg
        viewBox={`0 0 ${String(CHART_WIDTH)} ${String(CHART_HEIGHT)}`}
        style={{ width: "100%", maxWidth: "42rem", height: "auto", display: "block" }}
        role="img"
        aria-label={summaryLabel}
      >
        <title>{summaryLabel}</title>
        <line
          x1={PAD_X}
          y1={PAD_Y}
          x2={PAD_X}
          y2={CHART_HEIGHT - PAD_Y}
          stroke="var(--color-text-primary)"
          strokeWidth="1.5"
        />
        <line
          x1={PAD_X}
          y1={CHART_HEIGHT - PAD_Y}
          x2={CHART_WIDTH - PAD_X}
          y2={CHART_HEIGHT - PAD_Y}
          stroke="var(--color-text-primary)"
          strokeWidth="1.5"
        />

        <polygon points={bandPolygon} fill="var(--color-brand-primary)" fillOpacity="0.2" />
        <polyline
          points={pointPoints.join(" ")}
          fill="none"
          stroke="var(--color-brand-primary)"
          strokeWidth="2.5"
        />

        {stockoutX !== null && (
          <line
            x1={stockoutX}
            y1={PAD_Y}
            x2={stockoutX}
            y2={CHART_HEIGHT - PAD_Y}
            stroke="var(--color-critical-border)"
            strokeDasharray="4 4"
            strokeWidth="2"
          />
        )}

        <text
          x={PAD_X - 8}
          y={PAD_Y + 4}
          textAnchor="end"
          fontSize="12"
          fill="var(--color-text-primary)"
        >
          {item.usable_stock}
        </text>
        <text
          x={PAD_X - 8}
          y={CHART_HEIGHT - PAD_Y}
          textAnchor="end"
          fontSize="12"
          fill="var(--color-text-primary)"
        >
          0
        </text>
        <text
          x={PAD_X}
          y={CHART_HEIGHT - 4}
          textAnchor="start"
          fontSize="12"
          fill="var(--color-text-primary)"
        >
          Day 0
        </text>
        <text
          x={CHART_WIDTH - PAD_X}
          y={CHART_HEIGHT - 4}
          textAnchor="end"
          fontSize="12"
          fill="var(--color-text-primary)"
        >
          Day 30
        </text>
      </svg>

      <p style={{ fontSize: "0.875rem", marginBottom: showTable ? "0.75rem" : 0 }}>
        <strong>Forecast ({item.forecast_method}):</strong> {item.forecast_daily_demand.toFixed(2)}{" "}
        units/day (P10 {item.demand_p10.toFixed(2)} – P90 {item.demand_p90.toFixed(2)}) |{" "}
        <strong>Projected Stockout Date:</strong> {item.stockout_date ?? "None (0 demand)"} (
        {item.days_until_stockout !== null
          ? `${item.days_until_stockout.toFixed(1)} days`
          : "No depletion"}
        )
      </p>

      {showTable && (
        <div id="forecast-data-table" className="table-scroll">
          <table className="data-table">
            <caption style={{ textAlign: "left", fontWeight: 700, paddingBottom: "0.5rem" }}>
              30-Day Stock Runway Table for {item.facility_code} / {item.medicine_sku}
            </caption>
            <thead>
              <tr>
                <th scope="col">Horizon Day</th>
                <th scope="col">Expected Stock (Point)</th>
                <th scope="col">Optimistic Stock (P10 Demand)</th>
                <th scope="col">Conservative Stock (P90 Demand)</th>
              </tr>
            </thead>
            <tbody>
              {TABLE_DAYS.map((day) => {
                const expected = Math.max(0, item.usable_stock - item.forecast_daily_demand * day);
                const p10Stock = Math.max(0, item.usable_stock - item.demand_p10 * day);
                const p90Stock = Math.max(0, item.usable_stock - item.demand_p90 * day);
                return (
                  <tr key={day}>
                    <td>Day {day}</td>
                    <td>{expected.toFixed(1)} units</td>
                    <td>{p10Stock.toFixed(1)} units</td>
                    <td>{p90Stock.toFixed(1)} units</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
