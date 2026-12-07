import {
  useMutation,
  useQuery,
  useQueryClient,
  type UseMutationResult,
  type UseQueryResult,
} from "@tanstack/react-query";

import {
  askAssistant,
  fetchExpiryRisks,
  fetchProcurementRecommendations,
  fetchRiskExplanation,
  fetchStockoutRisks,
  fetchTransferAuditLogs,
  fetchTransferProposals,
  reviewTransferProposal,
  seedDemoScenario,
} from "../api/medisync";
import type {
  AssistantResponse,
  PaginatedExpiryRiskResponse,
  PaginatedProcurementResponse,
  PaginatedStockoutRiskResponse,
  PaginatedTransferAuditLogResponse,
  PaginatedTransferProposalResponse,
  RiskExplanationResponse,
  SeedSummary,
  TransferReviewResponse,
} from "../api/types";
import { useAuth } from "../context/useAuth";

export function useStockoutRisksQuery(params: {
  facility?: string;
  medicine?: string;
  risk_level?: string;
  page?: number;
  page_size?: number;
}): UseQueryResult<PaginatedStockoutRiskResponse> {
  const { session } = useAuth();
  const token = session?.token ?? "";
  return useQuery({
    queryKey: ["stockout-risks", token, params],
    queryFn: ({ signal }) => fetchStockoutRisks(token, params, signal),
    enabled: Boolean(token),
    staleTime: 60_000,
  });
}

export function useExpiryRisksQuery(params: {
  facility?: string;
  medicine?: string;
  expiry_status?: string;
  page?: number;
  page_size?: number;
}): UseQueryResult<PaginatedExpiryRiskResponse> {
  const { session } = useAuth();
  const token = session?.token ?? "";
  return useQuery({
    queryKey: ["expiry-risks", token, params],
    queryFn: ({ signal }) => fetchExpiryRisks(token, params, signal),
    enabled: Boolean(token),
    staleTime: 60_000,
  });
}

export function useTransferProposalsQuery(params: {
  status?: string;
  source_facility?: string;
  target_facility?: string;
  medicine?: string;
  page?: number;
  page_size?: number;
}): UseQueryResult<PaginatedTransferProposalResponse> {
  const { session } = useAuth();
  const token = session?.token ?? "";
  return useQuery({
    queryKey: ["transfer-proposals", token, params],
    queryFn: ({ signal }) => fetchTransferProposals(token, params, signal),
    enabled: Boolean(token),
    staleTime: 30_000,
  });
}

export function useReviewTransferMutation(): UseMutationResult<
  TransferReviewResponse,
  Error,
  { proposalId: number; decision: "approve" | "reject"; note: string }
> {
  const { session } = useAuth();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ proposalId, decision, note }) =>
      reviewTransferProposal(session?.token ?? "", proposalId, decision, note),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["transfer-proposals"] });
      await queryClient.invalidateQueries({ queryKey: ["audit-logs"] });
      await queryClient.invalidateQueries({ queryKey: ["procurement-recommendations"] });
      await queryClient.invalidateQueries({ queryKey: ["risk-explanation"] });
    },
  });
}

export function useTransferAuditLogsQuery(params: {
  proposal_id?: number;
  page?: number;
  page_size?: number;
}): UseQueryResult<PaginatedTransferAuditLogResponse> {
  const { session } = useAuth();
  const token = session?.token ?? "";
  return useQuery({
    queryKey: ["audit-logs", token, params],
    queryFn: ({ signal }) => fetchTransferAuditLogs(token, params, signal),
    enabled: Boolean(token),
    staleTime: 15_000,
  });
}

export function useProcurementQuery(params: {
  facility?: string;
  medicine?: string;
  urgency?: string;
  page?: number;
  page_size?: number;
}): UseQueryResult<PaginatedProcurementResponse> {
  const { session } = useAuth();
  const token = session?.token ?? "";
  return useQuery({
    queryKey: ["procurement-recommendations", token, params],
    queryFn: ({ signal }) => fetchProcurementRecommendations(token, params, signal),
    enabled: Boolean(token),
    staleTime: 60_000,
  });
}

export function useRiskExplanationQuery(
  riskId: string | null,
): UseQueryResult<RiskExplanationResponse> {
  const { session } = useAuth();
  const token = session?.token ?? "";
  return useQuery({
    queryKey: ["risk-explanation", token, riskId],
    queryFn: ({ signal }) => fetchRiskExplanation(token, riskId ?? "", signal),
    enabled: Boolean(token) && Boolean(riskId),
    staleTime: 120_000,
  });
}

export function useAssistantMutation(): UseMutationResult<AssistantResponse, Error, string> {
  const { session } = useAuth();
  return useMutation({
    mutationFn: (question: string) => askAssistant(session?.token ?? "", question),
  });
}

export function useSeedDemoMutation(): UseMutationResult<SeedSummary, Error, void> {
  const { session } = useAuth();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () => seedDemoScenario(session?.token ?? ""),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["stockout-risks"] });
      await queryClient.invalidateQueries({ queryKey: ["expiry-risks"] });
      await queryClient.invalidateQueries({ queryKey: ["transfer-proposals"] });
      await queryClient.invalidateQueries({ queryKey: ["procurement-recommendations"] });
      await queryClient.invalidateQueries({ queryKey: ["risk-explanation"] });
      await queryClient.invalidateQueries({ queryKey: ["audit-logs"] });
    },
  });
}
