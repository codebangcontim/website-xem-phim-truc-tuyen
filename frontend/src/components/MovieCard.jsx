import React from "react";
import { Link } from "react-router-dom";
import { Check, Compass, Play, Plus, X } from "lucide-react";
import { useUserSession } from "../context/UserSessionContext";
import MovieThumb from "./MovieThumb";

function movieMeta(movie) {
  const year = movie.year || (String(movie.title || "").match(/\((\d{4})\)/) || [])[1];
  const runtime = Number(movie.runtime) > 0 ? `${Math.round(movie.runtime)} phút` : null;
  return [year, runtime].filter(Boolean).join(" · ");
}

export default function MovieCard({
  movie,
  rank = null,
  isNew = false,
  showReason = true,
  sourceContext = "home",
  inGrid = false,
}) {
  const { favorites, starRatings, toggleFavorite, dismissMovie } = useUserSession();
  const isFav = favorites.includes(movie.movie_id);
  const userRating = starRatings[movie.movie_id];
  const meta = movieMeta(movie);

  const cardElement = (
    <article className="nf-card">
      <div className="nf-poster-wrap">
        <Link
          to={`/movie/${movie.movie_id}`}
          className="nf-poster-link"
          aria-label={movie.title}
          title={movie.title}
        >
          <MovieThumb movie={movie} variant="poster" />
        </Link>

        {(isNew || movie.is_exploration) && (
          <div className="nf-card-badges">
            {isNew && <span className="nf-badge nf-badge-red">MỚI</span>}
            {movie.is_exploration && (
              <span className="nf-badge nf-badge-explore">
                <Compass size={10} /> KHÁM PHÁ
              </span>
            )}
          </div>
        )}

        {/* Chỉ hiện thông tin & nút thao tác khi di chuột (hover) hoặc focus vào poster */}
        <div className="nf-poster-overlay">
          <Link to={`/movie/${movie.movie_id}`} className="nf-overlay-title" title={movie.title}>
            {movie.title}
          </Link>

          <div className="nf-overlay-meta">
            {meta && <span>{meta}</span>}
            {userRating && (
              <span style={{ color: "#e5a00d", fontWeight: 700 }}>• {userRating}★</span>
            )}
          </div>

          {showReason && movie.reason && (
            <div className={`nf-reason ${movie.is_exploration ? "explore" : ""}`}>
              {movie.reason}
            </div>
          )}

          <div className="nf-card-actions">
            <Link
              to={`/movie/${movie.movie_id}`}
              className="nf-icon-circle"
              style={{ background: "#ffffff", color: "#000000", borderColor: "#ffffff" }}
              title="Xem trailer & chi tiết"
              aria-label={`Xem trailer ${movie.title}`}
            >
              <Play size={12} fill="currentColor" style={{ marginLeft: 1 }} />
            </Link>

            <button
              type="button"
              className={`nf-icon-circle ${isFav ? "active" : ""}`}
              onClick={() => toggleFavorite(movie, sourceContext)}
              title={isFav ? "Bỏ khỏi Danh sách của tôi" : "Thêm vào Danh sách của tôi"}
              aria-label={isFav ? `Bỏ yêu thích ${movie.title}` : `Thêm ${movie.title} vào Yêu thích`}
            >
              {isFav ? <Check size={13} /> : <Plus size={14} />}
            </button>

            <button
              type="button"
              className="nf-icon-circle"
              onClick={() => dismissMovie(movie, sourceContext)}
              title="Không quan tâm, ẩn khỏi đề xuất"
              aria-label={`Không quan tâm ${movie.title}`}
            >
              <X size={13} />
            </button>
          </div>
        </div>
      </div>
    </article>
  );

  if (inGrid) return cardElement;

  return (
    <div className={`nf-card-slot ${rank !== null ? "ranked" : ""}`}>
      {rank !== null && (
        <span className="nf-rank-num" aria-hidden="true">
          {rank}
        </span>
      )}
      {cardElement}
    </div>
  );
}
