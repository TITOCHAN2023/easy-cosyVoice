import os

from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker, Session

from dotenv import load_dotenv

load_dotenv()

from logger import logger
from .models import BaseSchema

DEFAULT_SQLITE_URL = "sqlite:///data/tts.db"


def _get_database_url() -> str:
    url = os.getenv("DATABASE_URL", "").strip()
    if url:
        return url

    # 兼容旧版 PGSQLDB_CONFIG 环境变量
    pg_cfg = os.getenv("PGSQLDB_CONFIG", "").strip()
    if pg_cfg:
        try:
            from urllib.parse import quote_plus
            cfg = eval(pg_cfg)
            password = quote_plus(cfg["password"])
            return f'postgresql+psycopg2://{cfg["user"]}:{password}@{cfg["host"]}:{cfg["port"]}/{cfg["dbname"]}'
        except Exception as e:
            logger.warning(f"解析 PGSQLDB_CONFIG 失败，回退到 SQLite: {e}")

    return DEFAULT_SQLITE_URL


@logger.catch
def init_db_session() -> sessionmaker[Session]:
    db_url = _get_database_url()
    is_sqlite = db_url.startswith("sqlite")

    if is_sqlite:
        db_path = db_url.replace("sqlite:///", "")
        db_dir = os.path.dirname(db_path)
        if db_dir:
            os.makedirs(db_dir, exist_ok=True)

    engine_kwargs = {"echo": False}
    if not is_sqlite:
        engine_kwargs["client_encoding"] = "utf8"

    engine = create_engine(db_url, **engine_kwargs)
    session_factory = sessionmaker(bind=engine)

    BaseSchema.metadata.create_all(engine)

    if not is_sqlite:
        with engine.begin() as conn:
            conn.execute(text("CREATE INDEX IF NOT EXISTS idx_record_content_hash ON tts_record (content_hash)"))

    logger.info(f"数据库初始化完成: {'SQLite' if is_sqlite else 'PostgreSQL'}")
    return session_factory


session = init_db_session()
