/**
 * Strict TypeScript domain contracts matching MediSync FastAPI Pydantic schemas.
 */

export type UserRole = "viewer" | "pharmacist" | "approver";
export type RiskLevel = "CRITICAL" | "HIGH" | "MEDIUM" | "LOW";
export type ExpiryStatus = "EXPIRED" | "EXPIRING_30D" | "AT_RISK" | "SAFE";
export type ProposalStatus = "PENDING" | "APPROVED" | "REJECTED";
export type ProcurementUrgency = "CRITICAL" | "HIGH" | "MEDIUM" | "LOW";

export interface TokenResponse {
  access_token: string;
  token_type: "bearer";
  expires_in_seconds: number;
  username: string;
  role: UserRole;
  simulated_data_only: true;
}

export interface StockoutRiskItem {
  facility_id: number;
  facility_code: string;
  facility_name: string;
  medicine_id: number;
  medicine_sku: string;
  medicine_name: string;
  usable_stock: number;
  expired_stock: number;
  forecast_daily_demand: number;
  demand_p10: number;
  demand_p90: number;
  days_until_stockout: number | null;
  days_until_stockout_p10: number | null;
  days_until_stockout_p90: number | null;
  stockout_date: string | null;
  risk_level: RiskLevel;
  forecast_method: "holt_winters" | "moving_average";
  history_days: number;
}

export interface PaginatedStockoutRiskResponse {
  items: StockoutRiskItem[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
  as_of_date: string;
  simulated_data_only: true;
}

export interface ExpiryRiskItem {
  batch_id: number;
  batch_number: string;
  facility_id: number;
  facility_code: string;
  facility_name: string;
  medicine_id: number;
  medicine_sku: string;
  medicine_name: string;
  unit_cost: number;
  quantity_on_hand: number;
  expiry_date: string;
  days_to_expiry: number;
  fefo_rank: number;
  forecast_daily_demand: number;
  projected_consumed_before_expiry: number;
  expected_wastage_units: number;
  expected_wastage_value: number;
  expiry_status: ExpiryStatus;
  recommended_action: string;
  action_summary: string;
}

export interface PaginatedExpiryRiskResponse {
  items: ExpiryRiskItem[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
  total_expected_wastage_units: number;
  total_expected_wastage_value: number;
  as_of_date: string;
  simulated_data_only: true;
}

export interface TransferProposalItem {
  id: number;
  source_facility_id: number;
  source_facility_code: string;
  source_facility_name: string;
  target_facility_id: number;
  target_facility_code: string;
  target_facility_name: string;
  medicine_id: number;
  medicine_sku: string;
  medicine_name: string;
  batch_id: number;
  batch_number: string;
  batch_expiry_date: string;
  quantity: number;
  transit_hours: number;
  distance_km: number;
  risk_reduced: number;
  wastage_avoided: number;
  priority_score: number;
  status: ProposalStatus;
  rationale: string;
  reviewed_by: string | null;
  reviewed_at: string | null;
  review_note: string | null;
  created_at: string;
}

export interface PaginatedTransferProposalResponse {
  items: TransferProposalItem[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
  pending_count: number;
  approved_count: number;
  rejected_count: number;
  simulated_data_only: true;
  auto_execution_disabled: true;
}

export interface TransferReviewResponse {
  proposal: TransferProposalItem;
  audit_log_id: number;
  executed_automatically: false;
}

export interface TransferAuditLogItem {
  id: number;
  proposal_id: number;
  action: ProposalStatus;
  actor_id: string;
  actor_role: string;
  previous_status: ProposalStatus;
  new_status: ProposalStatus;
  note: string;
  created_at: string;
}

export interface PaginatedTransferAuditLogResponse {
  items: TransferAuditLogItem[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
  simulated_data_only: true;
}

export interface SeedSummary {
  random_seed: number;
  as_of_date: string;
  facilities_created: number;
  medicines_created: number;
  batches_created: number;
  consumption_rows_created: number;
}

export interface ProcurementRecommendationItem {
  facility_id: number;
  facility_code: string;
  facility_name: string;
  medicine_id: number;
  medicine_sku: string;
  medicine_name: string;
  unit: string;
  unit_cost: number;
  effective_lead_time_days: number;
  service_level: number;
  forecast_daily_demand: number;
  lead_time_demand: number;
  safety_stock_units: number;
  reorder_point: number;
  usable_stock: number;
  redistributed_inbound_units: number;
  redistributed_outbound_units: number;
  open_ordered_units: number;
  net_available_stock: number;
  shortage_remaining: number;
  recommended_order_quantity: number;
  estimated_cost: number;
  suggested_order_date: string;
  urgency: ProcurementUrgency;
  reason_code: string;
  rationale: string;
}

export interface PaginatedProcurementResponse {
  items: ProcurementRecommendationItem[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
  total_recommended_units: number;
  total_estimated_cost: number;
  service_level: number;
  as_of_date: string;
  simulated_data_only: true;
}

export interface RiskExplanationResponse {
  risk_id: string;
  source: "gemini" | "deterministic_fallback";
  cache_hit: boolean;
  input_hash: string;
  validation_passed: boolean;
  fallback_reason: string | null;
  why_shortage: string;
  affected_facilities: string;
  recommended_action: string;
  summary: string;
  simulated_data_only: true;
}

export interface AssistantResponse {
  question: string;
  answer: string;
  refused: boolean;
  safety_flags: string[];
  source: "gemini" | "deterministic_fallback" | "guardrail";
  cache_hit: boolean;
  cited_entities: string[];
  as_of_date: string;
  simulated_data_only: true;
}
