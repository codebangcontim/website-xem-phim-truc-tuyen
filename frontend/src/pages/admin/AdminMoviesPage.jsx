import React, { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { ExternalLink, Pencil, Plus, RotateCcw, Search, Trash2, X } from "lucide-react";
import { ALL_GENRES, GENRE_VI_MAP } from "../../data/featuredCatalog";
import { useUserSession } from "../../context/UserSessionContext";

const EMPTY_FORM = {
  title: "",
  year: new Date().getFullYear(),
  runtime: 115,
  rating: 4.3,
  director: "",
  cast: "",
  trailerId: "",
  overview: "",
  genres: ["Drama"],
  adult: false,
};

export default function AdminMoviesPage() {
  const {
    catalogMovies,
    addAdminMovie,
    updateAdminMovie,
    deleteAdminMovie,
    resetAdminCatalog,
  } = useUserSession();

  const [search, setSearch] = useState("");
  const [genreFilter, setGenreFilter] = useState("ALL");
  const [showForm, setShowForm] = useState(false);
  const [editingId, setEditingId] = useState(null);
  const [form, setForm] = useState(EMPTY_FORM);

  const filteredMovies = useMemo(() => {
    const q = search.trim().toLowerCase();
    return catalogMovies.filter((m) => {
      const matchSearch =
        !q ||
        m.title.toLowerCase().includes(q) ||
        String(m.movie_id).includes(q) ||
        (m.director || "").toLowerCase().includes(q);
      const matchGenre = genreFilter === "ALL" || (m.genres || []).includes(genreFilter);
      return matchSearch && matchGenre;
    });
  }, [catalogMovies, search, genreFilter]);

  const openCreateForm = () => {
    setEditingId(null);
    setForm(EMPTY_FORM);
    setShowForm(true);
  };

  const openEditForm = (movie) => {
    setEditingId(movie.movie_id);
    setForm({
      title: movie.title || "",
      year: movie.year || 2024,
      runtime: movie.runtime || 110,
      rating: movie.rating || 4.0,
      director: movie.director || "",
      cast: Array.isArray(movie.cast) ? movie.cast.join(", ") : "",
      trailerId: movie.trailerId || "",
      overview: movie.overview || "",
      genres: movie.genres && movie.genres.length > 0 ? [...movie.genres] : ["Drama"],
      adult: Boolean(movie.adult),
    });
    setShowForm(true);
  };

  const toggleFormGenre = (genre) => {
    setForm((prev) => {
      const exists = prev.genres.includes(genre);
      const next = exists
        ? prev.genres.filter((g) => g !== genre)
        : [...prev.genres, genre];
      return { ...prev, genres: next.length > 0 ? next : ["Drama"] };
    });
  };

  const handleSubmit = (e) => {
    e.preventDefault();
    if (!form.title.trim()) return;
    if (editingId) {
      updateAdminMovie(editingId, {
        ...form,
        year: Number(form.year) || 2024,
        runtime: Number(form.runtime) || 110,
        rating: Number(form.rating) || 4.0,
      });
    } else {
      addAdminMovie(form);
    }
    setShowForm(false);
    setEditingId(null);
    setForm(EMPTY_FORM);
  };

  return (
    <div>
      {/* TOOLBAR */}
      <div
        className="nf-panel"
        style={{
          padding: "16px 18px",
          marginBottom: 18,
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          gap: 12,
          flexWrap: "wrap",
        }}
      >
        <div style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap", flex: 1 }}>
          <div style={{ position: "relative", minWidth: 240, flex: "1 1 240px", maxWidth: 360 }}>
            <Search
              size={15}
              style={{ position: "absolute", left: 12, top: "50%", transform: "translateY(-50%)", color: "#8c8c8c" }}
            />
            <input
              type="search"
              className="nf-input"
              style={{ padding: "9px 12px 9px 34px", fontSize: "0.86rem" }}
              placeholder="Tìm theo tên phim, ID, đạo diễn..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
          </div>

          <select
            className="nf-input"
            style={{ width: "auto", padding: "9px 12px", fontSize: "0.86rem" }}
            value={genreFilter}
            onChange={(e) => setGenreFilter(e.target.value)}
            aria-label="Lọc theo thể loại"
          >
            <option value="ALL">Tất cả thể loại ({catalogMovies.length})</option>
            {ALL_GENRES.map((g) => (
              <option key={g} value={g}>
                {GENRE_VI_MAP[g] || g}
              </option>
            ))}
          </select>
        </div>

        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
          <button
            type="button"
            className="nf-btn nf-btn-outline nf-btn-sm"
            onClick={resetAdminCatalog}
            title="Khôi phục danh mục 40 phim gốc"
          >
            <RotateCcw size={14} /> Khôi phục gốc
          </button>
          <button type="button" className="nf-btn nf-btn-red nf-btn-sm" onClick={openCreateForm}>
            <Plus size={15} /> Thêm phim mới
          </button>
        </div>
      </div>

      {/* ADD / EDIT FORM */}
      {showForm && (
        <form
          onSubmit={handleSubmit}
          className="nf-panel"
          style={{ marginBottom: 20, borderColor: "rgba(229, 9, 20, 0.45)" }}
        >
          <div
            style={{
              display: "flex",
              justifyContent: "space-between",
              alignItems: "center",
              marginBottom: 16,
            }}
          >
            <h2 style={{ margin: 0, fontSize: "1.05rem" }}>
              {editingId ? `Chỉnh sửa phim #${editingId}` : "Thêm phim mới vào kho CineMatch"}
            </h2>
            <button
              type="button"
              className="nf-icon-circle"
              onClick={() => setShowForm(false)}
              aria-label="Đóng biểu mẫu"
            >
              <X size={14} />
            </button>
          </div>

          <div
            style={{
              display: "grid",
              gridTemplateColumns: "repeat(auto-fit, minmax(210px, 1fr))",
              gap: 12,
              marginBottom: 12,
            }}
          >
            <div>
              <label style={{ display: "block", fontSize: "0.78rem", color: "#b3b3b3", marginBottom: 5 }}>
                Tên phim *
              </label>
              <input
                required
                className="nf-input"
                placeholder="VD: Dune: Part Two (2024)"
                value={form.title}
                onChange={(e) => setForm({ ...form, title: e.target.value })}
              />
            </div>

            <div>
              <label style={{ display: "block", fontSize: "0.78rem", color: "#b3b3b3", marginBottom: 5 }}>
                Năm phát hành
              </label>
              <input
                type="number"
                className="nf-input"
                value={form.year}
                onChange={(e) => setForm({ ...form, year: e.target.value })}
              />
            </div>

            <div>
              <label style={{ display: "block", fontSize: "0.78rem", color: "#b3b3b3", marginBottom: 5 }}>
                Thời lượng (phút)
              </label>
              <input
                type="number"
                className="nf-input"
                value={form.runtime}
                onChange={(e) => setForm({ ...form, runtime: e.target.value })}
              />
            </div>

            <div>
              <label style={{ display: "block", fontSize: "0.78rem", color: "#b3b3b3", marginBottom: 5 }}>
                YouTube Trailer ID (tuỳ chọn)
              </label>
              <input
                className="nf-input"
                placeholder="VD: Way9Dexny3w"
                value={form.trailerId}
                onChange={(e) => setForm({ ...form, trailerId: e.target.value })}
              />
            </div>

            <div>
              <label style={{ display: "block", fontSize: "0.78rem", color: "#b3b3b3", marginBottom: 5 }}>
                Đạo diễn
              </label>
              <input
                className="nf-input"
                placeholder="VD: Denis Villeneuve"
                value={form.director}
                onChange={(e) => setForm({ ...form, director: e.target.value })}
              />
            </div>

            <div>
              <label style={{ display: "block", fontSize: "0.78rem", color: "#b3b3b3", marginBottom: 5 }}>
                Diễn viên (phân cách bằng dấu phẩy)
              </label>
              <input
                className="nf-input"
                placeholder="Timothée Chalamet, Zendaya"
                value={form.cast}
                onChange={(e) => setForm({ ...form, cast: e.target.value })}
              />
            </div>
          </div>

          <div style={{ marginBottom: 12 }}>
            <label style={{ display: "block", fontSize: "0.78rem", color: "#b3b3b3", marginBottom: 5 }}>
              Tóm tắt nội dung (dùng tính vector TF-IDF khởi động nguội)
            </label>
            <textarea
              rows={2}
              className="nf-input"
              placeholder="Mô tả ngắn gọn nội dung phim..."
              value={form.overview}
              onChange={(e) => setForm({ ...form, overview: e.target.value })}
            />
          </div>

          <div style={{ marginBottom: 14 }}>
            <div style={{ fontSize: "0.78rem", color: "#b3b3b3", marginBottom: 7 }}>
              Thể loại ({form.genres.length} đã chọn)
            </div>
            <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
              {ALL_GENRES.map((g) => (
                <button
                  key={g}
                  type="button"
                  className={`nf-chip ${form.genres.includes(g) ? "selected" : ""}`}
                  style={{ padding: "5px 10px", fontSize: "0.76rem" }}
                  onClick={() => toggleFormGenre(g)}
                >
                  {GENRE_VI_MAP[g] || g}
                </button>
              ))}
            </div>
          </div>

          <div
            style={{
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
              flexWrap: "wrap",
              gap: 12,
            }}
          >
            <label style={{ display: "inline-flex", alignItems: "center", gap: 8, fontSize: "0.84rem", cursor: "pointer" }}>
              <input
                type="checkbox"
                checked={form.adult}
                onChange={(e) => setForm({ ...form, adult: e.target.checked })}
              />
              Gắn cờ nội dung người lớn (18+ · tự động ẩn với tài khoản dưới 18 tuổi)
            </label>

            <div style={{ display: "flex", gap: 8 }}>
              <button type="button" className="nf-btn nf-btn-outline nf-btn-sm" onClick={() => setShowForm(false)}>
                Huỷ
              </button>
              <button type="submit" className="nf-btn nf-btn-red nf-btn-sm">
                {editingId ? "Lưu thay đổi" : "Lưu & Đồng bộ TF-IDF"}
              </button>
            </div>
          </div>
        </form>
      )}

      {/* TABLE */}
      <div className="nf-panel" style={{ padding: 0, overflow: "hidden" }}>
        <div style={{ overflowX: "auto" }}>
          <table style={{ width: "100%", borderCollapse: "collapse", fontSize: "0.84rem" }}>
            <thead>
              <tr
                style={{
                  background: "#121212",
                  color: "#8c8c8c",
                  textAlign: "left",
                  borderBottom: "1px solid rgba(255,255,255,0.08)",
                }}
              >
                <th style={{ padding: "12px 14px", fontWeight: 600 }}>ID</th>
                <th style={{ padding: "12px 14px", fontWeight: 600 }}>Tên phim</th>
                <th style={{ padding: "12px 14px", fontWeight: 600 }}>Thể loại</th>
                <th style={{ padding: "12px 14px", fontWeight: 600 }}>Thời lượng</th>
                <th style={{ padding: "12px 14px", fontWeight: 600 }}>Phân loại</th>
                <th style={{ padding: "12px 14px", fontWeight: 600 }}>TF-IDF</th>
                <th style={{ padding: "12px 14px", fontWeight: 600, textAlign: "right" }}>Thao tác</th>
              </tr>
            </thead>
            <tbody>
              {filteredMovies.map((m) => (
                <tr
                  key={m.movie_id}
                  style={{ borderBottom: "1px solid rgba(255,255,255,0.06)" }}
                >
                  <td style={{ padding: "11px 14px", color: "#8c8c8c", fontFamily: "monospace" }}>
                    #{m.movie_id}
                  </td>
                  <td style={{ padding: "11px 14px" }}>
                    <div style={{ fontWeight: 700, color: "#ffffff" }}>
                      {m.title}
                      {m.isCustomAdmin && (
                        <span
                          className="nf-badge nf-badge-red"
                          style={{ marginLeft: 8, fontSize: "0.62rem" }}
                        >
                          MỚI THÊM
                        </span>
                      )}
                    </div>
                    <div style={{ fontSize: "0.75rem", color: "#8c8c8c" }}>
                      {m.director || "Đang cập nhật"} · {m.year || "—"}
                    </div>
                  </td>
                  <td style={{ padding: "11px 14px", color: "#d4d4d4" }}>
                    {(m.genres || [])
                      .slice(0, 3)
                      .map((g) => GENRE_VI_MAP[g] || g)
                      .join(", ")}
                  </td>
                  <td style={{ padding: "11px 14px", color: "#d4d4d4" }}>
                    {m.runtime ? `${Math.round(m.runtime)} phút` : "—"}
                  </td>
                  <td style={{ padding: "11px 14px" }}>
                    {m.adult ? (
                      <span className="nf-badge nf-badge-red">18+</span>
                    ) : (
                      <span className="nf-badge nf-badge-dark">P / 13+</span>
                    )}
                  </td>
                  <td style={{ padding: "11px 14px" }}>
                    <span style={{ color: "#46d369", fontSize: "0.76rem", fontWeight: 700 }}>
                      Sẵn sàng
                    </span>
                  </td>
                  <td style={{ padding: "11px 14px", textAlign: "right" }}>
                    <div style={{ display: "inline-flex", gap: 6 }}>
                      <Link
                        to={`/movie/${m.movie_id}`}
                        className="nf-icon-circle"
                        title="Xem trên Web Người dùng"
                      >
                        <ExternalLink size={12} />
                      </Link>
                      <button
                        type="button"
                        className="nf-icon-circle"
                        onClick={() => openEditForm(m)}
                        title="Chỉnh sửa phim"
                      >
                        <Pencil size={12} />
                      </button>
                      <button
                        type="button"
                        className="nf-icon-circle"
                        onClick={() => deleteAdminMovie(m.movie_id, m.title)}
                        title="Gỡ phim khỏi danh mục"
                      >
                        <Trash2 size={12} />
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
              {filteredMovies.length === 0 && (
                <tr>
                  <td colSpan={7} style={{ padding: 32, textAlign: "center", color: "#8c8c8c" }}>
                    Không tìm thấy phim phù hợp bộ lọc.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
