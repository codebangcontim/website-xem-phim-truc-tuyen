import React, { useState } from "react";
import { Link } from "react-router-dom";
import {
  Bot,
  CheckCircle2,
  Clock,
  Info,
  Send,
  ShieldAlert,
  ThumbsDown,
  ThumbsUp,
} from "lucide-react";
import { sendChatMessage } from "../api/cinematchApi";
import { GENRE_VI_MAP } from "../data/featuredCatalog";
import { useUserSession } from "../context/UserSessionContext";
import MovieThumb from "../components/MovieThumb";

const SAMPLE_PROMPTS = [
  "phim hài nhẹ nhàng, khoảng 90 phút, giống Intouchables",
  "tối nay hơi buồn, muốn xem phim ấm áp chữa lành dưới 2 tiếng",
  "phim khoa học viễn tưởng hack não giống The Matrix",
  "mình chỉ rảnh khoảng 85 phút, gợi ý phim hoạt hình vui vẻ",
  "phim trinh thám ly kỳ không phải kinh dị, dài tầm 110 phút",
  "gợi ý phim Mai của Trấn Thành (kiểm thử chặn bịa phim ngoài kho)",
];

export default function ChatAIPage() {
  const {
    user,
    ratings,
    dislikedIds,
    preferredGenres,
    chatHistory,
    rememberMovies,
    recordChatTurn,
    rateChatTurn,
  } = useUserSession();

  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);

  const handleSend = async (customText) => {
    const text = (customText ?? input).trim();
    if (!text || sending) return;
    setSending(true);
    setInput("");

    const res = await sendChatMessage({
      message: text,
      user_id: user?.id || null,
      user_ratings: ratings,
      disliked_movie_ids: dislikedIds,
      preferred_genres: preferredGenres,
      allow_adult: Boolean(user?.allowAdult),
      birth_year: user?.birthYear || null,
      top_n: 5,
      use_llm: true,
    });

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

    setSending(false);
  };

  return (
    <div className="nf-main-wrap nf-page-offset">
      <div className="nf-row-header" style={{ marginBottom: 20 }}>
        <div>
          <div className="nf-series-mark" style={{ marginBottom: 6 }}>
            <span className="nf-n-badge">C</span>
            <span>TRỢ LÝ CHAT AI (RAG 5 BƯỚC · TASK B8)</span>
          </div>
          <h1 style={{ margin: 0, fontSize: "1.75rem", fontWeight: 800 }}>
            Hỏi Chat AI tìm phim trong kho CineMatch
          </h1>
          <p className="nf-row-sub">
            Nói tự nhiên về tâm trạng, thời gian rảnh hoặc phim bạn thích. Học máy CineMatch chọn 100% phim từ CSDL.
          </p>
        </div>
      </div>

      <div className="nf-chat-layout">
        <div className="nf-panel" style={{ display: "flex", flexDirection: "column", gap: 16 }}>
          <div
            style={{
              background: "#202020",
              borderLeft: "3px solid var(--nf-red)",
              borderRadius: 4,
              padding: "10px 14px",
              fontSize: "0.8rem",
              color: "#d4d4d4",
              display: "flex",
              gap: 10,
              alignItems: "flex-start",
            }}
          >
            <ShieldAlert size={16} color="#e50914" style={{ flexShrink: 0, marginTop: 2 }} />
            <span>
              <strong>Minh bạch AI &amp; Quyền riêng tư:</strong> Chat chỉ gửi câu hỏi và thông tin 5 phim trong kho tới mô hình ngôn ngữ (không gửi thông tin cá nhân). Mọi <code>movie_id</code> đều qua bước kiểm tra cứng với CSDL.
            </span>
          </div>

          <div className="nf-chat-stream">
            {chatHistory.length === 0 ? (
              <div style={{ textAlign: "center", padding: "56px 16px", color: "var(--nf-text-secondary)" }}>
                <Bot size={42} color="#e50914" style={{ marginBottom: 10 }} />
                <div style={{ fontWeight: 700, fontSize: "1rem", color: "#fff", marginBottom: 6 }}>
                  Xin chào{user?.name ? ` ${user.name}` : ""}! Tối nay bạn muốn xem phim gì?
                </div>
                <div style={{ fontSize: "0.86rem" }}>
                  Nhập câu hỏi bên dưới hoặc chọn nhanh một câu mẫu ở cột bên phải.
                </div>
              </div>
            ) : (
              [...chatHistory].reverse().map((turn) => (
                <div key={turn.id} style={{ display: "flex", flexDirection: "column", gap: 10 }}>
                  <div className="nf-bubble-user">{turn.query}</div>

                  <div className="nf-bubble-ai">
                    {turn.ok === false ? (
                      <div style={{ color: "#ff6b72" }}>{turn.error}</div>
                    ) : (
                      <>
                        <div style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 8 }}>
                          <span className="nf-n-badge">C</span>
                          <strong>CineMatch AI</strong>
                          <span
                            className="nf-badge"
                            style={{ background: "rgba(70, 211, 105, 0.16)", color: "#46d369" }}
                          >
                            <CheckCircle2 size={11} /> 100% trong kho
                          </span>
                          <span style={{ marginLeft: "auto", fontSize: "0.75rem", color: "var(--nf-text-muted)" }}>
                            {turn.latencyMs} ms
                          </span>
                        </div>

                        <p style={{ margin: "0 0 10px" }}>{turn.reply}</p>

                        <div style={{ display: "flex", flexWrap: "wrap", gap: 6, marginBottom: 10 }}>
                          {(turn.intent?.genres || []).map((g) => (
                            <span key={g} className="nf-badge nf-badge-dark">
                              Thể loại: {GENRE_VI_MAP[g] || g}
                            </span>
                          ))}
                          {turn.intent?.mood && (
                            <span className="nf-badge nf-badge-dark">Tâm trạng: {turn.intent.mood}</span>
                          )}
                          {turn.intent?.free_minutes && (
                            <span className="nf-badge nf-badge-dark">
                              <Clock size={11} /> ≤ {Math.round(turn.intent.free_minutes)} phút
                            </span>
                          )}
                          {turn.intent?.reference_movie && (
                            <span className="nf-badge nf-badge-dark">
                              Tham chiếu: {turn.intent.reference_movie}
                            </span>
                          )}
                        </div>

                        {turn.fallbackUsed && (
                          <div
                            style={{
                              fontSize: "0.76rem",
                              color: "#e5a00d",
                              marginBottom: 8,
                              display: "flex",
                              alignItems: "center",
                              gap: 5,
                            }}
                          >
                            <Info size={13} />
                            <span>
                              Đang chạy dự phòng an toàn (không gọi LLM ngoài) — vẫn trả đủ {turn.movies.length} thẻ phim từ kho CineMatch.
                            </span>
                          </div>
                        )}

                        <div className="nf-chat-movies">
                          {turn.movies.map((m) => (
                            <Link
                              key={m.movie_id}
                              to={`/movie/${m.movie_id}`}
                              className="nf-chat-movie-card"
                            >
                              <div style={{ position: "relative", aspectRatio: "16 / 9", overflow: "hidden" }}>
                                <MovieThumb movie={m} />
                                <div className="nf-thumb-scrim" />
                                <span
                                  className="nf-badge nf-badge-dark"
                                  style={{ position: "absolute", top: 6, left: 6, zIndex: 2 }}
                                >
                                  #{m.movie_id}
                                </span>
                                {m.runtime && (
                                  <span
                                    className="nf-badge nf-badge-dark"
                                    style={{ position: "absolute", top: 6, right: 6, zIndex: 2 }}
                                  >
                                    {Math.round(m.runtime)}p
                                  </span>
                                )}
                              </div>
                              <div style={{ padding: "10px 11px", display: "flex", flexDirection: "column", gap: 4 }}>
                                <div style={{ fontWeight: 700, fontSize: "0.86rem", color: "#fff" }}>
                                  {m.title}
                                </div>
                                <div style={{ fontSize: "0.75rem", color: "#b3b3b3", lineHeight: 1.4 }}>
                                  {m.chat_description || m.overview}
                                </div>
                              </div>
                            </Link>
                          ))}
                        </div>

                        <div
                          style={{
                            display: "flex",
                            alignItems: "center",
                            gap: 8,
                            marginTop: 14,
                            paddingTop: 10,
                            borderTop: "1px solid var(--nf-border)",
                          }}
                        >
                          <span style={{ fontSize: "0.78rem", color: "var(--nf-text-muted)" }}>
                            Gợi ý này có hợp ý bạn không?
                          </span>
                          <button
                            type="button"
                            className={`nf-btn nf-btn-sm ${turn.feedback === "helpful" ? "nf-btn-white" : "nf-btn-outline"}`}
                            onClick={() => rateChatTurn(turn.id, "helpful")}
                          >
                            <ThumbsUp size={13} /> Hữu ích (+0.3)
                          </button>
                          <button
                            type="button"
                            className={`nf-btn nf-btn-sm ${turn.feedback === "not_helpful" ? "nf-btn-danger" : "nf-btn-outline"}`}
                            onClick={() => rateChatTurn(turn.id, "not_helpful")}
                          >
                            <ThumbsDown size={13} /> Không hữu ích (−0.3)
                          </button>
                        </div>
                      </>
                    )}
                  </div>
                </div>
              ))
            )}
          </div>

          <form
            onSubmit={(e) => {
              e.preventDefault();
              handleSend();
            }}
            style={{ display: "flex", gap: 10 }}
          >
            <input
              className="nf-input"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              placeholder='Ví dụ: "phim hài nhẹ nhàng, khoảng 90 phút, giống Intouchables"...'
              disabled={sending}
            />
            <button
              type="submit"
              className="nf-btn nf-btn-red"
              disabled={sending || !input.trim()}
            >
              <Send size={15} />
              {sending ? "Đang tìm..." : "Gửi"}
            </button>
          </form>
        </div>

        <aside style={{ display: "flex", flexDirection: "column", gap: 16 }}>
          <div className="nf-panel">
            <h2 style={{ margin: "0 0 12px", fontSize: "1rem" }}>Câu hỏi mẫu gợi ý</h2>
            <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
              {SAMPLE_PROMPTS.map((q) => (
                <button
                  key={q}
                  type="button"
                  className="nf-btn nf-btn-outline nf-btn-sm"
                  style={{
                    justifyContent: "flex-start",
                    textAlign: "left",
                    lineHeight: 1.4,
                    padding: "9px 12px",
                    fontWeight: 500,
                  }}
                  onClick={() => handleSend(q)}
                  disabled={sending}
                >
                  “{q}”
                </button>
              ))}
            </div>
          </div>

          <div className="nf-panel" style={{ fontSize: "0.83rem", color: "var(--nf-text-secondary)", lineHeight: 1.6 }}>
            <h2 style={{ margin: "0 0 8px", fontSize: "0.98rem", color: "#fff" }}>
              Quy trình RAG 5 bước
            </h2>
            <ol style={{ margin: 0, paddingLeft: 18 }}>
              <li>Tách ý định (thể loại, tâm trạng, thời lượng, phim tham chiếu).</li>
              <li>Tìm &amp; xếp hạng 5 phim trong kho bằng luật ngữ cảnh + LightGBM.</li>
              <li>Gửi LLM chỉ 5 phim đó để viết lời mô tả.</li>
              <li>Kiểm tra cứng <code>movie_id</code> với CSDL.</li>
              <li>Lỗi API LLM → tự dự phòng trả 5 thẻ phim + tóm tắt kho.</li>
            </ol>
          </div>
        </aside>
      </div>
    </div>
  );
}
