import React, { useEffect, useState } from "react";
import { GENRE_VI_MAP } from "../data/featuredCatalog";

/**
 * Hiển thị ảnh phim chuẩn rạp:
 * - `variant="poster"` (mặc định cho thẻ phim): ưu tiên poster dọc 2:3 chính thức (`posterUrl`),
 *   dự phòng sang `thumbnailUrl` rồi poster điện ảnh tối giản nếu chưa có ảnh.
 * - `variant="backdrop"` (cho Billboard Hero): ưu tiên ảnh ngang 16:9 (`backdropUrl`).
 */
export default function MovieThumb({
  movie,
  className = "nf-thumb-img",
  preferHighRes = false,
  variant = "poster",
}) {
  const posterSrc = movie?.posterUrl || movie?.poster_url || null;
  const backdropSrc = movie?.backdropUrl || null;
  const thumbSrc = movie?.thumbnailUrl || null;

  const candidates =
    variant === "backdrop"
      ? (preferHighRes ? [backdropSrc, thumbSrc, posterSrc] : [thumbSrc, backdropSrc, posterSrc]).filter(Boolean)
      : [posterSrc, thumbSrc, backdropSrc].filter(Boolean);

  const primarySrc = candidates[0] || null;
  const [idx, setIdx] = useState(0);

  useEffect(() => {
    setIdx(0);
  }, [primarySrc, movie?.movie_id, variant]);

  const currentSrc = candidates[idx] || null;

  const handleError = () => {
    setIdx((prev) => prev + 1);
  };

  if (!currentSrc) {
    return (
      <div className={`${className} nf-thumb-fallback`}>
        <div
          style={{
            fontSize: "0.66rem",
            fontWeight: 800,
            color: "#e50914",
            letterSpacing: "0.14em",
            marginBottom: 6,
          }}
        >
          CINEMATCH {movie?.year ? `· ${movie.year}` : ""}
        </div>
        <div style={{ fontSize: "0.95rem", fontWeight: 800, color: "#fff", lineHeight: 1.25 }}>
          {movie?.title}
        </div>
        <div style={{ fontSize: "0.72rem", color: "#999", marginTop: 6 }}>
          {(movie?.genres || []).slice(0, 2).map((g) => GENRE_VI_MAP[g] || g).join(" • ")}
        </div>
      </div>
    );
  }

  return (
    <img
      src={currentSrc}
      alt={movie?.title || "Poster phim"}
      className={className}
      loading={preferHighRes ? "eager" : "lazy"}
      referrerPolicy="no-referrer"
      onError={handleError}
    />
  );
}
