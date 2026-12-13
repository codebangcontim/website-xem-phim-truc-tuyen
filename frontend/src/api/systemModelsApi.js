/**
 * Client API kết nối Frontend React với các Endpoint Học máy & Trụ cột 2.
 * Phụ trách phần tích hợp mô hình: Trần Lê Quang Hữu (N23DCCN024).
 */

const API_BASE_URL = import.meta.env?.VITE_API_BASE_URL || "http://localhost:8000";

export async function fetchPersonalizedRecommendations(payload) {
  const res = await fetch(`${API_BASE_URL}/api/recommend`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    throw new Error(`Recommend API error: ${res.status}`);
  }
  return res.json();
}

export async function fetchSystemModelStatus() {
  const res = await fetch(`${API_BASE_URL}/api/system/models`);
  if (!res.ok) {
    throw new Error(`System models API error: ${res.status}`);
  }
  return res.json();
}
