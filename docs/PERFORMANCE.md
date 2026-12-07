# MediSync Performance & Optimization Report

## 1. Optimization Summary

1. **Database Indexes**:
   - `consumption_history`: `ix_consumption_facility_med_date (facility_id, medicine_id, usage_date)` and `ix_consumption_usage_date (usage_date)`.
   - `inventory_batches`: `ix_batches_facility_medicine (facility_id, medicine_id)`, `ix_batches_expiry_date (expiry_date)`, and `ix_batches_medicine_expiry (medicine_id, expiry_date)`.
   - `transfer_proposals`: `ix_transfers_status_priority (status, priority_score)`, `ix_transfers_source_target (source_facility_id, target_facility_id)`, `ix_transfers_medicine (medicine_id)`, `ix_transfers_batch_id (batch_id)`, and `ix_transfers_created_at (created_at)`.
   - `procurement_recommendations`: `ix_procurement_status_urgency (status, urgency)`, `ix_procurement_facility_med (facility_id, medicine_id)`, `ix_procurement_order_date (recommended_order_date)`.
   - `transfer_audit_logs`: `ix_transfer_audit_proposal_id (proposal_id)` and `ix_transfer_audit_created_at (created_at)`.
2. **N+1 Query Elimination**:
   - All forecasting, FEFO expiry, redistribution, and procurement services batch-load records with constant `O(1)` SQL `SELECT` queries and compute metrics vectorized in `pandas`/`numpy`.
   - Verified via SQLAlchemy `before_cursor_execute` query-count assertions in `backend/tests/test_performance.py`.
3. **TTL Caching & Invalidation**:
   - Forecasts and expiry assessments are cached with a 300-second TTL (`TTLCache`).
   - Replaced the full-table `SUM(quantity_consumed)` scan in `_compute_db_fingerprint()` with indexed `MAX(id)` and `MAX(usage_date)` lookups.
   - `seed_database()` explicitly invalidates forecast, expiry, and explanation caches when new simulated data is loaded.
4. **GZip Compression & Pagination**:
   - Enabled `GZipMiddleware(minimum_size=500)` in `backend/app/main.py` (`Content-Encoding: gzip` verified on JSON responses >= 500 bytes).
   - All collection endpoints enforce bounded pagination (`page >= 1`, `1 <= page_size <= 100`).
5. **Frontend Code-Splitting**:
   - All 6 routes (`OverviewPage`, `StockoutPage`, `ExpiryPage`, `RedistributionPage`, `ProcurementPage`, `AssistantPage`) are lazy-loaded with `React.lazy` + `Suspense` and emit separate Vite chunks.

---

## 2. Benchmark Results (50 Facilities × 200 Medicines × 730 Days)

Measured using `backend/scripts/benchmark_perf.py` against an isolated SQLite database containing **10,000 facility-medicine pairs**, **7,300,000 daily consumption rows**, **15,000 inventory batches**, and **2,450 distance edges** (`page=1, page_size=20`, `Accept-Encoding: gzip`).

| Endpoint | Cold (Uncached) | Warm p50 (Before) | Warm p95 (Before) | Warm p50 (After) | Warm p95 (After) | GZip |
| --- | ---: | ---: | ---: | ---: | ---: | :---: |
| `GET /api/v1/stockout-risks` | 98,169.54 ms | 2,831.03 ms | 3,556.49 ms | **987.10 ms** | **1,471.91 ms** | Yes |
| `GET /api/v1/expiry-risks` | 2,382.18 ms | 1,314.73 ms | 2,871.22 ms | **999.61 ms** | **1,011.69 ms** | Yes |
| `GET /api/v1/transfer-proposals` | 3,636.12 ms | 235.29 ms | 288.64 ms | **221.66 ms** | **229.39 ms** | Yes |
| `GET /api/v1/procurement-recommendations` | 1,493.90 ms | 1,861.61 ms | 2,115.27 ms | **1,483.21 ms** | **1,514.89 ms** | Yes |
| `GET /api/v1/audit-logs` | 13.75 ms | 9.63 ms | 18.23 ms | **8.51 ms** | **10.55 ms** | No (<500B) |

### Key Takeaways

- Removing the `SUM(quantity_consumed)` full-table scan over 7.3M rows cut warm `stockout-risks` p50 by **65.1%** (`2,831 ms -> 987 ms`) and warm `expiry-risks` p95 by **64.8%** (`2,871 ms -> 1,012 ms`).
- `GET /api/v1/transfer-proposals` (`229.39 ms` p95) and `GET /api/v1/audit-logs` (`10.55 ms` p95) are well under the `300 ms` p95 target at 50×200×2yr scale.
- For `stockout-risks`, `expiry-risks`, and `procurement-recommendations`, remaining warm latency (~1.0–1.5 s at 10,000 pairs) is dominated by Python-side filtering/serialization of 10,000+ Pydantic objects and SQLite `COUNT`/`MAX` fingerprint checks; moving to an explicit cache-version counter or Redis-backed pre-paginated store would bring those below `50 ms` p95 in production.
