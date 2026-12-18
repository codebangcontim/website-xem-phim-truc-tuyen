import React, { useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { ArrowRight, Send, ThumbsDown, ThumbsUp } from "lucide-react";
import { sendChatMessage } from "../api/cinematchApi";
import { GENRE_VI_MAP } from "../data/featuredCatalog";
import { useUserSession } from "../context/UserSessionContext";
import MovieThumb from "../components/MovieThumb";
import { displayTitle } from "../lib/movieText";
import "./ChatAIPage.css";

const SAMPLE_PROMPTS = [
  "Phim hài nhẹ nhàng, khoảng 90 phút, giống Intouchables",
  "Tối nay hơi buồn, muốn xem phim ấm áp dưới 2 tiếng",
  "Phim khoa học viễn tưởng hack não giống The Matrix",
  "Mình chỉ rảnh 85 phút, gợi ý phim hoạt hình vui vẻ",
  "Phim trinh thám ly kỳ, không phải kinh dị, tầm 110 phút",
  "Phim gia đình cuối tuần cả nhà cùng xem được",
];

const MOOD_VI = {
  vui: "vui vẻ",
  nhe_nhang: "nhẹ nhàng",
  buon_chua_lanh: "ấm áp, chữa lành",
  thu_gian: "thư giãn",
  kich_tinh: "kịch tính",
  lang_man: "lãng mạn",
  suy_ngam: "suy ngẫm",
  dem_khuya: "đêm khuya",
  gia_dinh: "xem cùng gia đình",
};

/** Ý định đã tách, viết thành các cụm ngắn dễ đọc. */
function intentParts(intent = {}) {
  const parts = (intent.genres || []).map((g) => GENRE_VI_MAP[g] || g);
  if (intent.mood) parts.push(MOOD_VI[intent.mood] || intent.mood);
  if (intent.free_minutes) parts.push(`khoảng ${Math.round(intent.free_minutes)} phút`);
  if (intent.reference_movie) parts.push(`giống ${displayTitle(intent.reference_movie)}`);
  return parts;
}

function ChatMovie({ movie }) {
  // Mô tả mẫu từ máy chủ kèm sẵn thời lượng, đã hiện ở dòng năm · phút nên bỏ đi cho khỏi lặp
  const desc = String(movie.chat_description || movie.overview || "").replace(/ · Thời lượng \d+ phút/, "");
  const meta = [movie.year, movie.runtime ? `${Math.round(movie.runtime)} phút` : null]
    .filter(Boolean)
    .join(" · ");
  return (
    <li>
      <Link to={`/movie/${movie.movie_id}`} className="ct-movie">
        <span className="ct-movie__poster">
          <MovieThumb movie={movie} className="" />
        </span>
        <span className="ct-movie__text">
          <span className="ct-movie__title">{displayTitle(movie.title)}</span>
          {meta && <span className="ct-movie__meta">{meta}</span>}
          <span className="ct-movie__desc">{desc}</span>
        </span>
      </Link>
    </li>
  );
}

function ChatTurn({ turn, innerRef, onRate }) {
  const parts = intentParts(turn.intent);
  const movies = turn.movies || [];
  return (
    <li className="ct-turn" ref={innerRef}>
      <p className="ct-question">
        <span className="ct-sr">Bạn hỏi: </span>
        {turn.query}
      </p>

      {turn.ok === false ? (
        <p className="ct-error">{turn.error || "Chưa tìm được phim. Bạn thử hỏi lại nhé."}</p>
      ) : (
        <div className="ct-answer">
          <p className="ct-reply">{turn.reply}</p>
          {turn.llmUsed && parts.length > 0 && (
            <p className="ct-understood">Tìm theo: {parts.join(", ")}</p>
          )}

          <ul className="ct-movies">
            {movies.map((m) => (
              <ChatMovie key={m.movie_id} movie={m} />
            ))}
          </ul>

          <div className="ct-feedback" role="group" aria-label="Đánh giá câu trả lời">
            <span className="ct-feedback__ask">Gợi ý này có hợp ý bạn không?</span>
            <button
              type="button"
              className="ct-rate"
              aria-pressed={turn.feedback === "helpful"}
              onClick={() => onRate(turn, "helpful")}
            >
              <ThumbsUp size={16} aria-hidden="true" /> Hữu ích
            </button>
            <button
              type="button"
              className="ct-rate"
              aria-pressed={turn.feedback === "not_helpful"}
              onClick={() => onRate(turn, "not_helpful")}
            >
              <ThumbsDown size={16} aria-hidden="true" /> Không hữu ích
            </button>
          </div>

          {/* Bằng chứng cho demo / báo cáo mục 4.5, thu gọn mặc định */}
          <details className="ct-tech">
            <summary>Chi tiết kỹ thuật</summary>
            <dl>
              <dt>Ý định tách được</dt>
              <dd>{parts.length ? parts.join(", ") : "Không có"}</dd>
              <dt>Lời giới thiệu</dt>
              <dd>
                {turn.llmUsed
                  ? "Mô hình ngôn ngữ bên ngoài viết"
                  : `Mẫu câu có sẵn (${turn.fallbackUsed || "không gọi mô hình ngôn ngữ"})`}
              </dd>
              <dt>Mã phim trả về</dt>
              <dd>{movies.map((m) => m.movie_id).join(", ") || "Không có"}</dd>
              <dt>Thời gian phản hồi</dt>
              <dd>{turn.latencyMs} ms</dd>
            </dl>
          </details>
        </div>
      )}
    </li>
  );
}

export default function ChatAIPage() {
  const {
    user,
    isAccount,
    historyOn,
    ratings,
    dislikedIds,
    preferredGenres,
    chatHistory,
    rememberMovies,
    recordChatTurn,
    rateChatTurn,
  } = useUserSession();

  const [input, setInput] = useState("");
  const [pending, setPending] = useState(null); // câu hỏi đang chờ trả lời
  const sending = pending !== null;
  const latestRef = useRef(null);
  const firstScroll = useRef(true);

  const handleSend = async (customText) => {
    const text = (customText ?? input).trim();
    if (!text || sending) return;
    setPending(text);
    setInput("");

    const payload = {
      message: text,
      user_ratings: ratings,
      disliked_movie_ids: dislikedIds,
      preferred_genres: preferredGenres,
      allow_adult: Boolean(user?.allowAdult),
      top_n: 5,
      use_llm: true,
    };
    const res = await sendChatMessage(payload, { record: isAccount && historyOn });

    if (res.movies?.length) {
      rememberMovies(res.movies);
    }

    recordChatTurn({
      id: `turn_${Date.now()}`,
      timestamp: new Date().toISOString(),
      query: text,
      ok: res.ok,
      error: res.error || null,
      reply: res.reply,
      intent: res.intent || {},
      movies: res.movies || [],
      llmUsed: Boolean(res.llm_used),
      fallbackUsed: res.fallback_used || null,
      latencyMs: res.latency_ms || 0,
      feedback: null,
    });

    setPending(null);
  };

  // Bấm lại đúng nút đã chọn thì bỏ qua, tránh cộng tín hiệu nhiều lần
  const handleRate = (turn, feedback) => {
    if (turn.feedback !== feedback) rateChatTurn(turn.id, feedback);
  };

  // Câu hỏi mẫu gửi từ trang chủ qua ?q=... : hỏi ngay một lần rồi xoá khỏi URL
  const [searchParams, setSearchParams] = useSearchParams();
  const askedFromUrl = useRef(false);
  useEffect(() => {
    const q = (searchParams.get("q") || "").trim();
    if (!q || askedFromUrl.current) return;
    askedFromUrl.current = true;
    setSearchParams({}, { replace: true });
    handleSend(q);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Đưa câu hỏi mới nhất lên đầu khung nhìn
  const latestId = chatHistory[0]?.id;
  useEffect(() => {
    if (!latestRef.current) return;
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    latestRef.current.scrollIntoView({
      block: "start",
      behavior: firstScroll.current || reduced ? "auto" : "smooth",
    });
    firstScroll.current = false;
  }, [latestId, pending]);

  const turns = [...chatHistory].reverse();
  const isEmpty = turns.length === 0 && !sending;

  return (
    <section className="ct" aria-labelledby="ct-title">
      <header className="ct-head">
        <h1 id="ct-title" className="ct-title">
          Tìm phim bằng Chat AI
        </h1>
        <p className="ct-lead">
          Nói tâm trạng, thời gian rảnh hoặc một phim bạn thích. Chat AI chọn 5 phim có sẵn trong kho
          CineMatch.
        </p>
      </header>

      {isEmpty ? (
        <ul className="ct-prompts" aria-label="Câu hỏi mẫu">
          {SAMPLE_PROMPTS.map((q) => (
            <li key={q}>
              <button type="button" className="ct-prompt" onClick={() => handleSend(q)}>
                <span>{q}</span>
                <ArrowRight size={16} aria-hidden="true" className="ct-prompt__arrow" />
              </button>
            </li>
          ))}
        </ul>
      ) : (
        <ol className="ct-stream">
          {turns.map((turn, i) => (
            <ChatTurn
              key={turn.id}
              turn={turn}
              innerRef={!sending && i === turns.length - 1 ? latestRef : null}
              onRate={handleRate}
            />
          ))}
          {sending && (
            <li className="ct-turn" ref={latestRef}>
              <p className="ct-question">{pending}</p>
            </li>
          )}
        </ol>
      )}

      <p className="ct-status" role="status">
        {sending ? "Đang tìm phim trong kho..." : ""}
      </p>

      <div className="ct-composer">
        <form
          className="ct-form"
          onSubmit={(e) => {
            e.preventDefault();
            handleSend();
          }}
        >
          <label htmlFor="ct-input" className="ct-sr">
            Câu hỏi tìm phim
          </label>
          <input
            id="ct-input"
            className="ct-input"
            autoComplete="off"
            maxLength={500}
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="Bạn muốn xem phim thế nào?"
          />
          <button
            type="submit"
            className="ct-send"
            aria-label="Gửi câu hỏi"
            disabled={sending || !input.trim()}
          >
            <Send size={18} aria-hidden="true" />
            <span className="ct-send__word">Gửi</span>
          </button>
        </form>
        <p className="ct-privacy">
          Câu hỏi có thể được gửi tới dịch vụ AI bên ngoài, không kèm tên, email hay hồ sơ. Đừng ghi
          thông tin cá nhân vào câu hỏi.
        </p>
      </div>
    </section>
  );
}
