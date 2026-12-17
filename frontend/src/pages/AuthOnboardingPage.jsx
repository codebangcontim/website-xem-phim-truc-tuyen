import React, { useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { Check, ShieldCheck, SkipForward } from "lucide-react";
import { ALL_GENRES, FEATURED_MOVIES, GENRE_VI_MAP } from "../data/featuredCatalog";
import { useUserSession } from "../context/UserSessionContext";
import MovieThumb from "../components/MovieThumb";

export default function AuthOnboardingPage() {
  const location = useLocation();
  const navigate = useNavigate();
  const { user, preferredGenres, registerOrLogin, completeOnboarding, skipOnboarding } =
    useUserSession();

  const initialStep = location.pathname === "/onboarding" && user ? 2 : 1;
  const [step, setStep] = useState(initialStep);

  const [name, setName] = useState(user?.name || "");
  const [email, setEmail] = useState(user?.email || "");
  const [birthYear, setBirthYear] = useState(String(user?.birthYear || "2003"));
  const [consent, setConsent] = useState(true);

  const [selectedIds, setSelectedIds] = useState([]);
  const [selectedGenres, setSelectedGenres] = useState(preferredGenres || []);

  const onboardingPool = FEATURED_MOVIES.slice(0, 16);

  const handleAccountSubmit = (e) => {
    e.preventDefault();
    registerOrLogin({ name, email, birthYear, consentTelemetry: consent });
    setStep(2);
  };

  const toggleMovie = (mid) => {
    setSelectedIds((prev) => {
      if (prev.includes(mid)) return prev.filter((x) => x !== mid);
      if (prev.length >= 5) return prev;
      return [...prev, mid];
    });
  };

  const toggleGenre = (g) => {
    setSelectedGenres((prev) =>
      prev.includes(g) ? prev.filter((x) => x !== g) : [...prev, g]
    );
  };

  const handleFinishOnboarding = () => {
    const pickedMovies = onboardingPool.filter((m) => selectedIds.includes(m.movie_id));
    completeOnboarding({ selectedMovies: pickedMovies, selectedGenres });
    navigate("/");
  };

  const handleSkip = () => {
    skipOnboarding();
    navigate("/");
  };

  return (
    <div className="nf-main-wrap nf-page-offset" style={{ maxWidth: step === 1 ? 560 : 1140 }}>
      <div className="nf-panel" style={{ padding: 34, background: "rgba(0, 0, 0, 0.78)" }}>
        <div
          style={{
            display: "flex",
            justifyContent: "space-between",
            alignItems: "flex-start",
            flexWrap: "wrap",
            gap: 14,
            marginBottom: 24,
          }}
        >
          <div>
            <div className="nf-series-mark" style={{ marginBottom: 8 }}>
              <span className="nf-n-badge">C</span>
              <span>KHỞI ĐỘNG NGUỘI · TRỤ CỘT 1</span>
            </div>
            <h1 style={{ margin: 0, fontSize: "1.75rem", fontWeight: 800 }}>
              {step === 1
                ? "Đăng nhập CineMatch"
                : "Chọn 3–5 bộ phim bạn yêu thích"}
            </h1>
            <p style={{ margin: "6px 0 0", color: "var(--nf-text-secondary)", fontSize: "0.9rem" }}>
              {step === 1
                ? "Nhập năm sinh để bật luật cứng lọc độ tuổi ≥ 18. Dữ liệu chỉ thu thập khi bạn đồng ý."
                : "Hệ thống sẽ tạo ngay Top 10 riêng cho bạn. Bạn vẫn có thể bỏ qua bước này bất cứ lúc nào."}
            </p>
          </div>

          <div style={{ display: "flex", gap: 8 }}>
            <button
              type="button"
              className={`nf-btn nf-btn-sm ${step === 1 ? "nf-btn-red" : "nf-btn-outline"}`}
              onClick={() => setStep(1)}
            >
              1. Tài khoản
            </button>
            <button
              type="button"
              className={`nf-btn nf-btn-sm ${step === 2 ? "nf-btn-red" : "nf-btn-outline"}`}
              onClick={() => setStep(2)}
            >
              2. Chọn gu phim
            </button>
          </div>
        </div>

        {step === 1 ? (
          <form onSubmit={handleAccountSubmit} style={{ display: "grid", gap: 16 }}>
            <div>
              <label
                htmlFor="nf-name"
                style={{ display: "block", marginBottom: 6, fontSize: "0.84rem", color: "#d4d4d4" }}
              >
                Tên hiển thị
              </label>
              <input
                id="nf-name"
                className="nf-input"
                required
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="Ví dụ: Minh Anh"
              />
            </div>

            <div>
              <label
                htmlFor="nf-email"
                style={{ display: "block", marginBottom: 6, fontSize: "0.84rem", color: "#d4d4d4" }}
              >
                Email
              </label>
              <input
                id="nf-email"
                className="nf-input"
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="ban@example.com"
              />
            </div>

            <div>
              <label
                htmlFor="nf-birthyear"
                style={{ display: "block", marginBottom: 6, fontSize: "0.84rem", color: "#d4d4d4" }}
              >
                Năm sinh (luật cứng lọc độ tuổi ≥ 18)
              </label>
              <input
                id="nf-birthyear"
                className="nf-input"
                type="number"
                min="1930"
                max="2020"
                required
                value={birthYear}
                onChange={(e) => setBirthYear(e.target.value)}
              />
            </div>

            <label
              style={{
                display: "flex",
                alignItems: "flex-start",
                gap: 10,
                padding: 12,
                borderRadius: 4,
                background: "rgba(70, 211, 105, 0.08)",
                border: "1px solid rgba(70, 211, 105, 0.25)",
                fontSize: "0.83rem",
                lineHeight: 1.5,
                cursor: "pointer",
                color: "#d4d4d4",
              }}
            >
              <input
                type="checkbox"
                checked={consent}
                onChange={(e) => setConsent(e.target.checked)}
                style={{ marginTop: 3, accentColor: "#e50914" }}
              />
              <span>
                <ShieldCheck
                  size={14}
                  style={{ verticalAlign: "middle", marginRight: 4, color: "#46d369" }}
                />
                Tôi đồng ý để CineMatch ghi nhận lịch sử xem, đánh giá và phản hồi Chat nhằm cải thiện đề xuất. Tôi có thể xem và <strong>xoá lịch sử</strong> bất cứ lúc nào tại Hồ sơ sở thích.
              </span>
            </label>

            <div style={{ display: "flex", gap: 10, marginTop: 8, flexWrap: "wrap" }}>
              <button type="submit" className="nf-btn nf-btn-red" style={{ flex: 1 }}>
                Tiếp tục chọn gu phim
              </button>
              <button type="button" className="nf-btn nf-btn-outline" onClick={handleSkip}>
                Bỏ qua
              </button>
            </div>
          </form>
        ) : (
          <div>
            <div style={{ marginBottom: 22 }}>
              <h2 style={{ margin: "0 0 10px", fontSize: "1rem", color: "#e5e5e5" }}>
                Thể loại bạn thường xem (tuỳ chọn):
              </h2>
              <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
                {ALL_GENRES.map((g) => {
                  const active = selectedGenres.includes(g);
                  return (
                    <button
                      key={g}
                      type="button"
                      className={`nf-chip ${active ? "selected" : ""}`}
                      onClick={() => toggleGenre(g)}
                    >
                      {active && <Check size={13} />}
                      {GENRE_VI_MAP[g] || g}
                    </button>
                  );
                })}
              </div>
            </div>

            <div style={{ marginBottom: 26 }}>
              <h2 style={{ margin: "0 0 12px", fontSize: "1rem", color: "#e5e5e5" }}>
                Chọn 3–5 bộ phim bạn thích ({selectedIds.length}/5 đã chọn):
              </h2>
              <div
                style={{
                  display: "grid",
                  gridTemplateColumns: "repeat(auto-fill, minmax(220px, 1fr))",
                  gap: 14,
                }}
              >
                {onboardingPool.map((m) => {
                  const picked = selectedIds.includes(m.movie_id);
                  return (
                    <button
                      key={m.movie_id}
                      type="button"
                      onClick={() => toggleMovie(m.movie_id)}
                      style={{
                        textAlign: "left",
                        padding: 0,
                        borderRadius: 6,
                        overflow: "hidden",
                        cursor: "pointer",
                        background: "#181818",
                        border: picked
                          ? "2px solid var(--nf-red)"
                          : "1px solid rgba(255,255,255,0.12)",
                        color: "#ffffff",
                        transition: "transform 0.16s ease, border-color 0.16s ease",
                      }}
                    >
                      <div style={{ position: "relative", aspectRatio: "16 / 9", overflow: "hidden" }}>
                        <MovieThumb movie={m} />
                        <div className="nf-thumb-scrim" />
                        {picked && (
                          <span
                            className="nf-badge nf-badge-red"
                            style={{ position: "absolute", top: 8, right: 8, zIndex: 3 }}
                          >
                            <Check size={11} /> Đã chọn
                          </span>
                        )}
                      </div>
                      <div style={{ padding: "10px 12px" }}>
                        <div
                          style={{
                            fontWeight: 700,
                            fontSize: "0.86rem",
                            whiteSpace: "nowrap",
                            overflow: "hidden",
                            textOverflow: "ellipsis",
                          }}
                        >
                          {m.title}
                        </div>
                        <div style={{ fontSize: "0.75rem", color: "#b3b3b3", marginTop: 3 }}>
                          {m.genres
                            .slice(0, 2)
                            .map((g) => GENRE_VI_MAP[g] || g)
                            .join(" • ")}
                        </div>
                      </div>
                    </button>
                  );
                })}
              </div>
            </div>

            <div
              style={{
                display: "flex",
                justifyContent: "space-between",
                flexWrap: "wrap",
                gap: 12,
                paddingTop: 14,
                borderTop: "1px solid var(--nf-border)",
              }}
            >
              <button type="button" className="nf-btn nf-btn-outline" onClick={handleSkip}>
                <SkipForward size={15} />
                Bỏ qua bước này
              </button>

              <button
                type="button"
                className="nf-btn nf-btn-red"
                disabled={selectedIds.length === 0 && selectedGenres.length === 0}
                onClick={handleFinishOnboarding}
                style={{
                  opacity: selectedIds.length === 0 && selectedGenres.length === 0 ? 0.5 : 1,
                }}
              >
                Tạo Top 10 dành riêng cho tôi
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
