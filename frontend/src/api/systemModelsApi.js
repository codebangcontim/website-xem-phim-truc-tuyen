/**
 * Client API kết nối Frontend React với các Endpoint Học máy & Trụ cột 2.
 */

import { authHeaders, notifyIfUnauthorized } from "./accountApi";

const API_BASE_URL = import.meta.env?.VITE_API_BASE_URL || "http://localhost:8000";

export async function fetchPersonalizedRecommendations(payload) {
  const res = await fetch(`${API_BASE_URL}/api/recommend`, {
    method: "POST",
    headers: { "Content-Type": "application/json", ...authHeaders() },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    notifyIfUnauthorized(res);
    throw new Error(`Recommend API error: ${res.status}`);
  }
  return res.json();
}
