import { useCallback, useEffect, useState } from "react";
import { BrowserRouter, Navigate, Route, Routes, useNavigate } from "react-router-dom";
import { getSessionStatus } from "./api/client";
import LoginPage from "./pages/LoginPage";
import DashboardPage from "./pages/DashboardPage";

function AppRoutes() {
  const navigate = useNavigate();
  const [checkingSession, setCheckingSession] = useState(true);
  const [session, setSession] = useState(null);
  const [notice, setNotice] = useState("");

  useEffect(() => {
    let active = true;

    async function restoreSession() {
      try {
        const status = await getSessionStatus();
        if (!active) return;

        if (status.authenticated) {
          setSession(status);
          setNotice("");
        } else {
          setSession(null);
        }
      } catch {
        if (!active) return;
        setSession(null);
        setNotice("Unable to reach the FastAPI backend. Start it on port 8000.");
      } finally {
        if (active) {
          setCheckingSession(false);
        }
      }
    }

    restoreSession();
    return () => {
      active = false;
    };
  }, []);

  const handleLoginSuccess = useCallback(
    (newSession) => {
      setSession(newSession);
      setNotice("");
      navigate("/dashboard", { replace: true });
    },
    [navigate]
  );

  const handleLogout = useCallback(() => {
    setSession(null);
    setNotice("You have been logged out.");
    navigate("/login", { replace: true });
  }, [navigate]);

  const handleSessionExpired = useCallback(
    (message) => {
      setSession(null);
      setNotice(message || "Session expired. Please log in again.");
      navigate("/login", { replace: true });
    },
    [navigate]
  );

  if (checkingSession) {
    return (
      <div className="app-loader">
        <div className="spinner" aria-hidden="true" />
        <span>Checking saved Kite backend session...</span>
      </div>
    );
  }

  const isAuthenticated = Boolean(session?.authenticated);

  return (
    <Routes>
      <Route
        path="/login"
        element={
          isAuthenticated ? (
            <Navigate to="/dashboard" replace />
          ) : (
            <LoginPage onLoginSuccess={handleLoginSuccess} initialNotice={notice} />
          )
        }
      />
      <Route
        path="/dashboard"
        element={
          isAuthenticated ? (
            <DashboardPage
              session={session}
              onLogout={handleLogout}
              onSessionExpired={handleSessionExpired}
            />
          ) : (
            <Navigate to="/login" replace />
          )
        }
      />
      <Route
        path="*"
        element={<Navigate to={isAuthenticated ? "/dashboard" : "/login"} replace />}
      />
    </Routes>
  );
}

export default function App() {
  return (
    <BrowserRouter>
      <AppRoutes />
    </BrowserRouter>
  );
}
