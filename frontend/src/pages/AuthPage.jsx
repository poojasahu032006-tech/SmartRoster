import { useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { auth } from "../api/client";

export default function AuthPage({ onAuthenticated, initialMode = "login" }) {
  const [mode, setMode] = useState(initialMode);
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  const navigate = useNavigate();
  const location = useLocation();
  const isRegister = mode === "register";

  async function handleSubmit(event) {
    event.preventDefault();
    setError("");

    if (isRegister && !fullName.trim()) {
      setError("Please enter your full name.");
      return;
    }

    if (!email.trim() || !password) {
      setError("Please enter your email and password.");
      return;
    }

    if (isRegister && password.length < 8) {
      setError("Password must contain at least 8 characters.");
      return;
    }

    setLoading(true);

    try {
      const payload = isRegister
        ? await auth.register({
            full_name: fullName.trim(),
            email: email.trim(),
            password,
          })
        : await auth.login({
            email: email.trim(),
            password,
          });

      onAuthenticated(payload);
      const destination = location.state?.from?.pathname || "/";
      navigate(destination, { replace: true });
    } catch (requestError) {
      setError(requestError.message || "Authentication failed. Please try again.");
    } finally {
      setLoading(false);
    }
  }

  function switchMode(nextMode) {
    setMode(nextMode);
    setError("");
  }

  return (
    <main className="sr-auth-page">
      <div className="sr-auth-layout">
        <section className="sr-auth-showcase">
          <div className="sr-showcase-brand">
            <span className="sr-mark">SR</span>
            <div>
              <strong>SmartRoster</strong>
              <small>Workforce operations</small>
            </div>
          </div>

          <div className="sr-showcase-copy">
            <span className="sr-showcase-tag">SMART WORKFORCE MANAGEMENT</span>
            <h1>Plan smarter.<br />Work better.</h1>
            <p>
              Bring your teams, schedules and daily operations together
              in one organised workspace.
            </p>
          </div>

          <div className="sr-showcase-preview">
            <div className="sr-preview-top">
              <div>
                <span>WORKSPACE OVERVIEW</span>
                <strong>Team schedule</strong>
              </div>
              <span className="sr-preview-status">● Live preview</span>
            </div>

            <div className="sr-preview-stats">
              <div>
                <span>Employees</span>
                <strong>36</strong>
              </div>
              <div>
                <span>Pods</span>
                <strong>04</strong>
              </div>
              <div>
                <span>Coverage</span>
                <strong>100%</strong>
              </div>
            </div>

            <div className="sr-preview-divider" />
            <div className="sr-preview-week">
              <span>MON</span><span>TUE</span><span>WED</span>
              <span>THU</span><span>FRI</span>
            </div>
            <div className="sr-preview-bars">
              <div className="sr-preview-bar bar-one">Northstar</div>
              <div className="sr-preview-bar bar-two">Orbit</div>
              <div className="sr-preview-bar bar-three">Summit</div>
            </div>
            <div className="sr-preview-footer">
              <span className="sr-preview-check">✓</span>
              All teams organised and on track
            </div>
          </div>

          <div className="sr-showcase-footer">
            Organise people. Simplify operations. Stay ahead.
          </div>
        </section>

        <section className="sr-auth-card">
          <div className="sr-auth-mobile-brand">
            <span className="sr-mark">SR</span>
            <strong>SmartRoster</strong>
          </div>

          <div className="sr-auth-heading">
            <p className="sr-auth-eyebrow">YOUR WORKSPACE AWAITS</p>
            <h1>{isRegister ? "Create your account" : "Welcome back"}</h1>
            <p>
              {isRegister
                ? "Sign up to access your SmartRoster workspace."
                : "Sign in to continue to your SmartRoster workspace."}
            </p>
          </div>

          <div className="sr-auth-tabs">
            <button
              type="button"
              className={!isRegister ? "is-active" : ""}
              onClick={() => switchMode("login")}
            >
              Sign In
            </button>
            <button
              type="button"
              className={isRegister ? "is-active" : ""}
              onClick={() => switchMode("register")}
            >
              Sign Up
            </button>
          </div>

          <form className="sr-auth-form" onSubmit={handleSubmit}>
            {isRegister && (
              <label className="sr-auth-field">
                <span>Full name</span>
                <input
                  type="text"
                  autoComplete="name"
                  placeholder="Enter your full name"
                  value={fullName}
                  onChange={(event) => setFullName(event.target.value)}
                  required
                />
              </label>
            )}

            <label className="sr-auth-field">
              <span>Email address</span>
              <input
                type="email"
                autoComplete="email"
                placeholder="you@example.com"
                value={email}
                onChange={(event) => setEmail(event.target.value)}
                required
              />
            </label>

            <label className="sr-auth-field">
              <span>Password</span>
              <input
                type="password"
                autoComplete={isRegister ? "new-password" : "current-password"}
                placeholder={isRegister ? "At least 8 characters" : "Enter your password"}
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                minLength={isRegister ? 8 : undefined}
                required
              />
            </label>

            {error && (
              <div className="sr-auth-error" role="alert">
                {error}
              </div>
            )}

            <button className="sr-auth-submit" type="submit" disabled={loading}>
              {loading
                ? "Please wait..."
                : isRegister
                  ? "Create Account"
                  : "Sign In"}
            </button>
          </form>

          <p className="sr-auth-switch">
            {isRegister ? "Already have an account?" : "New to SmartRoster?"}{" "}
            {isRegister ? (
              <button type="button" onClick={() => switchMode("login")}>
                Sign in
              </button>
            ) : (
              <button type="button" onClick={() => switchMode("register")}>
                Create an account
              </button>
            )}
          </p>

          <p className="sr-auth-note">
            New accounts are assigned the Viewer role by default.
          </p>
        </section>
      </div>
    </main>
  );
}
