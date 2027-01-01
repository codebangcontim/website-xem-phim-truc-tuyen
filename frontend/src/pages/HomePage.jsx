import React, { useEffect, useMemo, useRef, useState } from "react";
import { Link, Navigate, useSearchParams } from "react-router-dom";
import gsap from "gsap";
import { ArrowRight, Info, MessageSquareText, Play, RefreshCw } from "lucide-react";
import { fetchSimilar, findMovies } from "../api/accountApi";
import { getRecommendations, getSimilarMoviesLocal } from "../api/cinematchApi";
import { enrichMovieRecord, FEATURED_MOVIES, GENRE_VI_MAP } from "../data/featuredCatalog";
import { useUserSession } from "../context/UserSessionContext";
import MovieRow from "../components/MovieRow";
import MovieThumb from "../components/MovieThumb";
import { displayTitle } from "../lib/movieText";
import "./HomePage.css";

const CHAT_PROMPTS = [
  "Phim hài nhẹ nhàng khoảng 90 phút",
  "Tối nay hơi buồn, muốn xem phim ấm áp",
  "Phim khoa học viễn tưởng giống The Matrix",
];

const ROW_SIZE = 16;
const browse = async (params) => (await findMovies({ limit: 40, ...params })).items;

const SeeAll = ({ to }) => (
  <Link to={to} className="hm-all">
    Xem tất cả
  </Link>
);

