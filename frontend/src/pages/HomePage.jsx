import React, { useEffect, useMemo, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import gsap from "gsap";
import { ArrowRight, Info, MessageSquareText, Play, RefreshCw } from "lucide-react";
import { getRecommendations, getSimilarMoviesLocal } from "../api/cinematchApi";
import { FEATURED_MOVIES, GENRE_VI_MAP } from "../data/featuredCatalog";
import { useUserSession } from "../context/UserSessionContext";
import MovieCard from "../components/MovieCard";
import MovieRow from "../components/MovieRow";
import MovieThumb from "../components/MovieThumb";
import { displayTitle } from "../lib/movieText";
import "./HomePage.css";

const CHAT_PROMPTS = [
  "Phim hài nhẹ nhàng khoảng 90 phút",
  "Tối nay hơi buồn, muốn xem phim ấm áp",
  "Phim khoa học viễn tưởng giống The Matrix",
];

const byRating = (a, b) => (b.rating || 0) - (a.rating || 0);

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
    favorites,
    profileAnalytics,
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

  // Phim bạn thích gần nhất (≥ 4 sao) làm mốc cho các hàng "Vì bạn thích …"
  const anchorLikedMovies = useMemo(() => {
    const likedEntries = Object.entries(ratings)
      .map(([id, r]) => [Number(id), Number(r)])
      .filter(([, r]) => r >= 4.0);
    const found = [];
    for (let i = likedEntries.length - 1; i >= 0 && found.length < 2; i -= 1) {
      const m = getMovieById(likedEntries[i][0]);
      if (m && FEATURED_MOVIES.some((f) => f.movie_id === m.movie_id)) found.push(m);
    }
    return found;
  }, [ratings, getMovieById]);

  const becauseYouLikedRows = useMemo(() => {
    const excluded = new Set([...dislikedIds, ...Object.keys(ratings).map(Number)]);
    return anchorLikedMovies
      .map((anchor) => ({
        anchor,
        movies: getSimilarMoviesLocal(anchor, 14)
          .filter((m) => !excluded.has(m.movie_id))
          .slice(0, 10)
          .map((m) => ({ ...m, reason: `Cùng thể loại với «${displayTitle(anchor.title)}»` })),
      }))
      .filter((row) => row.movies.length >= 4);
  }, [anchorLikedMovies, dislikedIds, ratings]);

  const visibleCatalog = useMemo(() => {
    const excluded = new Set(dislikedIds);
    return catalogMovies.filter((m) => !excluded.has(m.movie_id));
  }, [catalogMovies, dislikedIds]);

  const myListMovies = useMemo(
    () => favorites.map((id) => getMovieById(id)).filter(Boolean),
    [favorites, getMovieById]
  );

  // Hai thể loại hợp gu nhất (từ hồ sơ sở thích), mỗi thể loại một hàng
  const genreRows = useMemo(() => {
    const topGenres = profileAnalytics.genreChartData
      .filter((g) => g.score > 0 && g.genre !== "IMAX")
      .slice(0, 2)
      .map((g) => g.genre);
    const seenGenres = topGenres.length ? topGenres : preferredGenres.slice(0, 2);
    return seenGenres
      .map((genre) => {
        const vi = GENRE_VI_MAP[genre] || genre;
        return {
          genre,
          title: `Phim ${vi.toLowerCase()} hợp gu bạn`,
          movies: visibleCatalog
            .filter((m) => (m.genres || []).includes(genre))
            .sort(byRating)
            .slice(0, 12)
            .map((m) => ({ ...m, reason: `Bạn hay xem phim ${vi.toLowerCase()}` })),
        };
      })
      .filter((row) => row.movies.length >= 4);
  }, [profileAnalytics.genreChartData, preferredGenres, visibleCatalog]);

  const shortMovies = useMemo(
    () =>
      visibleCatalog
        .filter((m) => Number(m.runtime) > 0 && Number(m.runtime) <= 120)
        .sort(byRating)
        .slice(0, 12)
        .map((m) => ({ ...m, reason: `Dài ${Math.round(m.runtime)} phút` })),
    [visibleCatalog]
  );

  const classicMovies = useMemo(
    () =>
      visibleCatalog
        .filter((m) => Number(m.year) > 0 && Number(m.year) < 2000)
        .sort(byRating)
        .slice(0, 12),
    [visibleCatalog]
  );

  const trendingMovies = useMemo(() => {
    return [...visibleCatalog]
      .sort((a, b) => Number(Boolean(b.isCustomAdmin)) - Number(Boolean(a.isCustomAdmin)) || b.rating - a.rating)
      .slice(0, 12)
      .map((m) => ({
        ...m,
        reason: m.isCustomAdmin
          ? "Phim mới cập nhật từ kho CineMatch"
          : "Được nhiều người xem chấm điểm cao",
      }));
  }, [visibleCatalog]);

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

  const heroYear = heroMovie.year || (String(heroMovie.title).match(/\((\d{4})\)/) || [])[1];

  return (
    <div className="hm">
      {/* HERO: phim số 1 trong Top 10 */}
      <section className="nf-hero">
        <MovieThumb movie={heroMovie} className="nf-hero-backdrop" preferHighRes variant="backdrop" />
        <div className="nf-hero-vignette" />

        <div className="nf-hero-content">
          <div ref={heroBoxRef} className="nf-hero-box">
            <p className="hm-hero-label hero-stagger">
              {hasPersonalSignals ? "Số 1 trong Top 10 của bạn" : "Gợi ý hôm nay trên CineMatch"}
            </p>

            <h1 className="nf-hero-title hero-stagger">{displayTitle(heroMovie.title)}</h1>

            <div className="nf-hero-meta hero-stagger">
              {heroYear && <span>{heroYear}</span>}
              {heroMovie.runtime && <span>{Math.round(heroMovie.runtime)} phút</span>}
              <span style={{ color: "var(--nf-text-secondary)", fontWeight: 500 }}>
                {(heroMovie.genres || [])
                  .filter((g) => g !== "IMAX")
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
                Xem trailer
              </Link>
              <Link to={`/movie/${heroMovie.movie_id}`} className="nf-btn nf-btn-secondary">
                <Info size={18} />
                Thông tin phim
              </Link>
            </div>
          </div>
        </div>
      </section>

      {/* CÁC HÀNG PHIM */}
      <div className="nf-main-wrap hm-rows">
        <MovieRow
          title="Top 10 dành cho bạn hôm nay"
          subtitle={
            hasPersonalSignals
              ? "Xếp theo gu của bạn, mỗi phim kèm lý do. Hai phim cuối giúp bạn thử thể loại mới."
              : "Chọn vài phim bạn thích để danh sách này thành của riêng bạn."
          }
          movies={recState.items}
          ranked
          newlyEnteredIds={newlyEnteredIds}
          showReason
          sourceContext="top10_home"
          actionSlot={
            <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
              {!hasPersonalSignals && (
                <Link to="/auth" className="nf-btn nf-btn-red nf-btn-sm">
                  Chọn phim bạn thích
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

        {myListMovies.length > 0 && (
          <MovieRow
            title="Danh sách của tôi"
            movies={myListMovies}
            showReason={false}
            sourceContext="my_list_home"
          />
        )}

        {/* Thẻ mời hỏi Chat AI (thay cho bộ lọc tâm trạng) */}
        <section className="hm-chat" aria-labelledby="hm-chat-title">
          <div className="hm-chat__text">
            <h2 id="hm-chat-title" className="hm-chat__title">
              <MessageSquareText size={22} aria-hidden="true" />
              Tìm phim bằng một câu hỏi
            </h2>
            <p className="hm-chat__sub">
              Nói tâm trạng hoặc thời gian rảnh, Chat AI chọn 5 phim có sẵn trong kho theo gu của bạn.
            </p>
          </div>
          <ul className="hm-chat__prompts">
            {CHAT_PROMPTS.map((q) => (
              <li key={q}>
                <Link to={`/chat?q=${encodeURIComponent(q)}`} className="hm-prompt">
                  <span>{q}</span>
                  <ArrowRight size={16} aria-hidden="true" className="hm-prompt__arrow" />
                </Link>
              </li>
            ))}
          </ul>
        </section>

        {becauseYouLikedRows.map((row) => (
          <MovieRow
            key={row.anchor.movie_id}
            title={`Vì bạn thích ${displayTitle(row.anchor.title)}`}
            movies={row.movies}
            showReason
            sourceContext="because_you_liked"
          />
        ))}

        {genreRows.map((row) => (
          <MovieRow
            key={row.genre}
            title={row.title}
            movies={row.movies}
            showReason
            sourceContext={`genre_${row.genre}`}
          />
        ))}

        <MovieRow
          title="Xem trọn trong 2 tiếng"
          subtitle="Phim dưới 120 phút, xếp theo điểm của người xem."
          movies={shortMovies}
          showReason
          sourceContext="short_runtime"
        />

        <MovieRow
          title="Thịnh hành trên CineMatch"
          movies={trendingMovies}
          showReason={false}
          sourceContext="trending"
        />

        <MovieRow
          title="Kinh điển trước năm 2000"
          movies={classicMovies}
          showReason={false}
          sourceContext="classics"
        />
      </div>
    </div>
  );
}
