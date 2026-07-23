/**
 * LoginForm is no longer used — authentication is handled by
 * Cognito Hosted UI (OAuth2 redirect flow).
 *
 * This file is kept as a placeholder. The app auto-redirects
 * to the Cognito login page when unauthenticated.
 */

import { useAuth } from "../../hooks/useAuth";

export function LoginForm() {
  const { login, isLoading } = useAuth();

  // Auto-redirect to Cognito Hosted UI
  if (!isLoading) {
    login();
  }

  return (
    <div className="login-container">
      <h1>AI Jewelry Design Assistant</h1>
      <p>Redirecting to login...</p>
    </div>
  );
}
