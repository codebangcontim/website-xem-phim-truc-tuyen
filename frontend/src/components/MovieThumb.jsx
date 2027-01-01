import React, { useEffect, useState } from "react";
import { GENRE_VI_MAP } from "../data/featuredCatalog";

/** Bản nét hơn của cùng một poster (TMDB w780, Amazon 800px) cho chỗ hiện to. */
function largePoster(url) {
  return url?.replace("/t/p/w342/", "/t/p/w780/").replace("_UX400_", "_UX800_");
}

/**
 * Poster dọc 2:3 của phim; lỗi thì thử ảnh trailer, rồi tới thẻ chữ.
 * `large`: dùng khi ảnh hiện rộng hơn khoảng 200px, tải ngay và lấy bản nét.
 */
export default function MovieThumb({ movie, className = "nf-thumb-img", large = false }) {
  const poster = movie?.posterUrl || movie?.poster_url || null;
  const candidates = [large && largePoster(poster), poster, movie?.thumbnailUrl].filter(Boolean);
  const primarySrc = candidates[0] || null;
  const [idx, setIdx] = useState(0);

  useEffect(() => {
    setIdx(0);
  }, [primarySrc, movie?.movie_id]);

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
      loading={large ? "eager" : "lazy"}
      referrerPolicy="no-referrer"
      onError={handleError}
      onLoad={(e) => {
        // YouTube trả ảnh xám 120x90 thay vì báo lỗi khi video không có ảnh bìa
        if (e.currentTarget.naturalWidth <= 120) handleError();
      }}
    />
  );
}