/** Lấy phim từ kho (9.734 phim); mất kết nối thì dùng tạm 40 phim nổi bật có sẵn trên máy. */
function useMovies(load, fallback, key) {
  const [movies, setMovies] = useState([]);
  useEffect(() => {
    let active = true;
    load()
      .then((items) => items.map(enrichMovieRecord))
      .catch(fallback)
      .then((items) => active && setMovies(items));
    return () => {
      active = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);
  return movies;
}

const byRating = (a, b) => (b.rating || 0) - (a.rating || 0);

export default function HomePage() {
  const [searchParams] = useSearchParams();
  const queryText = (searchParams.get("q") || "").trim();

  const {
    user,
    ratings,
    dislikedIds,
    preferredGenres,
    previousTop10Ids,
    interactions,
    rememberMovies,
    updatePreviousTop10,
    getMovieById,
    favorites,
    profileAnalytics,
    trackTop10,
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
    trackTop10(res.items, res.model_version);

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

  const heroReady = recState.items.length > 0 || !recState.loading;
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
  }, [queryText, heroReady]);

  const hidden = useMemo(() => new Set(dislikedIds), [dislikedIds]);
  const featured = (filter) => () => FEATURED_MOVIES.filter(filter).sort(byRating).slice(0, ROW_SIZE);

  // Hai phim bạn thích gần nhất (≥ 4 sao) làm mốc cho hàng "Vì bạn thích …"
  const anchors = useMemo(() => {
    const liked = Object.entries(ratings)
      .filter(([, r]) => Number(r) >= 4)
      .map(([id]) => Number(id));
    const recent = interactions.filter((ev) => liked.includes(ev.movieId)).map((ev) => ev.movieId);
    return [...new Set([...recent, ...liked.reverse()])].slice(0, 2);
  }, [ratings, interactions]);

  const [similarRows, setSimilarRows] = useState([]);
  const anchorKey = anchors.join(",");
  useEffect(() => {
    let active = true;
    Promise.all(
      anchors.map(async (id) => {
        const anchor = getMovieById(id);
        if (!anchor) return null;
        const movies = await fetchSimilar(id, 20).catch(() => getSimilarMoviesLocal(anchor, 14));
        return { anchor, movies: movies.map(enrichMovieRecord) };
      })
    ).then((rows) => active && setSimilarRows(rows.filter(Boolean)));
    return () => {
      active = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [anchorKey]);

  const becauseYouLikedRows = similarRows
    .map(({ anchor, movies }) => ({
      anchor,
      movies: movies
        .filter((m) => !hidden.has(m.movie_id) && !ratings[m.movie_id])
        .slice(0, ROW_SIZE)
        .map((m) => ({ ...m, reason: `Nội dung gần với «${displayTitle(anchor.title)}»` })),
    }))
    .filter((row) => row.movies.length >= 4);

  const myListMovies = useMemo(
    () => favorites.map((id) => getMovieById(id)).filter(Boolean),
    [favorites, getMovieById]
  );

  // Hai thể loại hợp gu nhất (từ hồ sơ sở thích), mỗi thể loại một hàng
  const topGenres = useMemo(() => {
    const fromProfile = profileAnalytics.genreChartData
      .filter((g) => g.score > 0 && g.genre !== "IMAX")
      .map((g) => g.genre);
    return (fromProfile.length ? fromProfile : preferredGenres).slice(0, 2);
  }, [profileAnalytics.genreChartData, preferredGenres]);

  const genreMovies = [
    useMovies(
      async () => (topGenres[0] ? browse({ genre: topGenres[0] }) : []),
      featured((m) => m.genres.includes(topGenres[0])),
      topGenres[0]
    ),
    useMovies(
      async () => (topGenres[1] ? browse({ genre: topGenres[1] }) : []),
      featured((m) => m.genres.includes(topGenres[1])),
      topGenres[1]
    ),
  ];
  const visible = (movies) => movies.filter((m) => !hidden.has(m.movie_id)).slice(0, ROW_SIZE);
  const genreRows = topGenres
    .map((genre, i) => {
      const vi = (GENRE_VI_MAP[genre] || genre).toLowerCase();
      return {
        genre,
        title: `Phim ${vi} hợp gu bạn`,
        movies: visible(genreMovies[i].filter((m) => !ratings[m.movie_id])).map((m) => ({
          ...m,
          reason: `Bạn hay xem phim ${vi}`,
        })),
      };
    })
    .filter((row) => row.movies.length >= 4);

  const shortMovies = visible(
    useMovies(
      () => browse({ max_runtime: 100 }),
      featured((m) => m.runtime > 0 && m.runtime <= 100),
      "short"
    )
  ).map((m) => ({ ...m, reason: `Dài ${Math.round(m.runtime)} phút` }));
  const trendingMovies = visible(
    useMovies(() => browse({ sort: "popular" }), featured(() => true), "popular")
  );
  const classicMovies = visible(
    useMovies(
      () => browse({ to_year: 1979 }),
      featured((m) => m.year && m.year < 1980),
      "classic"
    )
  );

  // Chờ có Top 10 rồi mới hiện, tránh nháy một phim khác trong lúc tải
  const heroMovie = recState.items[0] || (recState.loading ? null : FEATURED_MOVIES[0]);

  const hasPersonalSignals =
    Object.keys(ratings).length > 0 || preferredGenres.length > 0;

  // Link tìm kiếm cũ (/?q=...) nay nằm ở trang Kho phim
  if (queryText) return <Navigate to={`/browse?q=${encodeURIComponent(queryText)}`} replace />;

  return (
    <div className="hm">
      {/* HERO: phim số 1 trong Top 10 */}
      <section className="hm-hero" aria-busy={!heroMovie}>
        {heroMovie && (
          <>
            {/* Nền: chính poster làm nhoè để lấy màu, không dùng ảnh kéo giãn */}
            <div className="hm-hero__bg" key={heroMovie.movie_id} aria-hidden="true">
              <MovieThumb movie={heroMovie} className="" />
            </div>
            <div ref={heroBoxRef} className="hm-hero__inner">
              <div className="hm-hero__text">
                <p className="hm-hero-label hero-stagger">
                  {hasPersonalSignals ? "Số 1 trong Top 10 của bạn" : "Gợi ý hôm nay trên CineMatch"}
                </p>
                <h1 className="nf-hero-title hero-stagger">{displayTitle(heroMovie.title)}</h1>
                <div className="nf-hero-meta hero-stagger">
                  {heroMovie.year && <span>{heroMovie.year}</span>}
                  {heroMovie.runtime && <span>{Math.round(heroMovie.runtime)} phút</span>}
                  <span className="hm-hero__genres">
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
                {heroMovie.overview && (
                  <p className="nf-hero-overview hero-stagger">{heroMovie.overview}</p>
                )}
                <div className="hm-hero__actions hero-stagger">
                  {heroMovie.trailerId && (
                    <Link to={`/movie/${heroMovie.movie_id}`} className="nf-btn nf-btn-white">
                      <Play size={18} fill="currentColor" aria-hidden="true" />
                      Xem trailer
                    </Link>
                  )}
                  <Link
                    to={`/movie/${heroMovie.movie_id}`}
                    className={`nf-btn ${heroMovie.trailerId ? "nf-btn-secondary" : "nf-btn-white"}`}
                  >
                    <Info size={18} aria-hidden="true" />
                    Thông tin phim
                  </Link>
                </div>
              </div>
              <Link
                to={`/movie/${heroMovie.movie_id}`}
                className="hm-hero__poster"
                aria-label={displayTitle(heroMovie.title)}
              >
                <MovieThumb movie={heroMovie} className="" large />
              </Link>
            </div>
          </>
        )}
      </section>

      {/* CÁC HÀNG PHIM */}
      <div className="nf-main-wrap hm-rows">
        <MovieRow
          title="Top 10 dành cho bạn hôm nay"
          subtitle={
            hasPersonalSignals
              ? "Xếp theo gu của bạn. Hai phim cuối giúp bạn thử thể loại mới."
              : "Chọn vài phim bạn thích để danh sách này thành của riêng bạn."
          }
          movies={recState.items}
          ranked
          newlyEnteredIds={newlyEnteredIds}
          sourceContext="top10_home"
          actionSlot={
            <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
              {!hasPersonalSignals && (
                <Link to="/onboarding" className="nf-btn nf-btn-red nf-btn-sm">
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
            sourceContext="because_you_liked"
          />
        ))}

        {genreRows.map((row) => (
          <MovieRow
            key={row.genre}
            title={row.title}
            movies={row.movies}
            sourceContext={`genre_${row.genre}`}
            actionSlot={<SeeAll to={`/browse?genre=${encodeURIComponent(row.genre)}`} />}
          />
        ))}

        <MovieRow
          title="Phim hay dưới 100 phút"
          movies={shortMovies}
          sourceContext="short_runtime"
        />

        <MovieRow
          title="Thịnh hành trên CineMatch"
          movies={trendingMovies}
          sourceContext="trending"
          actionSlot={<SeeAll to="/browse" />}
        />

        <MovieRow
          title="Kinh điển trước năm 1980"
          movies={classicMovies}
          sourceContext="classics"
          actionSlot={<SeeAll to="/browse?year=cu&sort=rating" />}
        />
      </div>
    </div>
  );
}
