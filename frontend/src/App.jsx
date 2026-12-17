import { useEffect, useState } from "react";
import { BrowserRouter, Routes, Route, Navigate, NavLink, useLocation, useNavigate } from "react-router-dom";
import Chat from "./pages/Chat";
import Agents from "./pages/Agents";
import AuditLog from "./pages/AuditLog";
import Connectors from "./pages/Connectors";
import Login from "./pages/Login";
import SecretVault from "./pages/admin/SecretVault";
import LlmEndpoints from "./pages/admin/LlmEndpoints";
import GuardrailProfiles from "./pages/admin/GuardrailProfiles";
import PatternRuleStudio from "./pages/admin/PatternRuleStudio";
import Overview from "./pages/admin/Overview";
import Collections from "./pages/admin/Collections";
import UserTokenSummary from "./pages/admin/UserTokenSummary";
import { chats as chatsApi, overview as overviewApi } from "./api/client";

function RequireAuth({ children }) {
  const token = localStorage.getItem("nexus_token");
  return token ? children : <Navigate to="/login" replace />;
}

function RequireAdmin({ children }) {
  const token = localStorage.getItem("nexus_token");
  const role = localStorage.getItem("nexus_role");
  if (!token) return <Navigate to="/login" replace />;
  return role === "admin" ? children : <Navigate to="/chat" replace />;
}

function initials(name) {
  return (name || "AD")
    .split(/\s+/)
    .slice(0, 2)
    .map((p) => p[0]?.toUpperCase() || "")
    .join("");
}

