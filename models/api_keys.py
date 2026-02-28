from sqlalchemy import Column, Integer, String, Boolean, DateTime, Text, Index
from datetime import datetime
from .base import Base


class ApiKeyStatus(Base):
    __tablename__ = 'api_key_status'
    
    id = Column(Integer, primary_key=True)
    service = Column(String(50), nullable=False)
    key_index = Column(Integer, nullable=False)
    key_hash = Column(String(64), nullable=False)
    is_valid = Column(Boolean, nullable=True)
    last_check = Column(DateTime, nullable=True)
    error_message = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.now)
    updated_at = Column(DateTime, default=datetime.now, onupdate=datetime.now)
    
    __table_args__ = (
        Index('ix_service_key_index', 'service', 'key_index'),
        Index('ix_key_hash', 'key_hash'),
    )
