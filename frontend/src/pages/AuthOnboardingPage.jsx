import React, { useEffect, useState } from "react";
import { Navigate, useLocation, useNavigate, useSearchParams } from "react-router-dom";
import { Check, Eye, EyeOff } from "lucide-react";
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

const THIS_YEAR = new Date().getFullYear();

/** Kiểm tra trước khi gửi; luật khớp với máy chủ (backend/auth/schemas.py). */
function validate(mode, f) {
  const errors = {};
  if (mode === "login") {
    if (!f.username.trim()) errors.username = "Nhập tên đăng nhập.";
    if (!f.password) errors.password = "Nhập mật khẩu.";
    return errors;
  }
  if (!/^\S{3,64}$/.test(f.username.trim()))
    errors.username = "Tên đăng nhập cần ít nhất 3 ký tự, không có khoảng trắng.";
  if (f.password.length < 6) errors.password = "Mật khẩu cần ít nhất 6 ký tự.";
  if (!f.name.trim()) errors.name = "Nhập tên hiển thị, ví dụ Minh Anh.";
  if (f.email.trim() && !/^\S+@\S+\.\S+$/.test(f.email.trim()))
    errors.email = "Email cần có dạng ten@gmail.com, hoặc để trống.";
  const y = Number(f.birthYear);
  if (!Number.isInteger(y) || y < 1920 || y > THIS_YEAR) errors.birthYear = `Nhập năm sinh từ 1920 đến ${THIS_YEAR}.`;
  return errors;
}

const FIELD_ORDER = ["username", "password", "name", "birthYear", "email"];

function Steps({ step }) {
  return (
    <ol className="ob-steps" aria-label="Các bước đăng ký">
      {["Tài khoản", "Chọn phim"].map((label, i) => (
        <li
          key={label}
          className={`ob-step ${step > i + 1 ? "is-done" : ""}`}
          aria-current={step === i + 1 ? "step" : undefined}
        >
          Bước {i + 1} · {label}
        </li>
      ))}
    </ol>
  );
}

function Field({ id, label, error, hint, children, ...input }) {
  return (
    <div className="ob-field">
      <label htmlFor={id}>{label}</label>
      <div className="ob-field__box">
        <input
          id={id}
          aria-invalid={error ? "true" : undefined}
          aria-describedby={error ? `${id}-error` : hint ? `${id}-hint` : undefined}
          {...input}
        />
        {children}
      </div>
      {error ? (
        <p id={`${id}-error`} className="ob-error">
          {error}
        </p>
      ) : (
        hint && (
          <p id={`${id}-hint`} className="ob-hint">
            {hint}
          </p>
        )
      )}
    </div>
  );
}

