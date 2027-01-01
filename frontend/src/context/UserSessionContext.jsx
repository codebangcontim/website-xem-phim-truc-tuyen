import React, { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import * as api from "../api/accountApi";
import { getToken, setToken, UNAUTHORIZED_EVENT } from "../api/accountApi";
import { checkBackendHealth } from "../api/cinematchApi";
import { displayTitle, dropSuperseded } from "../lib/movieText";
import { enrichMovieRecord, FEATURED_MOVIE_MAP, GENRE_VI_MAP } from "../data/featuredCatalog";

const STORAGE_KEY = "cinematch_user_session_v31";
const UNSYNCED_KEY = "cinematch_unsynced"; // còn thay đổi chưa gửi lên máy chủ

const DEFAULT_STATE = {
  user: null, // { id, username, name, email, birthYear, allowAdult, consentTelemetry, onboardingCompleted, isGuest }
  preferredGenres: [],
  ratings: {}, // { [movieId]: 1..5 }
  impliedRatingIds: [], // movie_id[] có điểm do hệ thống suy ra (Yêu thích, trailer, chat), không phải người dùng chấm sao
  favorites: [], // movie_id[]
  dislikedIds: [], // movie_id[] ("Không quan tâm")
  interactions: [], // [{ id, timestamp, context, action, movieId, movieTitle, genres, signalWeight, outcome }]
  chatHistory: [], // [{ id, timestamp, query, reply, intent, movies, feedback: 'helpful'|'not_helpful'|null, fallbackUsed, latencyMs }]
  previousTop10Ids: [],
  knownMoviesMap: {}, // Cache metadata cho mọi phim trả về từ FastAPI (9734 phim) để hiển thị ở trang Chi tiết / Hồ sơ
};

function loadInitialState() {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return DEFAULT_STATE;
    const parsed = JSON.parse(raw);
    const state = { ...DEFAULT_STATE, ...parsed };
    // Không có token thì chỉ là khách (kể cả "tài khoản" tạo bằng bản cũ chưa có mật khẩu)
    if (state.user && !getToken()) state.user = { ...state.user, isGuest: true, allowAdult: false };
    return state;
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

const GUEST = {
  id: null,
  name: "Khách",
  birthYear: null,
  allowAdult: false, // chưa khai năm sinh thì ẩn phim người lớn
  consentTelemetry: false, // chưa được hỏi thì coi như chưa đồng ý
  isGuest: true,
};

/** Lựa chọn chủ động, đồng bộ lên máy chủ cho mọi tài khoản. */
function toLibrary(s) {
  return {
    ratings: s.ratings,
    implied_rating_ids: s.impliedRatingIds,
    favorites: s.favorites,
    disliked_ids: s.dislikedIds,
    preferred_genres: s.preferredGenres,
  };
}

function toSettings(s) {
  return {
    birth_year: s.user.birthYear,
    history_consent: historyAllowed(s),
    onboarding_completed: Boolean(s.user.onboardingCompleted),
    library: toLibrary(s),
  };
}

/** Dựng phiên từ dữ liệu máy chủ; không giữ lại gì của người dùng trước trên máy này. */
function hydrate(prev, account, settings) {
  const lib = settings.library || {};
  const sameAccount = prev.user?.id === account.user_id && !prev.user?.isGuest;
  return {
    ...DEFAULT_STATE,
    knownMoviesMap: prev.knownMoviesMap,
    interactions: sameAccount ? prev.interactions : [],
    chatHistory: sameAccount ? prev.chatHistory : [],
    previousTop10Ids: sameAccount ? prev.previousTop10Ids : [],
    user: {
      id: account.user_id,
      username: account.username,
      name: account.full_name || account.username,
      email: account.email,
      birthYear: settings.birth_year,
      allowAdult: Boolean(settings.birth_year) && new Date().getFullYear() - settings.birth_year >= 18,
      consentTelemetry: Boolean(settings.history_consent),
      onboardingCompleted: Boolean(settings.onboarding_completed),
      isGuest: false,
    },
    ratings: lib.ratings || {},
    impliedRatingIds: lib.implied_rating_ids || [],
    favorites: lib.favorites || [],
    dislikedIds: lib.disliked_ids || [],
    preferredGenres: lib.preferred_genres || [],
  };
}

const omitKey = (obj, key) => Object.fromEntries(Object.entries(obj).filter(([k]) => k !== String(key)));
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

  const refreshBackendStatus = useCallback(() => {
    checkBackendHealth().then((res) => setBackendStatus(res));
  }, []);

  useEffect(() => {
    let active = true;
    checkBackendHealth().then((res) => {
      if (active) setBackendStatus(res);
    });
    return () => {
      active = false;
    };
  }, []);

  const stateRef = useRef(state);
  useEffect(() => {
    stateRef.current = state;
  }, [state]);
  const lastSyncedRef = useRef(undefined); // undefined = chưa tải cài đặt từ máy chủ
  const impressionRef = useRef(null); // { id, movieIds } của Top 10 đang hiện
  // Tăng sau mỗi lần máy chủ ghi xong hành vi, để trang Hồ sơ tải lại
  const [profileVersion, setProfileVersion] = useState(0);
  const isAccount = Boolean(state.user && !state.user.isGuest);

  const showToast = useCallback((message, type = "success") => {
    const id = `${Date.now()}_${Math.random().toString(36).slice(2, 7)}`;
    setToasts((prev) => [...prev.slice(-2), { id, message, type }]);
    setTimeout(() => {
      setToasts((prev) => prev.filter((t) => t.id !== id));
    }, 3400);
  }, []);

  const historyOn = historyAllowed(state);

  // Mở lại trang khi còn token: lấy dữ liệu mới nhất của tài khoản
  useEffect(() => {
    if (!getToken()) return;
    (async () => {
      try {
        const account = await api.fetchMe();
        const current = stateRef.current;
        const unsynced =
          localStorage.getItem(UNSYNCED_KEY) === "1" && current.user?.id === account.user_id;
        const settings = unsynced
          ? await api.saveSettings(toSettings(current))
          : await api.fetchSettings();
        localStorage.removeItem(UNSYNCED_KEY);
        lastSyncedRef.current = JSON.stringify(settings);
        setState((p) => hydrate(p, account, settings));
      } catch {
        // 401 đã báo qua UNAUTHORIZED_EVENT; mất kết nối thì dùng tạm dữ liệu trên máy
      }
    })();
  }, []);

  // Đồng bộ lựa chọn lên máy chủ sau mỗi thay đổi
  useEffect(() => {
    if (!isAccount || lastSyncedRef.current === undefined || !getToken()) return undefined;
    const settings = toSettings(state);
    const key = JSON.stringify(settings);
    if (key === lastSyncedRef.current) return undefined;
    localStorage.setItem(UNSYNCED_KEY, "1");
    const push = (options) =>
      api
        .saveSettings(settings, options)
        .then(() => {
          lastSyncedRef.current = key;
          localStorage.removeItem(UNSYNCED_KEY);
        })
        .catch(() => {});
    const timer = setTimeout(push, 250);
    const onHide = () => push({ keepalive: true });
    window.addEventListener("pagehide", onHide);
    return () => {
      clearTimeout(timer);
      window.removeEventListener("pagehide", onHide);
    };
  }, [state, isAccount]);

  // Gửi hành vi vào bảng `interactions` (Trụ cột 3), chỉ khi có tài khoản và đã đồng ý
  const track = useCallback((movieId, action, sourceContext, extra = {}) => {
    const s = stateRef.current;
    if (!s.user || s.user.isGuest || !historyAllowed(s)) return;
    const shown = impressionRef.current;
    const fromTop10 = sourceContext === "top10_home" && shown?.movieIds.has(Number(movieId));
    const { context, ...fields } = extra;
    api
      .sendFeedback({
        movie_id: Number(movieId),
        action,
        impression_id: fromTop10 ? shown.id : null,
        context: { surface: sourceContext, ...context },
        ...fields,
      })
      .then(() => setProfileVersion((v) => v + 1))
      .catch(() => {});
  }, []);

  /** Ghi danh sách Top 10 vừa hiện (impression), mỗi danh sách một lần. */
  const trackTop10 = useCallback(async (items, modelVersion) => {
    const s = stateRef.current;
    const key = items.map((m) => m.movie_id).join(",");
    if (!key || !s.user || s.user.isGuest || !historyAllowed(s)) return;
    if (impressionRef.current?.key === key) return;
    impressionRef.current = { key, movieIds: new Set() };
    try {
      const res = await api.sendImpression({
        surface: "home",
        model_version: modelVersion || null,
        policy: "8_exploit_2_explore",
        items: items.map((m, i) => ({
          movie_id: m.movie_id,
          position: i + 1,
          score: m.score ?? null,
          is_exploration: Boolean(m.is_exploration),
          reason: (m.reason || "").slice(0, 200) || null,
        })),
      });
      impressionRef.current = {
        key,
        id: res.impression_id,
        movieIds: new Set(items.map((m) => m.movie_id)),
      };
    } catch {
      impressionRef.current = null;
    }
  }, []);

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

  // Tài khoản mở trên máy khác: lấy thông tin những phim đã lưu mà máy này chưa có
  useEffect(() => {
    const ids = [...new Set([...Object.keys(state.ratings).map(Number), ...state.favorites, ...state.dislikedIds])];
    const missing = ids.filter((id) => !FEATURED_MOVIE_MAP[id] && !state.knownMoviesMap[id]).slice(0, 200);
    if (!missing.length) return;
    api
      .fetchMovies(missing)
      .then((items) => rememberMovies(items.map(enrichMovieRecord)))
      .catch(() => {});
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [state.ratings, state.favorites, state.dislikedIds, rememberMovies]);

  const getMovieById = useCallback(
    (movieId) => FEATURED_MOVIE_MAP[Number(movieId)] || state.knownMoviesMap[Number(movieId)] || null,
    [state.knownMoviesMap]
  );

  /** Đăng ký; lựa chọn khách đã chọn trước đó được chuyển sang tài khoản mới. */
  const signUp = useCallback(
    async ({ username, password, name, email, birthYear, historyConsent }) => {
      const { access_token: token, user: account } = await api.register({ username, password, name, email });
      const prev = stateRef.current;
      const settings = {
        birth_year: Number(birthYear),
        history_consent: Boolean(historyConsent),
        // Khách đã chọn đủ phim trước khi đăng ký thì không hỏi lại
        onboarding_completed: Object.keys(prev.ratings).length >= 3,
        library: toLibrary(prev),
      };
      setToken(token);
      try {
        await api.saveSettings(settings, { token });
        lastSyncedRef.current = JSON.stringify(settings);
      } catch {
        lastSyncedRef.current = null; // lần đồng bộ kế tiếp sẽ gửi lại
      }
      setState((p) => hydrate(p, account, settings));
      showToast(`Chào mừng ${account.full_name || account.username} đến với CineMatch!`);
    },
    [showToast]
  );

  const signIn = useCallback(
    async ({ username, password }) => {
      const { access_token: token, user: account } = await api.login(username, password);
      setToken(token);
      let settings;
      try {
        settings = await api.fetchSettings();
      } catch (err) {
        setToken(null);
        throw err;
      }
      lastSyncedRef.current = JSON.stringify(settings);
      setState((p) => hydrate(p, account, settings));
      showToast(`Chào ${account.full_name || account.username}, mừng bạn quay lại.`);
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
            ...(prev.user || GUEST),
            onboardingCompleted: true,
          },
          preferredGenres: Array.from(new Set([...(prev.preferredGenres || []), ...selectedGenres])),
          ratings: nextRatings,
          impliedRatingIds: prev.impliedRatingIds.filter((id) => !selectedMovies.some((m) => m.movie_id === id)),
          interactions: withEvents(prev, newEvents),
        };
      });
      for (const m of selectedMovies) track(m.movie_id, "rating", "onboarding", { rating: 5 });
      showToast("Đã xong. Top 10 của bạn đã sẵn sàng.");
    },
    [showToast, track]
  );

  const skipOnboarding = useCallback(() => {
    setState((prev) => ({
      ...prev,
      user: {
        ...(prev.user || GUEST),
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
      track(mid, "rating", sourceContext, { rating: val });
      showToast(`Bạn chấm ${val} sao cho «${displayTitle(movie.title)}».`);
    },
    [showToast, track]
  );

  const toggleFavorite = useCallback(
    (movie, sourceContext = "home") => {
      const mid = Number(movie.movie_id);
      const added = !stateRef.current.favorites.includes(mid);
      setState((prev) => {
        const exists = !added;
        const nextFavs = exists
          ? prev.favorites.filter((x) => x !== mid)
          : [...prev.favorites, mid];
        const nextRatings = { ...prev.ratings };
        let implied = prev.impliedRatingIds;
        if (added && !nextRatings[mid]) {
          nextRatings[mid] = 4.5; // Tín hiệu Yêu thích (+0.6) -> phản ánh vào /api/recommend ngay
          implied = addId(implied, mid);
        } else if (!added && implied.includes(mid)) {
          // Bỏ khỏi danh sách thì bỏ luôn điểm hệ thống tự suy ra từ việc thêm
          delete nextRatings[mid];
          implied = implied.filter((id) => id !== mid);
        }
        return {
          ...prev,
          favorites: nextFavs,
          ratings: nextRatings,
          impliedRatingIds: implied,
          knownMoviesMap: { ...prev.knownMoviesMap, [mid]: movie },
          interactions: withEvents(prev, [
            {
              id: `fav_${mid}_${Date.now()}`,
              timestamp: new Date().toISOString(),
              context: sourceContext,
              action: added ? "them_yeu_thich" : "bo_yeu_thich",
              movieId: mid,
              movieTitle: movie.title,
              genres: movie.genres || [],
              signalWeight: added ? 0.6 : 0,
              outcome: added ? "Thêm vào Yêu thích (+0.6)" : "Bỏ khỏi Yêu thích (huỷ lần thêm)",
            },
          ]),
        };
      });
      track(mid, added ? "add_to_list" : "remove_from_list", sourceContext);
      const title = displayTitle(movie.title);
      showToast(
        added ? `Đã thêm «${title}» vào Danh sách của tôi.` : `Đã bỏ «${title}» khỏi Danh sách của tôi.`
      );
    },
    [showToast, track]
  );

  const dismissMovie = useCallback(
    (movie, sourceContext = "home") => {
      const mid = Number(movie.movie_id);
      setState((prev) => ({
        ...prev,
        dislikedIds: Array.from(new Set([...prev.dislikedIds, mid])),
        favorites: prev.favorites.filter((x) => x !== mid),
        // Điểm hệ thống tự suy ra (lúc thêm vào danh sách, xem trailer) không còn đúng; sao tự chấm thì giữ
        ratings: prev.impliedRatingIds.includes(mid) ? omitKey(prev.ratings, mid) : prev.ratings,
        impliedRatingIds: prev.impliedRatingIds.filter((id) => id !== mid),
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
      track(mid, "not_interested", sourceContext);
      showToast(`Đã ẩn «${displayTitle(movie.title)}» khỏi đề xuất.`);
    },
    [showToast, track]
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
      track(mid, "complete", "movie_detail", { context: { media: "trailer" } });
      showToast(`Đã ghi lại bạn xem hết trailer «${displayTitle(movie.title)}».`);
    },
    [showToast, historyOn, track]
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
    track(mid, "detail_view", "movie_detail", { context: { seconds } });
  }, [track]);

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
    setProfileVersion((v) => v + 1);
  }, []);

  const rateChatTurn = useCallback(
    (turnId, feedback) => {
      const weight = feedback === "helpful" ? 0.3 : -0.3;
      // Áp cho mọi phim trong câu trả lời (Kế hoạch bảng 5.1): click = +0.3, skip = −0.3 phía máy chủ
      const turn = stateRef.current.chatHistory.find((t) => t.id === turnId);
      for (const m of turn?.movies || []) {
        track(m.movie_id, feedback === "helpful" ? "click" : "skip", "chat_feedback", {
          context: { query: turn.query.slice(0, 200), feedback },
        });
      }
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
    [showToast, historyOn, track]
  );

  const updatePreviousTop10 = useCallback((movieIds) => {
    setState((prev) => {
      const prevKey = (prev.previousTop10Ids || []).join(",");
      const nextKey = movieIds.join(",");
      if (prevKey === nextKey) return prev;
      return { ...prev, previousTop10Ids: movieIds };
    });
  }, []);

  const clearHistory = useCallback(async () => {
    const { user } = stateRef.current;
    if (user && !user.isGuest) {
      try {
        await api.deleteServerHistory();
      } catch (err) {
        showToast(`Chưa xoá được lịch sử. ${err.message}`, "error");
        return;
      }
    }
    impressionRef.current = null;
    setState((prev) => ({
      ...DEFAULT_STATE,
      user: prev.user ? { ...prev.user, onboardingCompleted: true } : null,
    }));
    setProfileVersion((v) => v + 1);
    showToast("Đã xoá toàn bộ lịch sử và lựa chọn phim của bạn.");
  }, [showToast]);

  /** Xoá phiên trên máy này; dữ liệu tài khoản vẫn ở máy chủ cho lần đăng nhập sau. */
  const endSession = useCallback(() => {
    setToken(null);
    localStorage.removeItem(UNSYNCED_KEY);
    lastSyncedRef.current = undefined;
    impressionRef.current = null;
    setState((prev) => ({ ...DEFAULT_STATE, knownMoviesMap: prev.knownMoviesMap }));
  }, []);

  const logout = useCallback(async () => {
    const s = stateRef.current;
    if (s.user && !s.user.isGuest && localStorage.getItem(UNSYNCED_KEY) === "1") {
      await api.saveSettings(toSettings(s)).catch(() => {});
    }
    endSession();
    showToast("Đã đăng xuất.");
  }, [endSession, showToast]);

  useEffect(() => {
    const onUnauthorized = () => {
      if (!getToken()) return; // nhiều lời gọi cùng báo 401 thì chỉ xử lý một lần
      endSession();
      showToast("Phiên đăng nhập đã hết hạn. Bạn đăng nhập lại nhé.", "error");
    };
    window.addEventListener(UNAUTHORIZED_EVENT, onUnauthorized);
    return () => window.removeEventListener(UNAUTHORIZED_EVENT, onUnauthorized);
  }, [endSession, showToast]);

  // Tính hồ sơ sở thích thể loại & Top 5 phim ảnh hưởng nhất (Mục 5.4 - Trang Hồ sơ sở thích B9)
  const profileAnalytics = useMemo(() => {
    const genreScores = {};
    for (const g of state.preferredGenres || []) {
      genreScores[g] = (genreScores[g] || 0) + 0.8;
    }

    const events = dropSuperseded(state.interactions || []);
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
    backendStatus,
    backendRefresh: refreshBackendStatus,
    toasts,
    profileAnalytics,
    historyOn,
    setHistoryConsent,
    starRatings,
    showToast,
    rememberMovies,
    getMovieById,
    signUp,
    signIn,
    isAccount,
    profileVersion,
    trackTop10,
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
