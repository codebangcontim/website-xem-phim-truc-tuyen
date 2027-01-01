import React, { useEffect, useMemo, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import gsap from "gsap";
import { Info, MessageSquareText, Play, RefreshCw } from "lucide-react";
import { getNewMovies, getRecommendations, getSimilarMoviesLocal } from "../api/cinematchApi";
import { FEATURED_MOVIES, GENRE_VI_MAP } from "../data/featuredCatalog";
import { useUserSession } from "../context/UserSessionContext";
import MovieCard from "../components/MovieCard";
import MovieRow from "../components/MovieRow";
import MovieThumb from "../components/MovieThumb";

export default function HomePage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const queryText = (searchParams.get("q") || "").trim();

  const {
    user,
    ratings,
    dislikedIds,
    preferredGenres,
    previousTop10Ids,
    catalogMovies,
    rememberMovies,
    updatePreviousTop10,
    getMovieById,
  } = useUserSession();

  const [recState, setRecState] = useState({
    loading: true,
    items: [],
    model_version: "",
    fallback_used: null,
    latency_ms: 0,
    source: "",
  });

  const [newlyEnteredIds, setNewlyEnteredIds] = useState(new Set());
  const [newMovies, setNewMovies] = useState([]);
  const prevIdsRef = useRef(previousTop10Ids || []);
  const heroBoxRef = useRef(null);

  const payloadKey = JSON.stringify({
    ratings,
    dislikedIds,
    preferredGenres,
    allowAdult: Boolean(user?.allowAdult),
  });

  const loadRecommendations = async () => {
    setRecState((prev) => ({ ...prev, loading: true }));
    const res = await getRecommendations({
      user_ratings: ratings,
      disliked_movie_ids: dislikedIds,
      preferred_genres: preferredGenres,
      allow_adult: Boolean(user?.allowAdult),
      top_k: 10,
      enable_exploration: true,
    });

    const newIds = res.items.map((m) => m.movie_id);
    const oldSet = new Set(prevIdsRef.current);
    const sameOrder =
      prevIdsRef.current.length === newIds.length &&
      prevIdsRef.current.every((id, idx) => id === newIds[idx]);
    if (oldSet.size > 0 && !sameOrder) {
      const fresh = new Set(newIds.filter((id) => !oldSet.has(id)));
      setNewlyEnteredIds(fresh);
      prevIdsRef.current = newIds;
    } else if (oldSet.size === 0) {
      prevIdsRef.current = newIds;
    }
    updatePreviousTop10(newIds);
    rememberMovies(res.items);

    setRecState({
      loading: false,
      items: res.items,
      model_version: res.model_version,
      fallback_used: res.fallback_used,
      latency_ms: res.latency_ms,
      source: res.source,
    });
  };

  useEffect(() => {
    loadRecommendations();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [payloadKey]);

  // Phim mới thêm từ trang quản trị (/admin) -> hiện ở hàng "Phim mới thêm gần đây"
  useEffect(() => {
    let active = true;
    getNewMovies({ limit: 12, allowAdult: Boolean(user?.allowAdult) }).then((res) => {
      if (!active) return;
      setNewMovies(res.items);
      rememberMovies(res.items);
    });
    return () => {
      active = false;
    };
  }, [user?.allowAdult, rememberMovies]);

  // Hero entrance một lần duy nhất khi tải trang (GSAP + tôn trọng prefers-reduced-motion)
  useEffect(() => {
    if (queryText || !heroBoxRef.current) return undefined;
    const mm = gsap.matchMedia();
    mm.add("(prefers-reduced-motion: no-preference)", () => {
      const ctx = gsap.context(() => {
        gsap.from(".hero-stagger", {
          y: 18,
          opacity: 0,
          duration: 0.55,
          stagger: 0.08,
          ease: "power3.out",
          clearProps: "transform,opacity",
        });
      }, heroBoxRef);
      return () => ctx.revert();
    });
    return () => mm.revert();
  }, [queryText]);

  const anchorLikedMovie = useMemo(() => {
    const likedEntries = Object.entries(ratings)
      .map(([id, r]) => [Number(id), Number(r)])
      .filter(([, r]) => r >= 4.0);
    for (let i = likedEntries.length - 1; i >= 0; i -= 1) {
      const found = getMovieById(likedEntries[i][0]);
      if (found) return found;
    }
    return null;
  }, [ratings, getMovieById]);

  const becauseYouLikedMovies = useMemo(() => {
    if (!anchorLikedMovie) return [];
    const excluded = new Set([
      anchorLikedMovie.movie_id,
      ...dislikedIds,
      ...Object.keys(ratings).map(Number),
    ]);
    return getSimilarMoviesLocal(anchorLikedMovie, 10)
      .filter((m) => !excluded.has(m.movie_id))
      .slice(0, 8)
      .map((m) => ({
        ...m,
        reason: `Tương đồng nội dung với «${anchorLikedMovie.title}»`,
      }));
  }, [anchorLikedMovie, dislikedIds, ratings]);

  const trendingMovies = useMemo(() => {
    const excluded = new Set(dislikedIds);
    return [...catalogMovies]
      .filter((m) => !excluded.has(m.movie_id))
      .sort((a, b) => Number(Boolean(b.isCustomAdmin)) - Number(Boolean(a.isCustomAdmin)) || b.rating - a.rating)
      .slice(0, 12)
      .map((m) => ({
        ...m,
        reason: m.isCustomAdmin
          ? "Phim mới cập nhật từ kho CineMatch"
          : "Đang thịnh hành trên toàn hệ thống",
      }));
  }, [catalogMovies, dislikedIds]);

  const searchResults = useMemo(() => {
    if (!queryText) return [];
    const lower = queryText.toLowerCase();
    return catalogMovies.filter((m) => {
      const inTitle = m.title.toLowerCase().includes(lower);
      const inGenres = m.genres.some(
        (g) =>
          g.toLowerCase().includes(lower) ||
          (GENRE_VI_MAP[g] || "").toLowerCase().includes(lower)
      );
      const inOverview = (m.overview || "").toLowerCase().includes(lower);
      return inTitle || inGenres || inOverview;
    });
  }, [catalogMovies, queryText]);

  const heroMovie = useMemo(() => {
    const firstWithArt = recState.items.find((m) => m.backdropUrl || m.thumbnailUrl);
    return recState.items[0] || firstWithArt || FEATURED_MOVIES[0];
  }, [recState.items]);

  const hasPersonalSignals =
    Object.keys(ratings).length > 0 || preferredGenres.length > 0;

  if (queryText) {
    return (
      <div className="nf-main-wrap nf-page-offset">
        <div className="nf-row-header">
          <div>
            <h1 className="nf-row-title" style={{ fontSize: "1.6rem" }}>
              Kết quả tìm kiếm cho «{queryText}» ({searchResults.length})
            </h1>
            <p className="nf-row-sub">
              Tìm trực tiếp trong kho phim CineMatch theo tên, thể loại hoặc nội dung.
            </p>
          </div>
          <button
            type="button"
            className="nf-btn nf-btn-outline nf-btn-sm"
            onClick={() => setSearchParams({})}
          >
            Quay lại Trang chủ
          </button>
        </div>

        {searchResults.length === 0 ? (
          <div className="nf-panel" style={{ textAlign: "center", padding: 48 }}>
            <p style={{ color: "var(--nf-text-secondary)", marginBottom: 18 }}>
              Không tìm thấy phim trùng khớp chính xác. Hãy mô tả tự nhiên với Chat AI để tìm theo tâm trạng hoặc nội dung.
            </p>
            <Link to="/chat" className="nf-btn nf-btn-red">
              <MessageSquareText size={16} /> Mở Chat AI tìm phim
            </Link>
          </div>
        ) : (
          <div className="nf-grid">
            {searchResults.map((m) => (
              <MovieCard
                key={m.movie_id}
                movie={m}
                showReason={false}
                sourceContext="search"
                inGrid
              />
            ))}
          </div>
        )}
      </div>
    );
  }

  return (
    <div>
      {/* FULL-BLEED NETFLIX BILLBOARD HERO */}
      <section className="nf-hero">
        <MovieThumb movie={heroMovie} className="nf-hero-backdrop" preferHighRes variant="backdrop" />
        <div className="nf-hero-vignette" />

        <div className="nf-hero-content">
          <div ref={heroBoxRef} className="nf-hero-box">
            <div className="nf-series-mark hero-stagger">
              <span className="nf-n-badge">C</span>
              <span>
                {hasPersonalSignals
                  ? `ĐỀ XUẤT #1 CHO BẠN · ${recState.model_version || "v4"}`
                  : "CINEMATCH TUYỂN CHỌN HÔM NAY"}
              </span>
            </div>

            <h1 className="nf-hero-title hero-stagger">{heroMovie.title}</h1>

            <div className="nf-hero-meta hero-stagger">
              <span className="nf-match-score">98% Hợp gu</span>
              {heroMovie.year && <span>{heroMovie.year}</span>}
              {heroMovie.runtime && <span>{Math.round(heroMovie.runtime)} phút</span>}
              <span className="nf-hd-tag">HD</span>
              <span style={{ color: "var(--nf-text-secondary)", fontWeight: 500 }}>
                {(heroMovie.genres || [])
                  .slice(0, 3)
                  .map((g) => GENRE_VI_MAP[g] || g)
                  .join(" • ")}
              </span>
            </div>

            {heroMovie.reason && (
              <div className="nf-hero-reason hero-stagger">{heroMovie.reason}</div>
            )}

            <p className="nf-hero-overview hero-stagger">{heroMovie.overview}</p>

            <div className="hero-stagger" style={{ display: "flex", gap: 12, flexWrap: "wrap" }}>
              <Link to={`/movie/${heroMovie.movie_id}`} className="nf-btn nf-btn-white">
                <Play size={18} fill="currentColor" />
                Phát Trailer
              </Link>
              <Link to={`/movie/${heroMovie.movie_id}`} className="nf-btn nf-btn-secondary">
                <Info size={18} />
                Thông tin chi tiết
              </Link>
            </div>
          </div>
        </div>
      </section>

      {/* DANH SÁCH HÀNG PHIM KIỂU NETFLIX */}
      <div className="nf-main-wrap" style={{ marginTop: -24, position: "relative", zIndex: 10 }}>
        {/* Hàng 1: TOP 10 DÀNH CHO BẠN */}
        <MovieRow
          title="Top 10 Dành Cho Bạn hôm nay"
          subtitle={`8 phim xếp hạng cao nhất (LightGBM ${recState.model_version || "v4"} · ${recState.latency_ms} ms) + 2 phim Khám phá chống buồng vang.`}
          movies={recState.items}
          ranked
          newlyEnteredIds={newlyEnteredIds}
          showReason
          sourceContext="top10_home"
          actionSlot={
            <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
              {!hasPersonalSignals && (
                <Link to="/auth" className="nf-btn nf-btn-red nf-btn-sm">
                  Chọn 3–5 phim yêu thích
                </Link>
              )}
              <button
                type="button"
                className="nf-btn nf-btn-outline nf-btn-sm"
                onClick={loadRecommendations}
                disabled={recState.loading}
              >
                <RefreshCw size={14} />
                {recState.loading ? "Đang tải..." : "Làm mới"}
              </button>
            </div>
          }
        />

        {/* Thanh mời dùng Chat AI (thay cho bộ lọc tâm trạng thủ công theo v3.1) */}
        <div
          className="nf-panel"
          style={{
            marginBottom: 40,
            padding: "16px 22px",
            borderLeft: "4px solid var(--nf-red)",
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            gap: 16,
            flexWrap: "wrap",
          }}
        >
          <div style={{ display: "flex", alignItems: "center", gap: 12, fontSize: "0.92rem" }}>
            <MessageSquareText size={20} color="#e50914" />
            <span>
              Bạn muốn tìm phim theo <strong>tâm trạng</strong> hoặc <strong>thời gian rảnh</strong> (ví dụ{" "}
              <em>“phim hài nhẹ nhàng khoảng 90 phút”</em>)? Hãy hỏi trực tiếp <strong>Chat AI</strong> – 100% phim trong kho.
            </span>
          </div>
          <Link to="/chat" className="nf-btn nf-btn-red nf-btn-sm">
            Mở Chat AI
          </Link>
        </div>

        {/* Hàng 2: VÌ BẠN THÍCH «PHIM» */}
        {anchorLikedMovie && becauseYouLikedMovies.length > 0 && (
          <MovieRow
            title={`Vì bạn thích «${anchorLikedMovie.title}»`}
            subtitle="Đề xuất theo độ tương đồng nội dung & thể loại từ lịch sử chấm điểm của bạn."
            movies={becauseYouLikedMovies}
            showReason
            sourceContext="because_you_liked"
          />
        )}

        {/* Hàng 3: THỊNH HÀNH */}
        <MovieRow
          title="Thịnh hành trên CineMatch"
          subtitle="Danh sách phổ biến (không cá nhân hoá) để đối chiếu trực tiếp với Top 10 riêng của bạn."
          movies={trendingMovies}
          showReason={false}
          sourceContext="trending"
        />

        {/* Hàng 4: PHIM MỚI THÊM TỪ QUẢN TRỊ */}
        <MovieRow
          title="Phim mới thêm gần đây"
          subtitle="Những phim vừa được thêm vào kho CineMatch từ trang quản trị."
          movies={newMovies.filter((m) => !dislikedIds.includes(m.movie_id))}
          showReason={false}
          sourceContext="new_movies"
        />
      </div>
    </div>
  );
}
