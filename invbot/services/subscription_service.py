import logging
from datetime import datetime, timedelta
from typing import List
from sqlalchemy import or_, and_
from ..models.user import User
from ..models.invite import Invite
from ..models.content import Generation, Image
from ..utils.database import Session
from ..config.tariffs import (
    BASIC_GENERATIONS, STANDARD_GENERATIONS, PREMIUM_GENERATIONS,
    BASIC_IMAGES, STANDARD_IMAGES, PREMIUM_IMAGES
)
from ..config.settings import INITIAL_FREE_GENERATIONS

logger = logging.getLogger(__name__)


def check_subscription_expiry(user) -> bool:
    """
    Checks if user's subscription has expired considering the new subscription system

    Args:
        user: User object from database

    Returns:
        bool: True if subscription is active, False if expired
    """
    # Use the new subscription system
    subscription_info = get_user_subscription_info(user)
    return subscription_info['active']


def deactivate_expired_subscriptions_sync(session):
    """
    Synchronous version of deactivating expired subscriptions with support for the new subscription system
    """
    try:
        current_time = datetime.utcnow()

        # Prodamus is no longer used - skip these users
        expired_prodamus_users = []

        # Find users with expired gift subscriptions
        expired_gift_users = session.query(User).filter(
            User.subscription_type == 'admin_gift',
            User.admin_gift_expires_at.isnot(None),
            User.admin_gift_expires_at < current_time
        ).all()

        deactivated_count = 0
        all_expired_users = expired_gift_users

        # Process users in batches for better performance
        batch_size = 50
        for i in range(0, len(all_expired_users), batch_size):
            batch = all_expired_users[i:i + batch_size]

            for user in batch:
                try:
                    logger.info(f"Deactivating expired subscription for user {user.telegram_id} (type: {user.subscription_type})")

                    if user.subscription_type == 'admin_gift':
                        # Deactivation of gift subscription
                        user.tariff = None
                        user.admin_gift_expires_at = None
                        user.admin_gift_granted_by = None
                        user.admin_gift_reason = None

                    # Update subscription type
                    update_user_subscription_type(user, session)
                    deactivated_count += 1

                except Exception as user_error:
                    logger.error(f"Error deactivating subscription for user {user.telegram_id}: {user_error}")
                    continue

            # Save batch
            try:
                session.flush()  # Apply changes without commit
                logger.debug(f"Processed batch {i//batch_size + 1}, users in batch: {len(batch)}")
            except Exception as batch_error:
                logger.error(f"Error saving deactivation batch: {batch_error}")
                session.rollback()
                raise

        # Save all changes
        session.commit()

        if all_expired_users:
            logger.info(f"Deactivated {deactivated_count} out of {len(all_expired_users)} expired subscriptions")
            logger.info(f"Gift subscriptions: {len(expired_gift_users)}")
        else:
            logger.info("No expired subscriptions to deactivate")

        return deactivated_count

    except Exception as e:
        logger.error(f"Error deactivating expired subscriptions: {e}")
        session.rollback()
        raise


async def deactivate_expired_subscriptions():
    """
    Asynchronous wrapper for deactivating expired subscriptions
    """
    try:
        # Create session and pass it explicitly
        session = Session()
        try:
            deactivated_count = await asyncio.to_thread(deactivate_expired_subscriptions_sync, session)
            logger.info(f"Asynchronous deactivation completed: {deactivated_count} subscriptions")
            return deactivated_count
        finally:
            session.close()
    except Exception as e:
        logger.error(f"Error in asynchronous subscription deactivation: {e}")
        return 0


@db_operation()
def get_users_for_expiry_notification(session):
    """Gets users for subscription expiry notification with support for the new system"""
    try:
        current_time = datetime.utcnow()
        warning_date = current_time + timedelta(days=3)

        # Prodamus is no longer used
        prodamus_users = []

        # Users with expiring gift subscriptions
        gift_users = session.query(User).filter(
            User.subscription_type == 'admin_gift',
            User.admin_gift_expires_at.isnot(None),
            User.admin_gift_expires_at <= warning_date,
            User.admin_gift_expires_at > current_time
        ).all()

        all_users = gift_users
        logger.info(f"Users found for notification: Gift - {len(gift_users)}")

        return all_users
    except Exception as e:
        logger.error(f"Error getting users for notification: {e}")
        return []


