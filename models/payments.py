from sqlalchemy import Column, Integer, BigInteger, String, Boolean, DateTime, ForeignKey, Text, Numeric, JSON, Index
from sqlalchemy.types import Enum as SqlEnum
from sqlalchemy.orm import relationship
from datetime import datetime
from .base import Base
# Import enums to make them available in this module's namespace
from .enums import RefundStatus, AdminActionType


class RefundsHistory(Base):
    __tablename__ = 'refunds_history'

    id = Column(Integer, primary_key=True)
    user_id = Column(BigInteger, nullable=False, comment='Telegram user ID')
    admin_id = Column(BigInteger, nullable=False, comment='Administrator Telegram ID')
    payment_id = Column(String(100), nullable=False, comment='Payment ID')
    refund_id = Column(String(100), nullable=True, comment='Refund ID')
    refund_amount = Column(Numeric(10, 2), nullable=False, comment='Refund amount in rubles')
    refund_status = Column(SqlEnum('pending', 'succeeded', 'failed', 'cancelled'), 
                          nullable=False, default='pending', comment='Refund status')
    refund_success = Column(Boolean, nullable=False, default=False, comment='Refund operation success')
    reason = Column(Text, nullable=False, comment='Refund reason')
    error_message = Column(Text, nullable=True, comment='Error message')
    user_info = Column(JSON, nullable=True, comment='User information at the time of refund')
    subscription_cancelled = Column(Boolean, nullable=False, default=True, comment='Was subscription cancelled')
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow, comment='Record creation time')
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow, comment='Last update time')

    __table_args__ = (
        Index('idx_user_id', 'user_id'),
        Index('idx_admin_id', 'admin_id'),
        Index('idx_payment_id', 'payment_id'),
        Index('idx_refund_id', 'refund_id'),
        Index('idx_refund_status', 'refund_status'),
        Index('idx_created_at', 'created_at'),
        Index('idx_refund_success', 'refund_success'),
        {'comment': 'Refund operations history'}
    )

class RefundAdminLogs(Base):
    __tablename__ = 'refund_admin_logs'

    id = Column(Integer, primary_key=True)
    admin_id = Column(BigInteger, nullable=False, comment='Administrator Telegram ID')
    action_type = Column(SqlEnum('search', 'view', 'confirm', 'execute', 'notification'), 
                        nullable=False, comment='Action type')
    target_user_id = Column(BigInteger, nullable=True, comment='User ID (action target)')
    refund_history_id = Column(Integer, ForeignKey('refunds_history.id'), nullable=True, comment='Link to record in refunds_history')
    action_details = Column(JSON, nullable=True, comment='Action details')
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow, comment='Action time')

    # Link to refund history
    refund_history = relationship("RefundsHistory", backref="admin_logs")

    __table_args__ = (
        Index('idx_admin_id', 'admin_id'),
        Index('idx_action_type', 'action_type'),
        Index('idx_target_user_id', 'target_user_id'),
        Index('idx_created_at', 'created_at'),
        {'comment': 'Administrative actions logs for refunds'}
    )