from sqlalchemy import Column, Integer, BigInteger, String, Boolean, DateTime, ForeignKey, Text, Numeric, JSON, Index
from sqlalchemy.types import Enum as SqlEnum
from sqlalchemy.orm import relationship
from datetime import datetime
from .base import Base


class RefundsHistory(Base):
    __tablename__ = 'refunds_history'

    id = Column(Integer, primary_key=True)
    user_id = Column(BigInteger, nullable=False)
    admin_id = Column(BigInteger, nullable=False)
    payment_id = Column(String(100), nullable=False)
    refund_id = Column(String(100), nullable=True)
    refund_amount = Column(Numeric(10, 2), nullable=False)
    refund_status = Column(SqlEnum('pending', 'succeeded', 'failed', 'cancelled'), nullable=False, default='pending')
    refund_success = Column(Boolean, nullable=False, default=False)
    reason = Column(Text, nullable=False)
    error_message = Column(Text, nullable=True)
    user_info = Column(JSON, nullable=True)
    subscription_cancelled = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    __table_args__ = (
        Index('idx_user_id', 'user_id'),
        Index('idx_admin_id', 'admin_id'),
        Index('idx_payment_id', 'payment_id'),
        Index('idx_refund_id', 'refund_id'),
        Index('idx_refund_status', 'refund_status'),
        Index('idx_created_at', 'created_at'),
        Index('idx_refund_success', 'refund_success'),
    )


class RefundAdminLogs(Base):
    __tablename__ = 'refund_admin_logs'

    id = Column(Integer, primary_key=True)
    admin_id = Column(BigInteger, nullable=False)
    action_type = Column(SqlEnum('search', 'view', 'confirm', 'execute', 'notification'), nullable=False)
    target_user_id = Column(BigInteger, nullable=True)
    refund_history_id = Column(Integer, ForeignKey('refunds_history.id'), nullable=True)
    action_details = Column(JSON, nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)

    refund_history = relationship("RefundsHistory", backref="admin_logs")

    __table_args__ = (
        Index('idx_admin_id', 'admin_id'),
        Index('idx_action_type', 'action_type'),
        Index('idx_target_user_id', 'target_user_id'),
        Index('idx_created_at', 'created_at'),
    )