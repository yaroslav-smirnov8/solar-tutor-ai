from sqlalchemy import Column, Integer, String, DateTime, ForeignKey
from sqlalchemy.orm import relationship
from datetime import datetime
from .base import Base


class ReferralBonus(Base):
    __tablename__ = 'referral_bonuses'

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey('users.id'))
    bonus_type = Column(String(20))
    amount = Column(Integer)
    reason = Column(String(50))
    referral_user_id = Column(Integer, ForeignKey('users.id'))
    created_at = Column(DateTime, default=datetime.utcnow)
    expires_at = Column(DateTime)
    used_count = Column(Integer, default=0)

    user = relationship("User", foreign_keys=[user_id])
    referral_user = relationship("User", foreign_keys=[referral_user_id])