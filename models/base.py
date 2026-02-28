from .db import Base, engine, Session
from .db_manager import DatabaseManager, db_operation
import logging

logger = logging.getLogger(__name__)

# Force clean metadata cache
engine.dispose()
Base.metadata.clear()

# Create global database manager instance
db_manager = DatabaseManager(Session)
