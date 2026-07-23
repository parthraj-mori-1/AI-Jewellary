import { useContext } from "react";
import { AuthContext } from "../components/auth/AuthProvider";
import type { AuthContextValue } from "../components/auth/AuthProvider";

/**
 * Hook to access authentication state and actions.
 * Must be used within an AuthProvider.
 *
 * login() — redirects to Cognito Hosted UI (no params needed)
 * logout() — clears tokens and redirects to Cognito logout
 */
export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext);

  if (!context) {
    throw new Error("useAuth must be used within an AuthProvider");
  }

  return context;
}