async def send_subscription_expiry_notifications(context):
    """
    Sends notifications about upcoming subscription expiration
    """
    try:
        # Get users through secure function
        users_to_notify = await asyncio.to_thread(get_users_for_expiry_notification)

        notification_count = 0
        error_count = 0

        for user in users_to_notify:
            try:
                # Get subscription information
                subscription_info = get_user_subscription_info(user)

                if subscription_info['type'] == 'telegram_payments':
                    days_left = max(1, (user.subscription_expires_at - datetime.utcnow()).days)
                    expires_date = user.subscription_expires_at.strftime('%d.%m.%Y')
                    subscription_type_text = "paid subscription"

                elif subscription_info['type'] == 'admin_gift':
                    days_left = max(1, (user.admin_gift_expires_at - datetime.utcnow()).days)
                    expires_date = user.admin_gift_expires_at.strftime('%d.%m.%Y')
                    subscription_type_text = "gift subscription"

                else:
                    continue  # Skip users without subscriptions

                logger.info(f"Sending subscription expiration notification to user {user.telegram_id} (type: {subscription_info['type']})")

                # Formulate notification text depending on subscription type
                if subscription_info['type'] == 'telegram_payments':
                    notification_text = (
                        f"⚠️ Your subscription expires in {days_left} days\n\n"
                        f"📅 Expiry date: {expires_date}\n"
                        f"💰 Tariff: {user.tariff.title() if user.tariff else 'Not specified'}\n"
                        f"💳 Type: Paid subscription\n\n"
                        f"If auto-renewal is enabled, the subscription will be automatically renewed.\n"
                        f"You can check the status in the 'My Subscription' section."
                    )
                elif subscription_info['type'] == 'admin_gift':
                    notification_text = (
                        f"⚠️ Your gift subscription expires in {days_left} days\n\n"
                        f"📅 Expiry date: {expires_date}\n"
                        f"💰 Tariff: {user.tariff.title() if user.tariff else 'Not specified'}\n"
                        f"🎁 Type: Gift from administrator\n\n"
                        f"To continue using the bot after expiration,\n"
                        f"subscribe to a paid subscription in the 'Get Access' section."
                    )

                # Send notification via context.bot
                await context.bot.send_message(
                    chat_id=user.telegram_id,
                    text=notification_text
                )

                notification_count += 1
                logger.info(f"Notification successfully sent to user {user.telegram_id}")

            except Exception as user_error:
                error_count += 1
                logger.error(f"Error sending notification to user {user.telegram_id}: {user_error}")
                continue

        logger.info(f"Notification sending completed. Successful: {notification_count}, Errors: {error_count}")

    except Exception as e:
        logger.error(f"Error sending subscription expiration notifications: {e}")


def get_user_subscription_info(user: User) -> dict:
    """
    Returns complete information about the user's subscription, taking priorities into account

    Returns:
        dict: {
            'type': str,  # 'prodamus', 'admin_gift', 'referral_bonus', 'free'
            'tariff': str or None,  # 'basic', 'standard', 'premium'
            'active': bool,  # whether the subscription is active
            'expires_at': datetime or None,  # expiration date
            'source': str,  # subscription source description
            'priority': int,  # subscription priority
            'auto_renewal': bool,  # whether auto-renewal is enabled (Prodamus only)
            'can_cancel': bool  # whether the subscription can be canceled
        }
    """
    current_time = datetime.utcnow()

    # Check Telegram Payments subscription (priority 110)
    if (user.subscription_type == 'telegram_payments' and
        user.telegram_payments_status == 'active' and
        user.tariff and
        user.payment_status == 'paid' and
        user.subscription_expires_at and
        user.subscription_expires_at > current_time):

        return {
            'type': 'telegram_payments',
            'tariff': user.tariff,
            'active': True,
            'expires_at': user.subscription_expires_at,
            'source': f'Paid subscription {user.tariff.title()} (Telegram Payments)',
            'priority': 110,
            'auto_renewal': False,  # Telegram Payments does not support auto-renewal
            'can_cancel': False  # Cancellation via Telegram is not supported
        }

    # Check Prodamus subscription (priority 100) - for backward compatibility
    if (user.subscription_type == 'prodamus' and
        user.prodamus_subscription_status == 'active' and
        user.tariff and
        user.payment_status == 'paid' and
        user.subscription_expires_at and
        user.subscription_expires_at > current_time):

        return {
            'type': 'prodamus',
            'tariff': user.tariff,
            'active': True,
            'expires_at': user.subscription_expires_at,
            'source': f'Paid subscription {user.tariff.title()} (Prodamus)',
            'priority': 100,
            'auto_renewal': user.auto_renewal or False,
            'can_cancel': True
        }

    # Check admin gift (priority 80)
    if (user.subscription_type == 'admin_gift' and
        user.admin_gift_expires_at and
        user.admin_gift_expires_at > current_time and
        user.tariff):

        return {
            'type': 'admin_gift',
            'tariff': user.tariff,
            'active': True,
            'expires_at': user.admin_gift_expires_at,
            'source': f'Gift from administrator ({user.tariff.title()})',
            'priority': 80,
            'auto_renewal': False,
            'can_cancel': False
        }

    # Check referral bonuses (priority 60)
    from ..utils.referral_utils import get_referral_bonus_limit
    referral_gen_bonuses = get_referral_bonus_limit(user, 'generation')
    referral_img_bonuses = get_referral_bonus_limit(user, 'image')

    if referral_gen_bonuses > 0 or referral_img_bonuses > 0:
        return {
            'type': 'referral_bonus',
            'tariff': None,
            'active': True,
            'expires_at': None,
            'source': f'Referral bonuses ({referral_gen_bonuses} text, {referral_img_bonuses} images)',
            'priority': 60,
            'auto_renewal': False,
            'can_cancel': False
        }

    # Free access (priority 0)
    return {
        'type': 'free',
        'tariff': None,
        'active': False,
        'expires_at': None,
        'source': 'Free access',
        'priority': 0,
        'auto_renewal': False,
        'can_cancel': False
    }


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
        if (user.tariff and
            user.payment_status == 'paid' and
            user.subscription_expires_at and
            user.subscription_expires_at > current_time and
            user.prodamus_subscription_id):
            # Prodamus subscription
            user.subscription_type = 'prodamus'
            user.subscription_priority = 100
            user.prodamus_subscription_status = 'active'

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


