from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, declarative_base
from ..config.settings import DB_URL
import logging

logger = logging.getLogger(__name__)

# Database setup
Base = declarative_base()

# Engine configuration with connection pooling
engine = create_engine(
    DB_URL,
    pool_size=20,
    max_overflow=30,
    pool_recycle=3600,
    pool_pre_ping=True,
    pool_timeout=30,
    echo=False,
    connect_args={
        "charset": "utf8mb4",
        "autocommit": False,
        "connect_timeout": 60,
        "read_timeout": 60,
        "write_timeout": 60
    }
)

# Force clean metadata cache
engine.dispose()
Base.metadata.clear()

Session = sessionmaker(bind=engine, expire_on_commit=False)

# Import DatabaseManager
from ..utils.database import DatabaseManager

# Create global database manager instance
db_manager = DatabaseManager(Session)