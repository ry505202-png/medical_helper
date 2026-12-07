import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { mapRiskTone } from "./riskTone";
import { StatusBadge } from "./StatusBadge";

describe("StatusBadge", () => {
  it("renders SVG icon, non-color text indicator, and label for tones", () => {
    const { container, rerender } = render(<StatusBadge tone="ok" label="Healthy" />);
    expect(container.querySelector("svg[aria-hidden='true']")).toBeInTheDocument();
    expect(screen.getByText("[OK]")).toBeInTheDocument();
    expect(screen.getByText("Healthy")).toBeInTheDocument();

    rerender(<StatusBadge tone="degraded" label="Warning" />);
    expect(screen.getByText("[WARN]")).toBeInTheDocument();

    rerender(<StatusBadge tone="error" label="Offline" />);
    expect(screen.getByText("[ERR]")).toBeInTheDocument();

    rerender(<StatusBadge tone="critical" label="Critical" />);
    expect(screen.getByText("[CRIT]")).toBeInTheDocument();

    rerender(<StatusBadge tone="high" label="High" />);
    expect(screen.getByText("[HIGH]")).toBeInTheDocument();

    rerender(<StatusBadge tone="medium" label="Medium" />);
    expect(screen.getByText("[MED]")).toBeInTheDocument();

    rerender(<StatusBadge tone="low" label="Low" />);
    expect(screen.getByText("[LOW]")).toBeInTheDocument();

    rerender(<StatusBadge tone="info" label="Info" />);
    expect(screen.getByText("[INFO]")).toBeInTheDocument();
  });

  it("maps risk, expiry, and proposal statuses consistently", () => {
    expect(mapRiskTone("CRITICAL")).toBe("critical");
    expect(mapRiskTone("EXPIRED")).toBe("critical");
    expect(mapRiskTone("REJECTED")).toBe("critical");
    expect(mapRiskTone("HIGH")).toBe("high");
    expect(mapRiskTone("AT_RISK")).toBe("high");
    expect(mapRiskTone("MEDIUM")).toBe("medium");
    expect(mapRiskTone("EXPIRING_30D")).toBe("medium");
    expect(mapRiskTone("PENDING")).toBe("medium");
    expect(mapRiskTone("LOW")).toBe("low");
    expect(mapRiskTone("SAFE")).toBe("low");
    expect(mapRiskTone("APPROVED")).toBe("low");
    expect(mapRiskTone("UNKNOWN_CODE")).toBe("info");
  });
});
