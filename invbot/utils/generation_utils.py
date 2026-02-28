import logging
from datetime import datetime, timezone
from typing import Tuple
from ..models.user import User
from ..models.content import Generation, Image
from ..models.referral import ReferralBonus
from ..utils.database import Session
from sqlalchemy import and_, or_

logger = logging.getLogger(__name__)


def check_and_record_generation_atomic(session, user_id: int, content_type: str) -> Tuple[bool, str]:
    """
    Atomic limit checking and generation usage recording
    Returns (success, error message)
    """
    try:
        # Lock user row for atomic operation
        user = session.query(User).filter(User.telegram_id == user_id).with_for_update().first()
        if not user:
            logger.error(f"User {user_id} not found during atomic check")
            return False, "User not found"

        # Check admin access
        from ..config.settings import ADMIN_IDS
        if user_id in ADMIN_IDS:
            from ..security.security_logger import security_logger
            security_logger.log_security_event("ADMIN_BYPASS_LIMITS", user_id, {"content_type": content_type}, "INFO")
            # For admins, record usage without limit checking
            if content_type == "generation":
                generation = Generation(user_id=user.id)
                session.add(generation)
            elif content_type == "image":
                image = Image(user_id=user.id)
                session.add(image)
            logger.info(f"Admin {user_id} used {content_type} without restrictions")
            return True, ""

        # Check access for unsubscribed users
        if user.unsubscribed_at:
            from ..services.subscription_service import get_user_subscription_info
            subscription_info = get_user_subscription_info(user)
            if not subscription_info['active']:
                from ..security.security_logger import security_logger
                security_logger.log_authorization_failure(user_id, f"access_{content_type}", {"reason": "unsubscribed_no_active_subscription"})
                return False, "You don't have an active subscription"

        # Get current date
        today = datetime.now(timezone.utc).date()

        # Count used generations for today
        if content_type == "generation":
            count = session.query(Generation).filter(
                Generation.user_id == user.id,
                Generation.created_at >= today
            ).count()
            limit = get_generation_limit(user)
        elif content_type == "image":
            count = session.query(Image).filter(
                Image.user_id == user.id,
                Image.created_at >= today
            ).count()
            limit = get_image_limit(user)
        else:
            raise ValueError(f"Invalid content type: {content_type}")

        # Check limit BEFORE recording
        if count >= limit:
            from ..security.security_logger import security_logger
            security_logger.log_authorization_failure(user_id, f"access_{content_type}",
                                                    {"reason": "limit_exceeded", "count": count, "limit": limit})
            return False, f"Reached limit for {content_type} generations today ({count}/{limit})"

        # Usage priority: Free generations -> Referral bonuses -> Regular usage
        free_generation_used = False
        bonus_used = False

        # First try to use free generation
        if can_use_initial_free_generation(user):
            free_generation_used = use_initial_free_generation(user, session)
            logger.info(f"User {user_id} used free generation")

        # If free generation wasn't used, try to use referral bonus
        if not free_generation_used:
            from ..utils.referral_utils import use_referral_bonus_safe
            bonus_used = use_referral_bonus_safe(session, user.id, content_type)

        # If neither free generation nor bonus was used, record regular usage
        if not free_generation_used and not bonus_used:
            if content_type == "generation":
                generation = Generation(user_id=user.id)
                session.add(generation)
            elif content_type == "image":
                image = Image(user_id=user.id)
                session.add(image)

        # Log successful recording
        from ..security.security_logger import security_logger
        security_logger.log_security_event("GENERATION_RECORDED_ATOMIC", user_id,
                                         {"content_type": content_type, "free_generation_used": free_generation_used, "bonus_used": bonus_used, "count_after": count + 1, "limit": limit}, "INFO")

        usage_type = "free" if free_generation_used else ("bonus" if bonus_used else "regular")
        logger.info(f"Atomically recorded {content_type} usage for user {user_id}, type: {usage_type}, limit: {count + 1}/{limit}")
        return True, ""

    except Exception as e:
        logger.error(f"Error in atomic check and generation recording: {e}")
        raise


def record_generation_usage_safe(session, user_id: int, content_type: str):
    """DEPRECATED: Use check_and_record_generation_atomic instead of this function"""
    try:
        success, error_msg = check_and_record_generation_atomic(session, user_id, content_type)
        return success
    except Exception as e:
        logger.error(f"Error recording generation usage: {e}")
        raise


def get_generation_limit(user: User) -> int:
    """
    Returns generation limit for user considering new subscription system
    Priority: Free generations -> Referral bonuses -> Subscription limits
    """
    from ..services.subscription_service import get_user_subscription_info
    from ..utils.referral_utils import get_referral_bonus_limit
    from ..services.subscription_service import get_initial_free_generations_remaining
    
    # Get subscription information
    subscription_info = get_user_subscription_info(user)

    # Base limit from subscription
    base_limit = 0
    if subscription_info['active'] and subscription_info['tariff']:
        if subscription_info['tariff'] == "premium":
            from ..config.tariffs import PREMIUM_GENERATIONS
            base_limit = PREMIUM_GENERATIONS
        elif subscription_info['tariff'] == "standard":
            from ..config.tariffs import STANDARD_GENERATIONS
            base_limit = STANDARD_GENERATIONS
        elif subscription_info['tariff'] == "basic":
            from ..config.tariffs import BASIC_GENERATIONS
            base_limit = BASIC_GENERATIONS

    # Referral bonuses (used second)
    bonus_limit = get_referral_bonus_limit(user, 'generation')

    # Free generations (used first)
    free_generations = get_initial_free_generations_remaining(user)

    return base_limit + bonus_limit + free_generations


def get_image_limit(user: User) -> int:
    """
    Returns image limit for user considering new subscription system
    Priority: Free generations -> Referral bonuses -> Subscription limits
    """
    from ..services.subscription_service import get_user_subscription_info
    from ..utils.referral_utils import get_referral_bonus_limit
    from ..services.subscription_service import get_initial_free_generations_remaining
    
    # Get subscription information
    subscription_info = get_user_subscription_info(user)

    # Base limit from subscription
    base_limit = 0
    if subscription_info['active'] and subscription_info['tariff']:
        if subscription_info['tariff'] == "premium":
            from ..config.tariffs import PREMIUM_IMAGES
            base_limit = PREMIUM_IMAGES
        elif subscription_info['tariff'] == "standard":
            from ..config.tariffs import STANDARD_IMAGES
            base_limit = STANDARD_IMAGES
        elif subscription_info['tariff'] == "basic":
            from ..config.tariffs import BASIC_IMAGES
            base_limit = BASIC_IMAGES

    # Referral bonuses (used second)
    bonus_limit = get_referral_bonus_limit(user, 'image')

    # Free generations (used first)
    free_generations = get_initial_free_generations_remaining(user)

    return base_limit + bonus_limit + free_generations