import { useState, type ReactElement, type ReactNode, type SyntheticEvent } from "react";
import { NavLink } from "react-router-dom";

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
  const { session, loginError, isSigningIn, signIn, signOut } = useAuth();
  const [username, setUsername] = useState<string>("");
  const [password, setPassword] = useState<string>("");

  const handleSubmit = (event: SyntheticEvent<HTMLFormElement>): void => {
    event.preventDefault();
    void signIn(username, password).then((ok) => {
      if (ok) {
        setPassword("");
      }
    });
  };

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

            {session ? (
              <div style={{ display: "flex", alignItems: "center", gap: "0.5rem" }}>
                <StatusBadge tone="ok" label={`${session.username} (${session.role})`} />
                <button type="button" className="btn btn--secondary" onClick={signOut}>
                  Sign Out
                </button>
              </div>
            ) : (
              <form
                onSubmit={handleSubmit}
                className="header-signin-form"
                aria-label="Sign in form"
              >
                <label htmlFor="header-username" className="header-label">
                  User
                </label>
                <input
                  id="header-username"
                  type="text"
                  required
                  minLength={3}
                  maxLength={64}
                  autoComplete="username"
                  value={username}
                  onChange={(e) => {
                    setUsername(e.target.value);
                  }}
                  placeholder="demo_approver"
                  className="header-input"
                />
                <label htmlFor="header-password" className="header-label">
                  Password
                </label>
                <input
                  id="header-password"
                  type="password"
                  required
                  minLength={8}
                  maxLength={128}
                  autoComplete="current-password"
                  value={password}
                  onChange={(e) => {
                    setPassword(e.target.value);
                  }}
                  placeholder="Password"
                  className="header-input"
                />
                <button type="submit" className="btn btn--secondary" disabled={isSigningIn}>
                  {isSigningIn ? "Signing In..." : "Sign In"}
                </button>
              </form>
            )}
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
