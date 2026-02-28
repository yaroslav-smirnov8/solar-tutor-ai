from sqlalchemy import Column, Integer, String, Boolean, BigInteger, DateTime, ForeignKey, Float, Numeric
from sqlalchemy.orm import relationship
from datetime import datetime
from .base import Base


class User(Base):
    __tablename__ = 'users'

    id = Column(Integer, primary_key=True)
    telegram_id = Column(BigInteger, unique=True)
    username = Column(String(255, collation='utf8mb4_unicode_ci'), nullable=True)
    first_name = Column(String(255, collation='utf8mb4_unicode_ci'), nullable=True)
    last_name = Column(String(255, collation='utf8mb4_unicode_ci'), nullable=True)
    invite_code = Column(String(36, collation='utf8mb4_unicode_ci'), unique=True)
    invites_count = Column(Integer, default=0)
    has_access = Column(Boolean, default=False)
    unsubscribed_at = Column(DateTime, nullable=True)
    first_join = Column(DateTime, default=datetime.utcnow)
    invite_code_generated_at = Column(DateTime, nullable=True)
    tariff = Column(String(20))
    tariff_purchased_at = Column(DateTime)
    prodamus_subscription_id = Column(String(100), nullable=True)
    prodamus_order_id = Column(String(100), nullable=True)
    payment_status = Column(String(20), nullable=True)
    last_payment_date = Column(DateTime, nullable=True)
    subscription_expires_at = Column(DateTime, nullable=True)
    subscription_active_manager = Column(Boolean, default=True, nullable=True)
    subscription_active_user = Column(Boolean, default=True, nullable=True)
    next_billing_date = Column(DateTime, nullable=True)
    subscription_created_at = Column(DateTime, nullable=True)
    auto_renewal = Column(Boolean, default=True, nullable=True)
    billing_attempts = Column(Integer, default=0, nullable=True)
    last_billing_attempt = Column(DateTime, nullable=True)
    subscription_type = Column(String(20), default='free', nullable=True)
    telegram_payment_charge_id = Column(String(100), nullable=True)
    provider_payment_charge_id = Column(String(100), nullable=True)
    invoice_payload = Column(String(255), nullable=True)
    invoice_message_id = Column(BigInteger, nullable=True)
    telegram_payments_status = Column(String(20), nullable=True)
    payment_currency = Column(String(3), default='RUB', nullable=True)
    payment_amount = Column(Integer, nullable=True)
    last_telegram_payments_sync = Column(DateTime, nullable=True)
    last_expiry_notification = Column(DateTime, nullable=True)
    last_renewal_reminder = Column(DateTime, nullable=True)
    last_reminder_sent = Column(DateTime, nullable=True)
    reminder_count = Column(Integer, default=0, nullable=True)
    prodamus_subscription_status = Column(String(20), nullable=True)
    admin_gift_expires_at = Column(DateTime, nullable=True)
    admin_gift_granted_by = Column(BigInteger, nullable=True)
    admin_gift_reason = Column(String(255), nullable=True)
    admin_gift_granted_at = Column(DateTime, nullable=True)
    subscription_priority = Column(Integer, default=0, nullable=True)
    initial_free_generations_used = Column(Integer, default=0, nullable=True)
    prodamus_customer_id = Column(String(100), nullable=True)
    subscription_status = Column(String(20), nullable=True)
    subscription_amount = Column(Float, nullable=True)
    subscription_currency = Column(String(3), default='RUB', nullable=True)
    subscription_discount = Column(Float, default=0.0, nullable=True)
    payment_attempts = Column(Integer, default=0, nullable=True)
    failed_payments_count = Column(Integer, default=0, nullable=True)
    last_prodamus_sync = Column(DateTime, nullable=True)
    prodamus_sync_status = Column(String(20), default='pending', nullable=True)
    subscription_cancelled_at = Column(DateTime, nullable=True)
    subscription_cancelled_reason = Column(String(255), nullable=True)
    last_subscription_sync = Column(DateTime, nullable=True)
    invited_by = Column(Integer, ForeignKey('users.id'), nullable=True)
    last_activity = Column(DateTime, nullable=True)
    total_generations = Column(Integer, default=0)
    total_images = Column(Integer, default=0)
    last_refund_date = Column(DateTime, nullable=True)
    refund_total_amount = Column(Numeric(10, 2), default=0.00)
    refund_count = Column(Integer, default=0)

    invites_sent = relationship("Invite", back_populates="inviter", foreign_keys="Invite.inviter_id")
    invites_received = relationship("Invite", back_populates="invited_user", foreign_keys="Invite.invited_user_id")
    generations = relationship("Generation", back_populates="user")
    images = relationship("Image", back_populates="user")
    inviter = relationship("User", remote_side=[id], backref="invited_users")


class Invite(Base):
    __tablename__ = 'invites'

    id = Column(Integer, primary_key=True)
    inviter_id = Column(Integer, ForeignKey('users.id'))
    invited_user_id = Column(Integer, ForeignKey('users.id'))
    invite_code = Column(String(36, collation='utf8mb4_unicode_ci'))
    status = Column(String(20, collation='utf8mb4_unicode_ci'), default="pending")
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    inviter = relationship("User", back_populates="invites_sent", foreign_keys=[inviter_id])
    invited_user = relationship("User", back_populates="invites_received", foreign_keys=[invited_user_id])


class ChannelMember(Base):
    __tablename__ = 'channel_members'

    id = Column(Integer, primary_key=True)
    channel_id = Column(String(255), nullable=False)
    user_id = Column(BigInteger, unique=True)
    username = Column(String(255, collation='utf8mb4_unicode_ci'), nullable=True)
    first_name = Column(String(255, collation='utf8mb4_unicode_ci'), nullable=True)
    last_name = Column(String(255, collation='utf8mb4_unicode_ci'), nullable=True)
    status = Column(String(50, collation='utf8mb4_unicode_ci'))
    joined_date = Column(DateTime)
    last_status_change = Column(DateTime)