import React, { useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import {
  ArrowLeft,
  Check,
  ExternalLink,
  PlayCircle,
  Plus,
  Star,
  ThumbsDown,
} from "lucide-react";
import { getSimilarMoviesLocal } from "../api/cinematchApi";
import { GENRE_VI_MAP } from "../data/featuredCatalog";
import { useUserSession } from "../context/UserSessionContext";
import MovieCard from "../components/MovieCard";
import { displayTitle } from "../lib/movieText";
import "./MovieDetailPage.css";

const DWELL_SECONDS = 30; // Kế hoạch v3.1, bảng 5.1: ở trang > 30 giây = quan tâm yếu (+0.2)

/** Chỉ hiện đạo diễn / diễn viên khi kho có dữ liệu thật. */
const known = (v) => (v && !String(v).startsWith("Đang cập nhật") ? v : null);

export default function MovieDetailPage() {
  const { id } = useParams();
  const navigate = useNavigate();
  const {
    getMovieById,
    starRatings,
    historyOn,
    interactions,
    favorites,
    dislikedIds,
    rateMovie,
    toggleFavorite,
    dismissMovie,
    recordTrailerComplete,
    recordDetailDwell,
  } = useUserSession();

  const movie = getMovieById(Number(id));
  const movieId = movie?.movie_id;
  const [hoverStar, setHoverStar] = useState(0);
  const [dwellSeconds, setDwellSeconds] = useState(0);
  const dwellLoggedRef = useRef(false);

  useEffect(() => {
    setDwellSeconds(0);
    dwellLoggedRef.current = false;
    if (!movieId || !historyOn) return undefined; // chưa đồng ý thì không đo thời gian
    const timer = setInterval(() => {
      setDwellSeconds((prev) => prev + 1);
    }, 1000);
    return () => clearInterval(timer);
  }, [movieId, historyOn]);

  useEffect(() => {
    if (movie && dwellSeconds >= DWELL_SECONDS && !dwellLoggedRef.current) {
      dwellLoggedRef.current = true;
      recordDetailDwell(movie, dwellSeconds);
    }
  }, [dwellSeconds, movie, recordDetailDwell]);

  const similarMovies = useMemo(() => {
    if (!movie) return [];
    const excluded = new Set(dislikedIds);
    return getSimilarMoviesLocal(movie, 6)
      .filter((m) => !excluded.has(m.movie_id))
      .map((m) => ({
        ...m,
        reason: `Cùng thể loại với «${displayTitle(movie.title)}»`,
      }));
  }, [movie, dislikedIds]);

  if (!movie) {
    return (
      <div className="nf-main-wrap nf-page-offset">
        <div className="nf-panel" style={{ textAlign: "center", padding: 48 }}>
          <h1 style={{ margin: "0 0 10px" }}>Không tìm thấy phim này</h1>
          <p style={{ color: "var(--nf-text-secondary)", marginBottom: 20 }}>
            Hãy quay lại Trang chủ hoặc mô tả tên phim trong Chat AI.
          </p>
          <Link to="/" className="nf-btn nf-btn-red">
            Quay lại Trang chủ
          </Link>
        </div>
      </div>
    );
  }

  const currentRating = starRatings[movie.movie_id] || 0;
  const isFav = favorites.includes(movie.movie_id);

  const title = displayTitle(movie.title);
  const director = known(movie.director);
  const cast = (movie.cast || []).filter(known).join(", ");
  const meta = [
    movie.year,
    movie.runtime ? `${Math.round(movie.runtime)} phút` : null,
    (movie.genres || [])
      .filter((g) => g !== "IMAX")
      .map((g) => GENRE_VI_MAP[g] || g)
      .join(", "),
  ].filter(Boolean);

  const handleDismiss = () => {
    dismissMovie(movie, "movie_detail");
    navigate("/");
  };

  const trailerLogged = interactions.some(
    (ev) => ev.action === "xem_het_trailer" && ev.movieId === movie.movie_id
  );
  const markTrailerButton = historyOn && (
    <button
      type="button"
      className="nf-btn nf-btn-outline"
      disabled={trailerLogged}
      onClick={() => recordTrailerComplete(movie)}
    >
      {trailerLogged ? <Check size={17} aria-hidden="true" /> : <PlayCircle size={17} aria-hidden="true" />}
      {trailerLogged ? "Đã ghi bạn xem hết trailer" : "Tôi đã xem hết trailer"}
    </button>
  );

  return (
    <div className="md">
      <Link to="/" className="md-back">
        <ArrowLeft size={16} aria-hidden="true" /> Về trang chủ
      </Link>

      <div className="md-grid">
        <div>
          <h1 className="md-title">{title}</h1>
          <p className="md-meta">{meta.join(" · ")}</p>
          <p className="md-overview">{movie.overview}</p>

          {(director || cast) && (
            <dl className="md-credits">
              {director && (
                <>
                  <dt>Đạo diễn</dt>
                  <dd>{director}</dd>
                </>
              )}
              {cast && (
                <>
                  <dt>Diễn viên</dt>
                  <dd>{cast}</dd>
                </>
              )}
            </dl>
          )}

          <div className="md-media">
            {movie.trailerId ? (
              <iframe
                className="nf-trailer-frame"
                src={`https://www.youtube.com/embed/${movie.trailerId}`}
                title={`Trailer ${title}`}
                allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture"
                allowFullScreen
              />
            ) : (
              <div className="md-notrailer">
                <p>Kho chưa có trailer của phim này.</p>
                <a
                  href={`https://www.youtube.com/results?search_query=${encodeURIComponent(`${movie.title} official trailer`)}`}
                  target="_blank"
                  rel="noreferrer"
                  className="nf-btn nf-btn-white"
                >
                  <ExternalLink size={16} aria-hidden="true" /> Tìm trailer trên YouTube
                </a>
              </div>
            )}
            {markTrailerButton && <div className="md-media__row">{markTrailerButton}</div>}
          </div>
        </div>

        <aside className="md-side" aria-labelledby="md-rate">
          <div>
            <h2 id="md-rate" className="md-h2">
              Đánh giá phim này
            </h2>
            <p className="md-sub">Top 10 ở trang chủ đổi theo ngay sau khi bạn chấm.</p>
          </div>

          <div className="md-stars">
            {[1, 2, 3, 4, 5].map((star) => {
              const active = star <= (hoverStar || currentRating);
              return (
                <button
                  key={star}
                  type="button"
                  className={`nf-star-btn ${active ? "active" : ""}`}
                  onMouseEnter={() => setHoverStar(star)}
                  onMouseLeave={() => setHoverStar(0)}
                  onClick={() => rateMovie(movie, star, "movie_detail")}
                  aria-label={`Chấm ${star} sao`}
                  aria-pressed={star === currentRating}
                >
                  <Star size={28} fill={active ? "currentColor" : "none"} />
                </button>
              );
            })}
            <span className="md-stars__value">
              {currentRating ? `Bạn chấm ${currentRating} sao` : "Chưa chấm"}
            </span>
          </div>

          <div className="md-actions">
            <button
              type="button"
              className={`nf-btn ${isFav ? "nf-btn-white" : "nf-btn-outline"}`}
              aria-pressed={isFav}
              onClick={() => toggleFavorite(movie, "movie_detail")}
            >
              {isFav ? <Check size={16} aria-hidden="true" /> : <Plus size={16} aria-hidden="true" />}
              {isFav ? "Đã có trong Danh sách của tôi" : "Thêm vào Danh sách của tôi"}
            </button>
            <button type="button" className="nf-btn nf-btn-outline" onClick={handleDismiss}>
              <ThumbsDown size={16} aria-hidden="true" />
              Không quan tâm, ẩn phim này
            </button>
          </div>

          <p className="md-note">
            {historyOn
              ? "CineMatch ghi lại phim bạn xem kỹ để đề xuất sát gu hơn. "
              : "Lưu lịch sử đang tắt, lượt xem trang này không được ghi lại. "}
            <Link to="/me/profile">Xem Hồ sơ sở thích</Link>
          </p>

          {/* Bằng chứng Trụ cột 3 cho demo, thu gọn mặc định */}
          {historyOn && (
            <details className="md-tech">
              <summary>Chi tiết kỹ thuật</summary>
              <p>
                Thời gian ở trang: {dwellSeconds} giây.{" "}
                {dwellSeconds >= DWELL_SECONDS
                  ? "Đã ghi tín hiệu quan tâm yếu (+0.2)."
                  : `Đủ ${DWELL_SECONDS} giây sẽ ghi tín hiệu +0.2.`}{" "}
                Trọng số khác: 4–5 sao +1.0, xem hết trailer hoặc thêm vào danh sách +0.6, 1–2 sao −0.5,
                không quan tâm −1.0.
              </p>
            </details>
          )}
        </aside>
      </div>

      {similarMovies.length > 0 && (
        <section aria-labelledby="md-similar">
          <h2 id="md-similar" className="nf-row-title" style={{ marginBottom: 14 }}>
            Phim tương tự
          </h2>
          <div className="nf-grid">
            {similarMovies.map((m) => (
              <MovieCard key={m.movie_id} movie={m} showReason sourceContext="similar_movies" inGrid />
            ))}
          </div>
        </section>
      )}
    </div>
  );
}
