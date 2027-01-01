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

/** Thống kê tương tác tổng hợp cho admin (không có định danh người dùng). */
export async function fetchInteractionSummary() {
  const res = await fetch(`${API_BASE_URL}/api/system/models/interactions/summary`);
  if (!res.ok) {
    throw new Error(`Interaction summary API error: ${res.status}`);
  }
  return res.json();
}

/** Trạng thái tác vụ huấn luyện lại chạy nền. */
export async function fetchRetrainStatus() {
  const res = await fetch(`${API_BASE_URL}/api/system/models/retrain/status`);
  if (!res.ok) {
    throw new Error(`Retrain status API error: ${res.status}`);
  }
  return res.json();
}

/** Bắt đầu huấn luyện lại ở chế độ nền. */
export async function startModelRetrain() {
  const res = await fetch(`${API_BASE_URL}/api/system/models/retrain`, {
    method: "POST",
  });
  if (!res.ok) {
    throw new Error(`Retrain API error: ${res.status}`);
  }
  return res.json();
}

/** Nạp lại kho phim cho bộ khuyến nghị sau khi admin sửa phim. */
export async function reloadRecommendationCatalog() {
  const res = await fetch(`${API_BASE_URL}/api/system/models/movies/reload`, {
    method: "POST",
  });
  if (!res.ok) {
    throw new Error(`Reload movies API error: ${res.status}`);
  }
  return res.json();
}
