import type { ReactElement } from "react";

import { StatusBadge } from "./StatusBadge";

interface LoadingStateProps {
  message: string;
}

export function LoadingState({ message }: LoadingStateProps): ReactElement {
  return (
    <div className="card" role="status" aria-live="polite">
      <StatusBadge tone="info" label="Loading" />
      <p>{message}</p>
    </div>
  );
}

interface EmptyStateProps {
  title: string;
  description: string;
  headingLevel?: "h2" | "h3";
}

export function EmptyState({
  title,
  description,
  headingLevel = "h3",
}: EmptyStateProps): ReactElement {
  return (
    <div className="card" role="status">
      {headingLevel === "h2" ? <h2>{title}</h2> : <h3>{title}</h3>}
      <p>{description}</p>
    </div>
  );
}

interface ErrorStateProps {
  message: string;
  onRetry?: () => void;
}

export function ErrorState({ message, onRetry }: ErrorStateProps): ReactElement {
  return (
    <div className="card" role="alert">
      <StatusBadge tone="error" label="Error" />
      <p>{message}</p>
      {onRetry && (
        <button type="button" className="btn" onClick={onRetry}>
          Retry
        </button>
      )}
    </div>
  );
}

export function AuthRequiredState(): ReactElement {
  return (
    <section className="card" aria-labelledby="auth-required-heading">
      <h2 id="auth-required-heading">Sign In Required</h2>
      <p>
        Use the Sign In form in the header to authenticate with a simulated MediSync account (e.g.,{" "}
        <code>demo_viewer</code>, <code>demo_pharmacist</code>, or <code>demo_approver</code>) to
        view live intelligence data.
      </p>
    </section>
  );
}
