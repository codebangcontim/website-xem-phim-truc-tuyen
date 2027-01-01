"""
ORM model cho hai bảng thu thập phản hồi người dùng (Task A2 - Trụ cột 3).

1. `impressions`  : mỗi lượt đề xuất/xem, lưu DANH SÁCH phim đã hiển thị
                    -> biết được cả phim người dùng nhìn thấy nhưng bỏ qua (bỏ qua = tín hiệu).
2. `interactions` : hành vi theo bộ ba Ngữ cảnh - Hành động - Kết quả,
                    có `impression_id` để nối về đúng lần hiển thị đã sinh ra hành vi đó.

Ghi chú thiết kế:
- `movie_id` là khóa mềm: kho phim nằm ở `ml/data/movies.parquet` (do Thành viên A làm ở A1),
  không đặt khóa ngoại cứng sang bảng movies để không phá vỡ dữ liệu ở `ml/data/`.
- Cột kiểu JSON: PostgreSQL dùng JSONB, SQLite lưu dạng TEXT nhưng vẫn đọc/ghi như dict/list.
- `signal_weight` là trọng số tín hiệu ngầm đã tính lúc ghi (theo `ml/config/signal_weights.json`,
  CHƯA nhân hệ số suy giảm thời gian). Suy giảm theo `occurred_at` được áp dụng khi dựng hồ sơ A4-A5.
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    delete,
    event,
    func,
    select,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.db.database import Base

# JSON: JSONB trên PostgreSQL, TEXT trên SQLite (SQLAlchemy tự chuyển đổi)
JSONType = JSON().with_variant(JSONB, "postgresql")
# BigInteger tự tăng: SQLite chỉ tự tăng với INTEGER PRIMARY KEY
BigIntPK = BigInteger().with_variant(Integer, "sqlite")


def utc_now() -> datetime:
    """Thời điểm hiện tại theo múi giờ UTC (có timezone để tính suy giảm chính xác)."""
    return datetime.now(timezone.utc)


class Impression(Base):
    """Một lượt hiển thị danh sách phim cho người dùng."""

    __tablename__ = "impressions"

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)

    # Người dùng đã đăng nhập (NULL nếu khách vãng lai -> dùng session_key)
    user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    session_key: Mapped[str | None] = mapped_column(String(64), nullable=True)

    # Mã lượt đề xuất, giúp nối một request /recommend với các sự kiện sau đó
    request_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    surface: Mapped[str] = mapped_column(String(32), nullable=False, default="home")
    model_version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    policy: Mapped[str | None] = mapped_column(String(32), nullable=True)

    # Ngữ cảnh của lượt hiển thị: thời điểm trong ngày, thiết bị, thời gian rảnh, thể loại chọn...
    context: Mapped[dict] = mapped_column(JSONType, nullable=False, default=dict)

    # Danh sách phim đã hiển thị theo đúng thứ tự trên màn hình:
    # [{"movie_id": 1, "position": 1, "score": 0.87, "is_exploration": false, "reason": "..."}]
    items: Mapped[list] = mapped_column(JSONType, nullable=False, default=list)
    item_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )

    interactions: Mapped[list["Interaction"]] = relationship(
        back_populates="impression",
        cascade="save-update, merge",
        passive_deletes=True,
    )

    __table_args__ = (
        Index("ix_impressions_user_created", "user_id", "created_at"),
        Index("ix_impressions_session_created", "session_key", "created_at"),
        Index("ix_impressions_request_id", "request_id"),
        CheckConstraint("item_count >= 0", name="ck_impressions_item_count_non_negative"),
    )

    def __repr__(self) -> str:  # pragma: no cover - chỉ để debug
        return f"<Impression id={self.id} user_id={self.user_id} items={self.item_count}>"


class Interaction(Base):
    """Một hành vi của người dùng: Ngữ cảnh - Hành động - Kết quả."""

    __tablename__ = "interactions"

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)

    # Nối về lượt hiển thị đã sinh ra hành vi (NULL khi hành vi không đến từ danh sách gợi ý)
    impression_id: Mapped[int | None] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"),
        ForeignKey("impressions.id", ondelete="SET NULL"),
        nullable=True,
    )

    user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    session_key: Mapped[str | None] = mapped_column(String(64), nullable=True)

    # Khóa mềm sang kho phim trong ml/data/movies.parquet
    movie_id: Mapped[int] = mapped_column(Integer, nullable=False)

    # --- Hành động ---
    # click | detail_view | play | watch | watch_short | complete | like | add_to_list
    # | remove_from_list | skip | not_interested | dislike | rating
    action: Mapped[str] = mapped_column(String(32), nullable=False)

    # --- Kết quả ---
    # engaged | explored | neutral | ignored_short_watch | rejected | completed | abandoned
    result: Mapped[str | None] = mapped_column(String(32), nullable=True)

    # --- Ngữ cảnh tại thời điểm hành vi ---
    context: Mapped[dict] = mapped_column(JSONType, nullable=False, default=dict)

    # Số liệu thô phục vụ lọc nhiễu và tính trọng số
    watch_seconds: Mapped[float | None] = mapped_column(Float, nullable=True)
    watch_ratio: Mapped[float | None] = mapped_column(Float, nullable=True)
    rating: Mapped[float | None] = mapped_column(Float, nullable=True)

    # Vị trí phim trong lần hiển thị (bias vị trí), lấy từ impressions.items
    position: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # Kết quả phân loại tín hiệu theo ml/config/signal_weights.json
    signal_type: Mapped[str] = mapped_column(String(16), nullable=False, default="neutral")
    signal_weight: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    exclude_from_recommendation: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )

    # Thời điểm hành vi thật sự xảy ra (dùng để tính suy giảm, half_life_days = 30)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )

    impression: Mapped[Impression | None] = relationship(back_populates="interactions")

    __table_args__ = (
        Index("ix_interactions_user_occurred", "user_id", "occurred_at"),
        Index("ix_interactions_movie_occurred", "movie_id", "occurred_at"),
        Index("ix_interactions_action", "action"),
        Index("ix_interactions_impression_id", "impression_id"),
        CheckConstraint(
            "signal_weight >= -5.0 AND signal_weight <= 5.0",
            name="ck_interactions_signal_weight_range",
        ),
    )

    def __repr__(self) -> str:  # pragma: no cover - chỉ để debug
        return (
            f"<Interaction id={self.id} movie_id={self.movie_id} "
            f"action={self.action} weight={self.signal_weight}>"
        )


class Movie(Base):
    """Kho phim quản trị bằng SQLAdmin (Task A8 - Trụ cột 3).

    Các cột khớp với `ml/data/movies.parquet` (20 cột) để A8 sửa phim trên
    giao diện quản trị và đồng bộ chỉ mục TF-IDF. `interactions.movie_id` vẫn là
    khóa mềm, không đặt khóa ngoại để giữ nguyên dữ liệu cũ.
    """

    __tablename__ = "movies"

    movie_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    title: Mapped[str] = mapped_column(String(512), nullable=False)
    genres: Mapped[str | None] = mapped_column(String(255), nullable=True)
    tmdb_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    keywords: Mapped[str | None] = mapped_column(Text, nullable=True)
    overview: Mapped[str | None] = mapped_column(Text, nullable=True)
    director: Mapped[str | None] = mapped_column(String(512), nullable=True)
    cast: Mapped[str | None] = mapped_column(Text, nullable=True)
    runtime: Mapped[float | None] = mapped_column(Float, nullable=True)
    adult: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    imdb_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    tmdb_genres: Mapped[str | None] = mapped_column(String(255), nullable=True)
    genres_all: Mapped[str | None] = mapped_column(String(512), nullable=True)
    tags_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    popularity: Mapped[float | None] = mapped_column(Float, nullable=True)
    vote_average: Mapped[float | None] = mapped_column(Float, nullable=True)
    vote_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    poster_path: Mapped[str | None] = mapped_column(String(255), nullable=True)
    trailer_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    tmdb_matched: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    # True = phim do quản trị viên thêm mới (hiện ở hàng "Phim mới thêm" trang chủ)
    is_custom: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )

    def __repr__(self) -> str:  # pragma: no cover - chỉ để debug
        return f"<Movie movie_id={self.movie_id} title={self.title!r}>"


class User(Base):
    """Tài khoản người dùng quản trị bằng SQLAdmin (Task A8 - Trụ cột 3).

    `interactions.user_id` / `impressions.user_id` vẫn là khóa mềm, không đặt
    khóa ngoại. Không tự seed 610 người dùng MovieLens; mật khẩu chỉ lưu dạng băm
    trong `hashed_password`.
    """

    __tablename__ = "users"

    user_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    full_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    hashed_password: Mapped[str | None] = mapped_column(String(255), nullable=True)
    role: Mapped[str] = mapped_column(String(16), nullable=False, default="user")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )

    __table_args__ = (
        CheckConstraint("role IN ('user', 'admin')", name="ck_users_role"),
    )

    def __repr__(self) -> str:  # pragma: no cover - chỉ để debug
        return f"<User user_id={self.user_id} username={self.username!r} role={self.role}>"


def _user_data_columns() -> list:
    """Cột `user_id` ở các bảng nối mềm với tài khoản, theo thứ tự xoá an toàn."""
    return [Interaction.user_id, Impression.user_id, user_settings.UserSettings.user_id]


@event.listens_for(User, "after_delete")
def _delete_user_data(_mapper, connection, user: User) -> None:
    """Xoá tài khoản thì xoá luôn lịch sử và cài đặt, trong cùng một giao dịch."""
    for column in _user_data_columns():
        connection.execute(delete(column.class_).where(column == user.user_id))


@event.listens_for(User, "before_insert")
def _skip_ids_with_old_data(_mapper, connection, user: User) -> None:
    """
    SQLite cấp lại mã của tài khoản đã xoá. Nếu CSDL cũ còn sót dữ liệu của mã đó,
    chọn mã lớn hơn để tài khoản mới không nhận lịch sử của người khác.
    """
    if user.user_id is not None or connection.dialect.name != "sqlite":
        return
    newest_user = connection.scalar(select(func.max(User.user_id))) or 0
    newest_data = max(connection.scalar(select(func.max(c))) or 0 for c in _user_data_columns())
    if newest_data > newest_user:
        user.user_id = newest_data + 1


class MovieDraft(Base):
    """Bản nháp phim đang nhập dở trong khu quản trị (Task A8).

    Tách riêng khỏi bảng `movies` để không làm thay đổi số liệu kho phim,
    thống kê hay chỉ mục TF-IDF cho tới khi người dùng bấm Lưu thật.
    """

    __tablename__ = "movie_drafts"

    draft_id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    # create = thêm phim mới; edit = sửa phim đang có
    source: Mapped[str] = mapped_column(String(16), nullable=False, default="create")
    movie_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Toàn bộ trường biểu mẫu dạng chuỗi thô để điền lại đúng như lúc nhập
    payload: Mapped[dict] = mapped_column(JSONType, nullable=False, default=dict)
    admin_user: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )

    __table_args__ = (
        Index("ix_movie_drafts_source_movie", "source", "movie_id"),
    )

    def __repr__(self) -> str:  # pragma: no cover - chỉ để debug
        return f"<MovieDraft draft_id={self.draft_id} source={self.source} movie_id={self.movie_id}>"


# Đặt cuối file vì module này dùng lại các khai báo ở trên. Nhờ vậy `create_all` luôn tạo đủ bảng,
# kể cả trong script chỉ import `backend.db.models`.
from backend.db import user_settings  # noqa: E402
