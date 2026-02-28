"""
Subscription Utility Functions
==============================
Handles subscription info, expiry checks, and cancellation logic.
"""

import logging
from datetime import datetime
from sqlalchemy.orm import Session
from models import User
from utils.helpers import get_referral_bonus_limit

logger = logging.getLogger(__name__)


def check_subscription_expiry(user: User) -> bool:
    """Checks if a user's subscription has expired"""
    if not user.subscription_expires_at:
        return True
    return datetime.utcnow() > user.subscription_expires_at

def update_user_subscription_type(user: User, session=None):
    """
    Updates the user's subscription type based on current data
    """
    should_close_session = session is None
    if session is None:
        session = Session()

    try:
        current_time = datetime.utcnow()

        # Determine the current subscription type
        if (user.subscription_type == 'demo' and
            user.payment_status == 'demo' and
            user.tariff and
            user.subscription_expires_at and
            user.subscription_expires_at > current_time):
            user.subscription_type = 'demo'
            user.subscription_priority = 90

        elif (user.tariff and
              user.admin_gift_expires_at and
              user.admin_gift_expires_at > current_time):
            # Admin gift
            user.subscription_type = 'admin_gift'
            user.subscription_priority = 80

        elif get_referral_bonus_limit(user, 'generation') > 0 or get_referral_bonus_limit(user, 'image') > 0:
            # Referral bonuses
            user.subscription_type = 'referral_bonus'
            user.subscription_priority = 60

        else:
            # Free access
            user.subscription_type = 'free'
            user.subscription_priority = 0

        if should_close_session:
            session.commit()

    except Exception as e:
        logger.error(f"Error updating subscription type for user {user.telegram_id}: {e}")
        if should_close_session:
            session.rollback()
        raise
    finally:
        if should_close_session:
            session.close()
