import React, { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { checkBackendHealth } from "../api/cinematchApi";
import { FEATURED_MOVIES, FEATURED_MOVIE_MAP, GENRE_VI_MAP } from "../data/featuredCatalog";

const STORAGE_KEY = "cinematch_user_session_v31";

const DEFAULT_STATE = {
  user: null, // { id, name, email, birthYear, allowAdult, consentTelemetry, onboardingCompleted }
  preferredGenres: [],
  ratings: {}, // { [movieId]: 1..5 }
  impliedRatingIds: [], // movie_id[] có điểm do hệ thống suy ra (Yêu thích, trailer, chat), không phải người dùng chấm sao
  favorites: [], // movie_id[]
  dislikedIds: [], // movie_id[] ("Không quan tâm")
  interactions: [], // [{ id, timestamp, context, action, movieId, movieTitle, genres, signalWeight, outcome }]
  chatHistory: [], // [{ id, timestamp, query, reply, intent, movies, feedback: 'helpful'|'not_helpful'|null, fallbackUsed, latencyMs }]
  previousTop10Ids: [],
  knownMoviesMap: {}, // Cache metadata cho mọi phim trả về từ FastAPI (9734 phim) để hiển thị ở trang Chi tiết / Hồ sơ
  customMovies: [], // Phim mới được Admin thêm trong cổng Quản trị (đồng bộ tức thời sang Web Người dùng)
  editedMoviesMap: {}, // Bản chỉnh sửa metadata phim từ cổng Quản trị { [movieId]: partial }
  deletedMovieIds: [], // Danh sách movie_id đã bị Admin gỡ khỏi danh mục
};

function loadInitialState() {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return DEFAULT_STATE;
    const parsed = JSON.parse(raw);
    return { ...DEFAULT_STATE, ...parsed };
  } catch {
    return DEFAULT_STATE;
  }
}

/**
 * Đồng ý lưu lịch sử (Kế hoạch mục 7.2: chỉ thu thập khi người dùng đồng ý).
 * Chưa đồng ý: không ghi interactions, không lưu chat, không suy ra điểm từ hành vi.
 * Sao đã chấm, Danh sách của tôi và phim đã ẩn vẫn giữ vì người dùng chủ động chọn.
 */
function historyAllowed(state) {
  return state.user?.consentTelemetry === true;
}

function withEvents(state, events) {
  return historyAllowed(state) ? [...events, ...state.interactions].slice(0, 150) : state.interactions;
}

const addId = (ids, id) => (ids.includes(id) ? ids : [...ids, id]);

const UserSessionContext = createContext(null);

