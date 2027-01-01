import React, { useCallback, useEffect, useRef, useState } from "react";
import { Link, useNavigationType, useSearchParams } from "react-router-dom";
import { Check, MessageSquareText, Search, X } from "lucide-react";
import { findMovies } from "../api/accountApi";
import { ALL_GENRES, enrichMovieRecord, FEATURED_MOVIES, GENRE_VI_MAP } from "../data/featuredCatalog";
import { useUserSession } from "../context/UserSessionContext";
import MovieCard from "../components/MovieCard";
import "./BrowsePage.css";

const PAGE_SIZE = 48;
const AUTO_PAGES = 4; // tự tải thêm khi cuộn; cứ 4 trang thì dừng ở nút bấm để còn tới được chân trang

// Giá trị nằm trên URL nên có thể gửi link hoặc bấm Back mà không mất bộ lọc
const YEARS = {
  "2010": { label: "Từ 2010", from_year: 2010 },
  "2000": { label: "2000 – 2009", from_year: 2000, to_year: 2009 },
  "1990": { label: "1990 – 1999", from_year: 1990, to_year: 1999 },
  "1980": { label: "1980 – 1989", from_year: 1980, to_year: 1989 },
  cu: { label: "Trước 1980", to_year: 1979 },
};
const LENGTHS = {
  ngan: { label: "Dưới 90 phút", max_runtime: 89 },
  vua: { label: "90 – 120 phút", min_runtime: 90, max_runtime: 120 },
  dai: { label: "Trên 2 tiếng", min_runtime: 121 },
};
const SORTS = {
  popular: "Nhiều người xem",
  rating: "Điểm cao nhất",
  newest: "Mới nhất",
  title: "Tên A – Z",
};

// Nhớ danh sách đang lướt để quay lại từ trang phim thấy đúng chỗ cũ
let saved = null;

function toApiParams(params, offset) {
  const q = params.get("q") || "";
  const api = new URLSearchParams({ offset, limit: PAGE_SIZE });
  if (q) api.set("q", q);
  params.getAll("genre").forEach((g) => api.append("genre", g));
  const limits = { ...YEARS[params.get("year")], ...LENGTHS[params.get("length")] };
  Object.entries(limits).forEach(([key, value]) => key !== "label" && api.set(key, value));
  // Đang tìm theo tên mà chưa chọn cách xếp: để máy chủ xếp phim khớp nhất lên đầu
  const sort = SORTS[params.get("sort")] ? params.get("sort") : q ? "" : "popular";
  if (sort) api.set("sort", sort);
  return api;
}

function SelectFilter({ label, value, options, emptyLabel, onChange }) {
  return (
    <label className="br-select">
      <span>{label}</span>
      <select value={value} onChange={(e) => onChange(e.target.value)}>
        {emptyLabel && <option value="">{emptyLabel}</option>}
        {Object.entries(options).map(([key, opt]) => (
          <option key={key} value={key}>
            {opt.label || opt}
          </option>
        ))}
      </select>
    </label>
  );
}

