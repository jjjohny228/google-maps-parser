/** Maps a 0-100 score to the CSS class that colours it (shared by the table and detail page). */
export function scoreClass(score: number | null): string {
  if (score === null) return "";
  if (score < 40) return "low";
  if (score < 70) return "mid";
  return "high";
}
