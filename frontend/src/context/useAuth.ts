import { createContext, useContext } from "react";

import type { UserRole } from "../api/types";

export interface AuthSession {
  token: string;
  username: string;
  role: UserRole;
}

export interface AuthContextValue {
  session: AuthSession | null;
  loginError: string | null;
  isSigningIn: boolean;
  signIn: (username: string, password: string) => Promise<boolean>;
  signOut: () => void;
}

export const AuthContext = createContext<AuthContextValue | null>(null);

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used inside AuthProvider.");
  }
  return ctx;
}
