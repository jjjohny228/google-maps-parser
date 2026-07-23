// Thin typed client over the Django DRF API. Vite proxies /api -> http://localhost:8000.

export interface Campaign {
  id: number;
  name: string;
  query: string;
  location: string;
  total: number;
  status: string;
  generation_tier: string;
  daily_send_limit: number;
  leads_count: number;
  created_at: string;
}

export interface Lead {
  id: number;
  campaign: number;
  name: string;
  address: string;
  website: string;
  email: string;
  phone_number: string;
  place_type: string;
  has_website: boolean;
  site_score: number | null;
  site_issues: string[];
  design_score: number | null;
  design_notes: string[];
  design_summary: string;
  status: string;
  mockup_url: string | null;
  mockup_status: string | null;
  mockup_error: string;
  latest_analysis_id: number | null;
  created_at: string;
}

/** One weighted heuristic check from the stage-1 score breakdown. */
export interface SiteCheck {
  key: string;
  label: string;
  weight: number;
  earned: number;
  passed: boolean;
  issue: string;
}

/** Stored evidence for one analysis run: heuristics + AI design review + screenshot. */
export interface SiteAnalysis {
  id: number;
  lead: number;
  lead_name: string;
  url: string;
  reachable: boolean;
  site_score: number | null;
  site_issues: string[];
  site_checks: SiteCheck[];
  fetch_seconds: number | null;
  design_url: string;
  design_score: number | null;
  design_notes: string[];
  design_summary: string;
  design_model: string;
  design_raw_response: string;
  screenshot_url: string | null;
  created_at: string;
}

export type Stage = "scrape" | "analyze" | "generate" | "outreach";

async function json<T>(res: Response): Promise<T> {
  if (!res.ok) {
    throw new Error(`${res.status} ${res.statusText}`);
  }
  return res.json() as Promise<T>;
}

export function listCampaigns(): Promise<Campaign[]> {
  return fetch("/api/campaigns/").then((r) => json<Campaign[]>(r));
}

export function createCampaign(
  data: Pick<Campaign, "name" | "query"> &
    Partial<Pick<Campaign, "location" | "total" | "generation_tier">>,
): Promise<Campaign> {
  return fetch("/api/campaigns/", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  }).then((r) => json<Campaign>(r));
}

export function runStage(campaignId: number, stage: Stage): Promise<{ status: string }> {
  return fetch(`/api/campaigns/${campaignId}/${stage}/`, { method: "POST" }).then((r) => json(r));
}

/** Generate image mockups for every analyzed lead in the campaign. */
export function generateCampaign(campaignId: number): Promise<{ status: string; queued: number }> {
  return fetch(`/api/campaigns/${campaignId}/generate/`, { method: "POST" }).then((r) => json(r));
}

export function listLeads(campaignId: number): Promise<Lead[]> {
  return fetch(`/api/leads/?campaign=${campaignId}`).then((r) => json<Lead[]>(r));
}

export function getLead(leadId: number): Promise<Lead> {
  return fetch(`/api/leads/${leadId}/`).then((r) => json<Lead>(r));
}

/** Delete one lead (and its analyses/mockups via cascade). */
export async function deleteLead(leadId: number): Promise<void> {
  const res = await fetch(`/api/leads/${leadId}/`, { method: "DELETE" });
  if (!res.ok && res.status !== 204) {
    throw new Error(`${res.status} ${res.statusText}`);
  }
}

/** Every stored analysis run for a lead, newest first. */
export function listLeadAnalyses(leadId: number): Promise<SiteAnalysis[]> {
  return fetch(`/api/leads/${leadId}/analyses/`).then((r) => json<SiteAnalysis[]>(r));
}

/** The offer email composed for a lead (analysis issues + pitch + mockup preview). */
export interface EmailPreview {
  lead_id: number;
  to: string;
  subject: string;
  html: string;
  text: string;
  mockup_url: string | null;
  ready: boolean;
  blockers: string[];
}

export function getEmailPreview(leadId: number): Promise<EmailPreview> {
  return fetch(`/api/leads/${leadId}/email-preview/`).then((r) => json<EmailPreview>(r));
}

export function runLeadStage(leadId: number, stage: Stage): Promise<{ status: string }> {
  return fetch(`/api/leads/${leadId}/${stage}/`, { method: "POST" }).then((r) => json(r));
}

/** Run one stage on a chosen set of leads. */
export function runLeads(
  stage: "analyze" | "generate" | "outreach",
  leadIds: number[],
): Promise<{ status: string; stage: string; queued: number }> {
  return fetch("/api/leads/run/", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ stage, lead_ids: leadIds }),
  }).then((r) => json(r));
}