function ChatSidebarGroup({ items, title, onToggleSave, onDelete }) {
  const location = useLocation();
  const [collapsed, setCollapsed] = useState(false);
  if (!items.length) return null;

  return (
    <div className="flex flex-col gap-xs pt-sm border-t border-outline-variant">
      <button
        type="button"
        onClick={() => setCollapsed((v) => !v)}
        className="flex items-center justify-between px-xs py-xs text-on-surface-muted hover:text-on-surface cursor-pointer"
      >
        <span className="font-label text-label-sm uppercase">{title}</span>
        <span className="material-symbols-outlined text-[16px]">
          {collapsed ? "chevron_right" : "expand_more"}
        </span>
      </button>
      {!collapsed && (
        <ul className="flex flex-col gap-xs max-h-40 overflow-y-auto pr-xs">
          {items.map((c) => {
            const active = location.pathname === `/chat/${c.id}`;
            return (
              <li
                key={c.id}
                className={`group flex items-center justify-between px-sm py-xs rounded-sm transition-colors ${
                  active
                    ? "bg-primary-container text-on-primary-container font-medium"
                    : "text-on-surface-variant hover:bg-surface-subtle hover:text-on-surface"
                }`}
              >
                <NavLink to={`/chat/${c.id}`} className="font-body text-body-sm truncate flex-1" title={c.title}>
                  {c.title}
                </NavLink>
                <span className="flex items-center gap-xs shrink-0 opacity-0 group-hover:opacity-100 transition-opacity">
                  <button
                    type="button"
                    title={c.is_saved ? "Unstar" : "Save chat"}
                    onClick={() => onToggleSave(c)}
                    className={`cursor-pointer ${c.is_saved ? "text-warning-accent" : "text-on-surface-muted hover:text-warning-accent"}`}
                  >
                    <span
                      className="material-symbols-outlined text-[14px]"
                      style={c.is_saved ? { fontVariationSettings: "'FILL' 1" } : undefined}
                    >
                      star
                    </span>
                  </button>
                  <button
                    type="button"
                    title="Delete chat"
                    onClick={() => onDelete(c.id)}
                    className="text-on-surface-muted hover:text-error cursor-pointer"
                  >
                    <span className="material-symbols-outlined text-[14px]">close</span>
                  </button>
                </span>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}

function Layout({ children }) {
  const role = localStorage.getItem("nexus_role");
  const fullName = localStorage.getItem("nexus_name") || "Admin";
  const email = localStorage.getItem("nexus_email") || "admin@enterprise.ai";
  const location = useLocation();
  const navigate = useNavigate();
  const inAdmin =
    location.pathname.startsWith("/admin") || location.pathname === "/audit";

  const [savedChats, setSavedChats] = useState([]);
  const [recentChats, setRecentChats] = useState([]);
  const [statusBar, setStatusBar] = useState({
    operational: true,
    running_jobs: 0,
    guardrail_triggers_24h: 0,
    rbac_intercepts: 0,
    role: (role || "USER").toUpperCase(),
  });

  const refreshChats = () => {
    if (!localStorage.getItem("nexus_token")) return;
    chatsApi
      .list()
      .then(({ data }) => {
        setSavedChats(data.saved || []);
        setRecentChats(data.recent || []);
      })
      .catch(() => {});
  };

  const refreshStatus = () => {
    if (!localStorage.getItem("nexus_token")) return;
    overviewApi
      .status()
      .then(({ data }) => setStatusBar(data))
      .catch(() => {});
  };

  useEffect(() => {
    refreshChats();
    refreshStatus();
    const timer = setInterval(refreshStatus, 30000);
    window.addEventListener("nexus:chats-updated", refreshChats);
    window.addEventListener("nexus:chats-updated", refreshStatus);
    return () => {
      clearInterval(timer);
      window.removeEventListener("nexus:chats-updated", refreshChats);
      window.removeEventListener("nexus:chats-updated", refreshStatus);
    };
  }, []);

  const handleToggleSave = async (chat) => {
    await chatsApi.update(chat.id, { is_saved: !chat.is_saved });
    refreshChats();
  };

  const handleDeleteChat = async (id) => {
    await chatsApi.remove(id);
    if (location.pathname === `/chat/${id}`) {
      navigate("/chat");
    }
    refreshChats();
  };

  const navClass = ({ isActive }) =>
    `flex items-center gap-sm px-md py-sm rounded-sm font-label text-label-lg transition-colors duration-state-change ${
      isActive
        ? "bg-primary-container text-on-primary-container"
        : "text-on-surface-variant hover:bg-surface-subtle hover:text-on-surface"
    }`;

  return (
    <div className="h-screen flex flex-col bg-surface text-on-surface overflow-hidden">
      <div className="flex-1 flex min-h-0 overflow-hidden">
        {/* Sidebar */}
        <aside className="w-sidebar shrink-0 bg-surface-card border-r border-outline-variant flex flex-col justify-between overflow-y-auto">
          <div className="flex flex-col gap-lg p-lg">
            {/* Brand */}
            <div className="flex items-center justify-between px-xs">
              <div className="flex items-center gap-sm min-w-0">
                <div className="w-8 h-8 rounded-sm bg-primary text-on-primary flex items-center justify-center shrink-0">
                  <span className="material-symbols-outlined text-[18px]" aria-hidden="true">
                    hub
                  </span>
                </div>
                <div className="flex flex-col min-w-0">
                  <span className="font-title text-[13px] font-semibold text-on-surface leading-tight">
                    Enterprise Intelligent Agent
                  </span>
                  <span className="font-label text-label-sm text-on-surface-muted">
                    {inAdmin ? "Governance & Admin" : "User Workspace"}
                  </span>
                </div>
              </div>
            </div>

            {!inAdmin ? (
              <>
                <nav aria-label="User Workspace" className="flex flex-col gap-xs">
                  <NavLink to="/chat" end className={navClass}>
                    <span className="material-symbols-outlined text-[18px]">chat_bubble</span>
                    <span>Home / Chat</span>
                  </NavLink>
                  <NavLink to="/agents" className={navClass}>
                    <span className="material-symbols-outlined text-[18px]">smart_toy</span>
                    <span>Agents</span>
                  </NavLink>
                  <NavLink to="/connectors" className={navClass}>
                    <span className="material-symbols-outlined text-[18px]">extension</span>
                    <span>Tools &amp; Connectors</span>
                  </NavLink>
                  {role === "admin" && (
                    <NavLink
                      to="/admin/overview"
                      className="mt-xs flex items-center justify-between px-md py-sm rounded-sm border border-outline-variant bg-surface text-on-surface hover:border-primary font-label text-label-lg transition-colors duration-state-change"
                    >
                      <span className="flex items-center gap-sm">
                        <span className="material-symbols-outlined text-[18px] text-primary">
                          admin_panel_settings
                        </span>
                        <span>Governance &amp; Admin</span>
                      </span>
                      <span className="material-symbols-outlined text-[16px] text-on-surface-muted">
                        arrow_forward
                      </span>
                    </NavLink>
                  )}
                </nav>

                <ChatSidebarGroup
                  title="Saved Chats"
                  items={savedChats}
                  onToggleSave={handleToggleSave}
                  onDelete={handleDeleteChat}
                />
                <ChatSidebarGroup
                  title="Recent Chats"
                  items={recentChats}
                  onToggleSave={handleToggleSave}
                  onDelete={handleDeleteChat}
                />
              </>
            ) : (
              <nav aria-label="Governance & Admin" className="flex flex-col gap-xs">
                <NavLink
                  to="/chat"
                  className="mb-sm flex items-center gap-sm px-md py-sm rounded-sm border border-outline-variant bg-surface text-primary hover:border-primary font-label text-label-lg transition-colors duration-state-change"
                >
                  <span className="material-symbols-outlined text-[18px]">arrow_back</span>
                  <span>Back to User</span>
                </NavLink>

                <p className="px-xs pt-xs font-label text-label-sm uppercase text-on-surface-muted">
                  Data &amp; Pipelines
                </p>
                <NavLink to="/admin/overview" className={navClass}>
                  <span className="material-symbols-outlined text-[18px]">monitoring</span>
                  <span>Pipeline Overview</span>
                </NavLink>
                <NavLink to="/admin/collections" className={navClass}>
                  <span className="material-symbols-outlined text-[18px]">folder_managed</span>
                  <span>Collections &amp; RBAC</span>
                </NavLink>

                <p className="px-xs pt-md font-label text-label-sm uppercase text-on-surface-muted">
                  AI Infrastructure
                </p>
                <NavLink to="/admin/endpoints" className={navClass}>
                  <span className="material-symbols-outlined text-[18px]">dns</span>
                  <span>LLM Endpoints</span>
                </NavLink>
                <NavLink to="/admin/vault" className={navClass}>
                  <span className="material-symbols-outlined text-[18px]">key</span>
                  <span>Secret Vault</span>
                </NavLink>

                <p className="px-xs pt-md font-label text-label-sm uppercase text-on-surface-muted">
                  AI Safety Centre
                </p>
                <NavLink to="/admin/guardrails" className={navClass}>
                  <span className="material-symbols-outlined text-[18px]">shield</span>
                  <span>Guardrail Profiles</span>
                </NavLink>
                <NavLink to="/admin/rules" className={navClass}>
                  <span className="material-symbols-outlined text-[18px]">rule</span>
                  <span>Pattern Rule Studio</span>
                </NavLink>

                <p className="px-xs pt-md font-label text-label-sm uppercase text-on-surface-muted">
                  Usage &amp; Compliance
                </p>
                <NavLink to="/admin/usage" className={navClass}>
                  <span className="material-symbols-outlined text-[18px]">payments</span>
                  <span>User Token Summary</span>
                </NavLink>
                <NavLink to="/audit" className={navClass}>
                  <span className="material-symbols-outlined text-[18px]">receipt_long</span>
                  <span>Audit Log</span>
                </NavLink>
              </nav>
            )}
          </div>

          {/* User Profile */}
          <div className="p-lg border-t border-outline-variant flex flex-col gap-md">
            <div className="flex items-center justify-between gap-sm">
              <div className="flex items-center gap-sm min-w-0">
                <div className="w-8 h-8 rounded-full bg-primary text-on-primary flex items-center justify-center font-label text-label-sm shrink-0">
                  {initials(fullName)}
                </div>
                <div className="flex flex-col min-w-0">
                  <span className="font-label text-label-lg text-on-surface truncate">{fullName}</span>
                  <span className="font-mono text-mono-sm text-on-surface-muted truncate">{email}</span>
                </div>
              </div>
              <button
                type="button"
                onClick={() => {
                  localStorage.clear();
                  window.location.href = "/login";
                }}
                className="font-label text-label-sm text-on-surface-variant hover:text-error transition-colors shrink-0 cursor-pointer"
              >
                Sign out
              </button>
            </div>
          </div>
        </aside>

        {/* Main Content Canvas */}
        <main className="flex-1 flex flex-col min-w-0 overflow-hidden bg-surface">{children}</main>
      </div>

      {/* Persistent Bottom Global Status Bar (28px) */}
      <footer className="h-status-bar bg-status-bar text-on-status-bar px-lg flex items-center justify-between border-t border-outline-variant/20 shrink-0">
        <div className="flex items-center gap-md font-mono text-mono-sm tabular-nums overflow-x-auto">
          <span className="inline-flex items-center gap-xs shrink-0">
            <span
              className={`w-2 h-2 rounded-full ${statusBar.operational ? "bg-healthy-accent" : "bg-error-accent"}`}
              aria-hidden="true"
            />
            <span>{statusBar.operational ? "All systems operational" : "System degraded"}</span>
          </span>
          <span className="text-on-surface-muted" aria-hidden="true">·</span>
          <span className="shrink-0">{statusBar.running_jobs} pipeline jobs running</span>
          <span className="text-on-surface-muted" aria-hidden="true">·</span>
          <span className="shrink-0">{statusBar.guardrail_triggers_24h} guardrail triggers (24h)</span>
          <span className="text-on-surface-muted" aria-hidden="true">·</span>
          <span className="shrink-0">RBAC intercepts: {statusBar.rbac_intercepts}</span>
        </div>
        <div className="flex items-center gap-md font-mono text-mono-sm tabular-nums shrink-0">
          <span>Role: {statusBar.role}</span>
          <span className="text-on-surface-muted" aria-hidden="true">·</span>
          <span className="text-healthy-accent">RBAC: ENFORCED</span>
        </div>
      </footer>
    </div>
  );
}

export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/login" element={<Login />} />
        <Route path="/chat" element={<RequireAuth><Layout><Chat /></Layout></RequireAuth>} />
        <Route path="/chat/:sessionId" element={<RequireAuth><Layout><Chat /></Layout></RequireAuth>} />
        <Route path="/agents" element={<RequireAuth><Layout><Agents /></Layout></RequireAuth>} />
        <Route path="/connectors" element={<RequireAuth><Layout><Connectors /></Layout></RequireAuth>} />
        <Route path="/audit" element={<RequireAdmin><Layout><AuditLog /></Layout></RequireAdmin>} />
        <Route path="/admin/overview" element={<RequireAdmin><Layout><Overview /></Layout></RequireAdmin>} />
        <Route path="/admin/collections" element={<RequireAdmin><Layout><Collections /></Layout></RequireAdmin>} />
        <Route path="/admin/endpoints" element={<RequireAdmin><Layout><LlmEndpoints /></Layout></RequireAdmin>} />
        <Route path="/admin/vault" element={<RequireAdmin><Layout><SecretVault /></Layout></RequireAdmin>} />
        <Route path="/admin/guardrails" element={<RequireAdmin><Layout><GuardrailProfiles /></Layout></RequireAdmin>} />
        <Route path="/admin/rules" element={<RequireAdmin><Layout><PatternRuleStudio /></Layout></RequireAdmin>} />
        <Route path="/admin/usage" element={<RequireAdmin><Layout><UserTokenSummary /></Layout></RequireAdmin>} />
        <Route path="*" element={<Navigate to="/chat" replace />} />
      </Routes>
    </BrowserRouter>
  );
}
