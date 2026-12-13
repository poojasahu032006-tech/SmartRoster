import { useState } from "react";
import { NavLink, useLocation } from "react-router-dom";
import Icon from "./Icons";

const NAV = [
  { to: "/", label: "Dashboard", icon: "dashboard", end: true },
  { to: "/roster", label: "Roster Management", icon: "roster" },
  { to: "/conflicts", label: "Conflict Management", icon: "conflicts" },
  { to: "/employees", label: "Employees", icon: "employees" },
  { to: "/brands", label: "Brands & Processes", icon: "brands" },
  { to: "/calendar", label: "Calendar & Availability", icon: "calendar" },
  { to: "/pods", label: "Pods & Assignments", icon: "pods" },
  { to: "/users", label: "User Management", icon: "employees" },
];

const TITLES = {
  "/": ["Dashboard", "Live workforce and roster health"],
  "/roster": ["Roster Management", "Monthly schedules, coverage, and publishing"],
  "/conflicts": ["Conflict Management", "Mandatory gaps and preference warnings"],
  "/employees": ["Employees", "Directory, capacity, and weekly-off rules"],
  "/brands": ["Brands & Processes", "Operating rules, staffing, and assignments"],
  "/calendar": ["Calendar & Availability", "Holidays, leave, and unavailability"],
  "/pods": ["Pods & Assignments", "Teams, leads, and brand ownership"],
  "/users": ["User Management", "Workspace accounts and access roles"],
};

export function Sidebar({ open, onNavigate, user, onLogout }) {
  const [accountOpen, setAccountOpen] = useState(false);
  const [accountView, setAccountView] = useState("profile");

  const initials = (user?.full_name || "User")
    .split(" ")
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part[0].toUpperCase())
    .join("");

  return (
    <aside className={`sr-sidebar ${open ? "is-open" : ""}`}>
      <div className="sr-brand">
        <span className="sr-mark">SR</span>
        <div>
          <strong>SmartRoster</strong>
          <small>Workforce operations</small>
        </div>
      </div>

      <nav className="sr-nav" aria-label="Primary">
        {NAV.filter(item => item.to !== "/users" || user?.role === "ADMIN").map((item) => (
          <NavLink
            key={item.to}
            to={item.to}
            end={item.end}
            className={({ isActive }) => `sr-nav-link ${isActive ? "is-active" : ""}`}
            onClick={onNavigate}
          >
            <Icon name={item.icon} />
            <span>{item.label}</span>
          </NavLink>
        ))}
      </nav>

      <div className="sr-sidebar-account">
        {accountOpen && (
          <div className="sr-account-panel">
            <div className="sr-account-tabs">
              <button
                type="button"
                className={accountView === "profile" ? "is-active" : ""}
                onClick={() => setAccountView("profile")}
              >
                User Profile
              </button>
              <button
                type="button"
                className={accountView === "settings" ? "is-active" : ""}
                onClick={() => setAccountView("settings")}
              >
                Account Settings
              </button>
            </div>

            {accountView === "profile" ? (
              <div className="sr-account-details">
                <strong>{user?.full_name}</strong>
                <span>{user?.email}</span>
                <span className="sr-account-role">{user?.role || "VIEWER"}</span>
              </div>
            ) : (
              <div className="sr-account-details">
                <strong>Account Settings</strong>
                <span>Account email: {user?.email}</span>
                <span>Access role: {user?.role || "VIEWER"}</span>
                <small>Your role and email are managed by the workspace administrator.</small>
              </div>
            )}

            <button
              type="button"
              className="sr-account-logout"
              onClick={onLogout}
            >
              <Icon name="logout" />
              <span>Logout</span>
            </button>
          </div>
        )}

        <button
          type="button"
          className={`sr-account-trigger ${accountOpen ? "is-open" : ""}`}
          onClick={() => setAccountOpen((value) => !value)}
          aria-expanded={accountOpen}
        >
          <span className="sr-account-avatar">{initials || "U"}</span>
          <span className="sr-account-user">
            <strong>{user?.full_name || "Account"}</strong>
            <small>{user?.role || "VIEWER"}</small>
          </span>
          <span className="sr-account-chevron">{accountOpen ? "?" : "^"}</span>
        </button>
      </div>

      <div className="sr-sidebar-foot">Local scheduling workspace</div>
    </aside>
  );
}

export function Topbar({ apiStatus, onMenu }) {
  const { pathname } = useLocation();
  const [title, detail] = TITLES[pathname] || ["SmartRoster", ""];

  return (
    <header className="sr-topbar">
      <button
        type="button"
        className="sr-icon-btn sr-menu-btn"
        onClick={onMenu}
        aria-label="Open navigation"
      >
        <Icon name="menu" />
      </button>
      <div className="sr-topbar-title">
        <h1>{title}</h1>
        <p>{detail}</p>
      </div>
      <div className={`sr-connection ${apiStatus.connected ? "is-online" : "is-offline"}`}>
        <span />
        {apiStatus.label}
      </div>
    </header>
  );
}
