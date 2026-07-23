// Detail page explaining a lead's scores: the stage-1 heuristic breakdown, the stage-2 AI
// design review, and the exact homepage screenshot the vision model was given.

import { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { type Lead, type SiteAnalysis, getLead, listLeadAnalyses, runLeadStage } from "./api";
import { SITE_CHECKS_TOTAL, fractionClass, scoreClass } from "./score";

function FractionTile({
  label,
  passed,
  hint,
}: {
  label: string;
  passed: number | null;
  hint?: string;
}) {
  return (
    <div className="tile">
      <div className="tile-label">{label}</div>
      <div className={`tile-score score ${fractionClass(passed)}`}>
        {passed === null ? "—" : `${passed}/${SITE_CHECKS_TOTAL}`}
      </div>
      {hint && <div className="tile-hint">{hint}</div>}
    </div>
  );
}

function ScoreTile({ label, score, hint }: { label: string; score: number | null; hint?: string }) {
  return (
    <div className="tile">
      <div className="tile-label">{label}</div>
      <div className={`tile-score score ${scoreClass(score)}`}>{score ?? "—"}</div>
      {hint && <div className="tile-hint">{hint}</div>}
    </div>
  );
}

function HeuristicBreakdown({ analysis }: { analysis: SiteAnalysis }) {
  if (analysis.site_checks.length === 0) {
    return (
      <div className="empty">
        No per-check breakdown stored for this run
        {analysis.reachable ? "." : " — the site was unreachable."}
      </div>
    );
  }
  return (
    <table>
      <thead>
        <tr>
          <th>Check</th>
          <th>Points</th>
          <th>Result</th>
        </tr>
      </thead>
      <tbody>
        {analysis.site_checks.map((check) => (
          <tr key={check.key}>
            <td>{check.label}</td>
            <td>
              <span className={`score ${check.passed ? "high" : "low"}`}>
                {check.earned}/{check.weight}
              </span>
            </td>
            <td>{check.passed ? "pass" : check.issue || "fail"}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function DesignReview({ analysis }: { analysis: SiteAnalysis }) {
  const hasReview = analysis.design_score !== null || analysis.design_notes.length > 0;
  return (
    <>
      {analysis.design_summary && <p className="sub">{analysis.design_summary}</p>}
      {analysis.design_notes.length > 0 && (
        <ul className="notes">
          {analysis.design_notes.map((note) => (
            <li key={note}>{note}</li>
          ))}
        </ul>
      )}
      {!hasReview && (
        <div className="empty">
          No AI verdict for this run — the vision provider is a stub or its reply failed to parse.
        </div>
      )}
      {analysis.design_model && (
        <div className="sub">
          Model: {analysis.design_model}
          {analysis.design_url && (
            <>
              {" · shot of "}
              <a href={analysis.design_url} target="_blank" rel="noreferrer">
                {analysis.design_url}
              </a>
            </>
          )}
        </div>
      )}
      {analysis.design_raw_response && (
        <details className="raw">
          <summary>Raw model reply</summary>
          <pre>{analysis.design_raw_response}</pre>
        </details>
      )}
    </>
  );
}

export function LeadAnalysisPage() {
  const { leadId } = useParams();
  const id = Number(leadId);
  const [lead, setLead] = useState<Lead | null>(null);
  const [runs, setRuns] = useState<SiteAnalysis[]>([]);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [error, setError] = useState("");
  const [note, setNote] = useState("");

  const load = useCallback(() => {
    setError("");
    Promise.all([getLead(id), listLeadAnalyses(id)])
      .then(([l, a]) => {
        setLead(l);
        setRuns(a);
        // Keep the user's pick across refreshes; otherwise show the newest run.
        setSelectedId((current) =>
          current !== null && a.some((r) => r.id === current) ? current : (a[0]?.id ?? null),
        );
      })
      .catch((err) => setError(String(err)));
  }, [id]);

  useEffect(() => {
    load();
  }, [load]);

  async function reanalyze() {
    setNote("");
    try {
      await runLeadStage(id, "analyze");
      setNote("Queued re-analysis — refresh in a moment to see the new run.");
    } catch (err) {
      setNote(String(err));
    }
  }

  if (error) {
    return (
      <div className="app">
        <Link to="/">← back to dashboard</Link>
        <div className="error">API error: {error}</div>
      </div>
    );
  }
  if (!lead) {
    return (
      <div className="app">
        <div className="empty">Loading…</div>
      </div>
    );
  }

  const selected = runs.find((r) => r.id === selectedId) ?? null;

  return (
    <div className="app">
      <Link to="/">← back to dashboard</Link>
      <h1 style={{ marginTop: 12 }}>{lead.name}</h1>
      <p className="sub">
        {lead.place_type || "—"}
        {lead.website && (
          <>
            {" · "}
            <a href={lead.website} target="_blank" rel="noreferrer">
              {lead.website}
            </a>
          </>
        )}
      </p>

      <div className="stages">
        <button type="button" className="ghost" onClick={reanalyze}>
          re-analyze
        </button>
        <button type="button" className="ghost" onClick={load}>
          refresh
        </button>
        {runs.length > 1 && (
          <select
            value={selectedId ?? ""}
            style={{ width: "auto", marginBottom: 0 }}
            onChange={(e) => setSelectedId(Number(e.target.value))}
          >
            {runs.map((r) => (
              <option key={r.id} value={r.id}>
                {new Date(r.created_at).toLocaleString()}
              </option>
            ))}
          </select>
        )}
      </div>
      {note && <div className="sub">{note}</div>}

      {!selected ? (
        <div className="card empty">
          No analysis stored for this lead yet. Run "re-analyze" with a Celery worker up.
        </div>
      ) : (
        <>
          <div className="tiles">
            <FractionTile
              label="Site score (heuristics)"
              passed={selected.site_score}
              hint={
                selected.fetch_seconds !== null
                  ? `fetched in ${selected.fetch_seconds.toFixed(1)}s`
                  : undefined
              }
            />
            <ScoreTile
              label="Design score (AI)"
              score={selected.design_score}
              hint={selected.design_model || "no vision provider"}
            />
            <div className="tile">
              <div className="tile-label">Run</div>
              <div className="tile-hint">{new Date(selected.created_at).toLocaleString()}</div>
              <div className="tile-hint">{selected.reachable ? "reachable" : "unreachable"}</div>
            </div>
          </div>

          <div className="layout-2">
            <div className="card">
              <h2>Stage 1 — HTML heuristics</h2>
              <p className="sub">
                {selected.url || "no URL"} · each check is worth 1 point ({selected.site_score ?? 0}
                /{SITE_CHECKS_TOTAL}).
              </p>
              <HeuristicBreakdown analysis={selected} />
              {selected.site_issues.length > 0 && (
                <>
                  <h2 style={{ marginTop: 16 }}>Pitch bullets</h2>
                  <ul className="notes">
                    {selected.site_issues.map((issue) => (
                      <li key={issue}>{issue}</li>
                    ))}
                  </ul>
                </>
              )}
            </div>

            <div className="card">
              <h2>Stage 2 — AI visual design (homepage)</h2>
              <DesignReview analysis={selected} />
              <h2 style={{ marginTop: 16 }}>Screenshot the model saw</h2>
              {selected.screenshot_url ? (
                <a href={selected.screenshot_url} target="_blank" rel="noreferrer">
                  <img className="shot" src={selected.screenshot_url} alt="Homepage screenshot" />
                </a>
              ) : (
                <div className="empty">No screenshot stored — the capture failed.</div>
              )}
            </div>
          </div>
        </>
      )}
    </div>
  );
}
