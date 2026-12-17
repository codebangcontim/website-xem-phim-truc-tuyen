import { describe, expect, it } from "vitest";
import { cn } from "./utils";
import { FEATURED_MOVIES, enrichMovieRecord } from "../data/featuredCatalog";

describe("Frontend UI utilities & catalog", () => {
  it("merges Tailwind classes cleanly with cn()", () => {
    expect(cn("px-2 py-1", "px-4")).toBe("py-1 px-4");
  });

  it("contains 40 verified MovieLens movies and enriches records safely", () => {
    expect(FEATURED_MOVIES).toHaveLength(40);
    const enriched = enrichMovieRecord({ movie_id: 1, title: "Toy Story (1995)", genres: "Animation|Comedy" });
    expect(enriched.movie_id).toBe(1);
    expect(enriched.trailerId).toBeTruthy();
    expect(enriched.genres).toContain("Animation");
  });
});
