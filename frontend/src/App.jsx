import { useState } from "react";
import Overview from "./pages/Overview.jsx";
import NewDeployment from "./pages/NewDeployment.jsx";
import Deployments from "./pages/Deployments.jsx";
import SecurityRules from "./pages/SecurityRules.jsx";
import Settings from "./pages/Settings.jsx";

const pages = [
  { id: "overview", label: "Overview", icon: "OV" },
  { id: "new", label: "New deployment", icon: "＋" },
  { id: "deployments", label: "Deployments", icon: "DP" },
  { id: "security", label: "Security rules", icon: "SR" },
  { id: "settings", label: "Infrastructure", icon: "IN" },
];

export default function App() {
  const [activePage, setActivePage] = useState("overview");

  const content = {
    overview: <Overview />,
    new: <NewDeployment onCreated={() => setActivePage("deployments")} />,
    deployments: <Deployments />,
    security: <SecurityRules />,
    settings: <Settings />,
  }[activePage];

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <a className="brand" href="#overview" onClick={() => setActivePage("overview")}>
          <span className="brand-mark">B</span>
          <span>
            <strong>BridgeOps</strong>
            <small>DEPLOYMENT CONTROL</small>
          </span>
        </a>
        <div className="nav-caption">WORKSPACE</div>
        <nav aria-label="Main navigation">
          {pages.map((page) => (
            <button
              aria-current={activePage === page.id ? "page" : undefined}
              className={`nav-link ${activePage === page.id ? "active" : ""}`}
              key={page.id}
              onClick={() => setActivePage(page.id)}
              type="button"
            >
              <span className="nav-icon">{page.icon}</span>
              {page.label}
            </button>
          ))}
        </nav>
        <div className="sidebar-foot">
          <span className="connection-dot" />
          <span>Local control plane</span>
        </div>
      </aside>
      <div className="main-column">
        <header className="topbar">
          <div className="breadcrumbs">BridgeOps <span>/</span> {pages.find((page) => page.id === activePage)?.label}</div>
          <span className="environment-badge">DEVELOPMENT</span>
        </header>
        <main className="page-content">{content}</main>
      </div>
    </div>
  );
}
