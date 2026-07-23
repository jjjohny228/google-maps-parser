/** Maps a 0-100 score to the CSS class that colours it (shared by the table and detail page). */
export function scoreClass(score: number | null): string {
  if (score === null) return "";
  if (score < 40) return "low";
  if (score < 70) return "mid";
  return "high";
}

/** Total heuristic checks; the site score is "passed / SITE_CHECKS_TOTAL". */
export const SITE_CHECKS_TOTAL = 11;

/** Colour class for a "passed / total" fraction (the stage-1 site score). */
export function fractionClass(passed: number | null, total = SITE_CHECKS_TOTAL): string {
  if (passed === null) return "";
  return scoreClass(Math.round((passed / total) * 100));
}
