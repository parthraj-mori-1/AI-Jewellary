import { BrowserRouter, Routes, Route, Navigate } from "react-router-dom";

const BASE = "/jewelry";
import { AuthProvider } from "./components/auth/AuthProvider";
import { useAuth } from "./hooks/useAuth";
import { WorkflowPage } from "./pages/WorkflowPage";
import "./App.css";

/**
 * ProtectedRoute wraps content that requires authentication.
 * Redirects to Cognito Hosted UI if the user is not authenticated.
 */
function ProtectedRoute({ children }: { children: React.ReactNode }) {
  const { isAuthenticated, isLoading, login } = useAuth();

  if (isLoading) {
    return (
      <div className="app-loading">
        <div className="app-loading__spinner" aria-label="Loading" />
        <p>Loading...</p>
      </div>
    );
  }

  if (!isAuthenticated) {
    // Redirect to Cognito Hosted UI
    login();
    return (
      <div className="app-loading">
        <div className="app-loading__spinner" aria-label="Redirecting to login" />
        <p>Redirecting to login...</p>
      </div>
    );
  }

  return <>{children}</>;
}

/**
 * CallbackRoute handles the OAuth2 redirect from Cognito.
 * The AuthProvider automatically picks up the ?code= param on mount.
 */
function CallbackRoute() {
  const { isAuthenticated, isLoading } = useAuth();

  if (isLoading) {
    return (
      <div className="app-loading">
        <div className="app-loading__spinner" aria-label="Authenticating" />
        <p>Authenticating...</p>
      </div>
    );
  }

  if (isAuthenticated) {
    return <Navigate to="/" replace />;
  }

  // If not authenticated after callback, something went wrong
  return <Navigate to="/login" replace />;
}

/**
 * LoginRoute — shows a login button instead of auto-redirecting.
 * This prevents infinite loops after logout.
 */
function LoginRoute() {
  const { isAuthenticated, isLoading, login } = useAuth();

  if (isLoading) {
    return (
      <div className="app-loading">
        <div className="app-loading__spinner" aria-label="Loading" />
        <p>Loading...</p>
      </div>
    );
  }

  if (isAuthenticated) {
    return <Navigate to="/" replace />;
  }

  // Show a login button instead of auto-redirecting (prevents loop after logout)
  return (
    <div className="app-loading">
      <h1 style={{ fontFamily: "var(--font-heading)", fontSize: "2rem", marginBottom: "8px" }}>
        💎 AI Jewelry Design Assistant
      </h1>
      <p style={{ color: "#78716C", marginBottom: "24px" }}>Sign in to continue</p>
      <button
        onClick={login}
        style={{
          padding: "14px 32px",
          background: "#CA8A04",
          color: "#fff",
          border: "none",
          borderRadius: "8px",
          fontSize: "15px",
          fontWeight: 600,
          cursor: "pointer",
        }}
      >
        Sign In with AWS
      </button>
    </div>
  );
}

function AppRoutes() {
  return (
    <Routes>
      <Route path="/callback" element={<CallbackRoute />} />
      <Route path="/login" element={<LoginRoute />} />
      <Route
        path="/"
        element={
          <ProtectedRoute>
            <WorkflowPage />
          </ProtectedRoute>
        }
      />
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}

function App() {
  return (
    <BrowserRouter basename={BASE}>
      <AuthProvider>
        <AppRoutes />
      </AuthProvider>
    </BrowserRouter>
  );
}

export default App;
