import { useState } from "react";
import {
  Activity,
  ClipboardList,
  Layers,
  LogOut,
  Radar,
  TrendingUp,
  User,
} from "lucide-react";
import { logoutSession } from "../api/client";
import { useAlgoGttWorkflow } from "../hooks/useAlgoGttWorkflow";
import UserTab from "../components/UserTab";
import SignalsTab from "../components/SignalsTab";
import AlgoSignalsTab from "../components/AlgoSignalsTab";
import GTTPlacementTab from "../components/GTTPlacementTab";
import StrategiesTab from "../components/StrategiesTab";

/**
 * Declarative tab registry — add new dashboard tabs here.
 */
const DASHBOARD_TABS = [
  {
    id: "user",
    label: "User",
    icon: User,
    render: ({ onSessionExpired }) => <UserTab onSessionExpired={onSessionExpired} />,
  },
  {
    id: "signals",
    label: "Signals",
    icon: TrendingUp,
    render: ({ onSessionExpired }) => <SignalsTab onSessionExpired={onSessionExpired} />,
  },
  {
    id: "algo-signals",
    label: "Algo Signals",
    icon: Radar,
    render: ({ workflow }) => <AlgoSignalsTab workflow={workflow} />,
  },
  {
    id: "gtt-placement",
    label: "GTT Placement",
    icon: ClipboardList,
    render: ({ workflow }) => <GTTPlacementTab workflow={workflow} />,
  },
  {
    id: "workspace",
    label: "Strategies & Customize",
    icon: Layers,
    render: () => <StrategiesTab />,
  },
];

export default function DashboardPage({ session, onLogout, onSessionExpired }) {
  const [activeTabId, setActiveTabId] = useState(DASHBOARD_TABS[0].id);
  const [loggingOut, setLoggingOut] = useState(false);

  // Shared live-tick & GTT workflow state across Algo Signals and GTT Placement
  const workflow = useAlgoGttWorkflow(onSessionExpired);

  const activeTab =
    DASHBOARD_TABS.find((tab) => tab.id === activeTabId) || DASHBOARD_TABS[0];

  async function handleLogout() {
    setLoggingOut(true);
    try {
      await logoutSession();
    } finally {
      setLoggingOut(false);
      onLogout();
    }
  }

  return (
    <div className="dashboard-shell">
      <header className="topbar">
        <div className="topbar-inner">
          <div className="topbar-brand">
            <div className="brand-mark" aria-hidden="true">
              <Activity size={18} />
            </div>
            <div>
              <h1 className="brand-title">Kite Algo Dashboard</h1>
              <p className="brand-caption">
                {session?.user_name
                  ? `${session.user_name} (${session.user_id})`
                  : "Connected to Zerodha Kite"}
              </p>
            </div>
          </div>

          <div className="topbar-actions">
            <span className="session-pill">
              <span className="session-dot" aria-hidden="true" />
              <span>Backend Session Active</span>
            </span>

            <button
              type="button"
              className="btn btn-ghost"
              onClick={handleLogout}
              disabled={loggingOut}
            >
              <LogOut size={15} />
              <span>{loggingOut ? "Logging out..." : "Logout"}</span>
            </button>
          </div>
        </div>
      </header>

      <main className="dashboard-main">
        <nav className="tabs-bar" aria-label="Dashboard Sections" role="tablist">
          {DASHBOARD_TABS.map((tab) => {
            const Icon = tab.icon;
            const isActive = tab.id === activeTab.id;
            return (
              <button
                key={tab.id}
                type="button"
                role="tab"
                aria-selected={isActive}
                className={`tab-btn ${isActive ? "active" : ""}`}
                onClick={() => setActiveTabId(tab.id)}
              >
                <Icon size={16} />
                <span>{tab.label}</span>
              </button>
            );
          })}
        </nav>

        <div role="tabpanel">{activeTab.render({ onSessionExpired, workflow })}</div>
      </main>
    </div>
  );
}
