/**
 * Tầng gọi API thống nhất cho Frontend CineMatch (Thành viên B - Trụ cột 1).
 * - Kết nối trực tiếp FastAPI Backend (`POST /api/recommend`, `POST /api/chat`, `GET /api/health`).
 * - Tự động dự phòng (Layered Fallback - Chương 3) khi Backend chưa bật hoặc lỗi mạng
 *   để trang chủ và Chat AI không bao giờ bị trống.
 */

import { authHeaders, fetchMovies, notifyIfUnauthorized } from "./accountApi";
import { fetchPersonalizedRecommendations } from "./systemModelsApi";
import {
  FEATURED_MOVIES,
  GENRE_VI_MAP,
  enrichMovieRecord,
} from "../data/featuredCatalog";

const API_BASE_URL =
  import.meta.env?.VITE_API_BASE_URL || "http://localhost:8000";

export async function checkBackendHealth() {
  try {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 2000);
    const res = await fetch(`${API_BASE_URL}/api/health`, {
      signal: controller.signal,
    });
    clearTimeout(timer);
    if (!res.ok) return { online: false };
    const data = await res.json();
    return { online: true, ...data };
  } catch {
    return { online: false };
  }
}

/**
 * Dự phòng cục bộ khi Backend FastAPI chưa khởi động:
 * chạy đúng nguyên lý Trụ cột 1 (hồ sơ thể loại + lọc an toàn cứng + 8 khai thác / 2 khám phá + lý do).
 */
function buildLocalFallbackRecommendations(payload) {
  const userRatings = payload.user_ratings || {};
  const disliked = new Set((payload.disliked_movie_ids || []).map(Number));
  const seen = new Set(Object.keys(userRatings).map(Number));
  const excluded = new Set([...disliked, ...seen]);
  const prefGenres = new Set(payload.preferred_genres || []);

  const likedEntries = Object.entries(userRatings)
    .map(([id, r]) => [Number(id), Number(r)])
    .filter(([, r]) => r >= 4.0);

  const genreWeights = {};
  for (const g of prefGenres) genreWeights[g] = (genreWeights[g] || 0) + 1.0;
  for (const [mid, r] of likedEntries) {
    const m = FEATURED_MOVIES.find((x) => x.movie_id === mid);
    if (!m) continue;
    for (const g of m.genres) {
      genreWeights[g] = (genreWeights[g] || 0) + (r >= 4.5 ? 1.5 : 1.0);
    }
  }

  const safePool = FEATURED_MOVIES.filter((m) => {
    if (excluded.has(m.movie_id)) return false;
    if (!payload.allow_adult && m.adult) return false;
    if (payload.free_minutes && m.runtime > payload.free_minutes + 15) return false;
    return true;
  });

  const scored = safePool.map((m) => {
    const gScore =
      m.genres.reduce((acc, g) => acc + (genreWeights[g] || 0), 0) /
      Math.max(1, m.genres.length);
    let bestRef = null;
    let bestOverlap = 0;
    for (const [mid] of likedEntries) {
      const lm = FEATURED_MOVIES.find((x) => x.movie_id === mid);
      if (!lm) continue;
      const overlap = m.genres.filter((g) => lm.genres.includes(g)).length;
      if (overlap > bestOverlap) {
        bestOverlap = overlap;
        bestRef = lm.title;
      }
    }
    const topGenre = m.genres.find((g) => (genreWeights[g] || 0) > 0);
    let reason = "Phim thịnh hành được cộng đồng đánh giá cao";
    if (bestRef && bestOverlap >= 2) {
      reason = `Vì bạn thích «${bestRef}»`;
    } else if (topGenre) {
      reason = `Bạn hay xem phim ${GENRE_VI_MAP[topGenre] || topGenre}`;
    } else if (bestRef) {
      reason = `Liên quan tới «${bestRef}» bạn đã chọn`;
    }
    return {
      ...m,
      score: Number((gScore * 1.4 + m.rating * 0.45).toFixed(3)),
      is_exploration: false,
      reason,
    };
  });

  scored.sort((a, b) => b.score - a.score);
  const topK = payload.top_k || 10;
  const exploitCount = Math.max(1, topK - 2);
  const exploit = scored.slice(0, exploitCount);
  const coveredGenres = new Set(exploit.slice(0, 4).flatMap((m) => m.genres));

  const rest = scored.slice(exploitCount);
  const diverse =
    rest.find((m) => m.genres.some((g) => !coveredGenres.has(g))) || rest[0];
  const restAfterDiverse = rest.filter((m) => m.movie_id !== diverse?.movie_id);
  const serendipity =
    restAfterDiverse[restAfterDiverse.length - 1] || restAfterDiverse[0];

  const items = [...exploit];
  if (diverse && items.length < topK) {
    const newG = diverse.genres.find((g) => !coveredGenres.has(g)) || diverse.genres[0];
    items.push({
      ...diverse,
      is_exploration: true,
      reason: `Khám phá: mở rộng sang thể loại ${GENRE_VI_MAP[newG] || newG} hợp gu mới`,
    });
  }
  if (serendipity && items.length < topK) {
    items.push({
      ...serendipity,
      is_exploration: true,
      reason: "Khám phá: phim hay ít xuất hiện giúp mở rộng góc nhìn",
    });
  }

  return {
    model_version: "local-fallback",
    fallback_used: "client_local_fallback",
    latency_ms: 4.2,
    items: items.slice(0, topK),
  };
}

