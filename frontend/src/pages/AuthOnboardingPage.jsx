import React, { useEffect, useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { Check } from "lucide-react";
import { ALL_GENRES, FEATURED_MOVIES, GENRE_VI_MAP } from "../data/featuredCatalog";
import { useUserSession } from "../context/UserSessionContext";
import MovieThumb from "../components/MovieThumb";
import "./AuthOnboardingPage.css";

const MAX_PICKS = 5;
const MIN_SUGGESTED = 3;
const CATALOG_SIZE = "9.734";

// Tường poster phía sau hộp đăng ký: lặp danh mục cho đủ 4 hàng × 10 cột.
const WALL_POSTERS = [...FEATURED_MOVIES, ...FEATURED_MOVIES]
  .filter((m) => m.posterUrl)
  .slice(0, 40);

function validateAccount({ name, email, birthYear }) {
  const errors = {};
  if (!name.trim()) errors.name = "Nhập tên hiển thị, ví dụ Minh Anh.";
  if (!/^\S+@\S+\.\S+$/.test(email.trim())) errors.email = "Nhập email có ký tự @, ví dụ ban@gmail.com.";
  const y = Number(birthYear);
  if (!Number.isInteger(y) || y < 1930 || y > 2020) errors.birthYear = "Nhập năm sinh từ 1930 đến 2020.";
  return errors;
}

function Steps({ step, setStep }) {
  return (
    <ol className="ob-steps" aria-label="Các bước đăng ký">
      <li>
        <button
          type="button"
          className={`ob-step ${step === 2 ? "is-done" : ""}`}
          aria-current={step === 1 ? "step" : undefined}
          onClick={() => setStep(1)}
        >
          Bước 1 · Tài khoản
        </button>
      </li>
      <li>
        <button
          type="button"
          className="ob-step"
          aria-current={step === 2 ? "step" : undefined}
          onClick={() => setStep(2)}
        >
          Bước 2 · Chọn phim
        </button>
      </li>
    </ol>
  );
}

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
  const [consent, setConsent] = useState(user ? user.consentTelemetry === true : true);
  const [errors, setErrors] = useState({});
  const fieldRefs = { name: useRef(null), email: useRef(null), birthYear: useRef(null) };

  const [selectedIds, setSelectedIds] = useState([]);
  const [selectedGenres, setSelectedGenres] = useState(preferredGenres || []);
  const [limitHit, setLimitHit] = useState(false);

  const onboardingPool = FEATURED_MOVIES.slice(0, 16);

  useEffect(() => {
    window.scrollTo(0, 0);
  }, [step]);

  const handleAccountSubmit = (e) => {
    e.preventDefault();
    const found = validateAccount({ name, email, birthYear });
    setErrors(found);
    const firstBad = ["name", "email", "birthYear"].find((k) => found[k]);
    if (firstBad) {
      fieldRefs[firstBad].current?.focus();
      return;
    }
    registerOrLogin({ name, email, birthYear, consentTelemetry: consent });
    setStep(2);
  };

  const toggleMovie = (mid) => {
    if (selectedIds.includes(mid)) {
      setLimitHit(false);
      setSelectedIds((prev) => prev.filter((x) => x !== mid));
    } else if (selectedIds.length >= MAX_PICKS) {
      setLimitHit(true);
    } else {
      setSelectedIds((prev) => [...prev, mid]);
    }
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

  const errorCount = Object.keys(errors).length;

  /* ---------------------------- BƯỚC 1 ---------------------------- */
  if (step === 1) {
    const fieldProps = (key) => ({
      ref: fieldRefs[key],
      "aria-invalid": errors[key] ? "true" : undefined,
      "aria-describedby": errors[key] ? `ob-${key}-error` : key === "birthYear" ? "ob-birthYear-hint" : undefined,
    });

    return (
      <section className="ob ob-auth ob-enter" aria-labelledby="ob-auth-title">
        <div className="ob-wall" aria-hidden="true">
          {WALL_POSTERS.map((m, i) => (
            <img key={`${m.movie_id}-${i}`} src={m.posterUrl} alt="" referrerPolicy="no-referrer" />
          ))}
        </div>

        <div className="ob-card">
          <Steps step={step} setStep={setStep} />

          <h1 id="ob-auth-title" className="ob-title">
            Đăng ký xem phim trên CineMatch
          </h1>
          <p className="ob-lead ob-rise">
            Chọn vài phim bạn thích, CineMatch xếp ngay 10 phim hợp gu từ kho {CATALOG_SIZE} phim,
            mỗi phim kèm một dòng lý do.
          </p>

          <form className="ob-form ob-rise" style={{ "--d": "60ms" }} onSubmit={handleAccountSubmit} noValidate>
            <div className="ob-field">
              <label htmlFor="ob-name">Tên hiển thị</label>
              <input
                id="ob-name"
                autoComplete="name"
                value={name}
                onChange={(e) => setName(e.target.value)}
                {...fieldProps("name")}
              />
              {errors.name && (
                <p id="ob-name-error" className="ob-error">
                  {errors.name}
                </p>
              )}
            </div>

            <div className="ob-field">
              <label htmlFor="ob-email">Email</label>
              <input
                id="ob-email"
                type="email"
                autoComplete="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                {...fieldProps("email")}
              />
              {errors.email && (
                <p id="ob-email-error" className="ob-error">
                  {errors.email}
                </p>
              )}
            </div>

            <div className="ob-field">
              <label htmlFor="ob-birthYear">Năm sinh</label>
              <input
                id="ob-birthYear"
                inputMode="numeric"
                value={birthYear}
                onChange={(e) => setBirthYear(e.target.value)}
                {...fieldProps("birthYear")}
              />
              {errors.birthYear ? (
                <p id="ob-birthYear-error" className="ob-error">
                  {errors.birthYear}
                </p>
              ) : (
                <p id="ob-birthYear-hint" className="ob-hint">
                  Dưới 18 tuổi sẽ không thấy phim dành cho người lớn.
                </p>
              )}
            </div>

            <label className="ob-consent">
              <input type="checkbox" checked={consent} onChange={(e) => setConsent(e.target.checked)} />
              <span>
                Cho phép lưu hoạt động xem phim và câu hỏi chat để đề xuất sát gu hơn. Bạn tắt hoặc xoá
                được bất cứ lúc nào trong Hồ sơ sở thích.
              </span>
            </label>

            <div className="ob-actions">
              <button type="submit" className="ob-btn ob-btn--primary">
                Tiếp tục chọn phim
              </button>
              <button type="button" className="ob-btn ob-btn--secondary" onClick={handleSkip}>
                Bỏ qua, xem phim phổ biến
              </button>
            </div>

            <p className="ob-status" role="status">
              {errorCount > 0 ? `Còn ${errorCount} ô cần sửa.` : ""}
            </p>
          </form>
        </div>
      </section>
    );
  }

  /* ---------------------------- BƯỚC 2 ---------------------------- */
  const nothingPicked = selectedIds.length === 0 && selectedGenres.length === 0;
  const countNote = limitHit
    ? "Đã đủ 5 phim. Bỏ chọn một phim để đổi."
    : selectedIds.length < MIN_SUGGESTED
      ? `Chọn thêm ${MIN_SUGGESTED - selectedIds.length} phim để Top 10 sát gu hơn.`
      : "Đủ để tạo Top 10 của bạn.";

  return (
    <section className="ob ob-pick ob-enter" aria-labelledby="ob-pick-title">
      <div className="ob-pick__head">
        <Steps step={step} setStep={setStep} />
        <h1 id="ob-pick-title" className="ob-title">
          Chọn 3 đến 5 phim bạn thích
        </h1>
        <p className="ob-lead ob-rise">
          CineMatch dùng các phim này để xếp Top 10 đầu tiên cho bạn. Thêm thể loại hay xem nếu muốn,
          hoặc bỏ qua để xem phim phổ biến.
        </p>
      </div>

      <div className="ob-section ob-rise" style={{ "--d": "60ms" }}>
        <h2 className="ob-h2">
          Thể loại hay xem. <span className="muted">Tuỳ chọn.</span>
        </h2>
        <div className="ob-chips">
          {ALL_GENRES.map((g) => {
            const active = selectedGenres.includes(g);
            return (
              <button
                key={g}
                type="button"
                className="ob-chip"
                aria-pressed={active}
                onClick={() => toggleGenre(g)}
              >
                {active && <Check size={15} aria-hidden="true" />}
                {GENRE_VI_MAP[g] || g}
              </button>
            );
          })}
        </div>
      </div>

      <div className="ob-section ob-rise" style={{ "--d": "120ms" }}>
        <h2 className="ob-h2">Phim bạn đã xem và thích</h2>
        <div className="ob-grid">
          {onboardingPool.map((m) => {
            const picked = selectedIds.includes(m.movie_id);
            const shortTitle = m.title.replace(/\s*\(\d{4}\)\s*$/, "");
            return (
              <button
                key={m.movie_id}
                type="button"
                className="ob-tile"
                aria-pressed={picked}
                aria-label={`${shortTitle}, ${m.year}`}
                onClick={() => toggleMovie(m.movie_id)}
              >
                <span className="ob-tile__frame">
                  <MovieThumb movie={m} className="" />
                  <span className="ob-tile__ring" />
                  <span className="ob-tile__check">
                    <Check size={18} strokeWidth={3} aria-hidden="true" />
                  </span>
                </span>
                <span className="ob-tile__name" aria-hidden="true">
                  {shortTitle}
                </span>
              </button>
            );
          })}
        </div>
      </div>

      <div className="ob-bar">
        <div className="ob-bar__inner">
          <div className="ob-count">
            <div className="ob-dots" aria-hidden="true">
              {Array.from({ length: MAX_PICKS }, (_, i) => (
                <span key={i} className={i < selectedIds.length ? "is-on" : ""} />
              ))}
            </div>
            <div role="status">
              <strong>
                Đã chọn {selectedIds.length} trên {MAX_PICKS} phim
              </strong>
              <span className="ob-count__note">{countNote}</span>
            </div>
          </div>

          <div className="ob-bar__actions">
            <button type="button" className="ob-btn ob-btn--secondary" onClick={handleSkip}>
              Bỏ qua bước này
            </button>
            <button
              type="button"
              className="ob-btn ob-btn--primary"
              disabled={nothingPicked}
              onClick={handleFinishOnboarding}
            >
              Xem Top 10 của tôi
            </button>
          </div>
        </div>
      </div>
    </section>
  );
}
