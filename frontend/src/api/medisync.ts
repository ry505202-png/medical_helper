import { requestJson } from "./client";
import type {
  AssistantResponse,
  PaginatedExpiryRiskResponse,
  PaginatedProcurementResponse,
  PaginatedStockoutRiskResponse,
  PaginatedTransferAuditLogResponse,
  PaginatedTransferProposalResponse,
  RiskExplanationResponse,
  SeedSummary,
  TokenResponse,
  TransferReviewResponse,
  UserRole,
} from "./types";

function buildQuery(params: Record<string, string | number | undefined>): string {
  const sp = new URLSearchParams();
  for (const [key, val] of Object.entries(params)) {
    if (val !== undefined && String(val).trim() !== "") {
      sp.set(key, String(val).trim());
    }
  }
  const qs = sp.toString();
  return qs ? `?${qs}` : "";
}

export async function loginUser(username: string, password: string): Promise<TokenResponse> {
  return requestJson<TokenResponse>("/api/v1/auth/login", {
    method: "POST",
    body: { username, password },
  });
}

export async function fetchStockoutRisks(
  token: string,
  params: {
    facility?: string;
    medicine?: string;
    risk_level?: string;
    page?: number;
    page_size?: number;
  } = {},
  signal?: AbortSignal,
): Promise<PaginatedStockoutRiskResponse> {
  const qs = buildQuery(params);
  return requestJson<PaginatedStockoutRiskResponse>(`/api/v1/stockout-risks${qs}`, {
    token,
    signal,
  });
}

export async function fetchExpiryRisks(
  token: string,
  params: {
    facility?: string;
    medicine?: string;
    expiry_status?: string;
    page?: number;
    page_size?: number;
  } = {},
  signal?: AbortSignal,
): Promise<PaginatedExpiryRiskResponse> {
  const qs = buildQuery(params);
  return requestJson<PaginatedExpiryRiskResponse>(`/api/v1/expiry-risks${qs}`, {
    token,
    signal,
  });
}

export async function fetchTransferProposals(
  token: string,
  params: {
    status?: string;
    source_facility?: string;
    target_facility?: string;
    medicine?: string;
    page?: number;
    page_size?: number;
  } = {},
  signal?: AbortSignal,
): Promise<PaginatedTransferProposalResponse> {
  const qs = buildQuery(params);
  return requestJson<PaginatedTransferProposalResponse>(`/api/v1/transfer-proposals${qs}`, {
    token,
    signal,
  });
}

export async function reviewTransferProposal(
  token: string,
  proposalId: number,
  decision: "approve" | "reject",
  note: string,
): Promise<TransferReviewResponse> {
  return requestJson<TransferReviewResponse>(
    `/api/v1/transfer-proposals/${String(proposalId)}/${decision}`,
    {
      method: "POST",
      token,
      body: { note },
    },
  );
}

export async function fetchTransferAuditLogs(
  token: string,
  params: {
    proposal_id?: number;
    page?: number;
    page_size?: number;
  } = {},
  signal?: AbortSignal,
): Promise<PaginatedTransferAuditLogResponse> {
  const qs = buildQuery(params);
  return requestJson<PaginatedTransferAuditLogResponse>(`/api/v1/audit-logs${qs}`, {
    token,
    signal,
  });
}

export async function fetchProcurementRecommendations(
  token: string,
  params: {
    facility?: string;
    medicine?: string;
    urgency?: string;
    page?: number;
    page_size?: number;
  } = {},
  signal?: AbortSignal,
): Promise<PaginatedProcurementResponse> {
  const qs = buildQuery(params);
  return requestJson<PaginatedProcurementResponse>(`/api/v1/procurement-recommendations${qs}`, {
    token,
    signal,
  });
}

export async function fetchRiskExplanation(
  token: string,
  riskId: string,
  signal?: AbortSignal,
): Promise<RiskExplanationResponse> {
  return requestJson<RiskExplanationResponse>(
    `/api/v1/explanations/${encodeURIComponent(riskId)}`,
    { token, signal },
  );
}

export async function askAssistant(token: string, question: string): Promise<AssistantResponse> {
  return requestJson<AssistantResponse>("/api/v1/assistant", {
    method: "POST",
    token,
    body: { question },
  });
}

export async function startDemoSession(role: UserRole): Promise<TokenResponse> {
  return requestJson<TokenResponse>("/api/v1/auth/demo-session", {
    method: "POST",
    body: { role },
  });
}

export async function seedDemoScenario(token: string): Promise<SeedSummary> {
  return requestJson<SeedSummary>("/api/v1/demo/seed", {
    method: "POST",
    token,
  });
}
