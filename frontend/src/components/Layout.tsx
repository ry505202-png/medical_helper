import { type ReactElement, type ReactNode } from "react";
import { NavLink } from "react-router-dom";

import type { UserRole } from "../api/types";
import { useAuth } from "../context/useAuth";
import { useTheme } from "../context/useTheme";
import { StatusBadge } from "./StatusBadge";

const NAV_ITEMS: readonly { to: string; label: string }[] = [
  { to: "/", label: "Overview" },
  { to: "/stockouts", label: "Stockout Risks" },
  { to: "/expiry", label: "Expiry" },
  { to: "/redistribution", label: "Redistribution" },
  { to: "/procurement", label: "Procurement" },
  { to: "/assistant", label: "AI Assistant" },
];

export function Layout({ children }: { children: ReactNode }): ReactElement {
  const { theme, toggleTheme } = useTheme();
  const { session, loginError, isSigningIn, selectDemoRole } = useAuth();

  return (
    <div>
      <header className="app-header">
        <a className="skip-link" href="#main-content">
          Skip to main content
        </a>

        <div className="app-header__top">
          <div>
            <h1 className="app-header__title">MediSync</h1>
            <p className="app-header__subtitle">AI Medicine Supply Intelligence Platform</p>
          </div>

          <div className="app-header__controls">
            <button
              type="button"
              className="btn btn--secondary"
              aria-pressed={theme === "dark"}
              onClick={toggleTheme}
            >
              {theme === "dark" ? "Switch to Light Mode" : "Switch to Dark Mode"}
            </button>

            <div className="header-signin-form" aria-label="Demo role switcher">
              {session && <StatusBadge tone="ok" label={`Role: ${session.role}`} />}
              <label htmlFor="demo-role-select" className="header-label">
                Continue as
              </label>
              <select
                id="demo-role-select"
                className="header-input"
                value={session?.role ?? "approver"}
                disabled={isSigningIn}
                onChange={(e) => {
                  void selectDemoRole(e.target.value as UserRole);
                }}
              >
                <option value="viewer">Viewer (Read-Only)</option>
                <option value="pharmacist">Pharmacist</option>
                <option value="approver">Approver</option>
              </select>
              <span className="sr-only" aria-live="polite">
                {session
                  ? `Active demo role: ${session.role}`
                  : "Starting simulated demo session"}
              </span>
            </div>
          </div>
        </div>

        {loginError && (
          <div role="alert" style={{ maxWidth: "80rem", margin: "0.5rem auto 0" }}>
            <StatusBadge tone="error" label={loginError} />
          </div>
        )}

        <nav className="nav-bar" aria-label="Primary navigation">
          {NAV_ITEMS.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.to === "/"}
              className={({ isActive }) => (isActive ? "nav-link nav-link--active" : "nav-link")}
            >
              {item.label}
            </NavLink>
          ))}
        </nav>
      </header>

      <main id="main-content" className="app-main" tabIndex={-1}>
        <div className="sim-banner" role="note">
          Simulated Data Only: All facilities, batches, forecasts, and transfer proposals are
          synthetic. Transfers require explicit human approval.
        </div>
        {children}
      </main>

      <footer className="app-footer">
        <p style={{ margin: 0 }}>
          MediSync Supply Intelligence — Simulated healthcare supply-chain data only.
          Human-in-the-loop approval required for all stock redistributions.
        </p>
      </footer>
    </div>
  );
}
