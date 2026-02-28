# NOTE: Functions copied 1:1 from legacy 0898_1.py without modifications.
# Only imports were added to satisfy references. Do not edit function bodies.

import logging
import asyncio
from datetime import datetime, timedelta
from typing import Tuple
from telegram.ext import ContextTypes
from utils.helpers import get_user_subscription_info  # used by notifications
from utils.database import db_operation  # decorator used in legacy file

from models import Session, User
from utils.helpers import get_user_subscription_info, check_and_record_generation_atomic
from utils.subscription_utils import update_user_subscription_type

logger = logging.getLogger(__name__)

# --- Copied functions start (do not modify bodies) ---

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


async def send_subscription_expiry_notifications(context: ContextTypes.DEFAULT_TYPE):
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


# === SUBSCRIPTION NOTIFICATION SYSTEM ===

async def send_subscription_notification(bot, user_telegram_id: int, notification_type: str, **kwargs):
    """
    Universal function for sending subscription notifications

    Args:
        bot: Telegram bot instance
        user_telegram_id: User's Telegram ID
        notification_type: Notification type
        </b>kwargs: Additional notification parameters
    """
    try:
        message_text = ""

        if notification_type == "subscription_activated":
            tariff = kwargs.get('tariff', 'Unknown')
            expires_at = kwargs.get('expires_at')
            subscription_type = kwargs.get('subscription_type', 'telegram_payments')

            if subscription_type == 'telegram_payments':
                message_text = (
                    f"✅ <b>Subscription activated!</b>\n\n"
                    f"🎯 Tariff: {tariff.title()}\n"
                    f"📅 Valid until: {expires_at.strftime('%d.%m.%Y') if expires_at else 'Unknown'}\n"
                    f"💳 Type: Paid subscription\n"
                    f"🔄 Auto-renewal: Enabled\n\n"
                    f"Now you can use all bot features!"
                )
            elif subscription_type == 'admin_gift':
                message_text = (
                    f"🎁 <b>Gift subscription activated!</b>\n\n"
                    f"🎯 Tariff: {tariff.title()}\n"
                    f"📅 Valid until: {expires_at.strftime('%d.%m.%Y') if expires_at else 'Unknown'}\n"
                    f"💝 Type: Gift from administrator\n\n"
                    f"Enjoy using the bot!"
                )

        elif notification_type == "subscription_renewed":
            tariff = kwargs.get('tariff', 'Unknown')
            expires_at = kwargs.get('expires_at')
            amount = kwargs.get('amount', 0)

            message_text = (
                f"🔄 <b>Subscription renewed!</b>\n\n"
                f"🎯 Tariff: {tariff.title()}\n"
                f"📅 Valid until: {expires_at.strftime('%d.%m.%Y') if expires_at else 'Unknown'}\n"
                f"💰 Charged: {amount}₽\n\n"
                f"Thank you for continuing to use our bot!"
            )

        elif notification_type == "subscription_cancelled":
            expires_at = kwargs.get('expires_at')
            reason = kwargs.get('reason', 'Cancelled by user')

            message_text = (
                f"❌ <b>Subscription cancelled</b>\n\n"
                f"📅 Access will remain until: {expires_at.strftime('%d.%m.%Y') if expires_at else 'Unknown'}\n"
                f"📝 Reason: {reason}\n\n"
                f"You can subscribe again at any time."
            )

        elif notification_type == "payment_failed":
            tariff = kwargs.get('tariff', 'Unknown')
            attempt_count = kwargs.get('attempt_count', 1)
            next_attempt = kwargs.get('next_attempt')

            message_text = (
                f"⚠️ <b>Payment attempt failed</b>\n\n"
                f"🎯 Tariff: {tariff.title()}\n"
                f"🔄 Attempt: {attempt_count}\n"
            )

            if next_attempt:
                message_text += f"📅 Next attempt: {next_attempt.strftime('%d.%m.%Y')}\n\n"

            message_text += (
                f"Check your card balance and autopayment settings.\n"
                f"If failures continue, the subscription will be cancelled."
            )

        elif notification_type == "subscription_expired":
            tariff = kwargs.get('tariff', 'Unknown')

            message_text = (
                f"⏰ <b>Subscription expired</b>\n\n"
                f"🎯 Tariff: {tariff.title()}\n"
                f"📅 Expired: {datetime.utcnow().strftime('%d.%m.%Y')}\n\n"
                f"Subscribe again to continue using the bot."
            )

        elif notification_type == "referral_bonus_received":
            gen_bonuses = kwargs.get('generation_bonuses', 0)
            img_bonuses = kwargs.get('image_bonuses', 0)
            inviter_name = kwargs.get('inviter_name', 'user')

            message_text = (
                f"🎁 <b>Referral bonuses received!</b>\n\n"
                f"👤 From: {inviter_name}\n"
                f"📝 Text generations: +{gen_bonuses}\n"
                f"🖼️ Image generations: +{img_bonuses}\n\n"
                f"💡 Bonuses are used first!"
            )

        else:
            logger.warning(f"Unknown notification type: {notification_type}")
            return False

        # Send notification
        await bot.send_message(
            chat_id=user_telegram_id,
            text=message_text,
            parse_mode='HTML'
        )

        logger.info(f"Sent notification '{notification_type}' to user {user_telegram_id}")
        return True

    except Exception as e:
        logger.error(f"Error sending notification '{notification_type}' to user {user_telegram_id}: {e}")
        return False

