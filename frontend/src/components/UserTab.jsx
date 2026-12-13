import { useCallback, useEffect, useState } from "react";
import {
  AlertCircle,
  BadgeCheck,
  Building2,
  Layers,
  RefreshCw,
  ShieldCheck,
  User,
} from "lucide-react";
import { getUserProfile } from "../api/client";

export default function UserTab({ onSessionExpired }) {
  const [profile, setProfile] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const loadProfile = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const data = await getUserProfile();
      setProfile(data);
    } catch (err) {
      if (err.status === 401) {
        onSessionExpired("Your Kite session expired. Please log in again.");
        return;
      }
      setError(err.message || "Unable to fetch user profile.");
    } finally {
      setLoading(false);
    }
  }, [onSessionExpired]);

  useEffect(() => {
    loadProfile();
  }, [loadProfile]);

  return (
    <section aria-label="User Profile">
      <div className="panel-header">
        <div>
          <h2 className="panel-title">User Profile</h2>
          <p className="panel-subtitle">
            Account details loaded from FastAPI <code className="code-inline">/api/profile</code>
          </p>
        </div>

        <button
          type="button"
          className="btn btn-secondary"
          onClick={loadProfile}
          disabled={loading}
        >
          <RefreshCw size={15} />
          <span>{loading ? "Refreshing..." : "Refresh Profile"}</span>
        </button>
      </div>

      {error && (
        <div className="alert alert-error" role="alert" style={{ marginBottom: 18 }}>
          <AlertCircle size={18} style={{ flexShrink: 0, marginTop: 2 }} />
          <span>{error}</span>
        </div>
      )}

      {loading && !profile ? (
        <div className="card">
          <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
            <span className="spinner spinner-sm" aria-hidden="true" />
            <span className="empty-state">Loading profile from Kite Connect...</span>
          </div>
        </div>
      ) : profile ? (
        <div className="cards-grid">
          <article className="card">
            <div className="stat-label">
              <User size={15} />
              <span>User Name</span>
            </div>
            <div className="stat-value">{profile.user_name || "—"}</div>
            {(profile.email || profile.broker) && (
              <div className="stat-meta">
                {[profile.broker, profile.email].filter(Boolean).join(" • ")}
              </div>
            )}
          </article>

          <article className="card">
            <div className="stat-label">
              <BadgeCheck size={15} />
              <span>User ID</span>
            </div>
            <div className="stat-value mono">{profile.user_id || "—"}</div>
            {profile.user_type && (
              <div className="stat-meta">Account type: {profile.user_type}</div>
            )}
          </article>

          <article className="card">
            <div className="stat-label">
              <Layers size={15} />
              <span>Products</span>
            </div>
            {profile.products?.length ? (
              <div className="chip-list">
                {profile.products.map((product) => (
                  <span key={product} className="chip chip-accent">
                    {product}
                  </span>
                ))}
              </div>
            ) : (
              <p className="empty-state">No products enabled.</p>
            )}
          </article>

          <article className="card">
            <div className="stat-label">
              <Building2 size={15} />
              <span>Exchanges</span>
            </div>
            {profile.exchanges?.length ? (
              <div className="chip-list">
                {profile.exchanges.map((exchange) => (
                  <span key={exchange} className="chip">
                    {exchange}
                  </span>
                ))}
              </div>
            ) : (
              <p className="empty-state">No exchanges enabled.</p>
            )}
          </article>

          <article className="card card-wide">
            <div className="stat-label">
              <ShieldCheck size={15} />
              <span>Session Security</span>
            </div>
            <p className="panel-subtitle">
              Your Kite <code className="code-inline">access_token</code> stays saved on
              the Python backend and is never sent to or stored in the browser.
            </p>
          </article>
        </div>
      ) : null}
    </section>
  );
}