/** Phim mới thêm từ trang quản trị (GET /api/movies/new). Lỗi mạng -> danh sách rỗng. */
export async function getNewMovies({ limit = 12, allowAdult = false } = {}) {
  try {
    const params = new URLSearchParams({
      limit: String(limit),
      allow_adult: String(Boolean(allowAdult)),
    });
    const res = await fetch(`${API_BASE_URL}/api/movies/new?${params.toString()}`);
    if (!res.ok) throw new Error(`New movies API error: ${res.status}`);
    const data = await res.json();
    return {
      items: (data.items || []).map(enrichMovieRecord),
      total: data.total ?? 0,
    };
  } catch {
    return { items: [], total: 0 };
  }
}

export async function getRecommendations(payload) {
  try {
    const res = await fetchPersonalizedRecommendations(payload);
    const items = res.items || [];
    // Bổ sung năm, đạo diễn... từ kho; lỗi thì vẫn hiện danh sách đề xuất
    const details = await fetchMovies(items.map((m) => m.movie_id)).catch(() => []);
    const byId = new Map(details.map((m) => [m.movie_id, m]));
    return {
      ...res,
      source: "fastapi",
      items: items.map((m) => enrichMovieRecord({ ...byId.get(m.movie_id), ...m })),
    };
  } catch {
    const fallback = buildLocalFallbackRecommendations(payload);
    return {
      ...fallback,
      source: "local_fallback",
      items: fallback.items.map(enrichMovieRecord),
    };
  }
}

/**
 * `record = true` (đã đăng nhập và đồng ý lưu lịch sử): gọi /chat/search để máy chủ ghi lại câu hỏi.
 * Ngược lại gọi /api/chat, cùng bộ xử lý nhưng không ghi.
 */
export async function sendChatMessage(payload, { record = false } = {}) {
  try {
    const res = await fetch(`${API_BASE_URL}${record ? "/chat/search" : "/api/chat"}`, {
      method: "POST",
      headers: { "Content-Type": "application/json", ...authHeaders() },
      body: JSON.stringify(payload),
    });
    notifyIfUnauthorized(res);
    if (!res.ok) throw new Error(`Chat API error: ${res.status}`);
    const data = await res.json();
    return {
      ...data,
      source: "fastapi",
      movies: (data.movies || []).map(enrichMovieRecord),
    };
  } catch {
    // Dự phòng cục bộ: tách ý định từ khóa cơ bản và chỉ trả phim có trong FEATURED_MOVIES (100% trong kho)
    const lower = String(payload.message || "").toLowerCase();
    const genreKeywords = {
      Comedy: ["hài", "vui", "nhẹ nhàng"],
      "Sci-Fi": ["viễn tưởng", "vũ trụ", "hack não", "sci-fi", "matrix", "interstellar"],
      Animation: ["hoạt hình", "anime", "pixar", "toy story"],
      Action: ["hành động", "kịch tính", "siêu anh hùng"],
      Romance: ["tình cảm", "lãng mạn"],
      Drama: ["tâm lý", "chữa lành", "buồn", "cảm động"],
      Horror: ["kinh dị", "ma"],
      Thriller: ["hồi hộp", "ly kỳ", "giật gân"],
      Crime: ["hình sự", "tội phạm"],
      Fantasy: ["giả tưởng", "phép thuật"],
    };
    const detectedGenres = Object.entries(genreKeywords)
      .filter(([, kws]) => kws.some((kw) => lower.includes(kw)))
      .map(([g]) => g);

    const minMatch = lower.match(/(\d{2,3})\s*(phút|p)\b/);
    const freeMinutes = minMatch
      ? Number(minMatch[1])
      : lower.includes("tiếng rưỡi")
        ? 90
        : lower.includes("2 tiếng")
          ? 120
          : null;

    const disliked = new Set((payload.disliked_movie_ids || []).map(Number));
    let pool = FEATURED_MOVIES.filter((m) => !disliked.has(m.movie_id));
    if (freeMinutes) {
      const byTime = pool.filter((m) => m.runtime <= freeMinutes + 15);
      if (byTime.length >= 3) pool = byTime;
    }
    if (detectedGenres.length > 0) {
      pool = [...pool].sort((a, b) => {
        const sa = a.genres.filter((g) => detectedGenres.includes(g)).length;
        const sb = b.genres.filter((g) => detectedGenres.includes(g)).length;
        return sb - sa || b.rating - a.rating;
      });
    }
    const top5 = pool.slice(0, payload.top_n || 5).map((m) => ({
      ...m,
      chat_description: m.overview,
      in_catalog_verified: true,
    }));
    return {
      ok: true,
      source: "local_fallback",
      reply:
        `Chưa kết nối được máy chủ, nên mình chọn nhanh ${top5.length} phim từ nhóm phim nổi bật:`,
      intent: {
        genres: detectedGenres,
        excluded_genres: [],
        mood: null,
        free_minutes: freeMinutes,
        reference_movie: null,
        source: "client_rule_fallback",
      },
      movies: top5,
      in_catalog_rate: 1.0,
      llm_used: false,
      fallback_used: "client_local_fallback",
      privacy_notice:
        "Chat AI sử dụng mô hình ngôn ngữ bên ngoài để diễn đạt câu trả lời; hệ thống chỉ gửi câu hỏi và thông tin 5 phim trong kho (không gửi thông tin cá nhân). Toàn bộ danh sách phim do học máy CineMatch chọn 100% từ kho phim của website.",
      latency_ms: 5.0,
    };
  }
}

export function getSimilarMoviesLocal(movie, k = 6) {
  const gSet = new Set(movie.genres || []);
  return FEATURED_MOVIES.filter((m) => m.movie_id !== movie.movie_id)
    .map((m) => {
      const inter = m.genres.filter((g) => gSet.has(g)).length;
      const union = new Set([...m.genres, ...gSet]).size || 1;
      return { ...m, sim: inter / union };
    })
    .sort((a, b) => b.sim - a.sim || b.rating - a.rating)
    .slice(0, k);
}
