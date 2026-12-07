import { useEffect, useRef, useState, type ReactElement } from "react";

import type { TransferProposalItem } from "../api/types";

interface ConfirmReviewModalProps {
  proposal: TransferProposalItem | null;
  decision: "approve" | "reject" | null;
  isSubmitting: boolean;
  onCancel: () => void;
  onConfirm: (note: string) => void;
}

function getFocusableElements(container: HTMLElement): HTMLElement[] {
  const selectors =
    'a[href], button:not([disabled]), textarea:not([disabled]), input:not([disabled]), select:not([disabled]), [tabindex]:not([tabindex="-1"])';
  return Array.from(container.querySelectorAll<HTMLElement>(selectors));
}

/**
 * Focus-trapped accessible confirmation dialog for human-in-the-loop transfer review.
 */
export function ConfirmReviewModal({
  proposal,
  decision,
  isSubmitting,
  onCancel,
  onConfirm,
}: ConfirmReviewModalProps): ReactElement | null {
  const [note, setNote] = useState<string>("");
  const panelRef = useRef<HTMLDivElement | null>(null);
  const cancelBtnRef = useRef<HTMLButtonElement | null>(null);
  const previousFocusRef = useRef<HTMLElement | null>(null);

  const isOpen = Boolean(proposal && decision);

  useEffect(() => {
    setNote("");
    if (!isOpen) {
      return;
    }

    previousFocusRef.current =
      document.activeElement instanceof HTMLElement ? document.activeElement : null;
    cancelBtnRef.current?.focus();

    const onKeyDown = (event: KeyboardEvent): void => {
      if (event.key === "Escape") {
        event.preventDefault();
        onCancel();
        return;
      }

      if (event.key === "Tab" && panelRef.current) {
        const focusables = getFocusableElements(panelRef.current);
        if (focusables.length === 0) {
          event.preventDefault();
          return;
        }
        const first = focusables[0];
        const last = focusables[focusables.length - 1];
        if (!first || !last) {
          return;
        }

        if (event.shiftKey && document.activeElement === first) {
          event.preventDefault();
          last.focus();
        } else if (!event.shiftKey && document.activeElement === last) {
          event.preventDefault();
          first.focus();
        }
      }
    };

    window.addEventListener("keydown", onKeyDown);
    return () => {
      window.removeEventListener("keydown", onKeyDown);
      previousFocusRef.current?.focus();
    };
  }, [isOpen, proposal, decision, onCancel]);

  if (!proposal || !decision) {
    return null;
  }

  const isApprove = decision === "approve";
  return (
    <div className="modal-backdrop" role="presentation">
      <div
        ref={panelRef}
        className="modal-panel"
        role="dialog"
        aria-modal="true"
        aria-labelledby="review-dialog-title"
        aria-describedby="review-dialog-desc"
      >
        <h2 id="review-dialog-title">
          {isApprove ? "Confirm Transfer Approval" : "Confirm Transfer Rejection"}
        </h2>
        <p id="review-dialog-desc">
          {isApprove ? "Approve" : "Reject"} proposal #{proposal.id}: move{" "}
          <strong>{proposal.quantity} units</strong> of <strong>{proposal.medicine_sku}</strong>{" "}
          (batch {proposal.batch_number}) from <strong>{proposal.source_facility_code}</strong> to{" "}
          <strong>{proposal.target_facility_code}</strong>. Proposals are audited and never
          auto-executed.
        </p>

        <div className="field" style={{ marginBottom: "1rem" }}>
          <label htmlFor="review-note-input">Decision Rationale (optional)</label>
          <textarea
            id="review-note-input"
            rows={3}
            maxLength={500}
            value={note}
            onChange={(event) => {
              setNote(event.target.value);
            }}
            placeholder="Add operator justification for the audit log..."
          />
        </div>

        <div className="proposal-card__actions">
          <button
            ref={cancelBtnRef}
            type="button"
            className="btn btn--secondary"
            onClick={onCancel}
            disabled={isSubmitting}
          >
            Cancel
          </button>
          <button
            type="button"
            className={isApprove ? "btn" : "btn btn--danger"}
            onClick={() => {
              onConfirm(note);
            }}
            disabled={isSubmitting}
          >
            {isSubmitting ? "Submitting..." : isApprove ? "Confirm Approval" : "Confirm Rejection"}
          </button>
        </div>
      </div>
    </div>
  );
}