export function UserSessionProvider({ children }) {
  const [state, setState] = useState(loadInitialState);
  const [toasts, setToasts] = useState([]);
  const [backendStatus, setBackendStatus] = useState({ online: false, active_model_version: null });

  useEffect(() => {
    try {
      // Câu hỏi chat hỏi lúc chưa đồng ý chỉ sống trong phiên này, không ghi xuống trình duyệt
      const chatHistory = state.chatHistory.filter((t) => t.saved !== false);
      localStorage.setItem(STORAGE_KEY, JSON.stringify({ ...state, chatHistory }));
    } catch {
      // ignore storage quota errors
    }
  }, [state]);

  useEffect(() => {
    let active = true;
    checkBackendHealth().then((res) => {
      if (active) setBackendStatus(res);
    });
    return () => {
      active = false;
    };
  }, []);

  const showToast = useCallback((message, type = "success") => {
    const id = `${Date.now()}_${Math.random().toString(36).slice(2, 7)}`;
    setToasts((prev) => [...prev.slice(-2), { id, message, type }]);
    setTimeout(() => {
      setToasts((prev) => prev.filter((t) => t.id !== id));
    }, 3400);
  }, []);

  const historyOn = historyAllowed(state);

  const setHistoryConsent = useCallback(
    (allowed) => {
      setState((prev) =>
        prev.user ? { ...prev, user: { ...prev.user, consentTelemetry: Boolean(allowed) } } : prev
      );
      showToast(
        allowed
          ? "Đã bật lưu lịch sử."
          : "Đã tắt lưu lịch sử. Từ giờ hoạt động của bạn không được ghi lại."
      );
    },
    [showToast]
  );

  // Chỉ những phim người dùng thật sự chấm sao (4.5 chỉ có thể do hệ thống suy ra ở phiên bản cũ)
  const starRatings = useMemo(() => {
    const implied = new Set(state.impliedRatingIds);
    return Object.fromEntries(
      Object.entries(state.ratings).filter(([id, r]) => !implied.has(Number(id)) && r !== 4.5)
    );
  }, [state.ratings, state.impliedRatingIds]);

  const rememberMovies = useCallback((movies) => {
    if (!Array.isArray(movies) || movies.length === 0) return;
    setState((prev) => {
      const nextMap = { ...prev.knownMoviesMap };
      let changed = false;
      for (const m of movies) {
        const mid = Number(m.movie_id);
        if (!mid) continue;
        if (!nextMap[mid] || (!nextMap[mid].overview && m.overview)) {
          nextMap[mid] = m;
          changed = true;
        }
      }
      return changed ? { ...prev, knownMoviesMap: nextMap } : prev;
    });
  }, []);

  const catalogMovies = useMemo(() => {
    const deletedSet = new Set(state.deletedMovieIds || []);
    const editedMap = state.editedMoviesMap || {};
    const customList = (state.customMovies || [])
      .filter((m) => !deletedSet.has(Number(m.movie_id)))
      .map((m) => ({ ...m, ...(editedMap[m.movie_id] || {}) }));
    const baseList = FEATURED_MOVIES
      .filter((m) => !deletedSet.has(Number(m.movie_id)))
      .map((m) => ({ ...m, ...(editedMap[m.movie_id] || {}) }));
    return [...customList, ...baseList];
  }, [state.customMovies, state.editedMoviesMap, state.deletedMovieIds]);

  const getMovieById = useCallback(
    (movieId) => {
      const mid = Number(movieId);
      if ((state.deletedMovieIds || []).includes(mid)) return null;
      const custom = (state.customMovies || []).find((m) => Number(m.movie_id) === mid);
      const base = custom || FEATURED_MOVIE_MAP[mid] || state.knownMoviesMap[mid] || null;
      if (!base) return null;
      const edits = (state.editedMoviesMap || {})[mid];
      return edits ? { ...base, ...edits } : base;
    },
    [state.customMovies, state.editedMoviesMap, state.deletedMovieIds, state.knownMoviesMap]
  );

  const addAdminMovie = useCallback(
    (movieData) => {
      const nextId = Math.floor(200000 + Math.random() * 790000);
      const trailerId = (movieData.trailerId || "").trim();
      const newMovie = {
        movie_id: nextId,
        tmdb_id: nextId,
        title: (movieData.title || "Phim mới").trim(),
        year: Number(movieData.year) || new Date().getFullYear(),
        genres: Array.isArray(movieData.genres) && movieData.genres.length > 0 ? movieData.genres : ["Drama"],
        runtime: Number(movieData.runtime) || 110,
        rating: Number(movieData.rating) || 4.2,
        director: (movieData.director || "Đang cập nhật").trim(),
        cast: typeof movieData.cast === "string"
          ? movieData.cast.split(",").map((s) => s.trim()).filter(Boolean)
          : (movieData.cast || []),
        overview: (movieData.overview || "Phim mới được thêm từ Cổng Quản trị CineMatch.").trim(),
        trailerId,
        backdropUrl: trailerId ? `https://i.ytimg.com/vi/${trailerId}/hqdefault.jpg` : null,
        thumbnailUrl: trailerId ? `https://i.ytimg.com/vi/${trailerId}/mqdefault.jpg` : null,
        gradient: "linear-gradient(135deg, #1a1a1a 0%, #450a0a 55%, #111827 100%)",
        adult: Boolean(movieData.adult),
        isCustomAdmin: true,
        tfidfIndexed: true,
        createdAt: new Date().toISOString(),
      };
      setState((prev) => ({
        ...prev,
        customMovies: [newMovie, ...(prev.customMovies || [])],
        knownMoviesMap: { ...prev.knownMoviesMap, [nextId]: newMovie },
      }));
      showToast(`Đã thêm phim «${newMovie.title}» & cập nhật vector TF-IDF tức thời.`);
      return newMovie;
    },
    [showToast]
  );

  const updateAdminMovie = useCallback(
    (movieId, patch) => {
      const mid = Number(movieId);
      const cleanPatch = { ...patch };
      if (typeof cleanPatch.trailerId === "string") {
        const tid = cleanPatch.trailerId.trim();
        cleanPatch.trailerId = tid;
        if (tid) {
          cleanPatch.backdropUrl = `https://i.ytimg.com/vi/${tid}/hqdefault.jpg`;
          cleanPatch.thumbnailUrl = `https://i.ytimg.com/vi/${tid}/mqdefault.jpg`;
        }
      }
      if (typeof cleanPatch.cast === "string") {
        cleanPatch.cast = cleanPatch.cast.split(",").map((s) => s.trim()).filter(Boolean);
      }
      setState((prev) => ({
        ...prev,
        editedMoviesMap: {
          ...(prev.editedMoviesMap || {}),
          [mid]: { ...((prev.editedMoviesMap || {})[mid] || {}), ...cleanPatch },
        },
      }));
      showToast(`Đã lưu chỉnh sửa phim #${mid}.`);
    },
    [showToast]
  );

  const deleteAdminMovie = useCallback(
    (movieId, title = "") => {
      const mid = Number(movieId);
      setState((prev) => ({
        ...prev,
        customMovies: (prev.customMovies || []).filter((m) => Number(m.movie_id) !== mid),
        deletedMovieIds: Array.from(new Set([...(prev.deletedMovieIds || []), mid])),
      }));
      showToast(`Đã gỡ phim ${title ? `«${title}»` : `#${mid}`} khỏi danh mục.`);
    },
    [showToast]
  );

  const resetAdminCatalog = useCallback(() => {
    setState((prev) => ({
      ...prev,
      customMovies: [],
      editedMoviesMap: {},
      deletedMovieIds: [],
    }));
    showToast("Đã khôi phục danh mục phim mặc định.");
  }, [showToast]);

  const registerOrLogin = useCallback(
    ({ name, email, birthYear, consentTelemetry }) => {
      const yearNum = Number(birthYear) || 2003;
      const allowAdult = new Date().getFullYear() - yearNum >= 18;
      setState((prev) => ({
        ...prev,
        user: {
          id: prev.user?.id || Math.floor(10000 + Math.random() * 90000),
          name: name.trim() || "Khán giả CineMatch",
          email: email.trim(),
          birthYear: yearNum,
          allowAdult,
          consentTelemetry: Boolean(consentTelemetry),
          onboardingCompleted: prev.user?.email === email.trim() ? prev.user.onboardingCompleted : false,
        },
      }));
      showToast(`Chào mừng ${name.trim() || "bạn"} đến với CineMatch!`);
    },
    [showToast]
  );

  const completeOnboarding = useCallback(
    ({ selectedMovies, selectedGenres }) => {
      const now = new Date().toISOString();
      setState((prev) => {
        const nextRatings = { ...prev.ratings };
        const newEvents = [];
        for (const m of selectedMovies) {
          nextRatings[m.movie_id] = 5.0;
          newEvents.push({
            id: `onb_${m.movie_id}_${Date.now()}`,
            timestamp: now,
            context: "onboarding",
            action: "chon_phim_khoi_dong_nguoi",
            movieId: m.movie_id,
            movieTitle: m.title,
            genres: m.genres || [],
            signalWeight: 1.0,
            outcome: "5.0 sao (khởi động nguội)",
          });
        }
        return {
          ...prev,
          user: {
            ...(prev.user || {
              id: Math.floor(10000 + Math.random() * 90000),
              name: "Khán giả mới",
              email: "guest@cinematch.local",
              birthYear: 2003,
              allowAdult: true,
              consentTelemetry: false, // chưa được hỏi thì coi như chưa đồng ý
            }),
            onboardingCompleted: true,
          },
          preferredGenres: Array.from(new Set([...(prev.preferredGenres || []), ...selectedGenres])),
          ratings: nextRatings,
          impliedRatingIds: prev.impliedRatingIds.filter((id) => !selectedMovies.some((m) => m.movie_id === id)),
          interactions: withEvents(prev, newEvents),
        };
      });
      showToast("Đã khởi tạo hồ sơ sở thích! Top 10 dành riêng cho bạn đã sẵn sàng.");
    },
    [showToast]
  );

  const skipOnboarding = useCallback(() => {
    setState((prev) => ({
      ...prev,
      user: {
        ...(prev.user || {
          id: Math.floor(10000 + Math.random() * 90000),
          name: "Khán giả mới",
          email: "guest@cinematch.local",
          birthYear: 2003,
          allowAdult: true,
          consentTelemetry: false, // chưa được hỏi thì coi như chưa đồng ý
        }),
        onboardingCompleted: true,
      },
    }));
    showToast("Đã bỏ qua. Trang chủ đang hiện những phim phổ biến.");
  }, [showToast]);

  const rateMovie = useCallback(
    (movie, stars, sourceContext = "movie_detail") => {
      const mid = Number(movie.movie_id);
      const val = Number(stars);
      // Trọng số theo Bảng 5.1 Kế hoạch v3.1
      const signalWeight = val >= 4 ? 1.0 : val <= 2 ? -0.5 : 0.2;
      setState((prev) => ({
        ...prev,
        ratings: { ...prev.ratings, [mid]: val },
        impliedRatingIds: prev.impliedRatingIds.filter((id) => id !== mid),
        dislikedIds: val <= 2 ? Array.from(new Set([...prev.dislikedIds, mid])) : prev.dislikedIds.filter((x) => x !== mid),
        knownMoviesMap: { ...prev.knownMoviesMap, [mid]: movie },
        interactions: withEvents(prev, [
          {
            id: `rate_${mid}_${Date.now()}`,
            timestamp: new Date().toISOString(),
            context: sourceContext,
            action: "danh_gia_sao",
            movieId: mid,
            movieTitle: movie.title,
            genres: movie.genres || [],
            signalWeight,
            outcome: `Chấm ${val}/5 sao`,
          },
        ]),
      }));
      showToast(`Đã cập nhật sở thích của bạn (chấm ${val}★ cho «${movie.title}»).`);
    },
    [showToast]
  );

  const toggleFavorite = useCallback(
    (movie, sourceContext = "home") => {
      const mid = Number(movie.movie_id);
      let added = false;
      setState((prev) => {
        const exists = prev.favorites.includes(mid);
        added = !exists;
        const nextFavs = exists
          ? prev.favorites.filter((x) => x !== mid)
          : [...prev.favorites, mid];
        const nextRatings = { ...prev.ratings };
        let implied = prev.impliedRatingIds;
        if (added && !nextRatings[mid]) {
          nextRatings[mid] = 4.5; // Tín hiệu Yêu thích (+0.6) -> phản ánh vào /api/recommend ngay
          implied = addId(implied, mid);
        }
        return {
          ...prev,
          favorites: nextFavs,
          ratings: nextRatings,
          impliedRatingIds: implied,
          knownMoviesMap: { ...prev.knownMoviesMap, [mid]: movie },
          interactions: added
            ? withEvents(prev, [
                {
                  id: `fav_${mid}_${Date.now()}`,
                  timestamp: new Date().toISOString(),
                  context: sourceContext,
                  action: "them_yeu_thich",
                  movieId: mid,
                  movieTitle: movie.title,
                  genres: movie.genres || [],
                  signalWeight: 0.6,
                  outcome: "Thêm vào Yêu thích (+0.6)",
                },
              ])
            : prev.interactions,
        };
      });
      showToast(
        added
          ? `Đã cập nhật sở thích của bạn (thêm «${movie.title}» vào Yêu thích).`
          : `Đã bỏ «${movie.title}» khỏi Yêu thích.`
      );
    },
    [showToast]
  );

  const dismissMovie = useCallback(
    (movie, sourceContext = "home") => {
      const mid = Number(movie.movie_id);
      setState((prev) => ({
        ...prev,
        dislikedIds: Array.from(new Set([...prev.dislikedIds, mid])),
        favorites: prev.favorites.filter((x) => x !== mid),
        knownMoviesMap: { ...prev.knownMoviesMap, [mid]: movie },
        interactions: withEvents(prev, [
          {
            id: `dismiss_${mid}_${Date.now()}`,
            timestamp: new Date().toISOString(),
            context: sourceContext,
            action: "khong_quan_tam",
            movieId: mid,
            movieTitle: movie.title,
            genres: movie.genres || [],
            signalWeight: -1.0,
            outcome: "Không quan tâm (−1.0, loại khỏi đề xuất)",
          },
        ]),
      }));
      showToast(`Đã cập nhật sở thích của bạn – ẩn «${movie.title}» khỏi các đề xuất sau.`);
    },
    [showToast]
  );

  const recordTrailerComplete = useCallback(
    (movie) => {
      if (!historyOn) return;
      const mid = Number(movie.movie_id);
      setState((prev) => ({
        ...prev,
        ratings: prev.ratings[mid] ? prev.ratings : { ...prev.ratings, [mid]: 4.0 },
        impliedRatingIds: prev.ratings[mid] ? prev.impliedRatingIds : addId(prev.impliedRatingIds, mid),
        knownMoviesMap: { ...prev.knownMoviesMap, [mid]: movie },
        interactions: withEvents(prev, [
          {
            id: `trl_${mid}_${Date.now()}`,
            timestamp: new Date().toISOString(),
            context: "movie_detail",
            action: "xem_het_trailer",
            movieId: mid,
            movieTitle: movie.title,
            genres: movie.genres || [],
            signalWeight: 0.6,
            outcome: "Xem hết trailer (+0.6)",
          },
        ]),
      }));
      showToast(`Đã ghi lại bạn xem hết trailer «${movie.title}».`);
    },
    [showToast, historyOn]
  );

  const recordDetailDwell = useCallback((movie, seconds) => {
    const mid = Number(movie.movie_id);
    if (seconds < 30) return; // Theo Bảng 5.1: mở < 10s = 0, mở > 30s = +0.2
    setState((prev) => ({
      ...prev,
      knownMoviesMap: { ...prev.knownMoviesMap, [mid]: movie },
      interactions: withEvents(prev, [
        {
          id: `dwell_${mid}_${Date.now()}`,
          timestamp: new Date().toISOString(),
          context: "movie_detail",
          action: "xem_chi_tiet_lau",
          movieId: mid,
          movieTitle: movie.title,
          genres: movie.genres || [],
          signalWeight: 0.2,
          outcome: `Ở trang chi tiết ${seconds} giây (+0.2)`,
        },
      ]),
    }));
  }, []);

  const recordChatTurn = useCallback((turn) => {
    const intentGenres = turn.intent?.genres || [];
    setState((prev) => ({
      ...prev,
      chatHistory: [{ ...turn, saved: historyAllowed(prev) }, ...prev.chatHistory].slice(0, 40),
      interactions: withEvents(prev, [
        {
          id: `chatq_${Date.now()}`,
          timestamp: turn.timestamp,
          context: "chat_ai",
          action: "hoi_chat_ai",
          movieId: null,
          movieTitle: `Hỏi Chat: "${turn.query}"`,
          genres: intentGenres,
          signalWeight: 0.1,
          outcome: `Tìm thấy ${turn.movies?.length || 0} phim trong kho (+0.1)`,
        },
      ]),
    }));
  }, []);

  const rateChatTurn = useCallback(
    (turnId, feedback) => {
      const weight = feedback === "helpful" ? 0.3 : -0.3;
      setState((prev) => {
        const target = prev.chatHistory.find((t) => t.id === turnId);
        if (!target) return prev;
        const nextChat = prev.chatHistory.map((t) =>
          t.id === turnId ? { ...t, feedback } : t
        );
        if (!historyAllowed(prev)) return { ...prev, chatHistory: nextChat };
        const relatedGenres = Array.from(
          new Set((target.movies || []).flatMap((m) => m.genres || []))
        ).slice(0, 4);

        const nextRatings = { ...prev.ratings };
        let implied = prev.impliedRatingIds;
        if (feedback === "helpful" && target.movies?.[0]) {
          const topId = Number(target.movies[0].movie_id);
          if (!nextRatings[topId]) {
            nextRatings[topId] = 4.0;
            implied = addId(implied, topId);
          }
        }
        return {
          ...prev,
          chatHistory: nextChat,
          ratings: nextRatings,
          impliedRatingIds: implied,
          interactions: withEvents(prev, [
            {
              id: `chatfb_${turnId}_${Date.now()}`,
              timestamp: new Date().toISOString(),
              context: "chat_ai",
              action: feedback === "helpful" ? "chat_huu_ich" : "chat_khong_huu_ich",
              movieId: target.movies?.[0]?.movie_id || null,
              movieTitle: `Đánh giá Chat: "${target.query}"`,
              genres: relatedGenres,
              signalWeight: weight,
              outcome: feedback === "helpful" ? "Hữu ích (+0.3)" : "Không hữu ích (−0.3)",
            },
          ]),
        };
      });
      showToast(
        !historyOn
          ? "Cảm ơn bạn đã phản hồi."
          : feedback === "helpful"
          ? "Đã ghi nhận. Đề xuất của bạn sẽ theo hướng này nhiều hơn."
          : "Đã ghi nhận câu trả lời chưa hợp ý bạn."
      );
    },
    [showToast, historyOn]
  );

  const updatePreviousTop10 = useCallback((movieIds) => {
    setState((prev) => {
      const prevKey = (prev.previousTop10Ids || []).join(",");
      const nextKey = movieIds.join(",");
      if (prevKey === nextKey) return prev;
      return { ...prev, previousTop10Ids: movieIds };
    });
  }, []);

  const clearHistory = useCallback(() => {
    setState((prev) => ({
      ...DEFAULT_STATE,
      user: prev.user ? { ...prev.user, onboardingCompleted: true } : null,
    }));
    showToast("Đã xoá toàn bộ lịch sử xem, đánh giá và phản hồi Chat AI.");
  }, [showToast]);

  const logout = useCallback(() => {
    setState(DEFAULT_STATE);
    showToast("Đã đăng xuất khỏi tài khoản hiện tại.");
  }, [showToast]);

  // Tính hồ sơ sở thích thể loại & Top 5 phim ảnh hưởng nhất (Mục 5.4 - Trang Hồ sơ sở thích B9)
  const profileAnalytics = useMemo(() => {
    const genreScores = {};
    for (const g of state.preferredGenres || []) {
      genreScores[g] = (genreScores[g] || 0) + 0.8;
    }

    const events = state.interactions || [];
    const total = Math.max(1, events.length);
    const movieInfluenceMap = {};

    events.forEach((ev, idx) => {
      // Sự kiện mới nhất ở đầu mảng -> recency cao nhất (1.0 -> 0.5)
      const recency = 1.0 - 0.5 * (idx / total);
      const w = Number(ev.signalWeight || 0) * recency;
      for (const g of ev.genres || []) {
        genreScores[g] = (genreScores[g] || 0) + w;
      }
      if (ev.movieId && ev.movieTitle) {
        const key = ev.movieId;
        if (!movieInfluenceMap[key]) {
          movieInfluenceMap[key] = {
            movieId: ev.movieId,
            title: ev.movieTitle,
            genres: ev.genres || [],
            impact: 0,
            latestOutcome: ev.outcome,
            latestTimestamp: ev.timestamp,
          };
        }
        movieInfluenceMap[key].impact += w;
      }
    });

    // Lựa chọn không có trong lịch sử (người dùng chưa đồng ý lưu): tính thẳng từ sao đã chấm và phim đã ẩn
    const logged = new Set(events.map((ev) => Number(ev.movieId)));
    const explicitWeights = new Map();
    for (const [id, r] of Object.entries(state.ratings)) {
      explicitWeights.set(Number(id), r >= 4 ? 1.0 : r <= 2 ? -0.5 : 0.2);
    }
    for (const id of state.dislikedIds) {
      if (!explicitWeights.has(id)) explicitWeights.set(id, -1.0);
    }
    for (const [id, w] of explicitWeights) {
      const m = logged.has(id) ? null : getMovieById(id);
      if (!m) continue;
      for (const g of m.genres || []) genreScores[g] = (genreScores[g] || 0) + w;
      movieInfluenceMap[id] = { movieId: id, title: m.title, genres: m.genres || [], impact: w };
    }

    const genreChartData = Object.entries(genreScores)
      .map(([genre, rawScore]) => ({
        genre,
        genreVi: GENRE_VI_MAP[genre] || genre,
        score: Number(rawScore.toFixed(2)),
      }))
      .sort((a, b) => b.score - a.score)
      .slice(0, 10);

    const topInfluentialMovies = Object.values(movieInfluenceMap)
      .sort((a, b) => Math.abs(b.impact) - Math.abs(a.impact))
      .slice(0, 5)
      .map((item) => ({ ...item, impact: Number(item.impact.toFixed(2)) }));

    return { genreChartData, topInfluentialMovies };
  }, [state.interactions, state.preferredGenres, state.ratings, state.dislikedIds, getMovieById]);

  const value = {
    ...state,
    catalogMovies,
    backendStatus,
    toasts,
    profileAnalytics,
    historyOn,
    setHistoryConsent,
    starRatings,
    showToast,
    rememberMovies,
    getMovieById,
    addAdminMovie,
    updateAdminMovie,
    deleteAdminMovie,
    resetAdminCatalog,
    registerOrLogin,
    completeOnboarding,
    skipOnboarding,
    rateMovie,
    toggleFavorite,
    dismissMovie,
    recordTrailerComplete,
    recordDetailDwell,
    recordChatTurn,
    rateChatTurn,
    updatePreviousTop10,
    clearHistory,
    logout,
  };

  return (
    <UserSessionContext.Provider value={value}>
      {children}
    </UserSessionContext.Provider>
  );
}

export function useUserSession() {
  const ctx = useContext(UserSessionContext);
  if (!ctx) throw new Error("useUserSession must be used within UserSessionProvider");
  return ctx;
}
