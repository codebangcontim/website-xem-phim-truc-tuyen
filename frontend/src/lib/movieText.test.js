import { describe, expect, it } from "vitest";
import { enrichMovieRecord } from "../data/featuredCatalog";
import { dropSuperseded } from "./movieText";

const ev = (action, movieId = 1, outcome = "") => ({ action, movieId, outcome });

describe("dropSuperseded (mới -> cũ)", () => {
  it("keeps only the latest stars of each movie", () => {
    const events = [ev("danh_gia_sao", 1, "1"), ev("danh_gia_sao", 2), ev("chon_phim_khoi_dong_nguoi", 1, "5")];
    expect(dropSuperseded(events)).toEqual(events.slice(0, 2));
  });

  it("cancels an add that was later removed or hidden, but keeps a newer add", () => {
    expect(dropSuperseded([ev("bo_yeu_thich"), ev("them_yeu_thich")])).toEqual([]);
    expect(dropSuperseded([ev("khong_quan_tam"), ev("them_yeu_thich")])).toEqual([ev("khong_quan_tam")]);
    expect(dropSuperseded([ev("them_yeu_thich"), ev("bo_yeu_thich"), ev("them_yeu_thich")])).toHaveLength(1);
  });
});

describe("enrichMovieRecord", () => {
  it("prefers the trailer entered by an admin", () => {
    expect(enrichMovieRecord({ movie_id: 1, trailer_id: "dQw4w9WgXcQ" }).trailerId).toBe("dQw4w9WgXcQ");
    expect(enrichMovieRecord({ movie_id: 999999 }).trailerId).toBeNull();
  });
});
