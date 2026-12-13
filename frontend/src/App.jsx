
import { useCallback, useEffect, useState } from "react";
import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import {
  auth,
  clearAccessToken,
  fetchHealth,
  getAccessToken,
  setAccessToken,
} from "./api/client";
import { Sidebar, Topbar } from "./components/AppShell";
import AuthPage from "./pages/AuthPage";
import BrandsPage from "./pages/BrandsPage";
import CalendarPage from "./pages/CalendarPage";
import ConflictsPage from "./pages/ConflictsPage";
import DashboardPage from "./pages/DashboardPage";
import EmployeesPage from "./pages/EmployeesPage";
import PodsPage from "./pages/PodsPage";
import RosterPage from "./pages/RosterPage";
import UsersPage from "./pages/UsersPage";

function useApiStatus() {
  const [apiStatus, setApiStatus] = useState({
    connected: false,
    label: "Checking API",
  });

  useEffect(() => {
    let active = true;
    fetchHealth()
      .then((res) => {
        if (!active) return;
        setApiStatus({
          connected: res.status === "ok",
          label: res.status === "ok" ? `API online · ${res.db_dialect}` : "API offline",
        });
      })
      .catch(() => {
        if (active) setApiStatus({ connected: false, label: "API unreachable" });
      });
    return () => {
      active = false;
    };
  }, []);

  return apiStatus;
}

function ProtectedRoutes({ user }) {
  return (
    <Routes>
      <Route path="/" element={<DashboardPage user={user} />} />
      <Route path="/roster" element={<RosterPage user={user} />} />
      <Route path="/conflicts" element={<ConflictsPage user={user} />} />
      <Route path="/employees" element={<EmployeesPage user={user} />} />
      <Route path="/brands" element={<BrandsPage user={user} />} />
      <Route path="/calendar" element={<CalendarPage user={user} />} />
      <Route path="/pods" element={<PodsPage user={user} />} />
      <Route path="/users" element={user?.role === "ADMIN" ? <UsersPage /> : <Navigate to="/" replace />} />
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}

export default function App() {
  const apiStatus = useApiStatus();
  const location = useLocation();
  const [navOpen, setNavOpen] = useState(false);
  const [user, setUser] = useState(null);
  const [authLoading, setAuthLoading] = useState(true);

  useEffect(() => {
    let active = true;

    async function restoreSession() {
      const token = getAccessToken();
      if (!token) {
        if (active) setAuthLoading(false);
        return;
      }

      try {
        const response = await auth.me();
        if (active) setUser(response.user);
      } catch {
        clearAccessToken();
        if (active) setUser(null);
      } finally {
        if (active) setAuthLoading(false);
      }
    }

    restoreSession();
    return () => {
      active = false;
    };
  }, []);

  const handleAuthenticated = useCallback((payload) => {
    setAccessToken(payload.access_token);
    setUser(payload.user);
  }, []);

  const handleLogout = useCallback(async () => {
    try {
      if (getAccessToken()) await auth.logout();
    } catch {
      // Always clear the local session, even if the API is unreachable.
    } finally {
      clearAccessToken();
      setUser(null);
      setNavOpen(false);
    }
  }, []);

  if (authLoading) {
    return (
      <div className="sr-auth-loading">
        <span className="sr-spinner" />
        <span>Restoring your SmartRoster session...</span>
      </div>
    );
  }

  if (!user) {
    return (
      <Routes>
        <Route
          path="/login"
          element={<AuthPage onAuthenticated={handleAuthenticated} />}
        />
        <Route
          path="/register"
          element={<AuthPage onAuthenticated={handleAuthenticated} initialMode="register" />}
        />
        <Route path="*" element={<Navigate to="/login" replace state={{ from: location }} />} />
      </Routes>
    );
  }

  return (
    <div className="sr-app">
      <Sidebar
        open={navOpen}
        onNavigate={() => setNavOpen(false)}
        user={user}
        onLogout={handleLogout}
      />
      {navOpen && (
        <button
          type="button"
          className="sr-backdrop"
          aria-label="Close navigation"
          onClick={() => setNavOpen(false)}
        />
      )}
      <div className="sr-workspace">
        <Topbar apiStatus={apiStatus} onMenu={() => setNavOpen(true)} />
        <main className="sr-content">
          <ProtectedRoutes user={user} />
        </main>
      </div>
    </div>
  );
}
