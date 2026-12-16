import React, { useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import {
  ArrowLeft,
  Check,
  CheckCircle2,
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
import MovieThumb from "../components/MovieThumb";

export default function MovieDetailPage() {
  const { id } = useParams();
  const navigate = useNavigate();
  const {
    getMovieById,
    ratings,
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
    if (!movieId) return undefined;
    const timer = setInterval(() => {
      setDwellSeconds((prev) => prev + 1);
    }, 1000);
    return () => clearInterval(timer);
  }, [movieId]);

  useEffect(() => {
    if (movie && dwellSeconds >= 30 && !dwellLoggedRef.current) {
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
        reason: `Tương đồng thể loại & nội dung với «${movie.title}»`,
      }));
  }, [movie, dislikedIds]);

  if (!movie) {
    return (
      <div className="nf-main-wrap nf-page-offset">
        <div className="nf-panel" style={{ textAlign: "center", padding: 48 }}>
          <h1 style={{ margin: "0 0 10px" }}>Không tìm thấy phim #{id}</h1>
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

  const currentRating = ratings[movie.movie_id] || 0;
  const isFav = favorites.includes(movie.movie_id);

  const handleDismiss = () => {
    dismissMovie(movie, "movie_detail");
    navigate("/");
  };

  return (
    <div className="nf-main-wrap nf-page-offset">
      <div style={{ marginBottom: 18 }}>
        <Link to="/" className="nf-btn nf-btn-outline nf-btn-sm">
          <ArrowLeft size={14} /> Quay lại Trang chủ
        </Link>
      </div>

      <div
        className="nf-panel"
        style={{
          display: "grid",
          gridTemplateColumns: "minmax(0, 1.45fr) minmax(0, 0.95fr)",
          gap: 28,
          padding: 28,
          marginBottom: 40,
        }}
      >
        {/* Trái: Trailer YouTube & Thông tin điện ảnh */}
        <div>
          <div style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap", marginBottom: 10, fontSize: "0.86rem" }}>
            <span className="nf-match-score">97% Hợp gu</span>
            {movie.year && <span>{movie.year}</span>}
            {movie.runtime && <span>{Math.round(movie.runtime)} phút</span>}
            <span className="nf-hd-tag">HD</span>
            <span style={{ color: "var(--nf-text-secondary)" }}>
              {(movie.genres || []).map((g) => GENRE_VI_MAP[g] || g).join(" • ")}
            </span>
          </div>

          <h1 style={{ margin: "0 0 12px", fontSize: "2rem", fontWeight: 800, lineHeight: 1.15 }}>
            {movie.title}
          </h1>

          <p style={{ color: "#d4d4d4", lineHeight: 1.65, margin: "0 0 18px", fontSize: "0.95rem" }}>
            {movie.overview}
          </p>

          <div
            style={{
              display: "flex",
              gap: 24,
              flexWrap: "wrap",
              marginBottom: 20,
              fontSize: "0.86rem",
              color: "var(--nf-text-secondary)",
            }}
          >
            <div>
              <span style={{ color: "var(--nf-text-muted)" }}>Đạo diễn: </span>
              <strong style={{ color: "#fff" }}>{movie.director || "Đang cập nhật"}</strong>
            </div>
            <div>
              <span style={{ color: "var(--nf-text-muted)" }}>Diễn viên: </span>
              <strong style={{ color: "#fff" }}>
                {movie.cast?.length ? movie.cast.join(", ") : "Đang cập nhật từ TMDB"}
              </strong>
            </div>
          </div>

          {movie.trailerId ? (
            <div>
              <iframe
                className="nf-trailer-frame"
                src={`https://www.youtube.com/embed/${movie.trailerId}`}
                title={`Trailer ${movie.title}`}
                allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture"
                allowFullScreen
              />
              <div
                style={{
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "center",
                  marginTop: 12,
                  flexWrap: "wrap",
                  gap: 10,
                }}
              >
                <span style={{ fontSize: "0.8rem", color: "var(--nf-text-muted)" }}>
                  Trailer nhúng chính thức từ YouTube · Không tự động phát.
                </span>
                <button
                  type="button"
                  className="nf-btn nf-btn-outline nf-btn-sm"
                  onClick={() => recordTrailerComplete(movie)}
                >
                  <PlayCircle size={15} /> Đánh dấu đã xem hết trailer (+0.6)
                </button>
              </div>
            </div>
          ) : (
            <div style={{ position: "relative", borderRadius: 6, overflow: "hidden", aspectRatio: "16 / 9" }}>
              <MovieThumb movie={movie} preferHighRes />
              <div
                style={{
                  position: "absolute",
                  inset: 0,
                  background: "rgba(0,0,0,0.68)",
                  display: "flex",
                  flexDirection: "column",
                  alignItems: "center",
                  justifyContent: "center",
                  gap: 12,
                  padding: 20,
                  textAlign: "center",
                }}
              >
                <div style={{ fontWeight: 700 }}>Chưa có link trailer nhúng trực tiếp cho phim này</div>
                <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
                  <a
                    href={`https://www.youtube.com/results?search_query=${encodeURIComponent(`${movie.title} official trailer`)}`}
                    target="_blank"
                    rel="noreferrer"
                    className="nf-btn nf-btn-white nf-btn-sm"
                  >
                    <ExternalLink size={14} /> Tìm trailer trên YouTube
                  </a>
                  <button
                    type="button"
                    className="nf-btn nf-btn-outline nf-btn-sm"
                    onClick={() => recordTrailerComplete(movie)}
                  >
                    Ghi nhận đã xem (+0.6)
                  </button>
                </div>
              </div>
            </div>
          )}
        </div>

        {/* Phải: Phản hồi người dùng (Trụ cột 3) */}
        <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
          <div className="nf-panel" style={{ background: "#202020" }}>
            <h2 style={{ margin: "0 0 6px", fontSize: "1.08rem" }}>Đánh giá phim này</h2>
            <p style={{ margin: "0 0 14px", fontSize: "0.84rem", color: "var(--nf-text-secondary)" }}>
              Mỗi đánh giá cập nhật hồ sơ sở thích ngay lập tức và làm đổi thứ tự Top 10 khi bạn về Trang chủ.
            </p>

            <div style={{ display: "flex", alignItems: "center", gap: 4, marginBottom: 16 }}>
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
                    aria-label={`Đánh giá ${star} sao`}
                  >
                    <Star size={30} fill={active ? "currentColor" : "none"} />
                  </button>
                );
              })}
              <span style={{ marginLeft: 8, fontWeight: 700, color: "#fff" }}>
                {currentRating ? `${currentRating}/5 sao` : "Chưa chấm"}
              </span>
            </div>

            <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
              <button
                type="button"
                className={`nf-btn ${isFav ? "nf-btn-white" : "nf-btn-outline"}`}
                onClick={() => toggleFavorite(movie, "movie_detail")}
              >
                {isFav ? <Check size={16} /> : <Plus size={16} />}
                {isFav ? "Đã có trong Danh sách của tôi" : "Thêm vào Danh sách Yêu thích (+0.6)"}
              </button>

              <button type="button" className="nf-btn nf-btn-danger" onClick={handleDismiss}>
                <ThumbsDown size={16} />
                Không quan tâm (−1.0 · Ẩn khỏi đề xuất)
              </button>
            </div>
          </div>

          <div
            className="nf-panel"
            style={{
              background: "rgba(70, 211, 105, 0.07)",
              borderColor: "rgba(70, 211, 105, 0.25)",
              fontSize: "0.84rem",
              lineHeight: 1.55,
            }}
          >
            <div
              style={{
                fontWeight: 700,
                color: "#46d369",
                marginBottom: 4,
                display: "flex",
                alignItems: "center",
                gap: 6,
              }}
            >
              <CheckCircle2 size={15} /> Ghi nhận tương tác (Trụ cột 3)
            </div>
            <div style={{ color: "#e5e5e5" }}>
              Thời gian ở trang: <strong>{dwellSeconds} giây</strong>
              {dwellSeconds >= 30 ? (
                <span style={{ color: "#46d369" }}> — Đã ghi tín hiệu quan tâm (+0.2).</span>
              ) : (
                <span style={{ color: "var(--nf-text-secondary)" }}>
                  {" "}
                  (Đủ 30 giây tự ghi +0.2; dưới 10 giây = trung tính 0).
                </span>
              )}
            </div>
            <div style={{ marginTop: 10 }}>
              <Link to="/me/profile" style={{ color: "#ffffff", textDecoration: "underline", fontWeight: 600 }}>
                Xem hồ sơ sở thích cập nhật ngay →
              </Link>
            </div>
          </div>
        </div>
      </div>

      {/* Phim tương tự */}
      <section>
        <div className="nf-row-header">
          <div>
            <h2 className="nf-row-title">Nội dung tương tự «{movie.title}»</h2>
            <p className="nf-row-sub">Lọc theo độ tương đồng nội dung (TF-IDF + Cosine – Tầng 1a).</p>
          </div>
        </div>
        <div className="nf-grid">
          {similarMovies.map((m) => (
            <MovieCard
              key={m.movie_id}
              movie={m}
              showReason
              sourceContext="similar_movies"
              inGrid
            />
          ))}
        </div>
      </section>
    </div>
  );
}