function AccountForm() {
  const [params, setParams] = useSearchParams();
  const navigate = useNavigate();
  const { signIn, signUp, skipOnboarding } = useUserSession();
  const mode = params.get("mode") === "register" ? "register" : "login";
  const isLogin = mode === "login";

  const [form, setForm] = useState({ username: "", password: "", name: "", birthYear: "", email: "" });
  const [consent, setConsent] = useState(true);
  const [showPassword, setShowPassword] = useState(false);
  const [errors, setErrors] = useState({});
  const [failure, setFailure] = useState("");
  const [busy, setBusy] = useState(false);

  const bind = (key) => ({
    id: `ob-${key}`,
    value: form[key],
    error: errors[key],
    onChange: (e) => setForm((f) => ({ ...f, [key]: e.target.value })),
  });

  const switchMode = (next) => {
    setErrors({});
    setFailure("");
    setParams(next === "register" ? { mode: "register" } : {}, { replace: true });
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (busy) return;
    const found = validate(mode, form);
    setErrors(found);
    setFailure("");
    const firstBad = FIELD_ORDER.find((k) => found[k]);
    if (firstBad) {
      document.getElementById(`ob-${firstBad}`)?.focus();
      return;
    }
    setBusy(true);
    try {
      // Thành công thì AuthOnboardingPage tự chuyển trang theo trạng thái tài khoản
      if (isLogin) await signIn({ username: form.username.trim(), password: form.password });
      else
        await signUp({
          username: form.username.trim(),
          password: form.password,
          name: form.name.trim(),
          email: form.email.trim(),
          birthYear: form.birthYear,
          historyConsent: consent,
        });
    } catch (err) {
      setFailure(err.message);
      setBusy(false);
    }
  };

  const passwordField = (
    <Field
      {...bind("password")}
      label="Mật khẩu"
      type={showPassword ? "text" : "password"}
      autoComplete={isLogin ? "current-password" : "new-password"}
      maxLength={128}
      hint={isLogin ? null : "Ít nhất 6 ký tự."}
    >
      <button
        type="button"
        className="ob-eye"
        aria-label={showPassword ? "Ẩn mật khẩu" : "Hiện mật khẩu"}
        aria-pressed={showPassword}
        onClick={() => setShowPassword((v) => !v)}
      >
        {showPassword ? <EyeOff size={18} aria-hidden="true" /> : <Eye size={18} aria-hidden="true" />}
      </button>
    </Field>
  );

  const usernameField = (
    <Field
      {...bind("username")}
      label="Tên đăng nhập"
      autoComplete="username"
      autoCapitalize="none"
      spellCheck={false}
      maxLength={64}
    />
  );

  return (
    <section className="ob ob-auth ob-enter" aria-labelledby="ob-auth-title">
      <div className="ob-wall" aria-hidden="true">
        {WALL_POSTERS.map((m, i) => (
          <img key={`${m.movie_id}-${i}`} src={m.posterUrl} alt="" referrerPolicy="no-referrer" />
        ))}
      </div>

      <div className={`ob-card ${isLogin ? "" : "ob-card--wide"}`}>
        {!isLogin && <Steps step={1} />}
        <h1 id="ob-auth-title" className="ob-title">
          {isLogin ? "Đăng nhập CineMatch" : "Đăng ký xem phim trên CineMatch"}
        </h1>
        <p className="ob-lead ob-rise">
          {isLogin
            ? "Top 10, danh sách và phim bạn đã chấm vẫn ở đây."
            : `Chọn vài phim bạn thích, CineMatch xếp ngay 10 phim hợp gu từ kho ${CATALOG_SIZE} phim.`}
        </p>

        <form key={mode} className="ob-form ob-rise" style={{ "--d": "60ms" }} onSubmit={handleSubmit} noValidate>
          {isLogin ? (
            <>
              {usernameField}
              {passwordField}
            </>
          ) : (
            <>
              <div className="ob-pair">
                {usernameField}
                {passwordField}
              </div>
              <div className="ob-pair">
                <Field {...bind("name")} label="Tên hiển thị" autoComplete="name" maxLength={255} />
                <Field
                  {...bind("birthYear")}
                  label="Năm sinh"
                  inputMode="numeric"
                  autoComplete="bday-year"
                  maxLength={4}
                  hint="Để ẩn phim người lớn nếu bạn dưới 18."
                />
              </div>
              <Field
                {...bind("email")}
                label="Email (không bắt buộc)"
                type="email"
                autoComplete="email"
                maxLength={255}
              />
              <label className="ob-consent">
                <input type="checkbox" checked={consent} onChange={(e) => setConsent(e.target.checked)} />
                <span>
                  Cho phép lưu hoạt động xem phim và câu hỏi chat để đề xuất sát gu hơn. Bạn tắt hoặc xoá
                  được bất cứ lúc nào trong Hồ sơ sở thích.
                </span>
              </label>
            </>
          )}

          <p className="ob-status" role="alert">
            {failure}
          </p>

          <div className="ob-actions">
            <button type="submit" className="ob-btn ob-btn--primary" disabled={busy}>
              {busy ? "Đang xử lý..." : isLogin ? "Đăng nhập" : "Tiếp tục chọn phim"}
            </button>
          </div>
        </form>

        <p className="ob-switch">
          {isLogin ? "Chưa có tài khoản?" : "Đã có tài khoản?"}{" "}
          <button type="button" onClick={() => switchMode(isLogin ? "register" : "login")}>
            {isLogin ? "Đăng ký" : "Đăng nhập"}
          </button>
        </p>
        <p className="ob-switch ob-switch--guest">
          <button
            type="button"
            onClick={() => {
              skipOnboarding();
              navigate("/");
            }}
          >
            Xem thử không cần tài khoản
          </button>
        </p>
      </div>
    </section>
  );
}

/**
 * /auth        : đăng nhập hoặc đăng ký. Đã đăng nhập thì tự chuyển đi: tài khoản chưa chọn phim
 *                lần nào -> /onboarding, còn lại -> trang chủ.
 * /onboarding  : chọn phim khởi động nguội (hoặc chọn lại, mở từ Hồ sơ).
 */
export default function AuthOnboardingPage() {
  const { pathname } = useLocation();
  const { user, isAccount } = useUserSession();
  if (pathname === "/onboarding") return <PickMovies />;
  if (isAccount) return <Navigate to={user.onboardingCompleted ? "/" : "/onboarding"} replace />;
  return <AccountForm />;
}

function PickMovies() {
  const navigate = useNavigate();
  const { user, isAccount, preferredGenres, completeOnboarding, skipOnboarding } = useUserSession();
  const [isFirstTime] = useState(!user?.onboardingCompleted);

  const [selectedIds, setSelectedIds] = useState([]);
  const [selectedGenres, setSelectedGenres] = useState(preferredGenres || []);
  const [limitHit, setLimitHit] = useState(false);

  const onboardingPool = FEATURED_MOVIES.slice(0, 16);

  useEffect(() => {
    window.scrollTo(0, 0);
  }, []);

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
    if (isFirstTime) skipOnboarding();
    navigate(isFirstTime ? "/" : "/me/profile");
  };

  const nothingPicked = selectedIds.length === 0 && selectedGenres.length === 0;
  const countNote = limitHit
    ? "Đã đủ 5 phim. Bỏ chọn một phim để đổi."
    : selectedIds.length < MIN_SUGGESTED
      ? `Chọn thêm ${MIN_SUGGESTED - selectedIds.length} phim để Top 10 sát gu hơn.`
      : "Đủ để tạo Top 10 của bạn.";

  return (
    <section className="ob ob-pick ob-enter" aria-labelledby="ob-pick-title">
      <div className="ob-pick__head">
        {isFirstTime && isAccount && <Steps step={2} />}
        <h1 id="ob-pick-title" className="ob-title">
          Chọn 3 đến 5 phim bạn thích
        </h1>
        <p className="ob-lead ob-rise">
          {isFirstTime
            ? "CineMatch dùng các phim này để xếp Top 10 đầu tiên cho bạn. Thêm thể loại hay xem nếu muốn, hoặc bỏ qua để xem phim phổ biến."
            : "Phim và thể loại bạn chọn được cộng thêm vào gu hiện tại, Top 10 đổi theo ngay."}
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
              {isFirstTime ? "Bỏ qua bước này" : "Quay lại Hồ sơ"}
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
