// Preview the offer email composed for a lead: subject, rendered HTML body (issues +
// pitch + mockup screenshot) and the plain-text alternative. Built server-side without
// sending, so it can be judged before outreach runs.

import { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { type EmailPreview, getEmailPreview } from "./api";

export function EmailPreviewPage() {
  const { leadId } = useParams();
  const id = Number(leadId);
  const [preview, setPreview] = useState<EmailPreview | null>(null);
  const [error, setError] = useState("");
  const [showText, setShowText] = useState(false);

  const load = useCallback(() => {
    setError("");
    getEmailPreview(id)
      .then(setPreview)
      .catch((err) => setError(String(err)));
  }, [id]);

  useEffect(() => {
    load();
  }, [load]);

  if (error) {
    return (
      <div className="app">
        <Link to="/">← back to dashboard</Link>
        <div className="error">API error: {error}</div>
      </div>
    );
  }
  if (!preview) {
    return (
      <div className="app">
        <div className="empty">Loading…</div>
      </div>
    );
  }

  return (
    <div className="app">
      <Link to="/">← back to dashboard</Link>
      <h1 style={{ marginTop: 12 }}>Offer email</h1>
      <p className="sub">
        {preview.ready ? (
          <span className="score high">Ready to send</span>
        ) : (
          <span className="score mid">Preview only — {preview.blockers.join(", ")}</span>
        )}
      </p>

      <div className="card" style={{ marginBottom: 16 }}>
        <div className="info-row">
          <span>To</span>
          <span>{preview.to || "—"}</span>
        </div>
        <div className="info-row">
          <span>Subject</span>
          <span>{preview.subject}</span>
        </div>
        {preview.mockup_url && (
          <div className="info-row">
            <span>Mockup</span>
            <a href={preview.mockup_url} target="_blank" rel="noreferrer">
              open live page
            </a>
          </div>
        )}
      </div>

      <div className="stages">
        <button type="button" className="ghost" onClick={() => setShowText(false)}>
          rendered
        </button>
        <button type="button" className="ghost" onClick={() => setShowText(true)}>
          plain text
        </button>
        <button type="button" className="ghost" onClick={load}>
          refresh
        </button>
      </div>

      {showText ? (
        <pre className="raw" style={{ padding: 16 }}>
          {preview.text}
        </pre>
      ) : (
        // srcDoc isolates the email's own styles from the dashboard. The injected <base>
        // makes links open in a new tab: the mockup sets X-Frame-Options, so following the
        // "see your homepage" link inside this iframe would just render blank. allow-popups
        // lets that new tab open; allow-popups-to-escape-sandbox keeps it un-sandboxed.
        <iframe
          title="Email preview"
          className="email-frame"
          srcDoc={`<base target="_blank">${preview.html}`}
          sandbox="allow-popups allow-popups-to-escape-sandbox"
        />
      )}
    </div>
  );
}
