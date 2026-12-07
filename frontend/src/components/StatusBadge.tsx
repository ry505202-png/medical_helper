import type { ReactElement } from "react";

import type { BadgeTone } from "./riskTone";

export interface StatusBadgeProps {
  tone: BadgeTone;
  label: string;
}

const TONE_ICONS: Record<BadgeTone, string> = {
  critical: "[CRIT]",
  high: "[HIGH]",
  medium: "[MED]",
  low: "[LOW]",
  ok: "[OK]",
  degraded: "[WARN]",
  error: "[ERR]",
  info: "[INFO]",
};

function ToneGlyph({ tone }: { tone: BadgeTone }): ReactElement {
  switch (tone) {
    case "critical":
    case "error":
      return (
        <svg width="14" height="14" viewBox="0 0 16 16" aria-hidden="true" focusable="false">
          <path
            d="M8 1.5 15 14H1L8 1.5zm0 4.2v4.1m0 1.8v1"
            stroke="currentColor"
            strokeWidth="1.6"
            fill="none"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </svg>
      );
    case "high":
    case "degraded":
      return (
        <svg width="14" height="14" viewBox="0 0 16 16" aria-hidden="true" focusable="false">
          <path
            d="M8 2 14 8 8 14 2 8 8 2zm0 3v3.5m0 2v.6"
            stroke="currentColor"
            strokeWidth="1.6"
            fill="none"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </svg>
      );
    case "medium":
      return (
        <svg width="14" height="14" viewBox="0 0 16 16" aria-hidden="true" focusable="false">
          <circle cx="8" cy="8" r="6" stroke="currentColor" strokeWidth="1.6" fill="none" />
          <path
            d="M8 4.5V8l2.5 1.5"
            stroke="currentColor"
            strokeWidth="1.6"
            fill="none"
            strokeLinecap="round"
          />
        </svg>
      );
    case "low":
    case "ok":
      return (
        <svg width="14" height="14" viewBox="0 0 16 16" aria-hidden="true" focusable="false">
          <circle cx="8" cy="8" r="6" stroke="currentColor" strokeWidth="1.6" fill="none" />
          <path
            d="m5.2 8.2 2 2 3.6-4"
            stroke="currentColor"
            strokeWidth="1.6"
            fill="none"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </svg>
      );
    case "info":
      return (
        <svg width="14" height="14" viewBox="0 0 16 16" aria-hidden="true" focusable="false">
          <circle cx="8" cy="8" r="6" stroke="currentColor" strokeWidth="1.6" fill="none" />
          <path
            d="M8 7v4m0-6v.5"
            stroke="currentColor"
            strokeWidth="1.6"
            fill="none"
            strokeLinecap="round"
          />
        </svg>
      );
  }
}

/**
 * Accessible status indicator pairing color, explicit SVG icon, text prefix, and descriptive label.
 */
export function StatusBadge({ tone, label }: StatusBadgeProps): ReactElement {
  return (
    <span className={`badge badge--${tone}`}>
      <ToneGlyph tone={tone} />
      <span aria-hidden="true">{TONE_ICONS[tone]}</span>
      <span>{label}</span>
    </span>
  );
}