export default function BrowsePage() {
  const [params, setParams] = useSearchParams();
  const { dislikedIds } = useUserSession();
  const key = params.toString();
  const query = params.get("q") || "";
  const genres = params.getAll("genre");

  const [list, setList] = useState(() =>
    saved?.key === key ? saved.list : { key: null, items: [], total: 0, pages: 0 }
  );
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [text, setText] = useState(query);
  const requestRef = useRef(0);
  const [cameBack] = useState(useNavigationType() === "POP");

  useEffect(() => setText(query), [query]);

  const load = useCallback(
    async (prev) => {
      const id = ++requestRef.current;
      setLoading(true);
      setError("");
      try {
        const res = await findMovies(toApiParams(params, prev.items.length));
        if (id !== requestRef.current) return; // người dùng đã đổi bộ lọc trong lúc chờ
        setList({
          key,
          items: [...prev.items, ...res.items.map(enrichMovieRecord)],
          total: res.total,
          pages: prev.pages + 1,
        });
      } catch (err) {
        if (id === requestRef.current) setError(err.message);
      } finally {
        if (id === requestRef.current) setLoading(false);
      }
    },
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [key]
  );

  // Đổi bộ lọc thì tải lại từ đầu; quay lại đúng danh sách cũ thì không tải
  useEffect(() => {
    if (list.key !== key) load({ items: [], pages: 0 });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);

  // Về đúng vị trí đang lướt, và ghi nhớ khi rời trang
  const listRef = useRef(list);
  useEffect(() => {
    listRef.current = list;
  }, [list]);
  useEffect(() => {
    if (cameBack && saved && saved.key === listRef.current.key) window.scrollTo(0, saved.scrollY);
    let scrollY = window.scrollY;
    const onScroll = () => {
      scrollY = window.scrollY;
    };
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => {
      window.removeEventListener("scroll", onScroll);
      saved = listRef.current.key === null ? null : { key: listRef.current.key, list: listRef.current, scrollY };
    };
  }, [cameBack]);

  const stale = list.key !== key;
  const hasMore = !stale && list.items.length < list.total;
  const autoLoad = hasMore && !loading && !error && list.pages % AUTO_PAGES !== 0;
  const endRef = useRef(null);
  useEffect(() => {
    if (!autoLoad || !endRef.current) return undefined;
    const observer = new IntersectionObserver(([entry]) => entry.isIntersecting && load(list), {
      rootMargin: "700px",
    });
    observer.observe(endRef.current);
    return () => observer.disconnect();
  }, [autoLoad, list, load]);

  const update = (change) => {
    const next = new URLSearchParams(params);
    change(next);
    setParams(next, { replace: true, preventScrollReset: true });
  };
  const setOne = (name) => (value) =>
    update((next) => (value ? next.set(name, value) : next.delete(name)));
  const toggleGenre = (genre) =>
    update((next) => {
      const rest = next.getAll("genre").filter((g) => g !== genre);
      const add = rest.length === next.getAll("genre").length;
      next.delete("genre");
      [...rest, ...(add ? [genre] : [])].forEach((g) => next.append("genre", g));
    });

  const filtered = Boolean(query || genres.length || params.get("year") || params.get("length"));
  const movies = list.items.filter((m) => !dislikedIds.includes(m.movie_id));

  return (
    <section className="br" aria-labelledby="br-title">
      <header className="br-head">
        <h1 id="br-title" className="br-title">
          Kho phim
        </h1>
        <form
          className="br-search"
          role="search"
          onSubmit={(e) => {
            e.preventDefault();
            setOne("q")(text.trim());
          }}
        >
          <Search size={18} aria-hidden="true" />
          <input
            type="search"
            value={text}
            onChange={(e) => setText(e.target.value)}
            placeholder="Tên phim hoặc đạo diễn"
            aria-label="Tìm trong kho phim"
            maxLength={100}
          />
          <button type="submit" className="nf-btn nf-btn-red">
            Tìm
          </button>
        </form>
      </header>

      <div className="br-genres" role="group" aria-label="Thể loại, chọn được nhiều">
        {ALL_GENRES.map((g) => {
          const on = genres.includes(g);
          return (
            <button key={g} type="button" className="br-chip" aria-pressed={on} onClick={() => toggleGenre(g)}>
              {on && <Check size={15} aria-hidden="true" />}
              {GENRE_VI_MAP[g]}
            </button>
          );
        })}
      </div>

      <div className="br-bar">
        <SelectFilter
          label="Năm"
          value={params.get("year") || ""}
          options={YEARS}
          emptyLabel="Mọi năm"
          onChange={setOne("year")}
        />
        <SelectFilter
          label="Thời lượng"
          value={params.get("length") || ""}
          options={LENGTHS}
          emptyLabel="Mọi thời lượng"
          onChange={setOne("length")}
        />
        <SelectFilter
          label="Sắp xếp"
          value={params.get("sort") || (query ? "" : "popular")}
          options={SORTS}
          emptyLabel={query ? "Khớp nhất" : null}
          onChange={setOne("sort")}
        />
        <p className="br-count" role="status">
          {stale ? "Đang tìm..." : `${list.total.toLocaleString("vi-VN")} phim`}
        </p>
        {filtered && (
          <button type="button" className="br-clear" onClick={() => setParams({}, { replace: true })}>
            <X size={16} aria-hidden="true" /> Xoá bộ lọc
          </button>
        )}
      </div>

      {error && list.items.length === 0 ? (
        <div className="br-empty">
          <p>{error} Tạm thời bạn xem các phim nổi bật nhé.</p>
          <button type="button" className="nf-btn nf-btn-outline" onClick={() => load({ items: [], pages: 0 })}>
            Thử lại
          </button>
          <div className="nf-grid br-grid">
            {FEATURED_MOVIES.filter((m) => genres.every((g) => m.genres.includes(g))).map((m) => (
              <MovieCard key={m.movie_id} movie={m} sourceContext="browse" inGrid />
            ))}
          </div>
        </div>
      ) : !stale && list.total === 0 ? (
        <div className="br-empty">
          <p>Không có phim nào khớp. Thử bỏ bớt điều kiện{query ? ", hoặc tả bằng lời với Chat AI" : ""}.</p>
          {query && (
            <Link to={`/chat?q=${encodeURIComponent(query)}`} className="nf-btn nf-btn-red">
              <MessageSquareText size={16} aria-hidden="true" /> Hỏi Chat AI
            </Link>
          )}
        </div>
      ) : (
        <div className={`nf-grid br-grid ${stale ? "is-stale" : ""}`} aria-busy={loading}>
          {movies.map((m) => (
            <MovieCard key={m.movie_id} movie={m} sourceContext="browse" inGrid />
          ))}
        </div>
      )}

      <div ref={endRef} className="br-end">
        {hasMore &&
          (error ? (
            <p>{error}</p>
          ) : loading ? (
            <p>Đang tải thêm...</p>
          ) : null)}
        {hasMore && !loading && !autoLoad && (
          <button type="button" className="nf-btn nf-btn-outline" onClick={() => load(list)}>
            Xem thêm phim
          </button>
        )}
      </div>
    </section>
  );
}
