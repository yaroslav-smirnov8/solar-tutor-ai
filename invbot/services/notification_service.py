import logging
from datetime import datetime
from typing import Optional
from ..models.user import User
from ..utils.database import Session

logger = logging.getLogger(__name__)


async def send_subscription_notification(bot, user_telegram_id: int, notification_type: str, **kwargs):
    """
    Universal function for sending subscription notifications

    Args:
        bot: Telegram bot instance
        user_telegram_id: User's Telegram ID
        notification_type: Notification type
        **kwargs: Additional notification parameters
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


async def notify_subscription_status_change(bot, user: User, old_status: dict, new_status: dict):
    """
    Notifies user about subscription status change

    Args:
        bot: Telegram bot instance
        user: User object
        old_status: Previous subscription status
        new_status: New subscription status
    """
    try:
        # Determine type of change
        if not old_status['active'] and new_status['active']:
            # Subscription activated
            await send_subscription_notification(
                bot, user.telegram_id, "subscription_activated",
                tariff=new_status['tariff'],
                expires_at=new_status['expires_at'],
                subscription_type=new_status['type']
            )

        elif old_status['active'] and not new_status['active']:
            # Subscription deactivated
            await send_subscription_notification(
                bot, user.telegram_id, "subscription_expired",
                tariff=old_status['tariff']
            )

        elif (old_status['active'] and new_status['active'] and
              old_status['expires_at'] != new_status['expires_at']):
            # Subscription renewed
            await send_subscription_notification(
                bot, user.telegram_id, "subscription_renewed",
                tariff=new_status['tariff'],
                expires_at=new_status['expires_at']
            )

    except Exception as e:
        logger.error(f"Error notifying about subscription status change for user {user.telegram_id}: {e}")