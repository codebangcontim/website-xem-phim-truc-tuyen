import React, { useRef } from "react";
import { ChevronLeft, ChevronRight } from "lucide-react";
import MovieCard from "./MovieCard";

export default function MovieRow({
  title,
  subtitle,
  movies,
  ranked = false,
  newlyEnteredIds = null,
  showReason = true,
  sourceContext = "home",
  actionSlot = null,
}) {
  const railRef = useRef(null);

  const scrollByAmount = (direction) => {
    if (!railRef.current) return;
    const distance = Math.max(560, railRef.current.clientWidth * 0.78);
    railRef.current.scrollBy({
      left: direction * distance,
      behavior: "smooth",
    });
  };

  if (!movies || movies.length === 0) return null;

  return (
    <section className="nf-row-section">
      <div className="nf-row-header">
        <div>
          <h2 className="nf-row-title">{title}</h2>
          {subtitle && <p className="nf-row-sub">{subtitle}</p>}
        </div>
        {actionSlot}
      </div>

      <div className="nf-rail-wrapper">
        <button
          type="button"
          className="nf-rail-arrow left"
          onClick={() => scrollByAmount(-1)}
          aria-label={`Cuộn trái ${title}`}
        >
          <ChevronLeft size={26} />
        </button>

        <div ref={railRef} className="nf-rail">
          {movies.map((movie, index) => (
            <MovieCard
              key={movie.movie_id}
              movie={movie}
              rank={ranked ? index + 1 : null}
              isNew={Boolean(newlyEnteredIds && newlyEnteredIds.has(movie.movie_id))}
              showReason={showReason}
              sourceContext={sourceContext}
            />
          ))}
        </div>

        <button
          type="button"
          className="nf-rail-arrow right"
          onClick={() => scrollByAmount(1)}
          aria-label={`Cuộn phải ${title}`}
        >
          <ChevronRight size={26} />
        </button>
      </div>
    </section>
  );
}
