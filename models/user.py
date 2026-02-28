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

    # Fields for Prodamus integration
    prodamus_subscription_id = Column(String(100), nullable=True)  # Subscription ID in Prodamus
    prodamus_order_id = Column(String(100), nullable=True)  # Order ID in Prodamus
    payment_status = Column(String(20), nullable=True)  # payment status: pending, paid, failed, cancelled
    last_payment_date = Column(DateTime, nullable=True)  # last payment date
    subscription_expires_at = Column(DateTime, nullable=True)  # subscription expiration date

    # Fields for auto-subscriptions
    subscription_active_manager = Column(Boolean, default=True, nullable=True)  # subscription activity from manager side
    subscription_active_user = Column(Boolean, default=True, nullable=True)  # subscription activity from user side
    next_billing_date = Column(DateTime, nullable=True)  # next billing date
    subscription_created_at = Column(DateTime, nullable=True)  # subscription creation date
    auto_renewal = Column(Boolean, default=True, nullable=True)  # is auto-renewal enabled
    billing_attempts = Column(Integer, default=0, nullable=True)  # number of billing attempts
    last_billing_attempt = Column(DateTime, nullable=True)  # last billing attempt date

    # === NEW FIELDS FOR INTEGRATED SUBSCRIPTION SYSTEM ===

    # Subscription type (determines priority and access source)
    subscription_type = Column(String(20), default='free', nullable=True)  # 'telegram_payments', 'admin_gift', 'referral_bonus', 'free'

    # === FIELDS FOR TELEGRAM PAYMENTS ===

    # Telegram payment IDs
    telegram_payment_charge_id = Column(String(100), nullable=True)  # Telegram payment ID
    provider_payment_charge_id = Column(String(100), nullable=True)  # Provider payment ID

    # Invoice data
    invoice_payload = Column(String(255), nullable=True)  # payload from invoice for tracking
    invoice_message_id = Column(BigInteger, nullable=True)  # Message ID with invoice

    # Telegram Payments subscription status
    telegram_payments_status = Column(String(20), nullable=True)  # 'active', 'expired', 'pending'

    # Additional payment information
    payment_currency = Column(String(3), default='RUB', nullable=True)  # payment currency
    payment_amount = Column(Integer, nullable=True)  # payment amount in cents

    # Synchronization with Telegram Payments
    last_telegram_payments_sync = Column(DateTime, nullable=True)  # last synchronization

    # Subscription notifications
    last_expiry_notification = Column(DateTime, nullable=True)  # last expiration notification
    last_renewal_reminder = Column(DateTime, nullable=True)  # last renewal reminder
    last_reminder_sent = Column(DateTime, nullable=True)  # last sent reminder
    reminder_count = Column(Integer, default=0, nullable=True)  # number of sent reminders

    # Prodamus subscription status (more detailed than payment_status)
    prodamus_subscription_status = Column(String(20), nullable=True)  # 'active', 'cancelled', 'expired', 'pending', 'failed'

    # Admin gift subscriptions
    admin_gift_expires_at = Column(DateTime, nullable=True)  # gift subscription expiration date
    admin_gift_granted_by = Column(BigInteger, nullable=True)  # ID of admin who granted
    admin_gift_reason = Column(String(255), nullable=True)  # gift reason
    admin_gift_granted_at = Column(DateTime, nullable=True)  # gift grant date

    # Subscription priority (to determine which to show in conflicts)
    subscription_priority = Column(Integer, default=0, nullable=True)  # 100-prodamus, 80-admin_gift, 60-referral, 0-free

    # Initial free generations system for new users
    initial_free_generations_used = Column(Integer, default=0, nullable=True)  # number of used from 3 free generations

    # === ADDITIONAL FIELDS FOR REST API ===

    # Customer ID in Prodamus (for REST API)
    prodamus_customer_id = Column(String(100), nullable=True)

    # Detailed subscription status (for REST API)
    subscription_status = Column(String(20), nullable=True)  # active, cancelled, expired, pending

    # Financial information
    subscription_amount = Column(Float, nullable=True)  # subscription amount
    subscription_currency = Column(String(3), default='RUB', nullable=True)  # currency
    subscription_discount = Column(Float, default=0.0, nullable=True)  # current discount in %

    # Counters and attempts
    payment_attempts = Column(Integer, default=0, nullable=True)  # number of payment attempts
    failed_payments_count = Column(Integer, default=0, nullable=True)  # number of failed payments

    # Synchronization with Prodamus
    last_prodamus_sync = Column(DateTime, nullable=True)  # last synchronization with Prodamus
    prodamus_sync_status = Column(String(20), default='pending', nullable=True)  # synchronization status

    # Additional tracking fields
    subscription_cancelled_at = Column(DateTime, nullable=True)  # subscription cancellation date by user
    subscription_cancelled_reason = Column(String(255), nullable=True)  # cancellation reason
    last_subscription_sync = Column(DateTime, nullable=True)  # last synchronization with Prodamus

    # New fields for enhanced analytics
    invited_by = Column(Integer, ForeignKey('users.id'), nullable=True)  # who invited the user
    last_activity = Column(DateTime, nullable=True)  # last activity date
    total_generations = Column(Integer, default=0)  # cache of total generations
    total_images = Column(Integer, default=0)  # cache of total images

    # Refund tracking fields
    last_refund_date = Column(DateTime, nullable=True, comment='Last refund date')
    refund_total_amount = Column(Numeric(10, 2), default=0.00, comment='Total refund amount')
    refund_count = Column(Integer, default=0, comment='Number of refunds')

    # Relationships
    invites_sent = relationship("Invite", back_populates="inviter", foreign_keys="Invite.inviter_id")
    invites_received = relationship("Invite", back_populates="invited_user", foreign_keys="Invite.invited_user_id")
    generations = relationship("Generation", back_populates="user")
    images = relationship("Image", back_populates="user")

    # Self-reference for referrals
    inviter = relationship("User", remote_side=[id], backref="invited_users")


class Invite(Base):
    __tablename__ = 'invites'

    id = Column(Integer, primary_key=True)
    inviter_id = Column(Integer, ForeignKey('users.id'))
    invited_user_id = Column(Integer, ForeignKey('users.id'))
    invite_code = Column(String(36, collation='utf8mb4_unicode_ci'))
    status = Column(String(20, collation='utf8mb4_unicode_ci'), default="pending")  # pending, subscribed, unsubscribed
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    inviter = relationship("User", back_populates="invites_sent", foreign_keys=[inviter_id])
    invited_user = relationship("User", back_populates="invites_received", foreign_keys=[invited_user_id])


class ChannelMember(Base):
    __tablename__ = 'channel_members'

    id = Column(Integer, primary_key=True)
    channel_id = Column(String(255), nullable=False)  # Add this line
    user_id = Column(BigInteger, unique=True)
    username = Column(String(255, collation='utf8mb4_unicode_ci'), nullable=True)
    first_name = Column(String(255, collation='utf8mb4_unicode_ci'), nullable=True)
    last_name = Column(String(255, collation='utf8mb4_unicode_ci'), nullable=True)
    status = Column(String(50, collation='utf8mb4_unicode_ci'))
    joined_date = Column(DateTime)
    last_status_change = Column(DateTime)
