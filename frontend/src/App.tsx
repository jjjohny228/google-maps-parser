import { useCallback, useEffect, useState } from "react";
import { Link, Route, Routes } from "react-router-dom";
import { EmailPreviewPage } from "./EmailPreviewPage";
import { LeadAnalysisPage } from "./LeadAnalysisPage";
import {
  type Campaign,
  type Lead,
  type Stage,
  createCampaign,
  deleteLead,
  generateCampaign,
  listCampaigns,
  listLeads,
  runLeads,
  runStage,
} from "./api";
import { SITE_CHECKS_TOTAL, fractionClass, scoreClass } from "./score";

// "generate" is handled on its own (whole-campaign image render); the rest are plain
// stage triggers.
const STAGES: Stage[] = ["scrape", "analyze", "outreach"];

function CreateCampaignForm({ onCreated }: { onCreated: () => void }) {
  const [name, setName] = useState("");
  const [query, setQuery] = useState("");
  const [total, setTotal] = useState(20);
  const [error, setError] = useState("");

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    try {
      await createCampaign({ name, query, total });
      setName("");
      setQuery("");
      onCreated();
    } catch (err) {
      setError(String(err));
    }
  }

  return (
    <form className="card" onSubmit={submit}>
      <h2>New campaign</h2>
      <input placeholder="Name" value={name} onChange={(e) => setName(e.target.value)} required />
      <input
        placeholder="Google Maps query (e.g. dentist berlin)"
        value={query}
        onChange={(e) => setQuery(e.target.value)}
        required
      />
      <input
        type="number"
        placeholder="Max results"
        value={total}
        onChange={(e) => setTotal(Number(e.target.value))}
        min={1}
      />
      <button type="submit">Create</button>
      {error && <div className="error">{error}</div>}
    </form>
  );
}

