import React, { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import {
  ArrowDownRight,
  ArrowUpRight,
  BookOpen,
  EyeOff,
  ListPlus,
  LogOut,
  MessageSquareText,
  PlayCircle,
  Sparkles,
  Star,
} from "lucide-react";
import { fetchMyProfile } from "../api/accountApi";
import { GENRE_VI_MAP } from "../data/featuredCatalog";
import { useUserSession } from "../context/UserSessionContext";
import MovieThumb from "../components/MovieThumb";
import MovieRow from "../components/MovieRow";
import { describeInteraction, displayTitle, fromServerEvents, relativeTimeVi } from "../lib/movieText";
import "./ProfilePage.css";

const KIND_ICON = {
  star: Star,
  list: ListPlus,
  hide: EyeOff,
  play: PlayCircle,
  read: BookOpen,
  pick: Sparkles,
  chat: MessageSquareText,
  other: Sparkles,
};

const HISTORY_STEP = 8;

function strengthWord(ratio) {
  if (ratio >= 0.75) return "Rất hợp";
  if (ratio >= 0.45) return "Hợp";
  return "Hơi hợp";
}

export default function ProfilePage() {
  const {
    user,
    starRatings,
    historyOn,
    setHistoryConsent,
    favorites,
    dislikedIds,
    interactions: localInteractions,
    profileAnalytics,
    isAccount,
    profileVersion,
    getMovieById,
    clearHistory,
    logout,
  } = useUserSession();
  const [confirmClear, setConfirmClear] = useState(false);
  const [historyCount, setHistoryCount] = useState(HISTORY_STEP);

  // Có tài khoản: đọc hồ sơ máy chủ dựng từ bảng `interactions` (API /me/profile của A)
  const [server, setServer] = useState(null);
  useEffect(() => {
    if (!isAccount) {
      setServer(null);
      return undefined;
    }
    let active = true;
    fetchMyProfile()
      .then((p) => active && setServer(p))
      .catch(() => active && setServer(null));
    return () => {
      active = false;
    };
  }, [isAccount, profileVersion]);

  const interactions = useMemo(
    () => (server ? fromServerEvents(server.recent_interactions) : localInteractions),
    [server, localInteractions]
  );
  // Đang tắt lưu lịch sử thì hồ sơ máy chủ đã cũ: tính từ sao, danh sách và phim đã ẩn
  const useServerTaste = historyOn && server?.genre_affinities?.length > 0;
  const genreChartData = useServerTaste
    ? server.genre_affinities.map((g) => ({ ...g, genreVi: GENRE_VI_MAP[g.genre] || g.genre }))
    : profileAnalytics.genreChartData;
  const topInfluentialMovies = useServerTaste
    ? server.top_influential_movies.map((m) => ({
        movieId: m.movie_id,
        title: m.title,
        impact: m.weight,
        genres: [],
      }))
    : profileAnalytics.topInfluentialMovies;

  // IMAX là định dạng chiếu, không phải thể loại: không đưa vào gu phim
  const realGenres = genreChartData.filter((g) => g.genre !== "IMAX");
  const likedGenres = realGenres.filter((g) => g.score > 0).slice(0, 8);
  const dislikedGenres = realGenres.filter((g) => g.score < 0);
  const maxScore = Math.max(0.01, ...likedGenres.map((g) => g.score));

  const favoriteMovies = useMemo(
    () => favorites.map((id) => getMovieById(id)).filter(Boolean),
    [favorites, getMovieById]
  );

  // Phim không có trong lịch sử thì ghi theo lựa chọn đang lưu
  const choiceLabel = (id) => {
    if (starRatings[id]) return `Bạn chấm ${starRatings[id]} sao`;
    if (dislikedIds.includes(id)) return "Bạn đã ẩn phim này";
    if (favorites.includes(id)) return "Trong Danh sách của tôi";
    return "";
  };

  const shapingMovies = topInfluentialMovies.map((item) => {
    const latest = interactions.find((ev) => ev.movieId === item.movieId);
    const movie = getMovieById(item.movieId) || {
      movie_id: item.movieId,
      title: item.title,
      genres: item.genres,
    };
    return {
      ...item,
      movie,
      label: latest ? describeInteraction(latest).short : choiceLabel(item.movieId),
    };
  });

  const displayName = user?.name || "Khách";
  const ratedCount = Object.keys(starRatings).length;

  return (
    <div className="pf">
      {/* ---------- Đầu trang ---------- */}
      <header className="pf-head">
        <div className="pf-id">
          <span className="pf-avatar" aria-hidden="true">
            {displayName.charAt(0).toUpperCase()}
          </span>
          <div>
            <h1 className="pf-title">Hồ sơ sở thích của bạn</h1>
            <p className="pf-who">
              {displayName}
              {isAccount ? <span className="pf-dot"> · {user.username}</span> : null}
            </p>
          </div>
        </div>
        <div className="pf-head__actions">
          <Link to="/onboarding" className="pf-btn pf-btn--secondary">
            Chọn lại phim yêu thích
          </Link>
          {isAccount ? (
            <button type="button" className="pf-btn pf-btn--ghost" onClick={logout}>
              <LogOut size={16} aria-hidden="true" /> Đăng xuất
            </button>
          ) : (
            <Link to="/auth?mode=register" className="pf-btn pf-btn--ghost">
              Đăng ký để giữ lại gu phim
            </Link>
          )}
        </div>
      </header>

      <dl className="pf-stats">
        <div>
          <dt>Phim đã chấm sao</dt>
          <dd>{ratedCount}</dd>
        </div>
        <div>
          <dt>Trong Danh sách của tôi</dt>
          <dd>{favorites.length}</dd>
        </div>
        <div>
          <dt>Phim đã ẩn</dt>
          <dd>{dislikedIds.length}</dd>
        </div>
      </dl>

      {/* ---------- Gu phim + phim định hình gu ---------- */}
      <div className="pf-grid">
        <section className="pf-card" aria-labelledby="pf-taste">
          <h2 id="pf-taste" className="pf-h2">
            Gu phim của bạn
          </h2>
          <p className="pf-sub">
            Đổi ngay sau mỗi lần bạn chấm sao, thêm vào danh sách hay ẩn một phim.
          </p>

          {likedGenres.length === 0 ? (
            <div className="pf-empty">
              <p>Chưa đủ dữ liệu để vẽ gu phim của bạn.</p>
              <Link to="/" className="pf-link">
                Chấm sao vài phim ở trang chủ
              </Link>
            </div>
          ) : (
            <ul className="pf-bars">
              {likedGenres.map((g) => {
                const ratio = g.score / maxScore;
                return (
                  <li key={g.genre}>
                    <span className="pf-bars__name">{g.genreVi}</span>
                    <span className="pf-bars__track" aria-hidden="true">
                      <span className="pf-bars__fill" style={{ width: `${Math.max(6, ratio * 100)}%` }} />
                    </span>
                    <span className="pf-bars__word">{strengthWord(ratio)}</span>
                  </li>
                );
              })}
            </ul>
          )}

          {dislikedGenres.length > 0 && (
            <p className="pf-less">
              Ít hợp với bạn:{" "}
              {dislikedGenres.map((g) => GENRE_VI_MAP[g.genre] || g.genre).join(", ")}
            </p>
          )}
        </section>

        <section className="pf-card" aria-labelledby="pf-shaping">
          <h2 id="pf-shaping" className="pf-h2">
            Phim định hình gu của bạn
          </h2>
          <p className="pf-sub">Những phim ảnh hưởng nhiều nhất tới đề xuất bạn đang thấy.</p>

          {shapingMovies.length === 0 ? (
            <div className="pf-empty">
              <p>Chưa có phim nào. Chấm sao hoặc thêm phim vào danh sách để bắt đầu.</p>
            </div>
          ) : (
            <ol className="pf-shaping">
              {shapingMovies.map((item) => {
                const up = item.impact >= 0;
                return (
                  <li key={item.movieId}>
                    <Link to={`/movie/${item.movieId}`} className="pf-shaping__item">
                      <span className="pf-shaping__poster">
                        <MovieThumb movie={item.movie} className="" />
                      </span>
                      <span className="pf-shaping__text">
                        <span className="pf-shaping__title">{displayTitle(item.title)}</span>
                        <span className="pf-shaping__label">{item.label}</span>
                      </span>
                      <span className={`pf-shaping__dir ${up ? "up" : "down"}`}>
                        {up ? (
                          <ArrowUpRight size={16} aria-hidden="true" />
                        ) : (
                          <ArrowDownRight size={16} aria-hidden="true" />
                        )}
                        {up ? "Đề xuất nhiều hơn" : "Đề xuất ít hơn"}
                      </span>
                    </Link>
                  </li>
                );
              })}
            </ol>
          )}
        </section>
      </div>

      {/* ---------- Danh sách của tôi ---------- */}
      <div className="pf-row">
        {favoriteMovies.length > 0 ? (
          <MovieRow
            title="Danh sách của tôi"
            movies={favoriteMovies}
            sourceContext="profile_my_list"
          />
        ) : (
          <section className="pf-card pf-card--flat">
            <h2 className="pf-h2">Danh sách của tôi</h2>
            <p className="pf-sub">
              Bấm dấu + trên một phim để lưu lại xem sau. Phim bạn lưu cũng giúp đề xuất sát gu hơn.
            </p>
          </section>
        )}
      </div>

      {/* ---------- Hoạt động gần đây ---------- */}
      <section className="pf-card" aria-labelledby="pf-activity">
        <h2 id="pf-activity" className="pf-h2">
          Hoạt động gần đây
        </h2>
        {!historyOn && interactions.length > 0 && (
          <p className="pf-sub">Lưu lịch sử đang tắt. Dưới đây là hoạt động cũ, bạn có thể xoá ở cuối trang.</p>
        )}
        {interactions.length === 0 ? (
          <p className="pf-sub">
            {historyOn
              ? "Chưa có hoạt động nào."
              : "Lưu lịch sử đang tắt nên hoạt động của bạn không được ghi lại."}
          </p>
        ) : (
          <>
            <ul className="pf-activity">
              {interactions.slice(0, historyCount).map((ev) => {
                const d = describeInteraction(ev);
                const Icon = KIND_ICON[d.kind] || Sparkles;
                const body = ev.movieId ? (
                  <Link to={`/movie/${ev.movieId}`} className="pf-activity__text">
                    {d.text}
                  </Link>
                ) : (
                  <span className="pf-activity__text">{d.text}</span>
                );
                return (
                  <li key={ev.id} className={`pf-activity__item kind-${d.kind}`}>
                    <span className="pf-activity__icon" aria-hidden="true">
                      <Icon size={16} />
                    </span>
                    {body}
                    <time className="pf-activity__time" dateTime={ev.timestamp}>
                      {relativeTimeVi(ev.timestamp)}
                    </time>
                  </li>
                );
              })}
            </ul>
            {interactions.length > historyCount && (
              <button
                type="button"
                className="pf-btn pf-btn--ghost pf-more"
                onClick={() => setHistoryCount((n) => n + HISTORY_STEP * 2)}
              >
                Xem thêm hoạt động
              </button>
            )}
          </>
        )}
      </section>

      {/* ---------- Quyền riêng tư ---------- */}
      <section className="pf-card" aria-labelledby="pf-privacy">
        <h2 id="pf-privacy" className="pf-h2">
          Quyền riêng tư và dữ liệu
        </h2>
        <ul className="pf-privacy">
          <li>
            <span className="pf-privacy__name">Lọc theo độ tuổi</span>
            <span className="pf-privacy__value">
              {user?.allowAdult
                ? "Bạn từ 18 tuổi trở lên, được xem mọi phim trong kho."
                : isAccount && user.birthYear
                  ? "Bạn dưới 18 tuổi, phim dành cho người lớn được ẩn."
                  : "Chưa có năm sinh nên phim dành cho người lớn được ẩn."}
            </span>
          </li>
          <li>
            <span className="pf-privacy__name" id="pf-history-label">
              Lưu lịch sử để gợi ý
            </span>
            <span className="pf-privacy__value pf-consent">
              <span>
                {historyOn
                  ? "Đang bật. Hoạt động và câu hỏi chat được lưu vào tài khoản để chọn phim cho bạn."
                  : "Đang tắt. Chỉ giữ sao bạn chấm, Danh sách của tôi và phim bạn ẩn."}
              </span>
              {isAccount ? (
                <button
                  type="button"
                  role="switch"
                  aria-checked={historyOn}
                  aria-labelledby="pf-history-label"
                  className="pf-switch"
                  onClick={() => setHistoryConsent(!historyOn)}
                />
              ) : (
                <Link to="/auth?mode=register" className="pf-link">
                  Đăng ký để bật
                </Link>
              )}
            </span>
          </li>
          <li>
            <span className="pf-privacy__name">Câu hỏi Chat AI</span>
            <span className="pf-privacy__value">
              Có thể được gửi tới dịch vụ AI bên ngoài, không kèm tên, email hay hồ sơ của bạn.
            </span>
          </li>
        </ul>

        <div className="pf-danger">
          <div>
            <p className="pf-danger__title">Xoá toàn bộ lịch sử</p>
            <p className="pf-sub">
              Xoá phim đã chấm, danh sách, phim đã ẩn và câu hỏi chat. Đề xuất sẽ quay về như lúc mới đăng ký.
            </p>
          </div>
          {!confirmClear ? (
            <button type="button" className="pf-btn pf-btn--danger" onClick={() => setConfirmClear(true)}>
              Xoá lịch sử
            </button>
          ) : (
            <div className="pf-danger__confirm" role="group" aria-label="Xác nhận xoá lịch sử">
              <button
                type="button"
                className="pf-btn pf-btn--danger-solid"
                onClick={() => {
                  clearHistory();
                  setConfirmClear(false);
                }}
              >
                Xoá hết lịch sử
              </button>
              <button type="button" className="pf-btn pf-btn--ghost" onClick={() => setConfirmClear(false)}>
                Giữ lại
              </button>
            </div>
          )}
        </div>
      </section>

      {/* ---------- Chi tiết kỹ thuật (cho demo / báo cáo Trụ cột 3) ---------- */}
      <details className="pf-tech">
        <summary>Chi tiết kỹ thuật: tín hiệu và trọng số</summary>
        <p className="pf-sub">
          Mỗi tương tác là một tín hiệu có trọng số (đọc từ <code>ml/config/signal_weights.json</code>), nhân với độ gần đây để cập nhật hồ
          sơ ngay lập tức.
        </p>
        <div className="pf-tech__scroll">
          <table>
            <thead>
              <tr>
                <th scope="col">Thời điểm</th>
                <th scope="col">Ngữ cảnh</th>
                <th scope="col">Hành động</th>
                <th scope="col">Kết quả</th>
                <th scope="col" className="num">
                  Trọng số
                </th>
              </tr>
            </thead>
            <tbody>
              {interactions.slice(0, 25).map((ev) => (
                <tr key={ev.id}>
                  <td>{new Date(ev.timestamp).toLocaleString("vi-VN")}</td>
                  <td>
                    <code>{ev.context}</code>
                  </td>
                  <td>{ev.movieTitle}</td>
                  <td>{ev.outcome}</td>
                  <td className={`num ${ev.signalWeight >= 0 ? "pos" : "neg"}`}>
                    {ev.signalWeight >= 0 ? `+${ev.signalWeight}` : ev.signalWeight}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {genreChartData.length > 0 && (
          <p className="pf-sub">
            Điểm thể loại:{" "}
            {genreChartData.map((g) => `${g.genreVi} ${g.score}`).join(" · ")}
          </p>
        )}
      </details>
    </div>
  );
}
