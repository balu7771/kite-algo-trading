import { Code2, Palette, PlusCircle } from "lucide-react";

/**
 * Starter template tab showing beginners how easy it is to add new tabs
 * (e.g. Holdings, Positions, Orders, or Trading Strategies) and customize theme colors.
 */
export default function StrategiesTab() {
  return (
    <section aria-label="Workspace Guide">
      <div className="panel-header">
        <div>
          <h2 className="panel-title">Extend Your Dashboard</h2>
          <p className="panel-subtitle">
            Starter tab ready for your algo trading modules, holdings, or order books.
          </p>
        </div>
      </div>

      <div className="cards-grid">
        <article className="card">
          <div className="stat-label">
            <PlusCircle size={15} />
            <span>Add a New Tab</span>
          </div>
          <p className="panel-subtitle" style={{ lineHeight: 1.6 }}>
            Add an endpoint in <code className="code-inline">backend/main.py</code> (for
            example <code className="code-inline">kite.holdings()</code> or{" "}
            <code className="code-inline">kite.positions()</code>) and register a new entry
            in <code className="code-inline">DASHBOARD_TABS</code> inside{" "}
            <code className="code-inline">frontend/src/pages/DashboardPage.jsx</code>.
          </p>
        </article>

        <article className="card">
          <div className="stat-label">
            <Palette size={15} />
            <span>Customize Dark Theme</span>
          </div>
          <p className="panel-subtitle" style={{ lineHeight: 1.6 }}>
            Edit CSS variables like <code className="code-inline">--accent-primary</code>{" "}
            and <code className="code-inline">--bg-canvas</code> in{" "}
            <code className="code-inline">frontend/src/styles/theme.css</code> to rebrand
            the entire dashboard in seconds.
          </p>
        </article>

        <article className="card card-wide">
          <div className="stat-label">
            <Code2 size={15} />
            <span>Local Dev Persistence</span>
          </div>
          <p className="panel-subtitle" style={{ lineHeight: 1.6 }}>
            Because your Kite access token is saved on the FastAPI backend, editing React
            components or restarting the server keeps you signed in until your Kite
            session expires or you click Logout.
          </p>
        </article>
      </div>
    </section>
  );
}
