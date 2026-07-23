import { createContext, useState, useCallback, useEffect } from "react";
import type { ReactNode } from "react";
import { setAccessToken, getAccessToken } from "../../services/api";
import type { AuthUser } from "../../types";

// Cognito Hosted UI configuration from environment
const COGNITO_DOMAIN = import.meta.env.VITE_COGNITO_DOMAIN || "";
const COGNITO_CLIENT_ID = import.meta.env.VITE_COGNITO_CLIENT_ID || "";
const COGNITO_REDIRECT_URI = import.meta.env.VITE_COGNITO_REDIRECT_URI || "http://localhost:5173/callback";
const COGNITO_LOGOUT_URI = import.meta.env.VITE_COGNITO_LOGOUT_URI || "http://localhost:5173/login";

export interface AuthContextValue {
  user: AuthUser | null;
  isAuthenticated: boolean;
  isLoading: boolean;
  login: () => void;
  logout: () => void;
  error: string | null;
}

export const AuthContext = createContext<AuthContextValue | null>(null);

interface AuthProviderProps {
  children: ReactNode;
}

/**
 * Decodes a JWT token payload without verification (client-side only).
 */
function decodeJwtPayload(token: string): Record<string, unknown> | null {
  try {
    const parts = token.split(".");
    if (parts.length !== 3) return null;
    const payload = atob(parts[1].replace(/-/g, "+").replace(/_/g, "/"));
    return JSON.parse(payload);
  } catch {
    return null;
  }
}

export function AuthProvider({ children }: AuthProviderProps) {
  const [user, setUser] = useState<AuthUser | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  /**
   * On mount, check for:
   * 1. Existing token in sessionStorage (page refresh persistence)
   * 2. OAuth callback code in URL (returning from Cognito Hosted UI)
   */
  useEffect(() => {
    const init = async () => {
      // Check for stored token first
      const storedToken = sessionStorage.getItem("access_token");
      const storedUser = sessionStorage.getItem("auth_user");

      if (storedToken && storedUser) {
        setAccessToken(storedToken);
        setUser(JSON.parse(storedUser));
        setIsLoading(false);
        return;
      }

      // Check for OAuth callback (authorization code in URL)
      const params = new URLSearchParams(window.location.search);
      const code = params.get("code");

      if (code) {
        await exchangeCodeForTokens(code);
        // Clean up URL
        window.history.replaceState({}, "", window.location.pathname);
      }

      setIsLoading(false);
    };

    init();
  }, []);

  /**
   * Exchange the authorization code for tokens using Cognito token endpoint.
   */
  const exchangeCodeForTokens = async (code: string) => {
    try {
      const tokenUrl = `${COGNITO_DOMAIN}/oauth2/token`;

      const body = new URLSearchParams({
        grant_type: "authorization_code",
        client_id: COGNITO_CLIENT_ID,
        code,
        redirect_uri: COGNITO_REDIRECT_URI,
      });

      const response = await fetch(tokenUrl, {
        method: "POST",
        headers: { "Content-Type": "application/x-www-form-urlencoded" },
        body: body.toString(),
      });

      if (!response.ok) {
        throw new Error("Token exchange failed");
      }

      const data = await response.json();
      const accessToken = data.access_token;
      const idToken = data.id_token;

      // Store token
      setAccessToken(accessToken);
      sessionStorage.setItem("access_token", accessToken);

      // Decode id_token to get user info
      const payload = decodeJwtPayload(idToken);
      const authUser: AuthUser = {
        user_id: (payload?.sub as string) || "",
        username: (payload?.email as string) || (payload?.["cognito:username"] as string) || "",
      };

      setUser(authUser);
      sessionStorage.setItem("auth_user", JSON.stringify(authUser));
    } catch (err) {
      setError("Authentication failed. Please try again.");
      setAccessToken(null);
      sessionStorage.removeItem("access_token");
      sessionStorage.removeItem("auth_user");
    }
  };

  /**
   * Redirect to Cognito Hosted UI for login.
   */
  const login = useCallback(() => {
    const loginUrl =
      `${COGNITO_DOMAIN}/login?` +
      `client_id=${COGNITO_CLIENT_ID}` +
      `&response_type=code` +
      `&scope=openid+email+profile` +
      `&redirect_uri=${encodeURIComponent(COGNITO_REDIRECT_URI)}`;

    window.location.href = loginUrl;
  }, []);

  /**
   * Logout: clear local state and redirect to Cognito logout endpoint.
   */
  const logout = useCallback(() => {
    // Clear local state
    setAccessToken(null);
    setUser(null);
    sessionStorage.removeItem("access_token");
    sessionStorage.removeItem("auth_user");

    // Redirect to Cognito Hosted UI logout
    const logoutUrl =
      `${COGNITO_DOMAIN}/logout?` +
      `client_id=${COGNITO_CLIENT_ID}` +
      `&logout_uri=${encodeURIComponent(COGNITO_LOGOUT_URI)}`;

    window.location.href = logoutUrl;
  }, []);

  const isAuthenticated = user !== null && getAccessToken() !== null;

  return (
    <AuthContext.Provider
      value={{ user, isAuthenticated, isLoading, login, logout, error }}
    >
      {children}
    </AuthContext.Provider>
  );
}
