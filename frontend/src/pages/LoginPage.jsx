import { useState } from "react";
import {
  AlertCircle,
  Check,
  Copy,
  ExternalLink,
  Eye,
  EyeOff,
  KeyRound,
  Link2,
  Lock,
  LogIn,
  ShieldCheck,
} from "lucide-react";
import { getKiteLoginUrl, loginWithKite } from "../api/client";

export default function LoginPage({ onLoginSuccess, initialNotice = "" }) {
  const [apiKey, setApiKey] = useState("");
  const [apiSecret, setApiSecret] = useState("");
  const [requestToken, setRequestToken] = useState("");
  const [showSecret, setShowSecret] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");

  const [generatedUrl, setGeneratedUrl] = useState("");
  const [generatingUrl, setGeneratingUrl] = useState(false);
  const [urlError, setUrlError] = useState("");
  const [copiedUrl, setCopiedUrl] = useState(false);

  function handleApiKeyChange(value) {
    setApiKey(value);
    if (generatedUrl) {
      setGeneratedUrl("");
      setCopiedUrl(false);
    }
    if (urlError) {
      setUrlError("");
    }
  }

  async function handleGenerateUrl() {
    setUrlError("");
    setCopiedUrl(false);
    setGeneratingUrl(true);

    try {
      const data = await getKiteLoginUrl(apiKey);
      setGeneratedUrl(data.login_url);
      if (!apiKey.trim() && data.api_key) {
        setApiKey(data.api_key);
      }
    } catch (err) {
      if (apiKey.trim()) {
        setGeneratedUrl(
          `https://kite.zerodha.com/connect/login?api_key=${encodeURIComponent(
            apiKey.trim()
          )}&v=3`
        );
      } else {
        setUrlError(
          err.message || "Enter your API Key above to generate the Kite login URL."
        );
      }
    } finally {
      setGeneratingUrl(false);
    }
  }

  async function handleCopyUrl() {
    if (!generatedUrl) return;
    try {
      await navigator.clipboard.writeText(generatedUrl);
      setCopiedUrl(true);
      setTimeout(() => setCopiedUrl(false), 2000);
    } catch {
      setUrlError("Could not copy automatically. Please copy the URL from the box.");
    }
  }

  async function handleSubmit(event) {
    event.preventDefault();
    setError("");

    if (!apiKey.trim() || !apiSecret.trim() || !requestToken.trim()) {
      setError("Please fill in your API Key, API Secret, and Request Token.");
      return;
    }

    setSubmitting(true);
    try {
      const session = await loginWithKite({
        apiKey: apiKey.trim(),
        apiSecret: apiSecret.trim(),
        requestToken: requestToken.trim(),
      });
      onLoginSuccess(session);
    } catch (err) {
      setError(err.message || "Authentication failed. Please check your credentials.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <main className="login-shell">
      <section className="login-card" aria-label="Kite Connect Login">
        <div className="brand-badge">
          <KeyRound size={14} />
          <span>Zerodha Kite Connect</span>
        </div>

        <h1 className="login-title">Sign in to Dashboard</h1>
        <p className="login-subtitle">
          Enter your Kite Connect credentials to generate a backend session. Your
          access token is stored only on the FastAPI server.
        </p>

        {initialNotice && !error && (
          <div className="alert alert-info" role="status" style={{ marginBottom: 16 }}>
            <AlertCircle size={18} style={{ flexShrink: 0, marginTop: 2 }} />
            <span>{initialNotice}</span>
          </div>
        )}

        {error && (
          <div className="alert alert-error" role="alert" style={{ marginBottom: 16 }}>
            <AlertCircle size={18} style={{ flexShrink: 0, marginTop: 2 }} />
            <span>{error}</span>
          </div>
        )}

        <form className="form-stack" onSubmit={handleSubmit}>
          <div className="field-group">
            <label className="field-label" htmlFor="api-key">
              API Key
            </label>
            <input
              id="api-key"
              name="apiKey"
              type="text"
              className="text-input"
              placeholder="Enter your Kite API key"
              value={apiKey}
              onChange={(e) => handleApiKeyChange(e.target.value)}
              autoComplete="off"
              required
            />
          </div>

          <div className="field-group">
            <label className="field-label" htmlFor="api-secret">
              API Secret
            </label>
            <div className="input-wrapper">
              <input
                id="api-secret"
                name="apiSecret"
                type={showSecret ? "text" : "password"}
                className="text-input has-trailing"
                placeholder="Enter your Kite API secret"
                value={apiSecret}
                onChange={(e) => setApiSecret(e.target.value)}
                autoComplete="off"
                required
              />
              <button
                type="button"
                className="icon-toggle-btn"
                onClick={() => setShowSecret((prev) => !prev)}
                aria-label={showSecret ? "Hide API Secret" : "Show API Secret"}
              >
                {showSecret ? <EyeOff size={18} /> : <Eye size={18} />}
              </button>
            </div>
          </div>

          <div className="field-group">
            <label className="field-label" htmlFor="request-token">
              Request Token
            </label>
            <input
              id="request-token"
              name="requestToken"
              type="text"
              className="text-input"
              placeholder="Paste one-time request_token from redirect URL"
              value={requestToken}
              onChange={(e) => setRequestToken(e.target.value)}
              autoComplete="off"
              required
            />
          </div>

          <button type="submit" className="btn btn-primary" disabled={submitting}>
            {submitting ? (
              <>
                <span className="spinner spinner-sm" aria-hidden="true" />
                <span>Connecting to Kite...</span>
              </>
            ) : (
              <>
                <LogIn size={18} />
                <span>Login</span>
              </>
            )}
          </button>
        </form>

        <div className="helper-box">
          <div className="helper-header">
            <strong>Need a fresh Request Token?</strong>
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={handleGenerateUrl}
              disabled={generatingUrl}
            >
              <Link2 size={14} />
              <span>{generatingUrl ? "Generating..." : "Generate Login URL"}</span>
            </button>
          </div>

          <ol className="helper-steps">
            <li>
              Click <strong>Generate Login URL</strong> (uses your API Key above or{" "}
              <code className="code-inline">.env</code>).
            </li>
            <li>Open the generated URL and complete Zerodha login.</li>
            <li>
              Copy the <code className="code-inline">request_token</code> value from
              the redirected URL and paste it above.
            </li>
          </ol>

          {urlError && (
            <p className="helper-error" role="alert">
              {urlError}
            </p>
          )}

          {generatedUrl && (
            <div className="generated-url-box">
              <div className="generated-url-text">{generatedUrl}</div>
              <div className="helper-actions">
                <button
                  type="button"
                  className="btn btn-ghost btn-sm"
                  onClick={handleCopyUrl}
                >
                  {copiedUrl ? <Check size={14} /> : <Copy size={14} />}
                  <span>{copiedUrl ? "Copied" : "Copy URL"}</span>
                </button>
                <a
                  href={generatedUrl}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="btn btn-secondary btn-sm"
                >
                  <span>Open Kite Login</span>
                  <ExternalLink size={14} />
                </a>
              </div>
            </div>
          )}
        </div>

        <div className="security-note">
          <Lock size={14} />
          <ShieldCheck size={14} />
          <span>
            Access tokens stay on the backend and are reused across local dev reloads.
          </span>
        </div>
      </section>
    </main>
  );
}
