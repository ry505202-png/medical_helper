import { useState, type ReactElement } from "react";

import { useRiskExplanationQuery } from "../hooks/useMediSyncQueries";
import { StatusBadge } from "./StatusBadge";

interface InlineExplanationPanelProps {
  riskId: string;
  defaultOpen?: boolean;
}

/**
 * Expandable inline AI explanation panel grounded strictly in MediSync model metrics.
 */
export function InlineExplanationPanel({
  riskId,
  defaultOpen = false,
}: InlineExplanationPanelProps): ReactElement {
  const [isOpen, setIsOpen] = useState<boolean>(defaultOpen);
  const { data, isLoading, isError, error } = useRiskExplanationQuery(isOpen ? riskId : null);

  return (
    <div>
      <button
        type="button"
        className="btn btn--secondary"
        aria-expanded={isOpen}
        onClick={() => {
          setIsOpen((prev) => !prev);
        }}
      >
        {isOpen ? "Hide AI Explanation" : "Show AI Explanation"}
      </button>

      {isOpen && (
        <div className="explanation-box" aria-live="polite">
          {isLoading && <p>Generating grounded AI explanation...</p>}
          {isError && (
            <p role="alert">
              Could not load explanation: {error instanceof Error ? error.message : "Unknown error"}
            </p>
          )}
          {data && (
            <div>
              <div style={{ marginBottom: "0.5rem" }}>
                <StatusBadge
                  tone={data.source === "gemini" ? "info" : "medium"}
                  label={
                    data.source === "gemini" ? "Gemini Grounded AI" : "Offline Template Fallback"
                  }
                />
              </div>
              <p>
                <strong>Why risk occurs:</strong> {data.why_shortage}
              </p>
              <p>
                <strong>Affected facilities:</strong> {data.affected_facilities}
              </p>
              <p>
                <strong>Recommended action:</strong> {data.recommended_action}
              </p>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