function LeadsPanel({ campaign }: { campaign: Campaign }) {
  const [leads, setLeads] = useState<Lead[]>([]);
  const [busy, setBusy] = useState<string | null>(null);
  const [note, setNote] = useState("");
  const [selectedIds, setSelectedIds] = useState<Set<number>>(new Set());

  const load = useCallback(() => {
    listLeads(campaign.id)
      .then((rows) => {
        setLeads(rows);
        // Drop selections for leads that no longer exist after a refresh.
        setSelectedIds((prev) => {
          const live = new Set(rows.map((r) => r.id));
          return new Set([...prev].filter((id) => live.has(id)));
        });
      })
      .catch(() => setLeads([]));
  }, [campaign.id]);

  useEffect(() => {
    load();
  }, [load]);

  function toggleOne(id: number) {
    setSelectedIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) {
        next.delete(id);
      } else {
        next.add(id);
      }
      return next;
    });
  }

  const allSelected = leads.length > 0 && selectedIds.size === leads.length;

  function toggleAll() {
    setSelectedIds(allSelected ? new Set() : new Set(leads.map((l) => l.id)));
  }

  async function runSelected(stage: "analyze" | "generate" | "outreach") {
    const ids = [...selectedIds];
    if (ids.length === 0) return;
    setBusy(`sel-${stage}`);
    setNote("");
    try {
      const res = await runLeads(stage, ids);
      setNote(`Queued "${stage}" for ${res.queued} lead(s). Needs a worker; refresh shortly.`);
    } catch (err) {
      setNote(String(err));
    } finally {
      setBusy(null);
    }
  }

  async function deleteSelected() {
    const ids = [...selectedIds];
    if (ids.length === 0) return;
    if (
      !window.confirm(`Delete ${ids.length} lead(s)? This also removes their analyses and mockups.`)
    )
      return;
    setBusy("sel-delete");
    setNote("");
    try {
      await Promise.all(ids.map((id) => deleteLead(id)));
      setSelectedIds(new Set());
      setNote(`Deleted ${ids.length} lead(s).`);
      load();
    } catch (err) {
      setNote(String(err));
    } finally {
      setBusy(null);
    }
  }

  async function trigger(stage: Stage) {
    setBusy(stage);
    setNote("");
    try {
      await runStage(campaign.id, stage);
      setNote(`Queued "${stage}" — refresh in a moment to see results.`);
    } catch (err) {
      setNote(String(err));
    } finally {
      setBusy(null);
    }
  }

  async function generate() {
    setBusy("generate");
    setNote("");
    try {
      const res = await generateCampaign(campaign.id);
      setNote(
        res.queued === 0
          ? "No analyzed leads to generate — run analyze first."
          : `Queued ${res.queued} mockup(s). Needs a Celery worker; refresh shortly.`,
      );
    } catch (err) {
      setNote(String(err));
    } finally {
      setBusy(null);
    }
  }

  return (
    <div className="card">
      <h2>
        {campaign.name} <span className="badge">{campaign.status}</span>
      </h2>
      <div className="stages">
        {STAGES.map((s) => (
          <button
            key={s}
            type="button"
            className="ghost"
            disabled={busy !== null}
            onClick={() => trigger(s)}
          >
            {busy === s ? "…" : s}
          </button>
        ))}
        <button type="button" className="ghost" disabled={busy !== null} onClick={() => generate()}>
          {busy === "generate" ? "…" : "generate all"}
        </button>
        <button type="button" className="ghost" onClick={load}>
          refresh
        </button>
      </div>
      {selectedIds.size > 0 && (
        <div className="selbar">
          <span className="sub">{selectedIds.size} selected</span>
          <button
            type="button"
            className="ghost"
            disabled={busy !== null}
            onClick={() => runSelected("analyze")}
          >
            {busy === "sel-analyze" ? "…" : "analyze"}
          </button>
          <button
            type="button"
            className="ghost"
            disabled={busy !== null}
            onClick={() => runSelected("generate")}
          >
            {busy === "sel-generate" ? "…" : "generate"}
          </button>
          <button
            type="button"
            className="ghost"
            disabled={busy !== null}
            onClick={() => runSelected("outreach")}
          >
            {busy === "sel-outreach" ? "…" : "outreach"}
          </button>
          <button
            type="button"
            className="ghost danger"
            disabled={busy !== null}
            onClick={deleteSelected}
          >
            {busy === "sel-delete" ? "…" : "delete"}
          </button>
          <button type="button" className="ghost" onClick={() => setSelectedIds(new Set())}>
            clear
          </button>
        </div>
      )}
      {note && <div className="sub">{note}</div>}
      {leads.length === 0 ? (
        <div className="empty">No leads yet. Run "scrape" to populate.</div>
      ) : (
        <table>
          <thead>
            <tr>
              <th className="check">
                <input
                  type="checkbox"
                  checked={allSelected}
                  onChange={toggleAll}
                  aria-label="Select all leads"
                />
              </th>
              <th>Name</th>
              <th>Type</th>
              <th>Site</th>
              <th>Score</th>
              <th>Design</th>
              <th>Status</th>
              <th>Analysis</th>
              <th>Mockup</th>
              <th>Email</th>
            </tr>
          </thead>
          <tbody>
            {leads.map((lead) => (
              <tr key={lead.id} className={selectedIds.has(lead.id) ? "selected" : undefined}>
                <td className="check">
                  <input
                    type="checkbox"
                    checked={selectedIds.has(lead.id)}
                    onChange={() => toggleOne(lead.id)}
                    aria-label={`Select ${lead.name}`}
                  />
                </td>
                <td>{lead.name}</td>
                <td>{lead.place_type}</td>
                <td>{lead.has_website ? "yes" : "no"}</td>
                <td className={`score ${fractionClass(lead.site_score)}`}>
                  {lead.site_score === null ? "—" : `${lead.site_score}/${SITE_CHECKS_TOTAL}`}
                </td>
                <td
                  className={`score ${scoreClass(lead.design_score)}`}
                  title={lead.design_summary || undefined}
                >
                  {lead.design_score ?? "—"}
                </td>
                <td>
                  <span className="badge">{lead.status}</span>
                </td>
                <td>
                  {lead.latest_analysis_id !== null ? (
                    <Link to={`/leads/${lead.id}/analysis`}>details</Link>
                  ) : (
                    "—"
                  )}
                </td>
                <td>
                  {lead.mockup_url ? (
                    <a href={lead.mockup_url} target="_blank" rel="noreferrer">
                      view
                    </a>
                  ) : lead.mockup_status === "failed" ? (
                    <span className="score low" title={lead.mockup_error || "generation failed"}>
                      failed
                    </span>
                  ) : lead.mockup_status === "pending" ? (
                    "pending…"
                  ) : (
                    "—"
                  )}
                </td>
                <td>
                  <Link to={`/leads/${lead.id}/email`}>preview</Link>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}

function Dashboard() {
  const [campaigns, setCampaigns] = useState<Campaign[]>([]);
  const [selected, setSelected] = useState<Campaign | null>(null);
  const [error, setError] = useState("");

  const load = useCallback(() => {
    listCampaigns()
      .then(setCampaigns)
      .catch((err) => setError(String(err)));
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  return (
    <div className="app">
      <h1>Website Sales Platform</h1>
      <p className="sub">
        Scrape → analyze → generate → outreach. Run a Celery worker for the stages to execute.
      </p>
      {error && <div className="error">API error: {error}. Is the Django server running?</div>}
      <div className="layout">
        <div>
          <CreateCampaignForm onCreated={load} />
          <div className="card" style={{ marginTop: 16 }}>
            <h2>Campaigns</h2>
            {campaigns.length === 0 ? (
              <div className="empty">None yet.</div>
            ) : (
              campaigns.map((c) => (
                <button
                  type="button"
                  key={c.id}
                  className={`campaign-item ${selected?.id === c.id ? "active" : ""}`}
                  onClick={() => setSelected(c)}
                >
                  <div className="name">{c.name}</div>
                  <div className="meta">
                    {c.query} · {c.leads_count} leads · {c.status}
                  </div>
                </button>
              ))
            )}
          </div>
        </div>
        <div>
          {selected ? (
            <LeadsPanel campaign={selected} />
          ) : (
            <div className="card empty">Select a campaign to see its leads.</div>
          )}
        </div>
      </div>
    </div>
  );
}

export function App() {
  return (
    <Routes>
      <Route path="/" element={<Dashboard />} />
      <Route path="/leads/:leadId/analysis" element={<LeadAnalysisPage />} />
      <Route path="/leads/:leadId/email" element={<EmailPreviewPage />} />
    </Routes>
  );
}