def get_generation_limit(user: User) -> int:
    """
    Returns generation limit for user considering new subscription system
    Priority: Free generations -> Referral bonuses -> Subscription limits
    """
    # Get subscription information
    subscription_info = get_user_subscription_info(user)

    # Base limit from subscription
    base_limit = 0
    if subscription_info['active'] and subscription_info['tariff']:
        if subscription_info['tariff'] == "premium":
            base_limit = PREMIUM_GENERATIONS
        elif subscription_info['tariff'] == "standard":
            base_limit = STANDARD_GENERATIONS
        elif subscription_info['tariff'] == "basic":
            base_limit = BASIC_GENERATIONS

    # Referral bonuses (used second)
    from ..utils.referral_utils import get_referral_bonus_limit
    bonus_limit = get_referral_bonus_limit(user, 'generation')

    # Free generations (used first)
    free_generations = get_initial_free_generations_remaining(user)

    return base_limit + bonus_limit + free_generations


def get_image_limit(user: User) -> int:
    """
    Returns image limit for user considering new subscription system
    Priority: Free generations -> Referral bonuses -> Subscription limits
    """
    # Get subscription information
    subscription_info = get_user_subscription_info(user)

    # Base limit from subscription
    base_limit = 0
    if subscription_info['active'] and subscription_info['tariff']:
        if subscription_info['tariff'] == "premium":
            base_limit = PREMIUM_IMAGES
        elif subscription_info['tariff'] == "standard":
            base_limit = STANDARD_IMAGES
        elif subscription_info['tariff'] == "basic":
            base_limit = BASIC_IMAGES

    # Referral bonuses (used second)
    from ..utils.referral_utils import get_referral_bonus_limit
    bonus_limit = get_referral_bonus_limit(user, 'image')

    # Free generations (used first)
    free_generations = get_initial_free_generations_remaining(user)

    return base_limit + bonus_limit + free_generations


def get_initial_free_generations_remaining(user: User) -> int:
    """
    Returns number of remaining free generations for user

    Args:
        user: User object from database

    Returns:
        int: Number of remaining free generations (0-3)
    """
    if user.initial_free_generations_used is None:
        # For existing users who haven't used free generations yet
        user.initial_free_generations_used = 0

    used = user.initial_free_generations_used or 0
    remaining = max(0, INITIAL_FREE_GENERATIONS - used)

    return remaining


def can_use_initial_free_generation(user: User) -> bool:
    """
    Checks if user can use free generation

    Args:
        user: User object from database

    Returns:
        bool: True if can use free generation
    """
    return get_initial_free_generations_remaining(user) > 0


def use_initial_free_generation(user: User, session) -> bool:
    """
    Uses one free generation of the user

    Args:
        user: User object from the database
        session: Database session

    Returns:
        bool: True if generation was successfully used
    """
    if not can_use_initial_free_generation(user):
        return False

    if user.initial_free_generations_used is None:
        user.initial_free_generations_used = 0

    user.initial_free_generations_used += 1
    session.commit()

    logger.info(f"User {user.telegram_id} used a free generation. "
               f"Used: {user.initial_free_generations_used}/{INITIAL_FREE_GENERATIONS}")

    return True