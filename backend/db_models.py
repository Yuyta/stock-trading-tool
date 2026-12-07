import uuid
from sqlalchemy import Column, Integer, String, Boolean, DateTime, Float, ForeignKey, Uuid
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
    created_at = Column(DateTime(timezone=True), server_default=func.now())
