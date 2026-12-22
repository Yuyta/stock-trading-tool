from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import declarative_base, sessionmaker
import os

SQLALCHEMY_DATABASE_URL = os.environ.get("DATABASE_URL", "sqlite:///./stock_app.db")

# Supabase などが返す 'postgres://' / 'postgresql://' を psycopg (v3) ドライバに明示的に統一する。
# ('postgres://' は SQLAlchemy 1.4+ で非対応。ドライバ未指定だと環境によって psycopg2 を探しに行く)
for _prefix in ("postgres://", "postgresql://"):
    if SQLALCHEMY_DATABASE_URL.startswith(_prefix):
        SQLALCHEMY_DATABASE_URL = "postgresql+psycopg://" + SQLALCHEMY_DATABASE_URL[len(_prefix):]
        break

engine_args = {}
if SQLALCHEMY_DATABASE_URL.startswith("sqlite"):
    engine_args["connect_args"] = {"check_same_thread": False}
elif SQLALCHEMY_DATABASE_URL.startswith("postgresql+psycopg://"):
    # Supabase の接続プーラー (PgBouncer transaction mode) では server-side prepared statement が
    # "prepared statement already exists" エラーになるため、psycopg3 の自動 prepare を無効化する。
    engine_args["connect_args"] = {"prepare_threshold": None}
    engine_args["pool_pre_ping"] = True

engine = create_engine(SQLALCHEMY_DATABASE_URL, **engine_args)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()


def ensure_schema_compatibility(target_engine=engine) -> None:
    """既存のテーブルに新カラムが存在しない場合、安全に互換カラムを追加する。"""
    inspector = inspect(target_engine)
    if "users" in inspector.get_table_names():
        columns = {col["name"] for col in inspector.get_columns("users")}
        if "token_version" not in columns:
            with target_engine.begin() as conn:
                conn.execute(
                    text("ALTER TABLE users ADD COLUMN token_version INTEGER NOT NULL DEFAULT 1")
                )
        # アカウント保護（パスワードログイン無効化・二要素認証）用のカラム
        security_columns = {
            "password_login_enabled": "BOOLEAN NOT NULL DEFAULT TRUE",
            "totp_secret_enc": "VARCHAR",
            "totp_enabled_at": "TIMESTAMP WITH TIME ZONE",
            "totp_last_step": "BIGINT",
            "totp_pending_secret_enc": "VARCHAR",
            "totp_pending_created_at": "TIMESTAMP WITH TIME ZONE",
        }
        for column, ddl in security_columns.items():
            if column not in columns:
                with target_engine.begin() as conn:
                    conn.execute(text(f"ALTER TABLE users ADD COLUMN {column} {ddl}"))
    if "analysis_histories" in inspector.get_table_names():
        columns = {col["name"] for col in inspector.get_columns("analysis_histories")}
        for column in ("metrics_json", "note", "tags"):
            if column not in columns:
                with target_engine.begin() as conn:
                    conn.execute(text(f"ALTER TABLE analysis_histories ADD COLUMN {column} TEXT"))
    if "holdings" in inspector.get_table_names():
        columns = {col["name"] for col in inspector.get_columns("holdings")}
        if "basis_at" not in columns:
            with target_engine.begin() as conn:
                conn.execute(text("ALTER TABLE holdings ADD COLUMN basis_at TIMESTAMP WITH TIME ZONE"))


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
