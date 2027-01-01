/**
 * Gọi API tài khoản, kho phim và ghi nhận hành vi (FastAPI của Thành viên A).
 * Token JWT giữ trong localStorage và tự gắn vào mọi lời gọi cần danh tính.
 */

export const API_BASE_URL = import.meta.env?.VITE_API_BASE_URL || "http://localhost:8000";
const TOKEN_KEY = "cinematch_token";
export const UNAUTHORIZED_EVENT = "cinematch:unauthorized";

export function getToken() {
  try {
    return localStorage.getItem(TOKEN_KEY);
  } catch {
    return null;
  }
}

export function setToken(token) {
  try {
    if (token) localStorage.setItem(TOKEN_KEY, token);
    else localStorage.removeItem(TOKEN_KEY);
  } catch {
    // trình duyệt chặn lưu trữ: phiên chỉ sống tới khi tải lại trang
  }
}

export function authHeaders(token = getToken()) {
  return token ? { Authorization: `Bearer ${token}` } : {};
}

/** Token hết hạn hoặc tài khoản bị khoá: báo cho UserSessionContext đăng xuất. */
export function notifyIfUnauthorized(res) {
  if (res.status === 401 && getToken()) window.dispatchEvent(new Event(UNAUTHORIZED_EVENT));
}

export class ApiError extends Error {
  constructor(status, message) {
    super(message);
    this.status = status; // 0 = không kết nối được máy chủ
  }
}

async function request(path, { method = "GET", body, token, keepalive = false } = {}) {
  let res;
  try {
    res = await fetch(`${API_BASE_URL}${path}`, {
      method,
      keepalive,
      headers: {
        ...(body ? { "Content-Type": "application/json" } : {}),
        ...authHeaders(token),
      },
      body: body ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new ApiError(0, "Chưa kết nối được máy chủ. Bạn thử lại sau ít phút.");
  }
  const data = await res.json().catch(() => null);
  if (!res.ok) {
    if (path !== "/api/auth/login") notifyIfUnauthorized(res);
    const detail = typeof data?.detail === "string" ? data.detail : "Thông tin chưa hợp lệ, bạn kiểm tra lại.";
    throw new ApiError(res.status, detail);
  }
  return data;
}

// ---------- Tài khoản ----------
export const login = (username, password) =>
  request("/api/auth/login", { method: "POST", body: { username, password } });

export const register = ({ username, password, name, email }) =>
  request("/api/auth/register", {
    method: "POST",
    body: { username, password, full_name: name, email: email || null },
  });

export const fetchMe = () => request("/api/auth/me");
export const fetchSettings = () => request("/api/me/settings");
export const saveSettings = (settings, options = {}) =>
  request("/api/me/settings", { method: "PUT", body: settings, ...options });
export const deleteServerHistory = () => request("/api/me/history", { method: "DELETE" });
export const fetchMyProfile = () => request("/me/profile?top_movies_limit=5");

// ---------- Ghi nhận hành vi (chỉ gọi khi người dùng đã đồng ý) ----------
export const sendFeedback = (event) => request("/api/feedback", { method: "POST", body: event, keepalive: true });
export const sendImpression = (impression) => request("/api/events", { method: "POST", body: impression });

// ---------- Kho phim ----------
export const fetchMovie = (id) => request(`/api/movies/${id}`);
export const fetchMovies = async (ids) =>
  ids.length ? (await request(`/api/movies?ids=${ids.join(",")}`)).items : [];
export const fetchSimilar = async (id, k = 10) => (await request(`/api/movies/${id}/similar?k=${k}`)).items;
/** Tìm và lọc toàn kho: { total, items }. `params` là đối tượng hoặc URLSearchParams. */
export const findMovies = (params) => request(`/api/movies?${new URLSearchParams(params)}`);

// ---------- Khu quản trị ----------
/** Trang đăng nhập quản trị dùng chung; đăng nhập xong quay lại trang đang mở. */
export const adminLoginUrl = () =>
  `${API_BASE_URL}/admin/login?next=${encodeURIComponent(window.location.href)}`;

/** Tên quản trị viên đang đăng nhập, hoặc null nếu chưa. Mất kết nối thì ném ApiError. */
export async function fetchAdminName() {
  let res;
  try {
    res = await fetch(`${API_BASE_URL}/api/admin/session`, { credentials: "include" });
  } catch {
    throw new ApiError(0, "Chưa kết nối được máy chủ.");
  }
  return res.ok ? (await res.json()).username : null;
}
