import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { auth } from "../api/client";

export default function Login() {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const navigate = useNavigate();

  const handleLogin = async (e) => {
    e.preventDefault();
    setLoading(true);
    setError("");
    try {
      const { data } = await auth.login(email, password);
      localStorage.setItem("nexus_token", data.access_token);
      localStorage.setItem("nexus_role", data.role);
      localStorage.setItem("nexus_name", data.full_name);
      localStorage.setItem("nexus_email", email);
      navigate("/chat");
    } catch (err) {
      if (!err.response) {
        setError("Cannot reach the backend API. Check VITE_API_URL and backend CORS settings.");
      } else {
        setError("Invalid enterprise credentials. Please verify your email and password.");
      }
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen bg-surface text-on-surface flex flex-col justify-between">
      <main className="flex-1 flex items-center justify-center p-xl">
        <section
          className="w-full max-w-md bg-surface-card border border-outline-variant rounded-xl p-2xl flex flex-col gap-xl"
          style={{ boxShadow: "0 10px 25px -5px rgba(15, 23, 42, 0.06)" }}
        >
          <header className="flex flex-col items-center text-center gap-sm">
            <div className="w-11 h-11 rounded-lg bg-primary text-on-primary flex items-center justify-center">
              <span className="material-symbols-outlined text-[24px]" aria-hidden="true">
                hub
              </span>
            </div>
            <div className="flex flex-col gap-xs">
              <h1 className="font-headline text-headline-lg text-on-surface">
                Enterprise Intelligent Agent
              </h1>
              <p className="font-body text-body-md text-on-surface-variant">
                Unified AI Intelligence Platform
              </p>
            </div>
          </header>

          {error && (
            <div
              role="alert"
              className="flex items-start gap-sm p-md rounded-sm bg-error-container border border-error-accent/30 text-on-error-container"
            >
              <span className="material-symbols-outlined text-[18px] text-error shrink-0 mt-0.5">
                error
              </span>
              <div className="flex flex-col gap-xs">
                <span className="font-label text-label-lg">Authentication failed</span>
                <span className="font-body text-body-sm">{error}</span>
              </div>
            </div>
          )}

          <form onSubmit={handleLogin} className="flex flex-col gap-lg">
            <label className="flex flex-col gap-xs">
              <span className="font-label text-label-lg text-on-surface">Email</span>
              <input
                type="email"
                placeholder="name@company.com"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                required
                className="w-full px-md py-sm rounded-sm border border-outline bg-surface-card text-body-md text-on-surface placeholder:text-on-surface-muted focus:border-primary focus:ring-2 focus:ring-primary/20 focus:outline-none transition-colors duration-state-change"
              />
            </label>

            <label className="flex flex-col gap-xs">
              <span className="font-label text-label-lg text-on-surface">Password</span>
              <input
                type="password"
                placeholder="Enter your password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                required
                className="w-full px-md py-sm rounded-sm border border-outline bg-surface-card text-body-md text-on-surface placeholder:text-on-surface-muted focus:border-primary focus:ring-2 focus:ring-primary/20 focus:outline-none transition-colors duration-state-change"
              />
            </label>

            <button
              type="submit"
              disabled={loading}
              className="w-full inline-flex items-center justify-center gap-sm px-lg py-md rounded-sm bg-primary text-on-primary hover:bg-primary-hover disabled:opacity-50 font-label text-label-lg transition-colors duration-state-change cursor-pointer"
            >
              {loading ? "Signing in..." : "Sign In"}
            </button>
          </form>

          <footer className="pt-md border-t border-outline-variant flex items-center justify-between">
            <span className="font-mono text-mono-sm text-on-surface-muted">JWT · RBAC PROTECTED</span>
            <span className="font-mono text-mono-sm text-on-surface-muted">v0.1.0</span>
          </footer>
        </section>
      </main>

      <footer className="h-status-bar bg-status-bar text-on-status-bar px-lg flex items-center justify-between border-t border-outline-variant/20 shrink-0">
        <div className="flex items-center gap-md font-mono text-mono-sm tabular-nums">
          <span className="inline-flex items-center gap-xs">
            <span className="w-2 h-2 rounded-full bg-healthy-accent" aria-hidden="true" />
            <span>All systems operational</span>
          </span>
        </div>
        <div className="flex items-center gap-md font-mono text-mono-sm tabular-nums">
          <span>RBAC: ENFORCED</span>
        </div>
      </footer>
    </div>
  );
}
