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
  status: string;
  mockup_url: string | null;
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

export function listLeads(campaignId: number): Promise<Lead[]> {
  return fetch(`/api/leads/?campaign=${campaignId}`).then((r) => json<Lead[]>(r));
}
