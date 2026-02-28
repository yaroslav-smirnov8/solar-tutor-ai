from sqlalchemy import Column, Integer, String, DateTime, ForeignKey
from sqlalchemy.orm import relationship
from datetime import datetime
from .base import Base


class ReferralBonus(Base):
    __tablename__ = 'referral_bonuses'

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey('users.id'))
    bonus_type = Column(String(20))  # 'generation' or 'image'
    amount = Column(Integer)  # number of bonus generations/images
    reason = Column(String(50))  # 'invited_user' or 'was_invited'
    referral_user_id = Column(Integer, ForeignKey('users.id'))  # ID of user associated with bonus
    created_at = Column(DateTime, default=datetime.utcnow)
    expires_at = Column(DateTime)  # bonus expiration date (optional)
    used_count = Column(Integer, default=0)  # how many already used

    # Relationships
    user = relationship("User", foreign_keys=[user_id])
    referral_user = relationship("User", foreign_keys=[referral_user_id])
