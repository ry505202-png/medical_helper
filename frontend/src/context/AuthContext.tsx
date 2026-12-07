import { useCallback, useEffect, useState, type ReactElement, type ReactNode } from "react";

import { setUnauthorizedHandler } from "../api/client";
import { startDemoSession } from "../api/medisync";
import type { UserRole } from "../api/types";
import { AuthContext, type AuthSession } from "./useAuth";

const STORAGE_KEY = "medisync_auth_session";

function loadInitialSession(): AuthSession | null {
  try {
    const raw = window.sessionStorage.getItem(STORAGE_KEY);
    if (!raw) {
      return null;
    }
    const parsed = JSON.parse(raw) as Partial<AuthSession>;
    if (
      typeof parsed.token === "string" &&
      typeof parsed.username === "string" &&
      (parsed.role === "viewer" || parsed.role === "pharmacist" || parsed.role === "approver")
    ) {
      return { token: parsed.token, username: parsed.username, role: parsed.role };
    }
  } catch {
    // Ignore invalid storage entries.
  }
  return null;
}

export function AuthProvider({ children }: { children: ReactNode }): ReactElement {
  const [session, setSession] = useState<AuthSession | null>(loadInitialSession);
  const [loginError, setLoginError] = useState<string | null>(null);
  const [isSigningIn, setIsSigningIn] = useState<boolean>(false);

  const selectDemoRole = useCallback(async (role: UserRole): Promise<boolean> => {
    setIsSigningIn(true);
    setLoginError(null);
    try {
      const resp = await startDemoSession(role);
      const next: AuthSession = {
        token: resp.access_token,
        username: resp.username,
        role: resp.role,
      };
      window.sessionStorage.setItem(STORAGE_KEY, JSON.stringify(next));
      setSession(next);
      return true;
    } catch (err: unknown) {
      setLoginError(err instanceof Error ? err.message : "Demo session failed.");
      return false;
    } finally {
      setIsSigningIn(false);
    }
  }, []);

  useEffect(() => {
    if (session === null) {
      void selectDemoRole("approver");
    }
  }, [session, selectDemoRole]);

  useEffect(() => {
    setUnauthorizedHandler(async () => {
      setLoginError("Session expired, refreshing...");
      try {
        const resp = await startDemoSession(session?.role ?? "approver");
        const next: AuthSession = {
          token: resp.access_token,
          username: resp.username,
          role: resp.role,
        };
        window.sessionStorage.setItem(STORAGE_KEY, JSON.stringify(next));
        setSession(next);
        setLoginError(null);
        return next.token;
      } catch {
        setLoginError("Session expired, refreshing...");
        return null;
      }
    });
    return () => {
      setUnauthorizedHandler(null);
    };
  }, [session?.role]);

  const signOut = useCallback((): void => {
    window.sessionStorage.removeItem(STORAGE_KEY);
    setSession(null);
    setLoginError(null);
  }, []);

  return (
    <AuthContext.Provider value={{ session, loginError, isSigningIn, selectDemoRole, signOut }}>
      {children}
    </AuthContext.Provider>
  );
}
