"""Admin gift subscription handlers"""
# Handlers for managing gift subscriptions and gift history
# All functions extracted with 100% logic and naming preservation

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.constants import ChatType
from telegram.ext import ContextTypes
from models import Session, User
from config.settings import ADMIN_IDS
from utils.decorators import admin_only
import logging
from datetime import datetime

logger = logging.getLogger(__name__)


# Gift subscription main handlers are in admin_access.py
# (admin_activate_access_callback, admin_gift_tariff_callback, admin_gift_duration_callback,
#  gift_by_username_callback, gift_by_telegram_id_callback, gift_subscription_input)
# This module contains utility functions for gift subscription management

@admin_only
async def admin_gift_history_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Shows history of gift subscriptions"""
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return
    query = update.callback_query
    await query.answer()

    session = Session()
    try:
        # Get recent gift subscriptions
        recent_gifts = session.query(User).filter(
            User.subscription_type == 'admin_gift'
        ).order_by(User.admin_gift_created_at.desc()).limit(15).all()

        if not recent_gifts:
            message_text = "🎁 <b>Gift History</b>\n\nNo gift subscriptions yet."
        else:
            message_text = f"🎁 <b>Gift History</b> ({len(recent_gifts)})\n\n"
            for user in recent_gifts:
                created_str = user.admin_gift_created_at.strftime('%d.%m %H:%M') if user.admin_gift_created_at else 'Unknown'
                expires_str = user.admin_gift_expires_at.strftime('%d.%m %H:%M') if user.admin_gift_expires_at else 'Expired'
                message_text += f"👤 {user.telegram_id} | {user.tariff or 'Unknown'} | {created_str}\n"

        keyboard = [
            [InlineKeyboardButton("🔄 Refresh", callback_data='admin_gift_history')],
            [InlineKeyboardButton("🔙 Back", callback_data='admin_subscription_management')]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)

        await query.edit_message_text(message_text, reply_markup=reply_markup, parse_mode='HTML')

    except Exception as e:
        logger.error(f"Error getting gift history: {e}")
        await query.edit_message_text(
            "❌ Error getting gift history.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data='admin_subscription_management')]])
        )
    finally:
        session.close()
