import uuid
from sqlalchemy import BigInteger, Boolean, Column, Date, DateTime, Float, ForeignKey, Integer, LargeBinary, String, UniqueConstraint, Uuid
from sqlalchemy.sql import func
from sqlalchemy.orm import relationship
from database import Base


class User(Base):
    __tablename__ = "users"

    id = Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    username = Column(String, unique=True, index=True, nullable=False)
    hashed_password = Column(String, nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)
    token_version = Column(Integer, default=1, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    # リレーションシップとカスケード削除の設定
    histories = relationship("AnalysisHistory", back_populates="user", cascade="all, delete-orphan")
    passkeys = relationship(
        "WebAuthnCredential",
        back_populates="user",
        cascade="all, delete-orphan",
        order_by="WebAuthnCredential.created_at",
    )
    watchlist_items = relationship("WatchlistItem", back_populates="user", cascade="all, delete-orphan")
    holdings = relationship("Holding", back_populates="user", cascade="all, delete-orphan")
    preferences = relationship("UserPreference", back_populates="user", cascade="all, delete-orphan", uselist=False)


class AnalysisHistory(Base):
    __tablename__ = "analysis_histories"

    id = Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False)

    # 逆方向のリレーションシップ
    user = relationship("User", back_populates="histories")
    symbol = Column(String, index=True, nullable=False)
    symbol_name = Column(String, index=True)
    trade_style = Column(String, nullable=False)
    signal = Column(String, nullable=False)
    total_score = Column(Float, nullable=True)
    max_score = Column(Float, nullable=False)
    analysis_mode = Column(String, nullable=False)
    result_json = Column(String, nullable=False)  # JSON string of the full AnalysisResult
    # 前回比較・スコア推移・答え合わせ用の軽量指標（数百バイトの JSON）。
    # 一覧系 API で result_json（約18KB）を DB から読み出さずに済むようにするための冗長カラム。
    metrics_json = Column(String, nullable=True)
    # 投資メモとタグ（タグは JSON 配列文字列）
    note = Column(String, nullable=True)
    tags = Column(String, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class WebAuthnCredential(Base):
    """ユーザーに紐づくパスキー（WebAuthn 公開鍵クレデンシャル）。1ユーザーにつき複数登録できる。"""

    __tablename__ = "webauthn_credentials"

    id = Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    credential_id = Column(String, unique=True, index=True, nullable=False)  # base64url
    public_key = Column(LargeBinary, nullable=False)  # COSE 形式の公開鍵
    sign_count = Column(BigInteger, default=0, nullable=False)
    transports = Column(String, nullable=True)  # JSON 配列文字列（例: ["internal","hybrid"]）
    name = Column(String, nullable=False)
    aaguid = Column(String, nullable=True)
    backed_up = Column(Boolean, default=False, nullable=False)  # 同期パスキー（iCloud キーチェーン等）か
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    last_used_at = Column(DateTime(timezone=True), nullable=True)

    user = relationship("User", back_populates="passkeys")


class WebAuthnChallenge(Base):
    """パスキー登録・認証用のチャレンジ。短時間で失効し、検証時に削除される（使い捨て）。"""

    __tablename__ = "webauthn_challenges"

    id = Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    challenge = Column(String, nullable=False)  # base64url
    purpose = Column(String, nullable=False)  # "registration" | "authentication"
    user_id = Column(Uuid(as_uuid=True), nullable=True, index=True)
    expires_at = Column(DateTime(timezone=True), nullable=False, index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class WatchlistItem(Base):
    """ユーザーのウォッチリスト（1ユーザーあたりの上限は API 側で制御）。"""

    __tablename__ = "watchlist_items"
    __table_args__ = (UniqueConstraint("user_id", "symbol", name="uq_watchlist_user_symbol"),)

    id = Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    symbol = Column(String, nullable=False)
    symbol_name = Column(String, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    user = relationship("User", back_populates="watchlist_items")


class Holding(Base):
    """保有銘柄の記録（発注機能はなく、損益の確認だけに使う）。同じ銘柄を複数ロットで登録できる。"""

    __tablename__ = "holdings"

    id = Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    symbol = Column(String, nullable=False)
    symbol_name = Column(String, nullable=True)
    quantity = Column(Float, nullable=False)
    avg_cost = Column(Float, nullable=False)  # 1株あたりの取得単価
    acquired_on = Column(Date, nullable=True)
    note = Column(String, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    user = relationship("User", back_populates="holdings")


class UserPreference(Base):
    """ユーザー設定（マイスコアの重み・閾値、既定の投資スタイル）。JSON で保存する。"""

    __tablename__ = "user_preferences"

    user_id = Column(Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    prefs_json = Column(String, nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    user = relationship("User", back_populates="preferences")
