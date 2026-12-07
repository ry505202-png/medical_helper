import { useState, type ReactElement, type SyntheticEvent } from "react";

import type { AssistantResponse } from "../api/types";
import { AuthRequiredState, ErrorState, LoadingState } from "../components/StateMessage";
import { StatusBadge } from "../components/StatusBadge";
import { useAuth } from "../context/useAuth";
import { useAssistantMutation } from "../hooks/useMediSyncQueries";

const SAMPLE_QUESTIONS: readonly string[] = [
  "Which facilities will run short of Medicine X this week?",
  "Which Medicine X batches are expiring soon?",
  "What transfers are proposed for Medicine X?",
  "What procurement orders are needed right now?",
];

export default function AssistantPage(): ReactElement {
  const { session } = useAuth();
  const [question, setQuestion] = useState<string>("");
  const [history, setHistory] = useState<AssistantResponse[]>([]);
  const mutation = useAssistantMutation();

  if (!session) {
    return <AuthRequiredState />;
  }

  const submitQuestion = (text: string): void => {
    const trimmed = text.trim();
    if (trimmed.length < 3) {
      return;
    }
    mutation.mutate(trimmed, {
      onSuccess: (resp) => {
        setHistory((prev) => [resp, ...prev]);
        setQuestion("");
      },
    });
  };

  const handleSubmit = (event: SyntheticEvent<HTMLFormElement>): void => {
    event.preventDefault();
    submitQuestion(question);
  };

  return (
    <section className="card" aria-labelledby="assistant-heading">
      <h2 id="assistant-heading">AI Decision Intelligence Assistant</h2>
      <p>
        Ask natural-language questions grounded strictly in simulated MediSync forecasts, expiry
        risks, transfer proposals, and procurement plans.
      </p>

      <div style={{ display: "flex", flexWrap: "wrap", gap: "0.5rem", marginBottom: "1rem" }}>
        {SAMPLE_QUESTIONS.map((q) => (
          <button
            key={q}
            type="button"
            className="btn btn--secondary"
            onClick={() => {
              setQuestion(q);
              submitQuestion(q);
            }}
            disabled={mutation.isPending}
          >
            {q}
          </button>
        ))}
      </div>

      <form onSubmit={handleSubmit} style={{ marginBottom: "1.25rem" }}>
        <div className="field" style={{ marginBottom: "0.75rem" }}>
          <label htmlFor="assistant-question-input">Ask a Supply-Chain Question</label>
          <textarea
            id="assistant-question-input"
            rows={3}
            minLength={3}
            maxLength={500}
            required
            value={question}
            onChange={(e) => {
              setQuestion(e.target.value);
            }}
            placeholder="e.g., Which facilities will run short of Medicine X this week?"
          />
        </div>
        <button type="submit" className="btn" disabled={mutation.isPending}>
          {mutation.isPending ? "Analyzing Grounded Data..." : "Ask AI Assistant"}
        </button>
      </form>

      {mutation.isPending && <LoadingState message="Evaluating grounded MediSync data..." />}
      {mutation.isError && (
        <ErrorState
          message={
            mutation.error instanceof Error ? mutation.error.message : "Assistant request failed."
          }
        />
      )}

      <div aria-live="polite" style={{ display: "grid", gap: "1rem" }}>
        {history.map((entry, idx) => (
          <article key={`${entry.question}-${String(idx)}`} className="card">
            <div
              style={{ display: "flex", flexWrap: "wrap", gap: "0.5rem", marginBottom: "0.5rem" }}
            >
              <StatusBadge
                tone={entry.refused ? "error" : entry.source === "gemini" ? "info" : "medium"}
                label={
                  entry.refused
                    ? "Refused by Safety Guardrail"
                    : entry.source === "gemini"
                      ? "Gemini Grounded Response"
                      : "Offline Grounded Response"
                }
              />
              {entry.cited_entities.map((entity) => (
                <StatusBadge key={entity} tone="low" label={entity} />
              ))}
            </div>
            <p>
              <strong>Q:</strong> {entry.question}
            </p>
            <p style={{ marginBottom: 0 }}>
              <strong>A:</strong> {entry.answer}
            </p>
          </article>
        ))}
      </div>
    </section>
  );
}
