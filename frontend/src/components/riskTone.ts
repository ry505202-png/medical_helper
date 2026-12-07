export type BadgeTone =
  "critical" | "high" | "medium" | "low" | "ok" | "degraded" | "error" | "info";

/**
 * Map risk, expiry, urgency, and proposal statuses to WCAG-accessible badge tones.
 */
export function mapRiskTone(level: string): BadgeTone {
  switch (level.toUpperCase()) {
    case "CRITICAL":
    case "EXPIRED":
    case "REJECTED":
      return "critical";
    case "HIGH":
    case "AT_RISK":
      return "high";
    case "MEDIUM":
    case "EXPIRING_30D":
    case "PENDING":
      return "medium";
    case "LOW":
    case "SAFE":
    case "APPROVED":
      return "low";
    default:
      return "info";
  }
}
