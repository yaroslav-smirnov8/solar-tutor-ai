# ===== HANDLERS/SUBSCRIPTIONS.PY =====

import logging
from datetime import datetime, timedelta
from typing import Optional

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.constants import ChatType
from telegram.ext import ContextTypes

from models import Session, User

from core.keyboards import main_menu_keyboard
from config import (
    BASIC_GENERATIONS, BASIC_IMAGES,
    STANDARD_GENERATIONS, STANDARD_IMAGES,
    PREMIUM_GENERATIONS, PREMIUM_IMAGES
)
from utils.helpers import get_user_subscription_info
from utils.subscription_utils import (
    check_subscription_expiry,
    update_user_subscription_type
)
from security.security_logger import centralized_security_logger as security_logger

logger = logging.getLogger(__name__)

TARIFF_CONFIGS = {
    "basic": {
        "name": "Basic Plan (Demo)",
        "price": 0,
        "description": "Demo access: 8 text generations + 4 images per day",
        "generations": 8,
        "images": 4,
    },
    "standard": {
        "name": "Standard Plan (Demo)",
        "price": 0,
        "description": "Demo access: 16 text generations + 8 images per day",
        "generations": 16,
        "images": 8,
    },
    "premium": {
        "name": "Premium Plan (Demo)",
        "price": 0,
        "description": "Demo access: 25 text generations + 15 images per day",
        "generations": 25,
        "images": 15,
    }
}


async def my_subscription_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Shows information about current subscription considering new system"""
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return
    query = update.callback_query
    await query.answer()

    user_id = query.from_user.id
    session = Session()

    try:
        user = session.query(User).filter(User.telegram_id == user_id).first()
        if not user:
            await query.edit_message_text(
                "User not found.",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🏠 Main Menu", callback_data="main_menu")]])
            )
            return

        # Get subscription information
        subscription_info = get_user_subscription_info(user)

        if not subscription_info['active']:
            await query.edit_message_text(
                "You don't have an active subscription.",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🛒 Buy Subscription", callback_data="buy_access")]])
            )
            return

        # Form message depending on subscription type
        message_text = f"📊 <b>My Subscription</b>\n\n"

        if subscription_info['type'] == 'demo':
            tariff_config = TARIFF_CONFIGS.get(subscription_info['tariff'], {})
            tariff_name = tariff_config.get('name', subscription_info['tariff'].title())

            message_text += f"📋 <b>Plan:</b> {tariff_name} 🚀\n"
            message_text += f"💳 <b>Type:</b> Demo access\n"

            if subscription_info['expires_at']:
                expires_date = subscription_info['expires_at'].strftime('%d.%m.%Y')
                message_text += f"📅 <b>Valid until:</b> {expires_date}\n"

            message_text += f"\n📝 <b>Included:</b>\n"
            message_text += f"• {tariff_config.get('generations', 0)} text generations per day\n"
            message_text += f"• {tariff_config.get('images', 0)} images per day"

        elif subscription_info['type'] == 'admin_gift':
            # Gift subscription from administrator
            tariff_names = {
                "basic": "💎 Basic",
                "standard": "⭐ Standard",
                "premium": "🔥 Premium"
            }
            tariff_name = tariff_names.get(subscription_info['tariff'], subscription_info['tariff'].title())

            message_text += f"📋 <b>Tariff:</b> {tariff_name} 🎁\n"
            message_text += f"💝 <b>Type:</b> Gift from administrator\n"

            if subscription_info['expires_at']:
                expires_date = subscription_info['expires_at'].strftime('%d.%m.%Y')
                message_text += f"📅 <b>Valid until:</b> {expires_date}\n"

            # Get limits for gift subscription
            if subscription_info['tariff'] == "premium":
                gens, imgs = PREMIUM_GENERATIONS, PREMIUM_IMAGES
            elif subscription_info['tariff'] == "standard":
                gens, imgs = STANDARD_GENERATIONS, STANDARD_IMAGES
            elif subscription_info['tariff'] == "basic":
                gens, imgs = BASIC_GENERATIONS, BASIC_IMAGES
            else:
                gens, imgs = 0, 0

            message_text += f"\n📝 <b>Included:</b>\n"
            message_text += f"• {gens} text generations per day\n"
            message_text += f"• {imgs} images per day"

        elif subscription_info['type'] == 'referral_bonus':
            # Referral bonuses
            message_text += f"🎁 <b>Type:</b> Referral bonuses\n"
            message_text += f"📝 <b>Available:</b> {subscription_info['source']}\n"
            message_text += f"\n💡 Bonuses are used first!"

        keyboard = []

        # Subscription cancellation button removed at user request
        # if subscription_info['can_cancel']:
        #     keyboard.append([InlineKeyboardButton("❌ Cancel Subscription", callback_data="cancel_subscription_confirm")])

        keyboard.extend([
            [InlineKeyboardButton("📊 My Limits", callback_data="check_limits")],
            [InlineKeyboardButton("🏠 Main Menu", callback_data="main_menu")]
        ])

        await query.edit_message_text(
            message_text,
            reply_markup=InlineKeyboardMarkup(keyboard),
            parse_mode='HTML'
        )

    except Exception as e:
        logger.error(f"Error viewing subscription: {e}")
        await query.edit_message_text(
            "An error occurred while retrieving subscription information.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🏠 Main Menu", callback_data="main_menu")]])
        )
    finally:
        session.close()


async def cancel_subscription_confirm_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Subscription cancellation confirmation"""
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return
    query = update.callback_query
    await query.answer()

    message_text = (
        "⚠️ <b>Cancel Subscription</b>\n\n"
        "Are you sure you want to cancel your subscription?\n\n"
        "❗ After cancellation:\n"
        "• Automatic charges will stop\n"
        "• Access will remain until the end of the current period\n"
        "• You can subscribe again at any time\n\n"
        "Confirm subscription cancellation:"
    )

    keyboard = [
        [InlineKeyboardButton("✅ Yes, Cancel Subscription", callback_data="cancel_subscription_execute")],
        [InlineKeyboardButton("❌ No, Keep Subscription", callback_data="my_subscription")],
        [InlineKeyboardButton("🏠 Main Menu", callback_data="main_menu")]
    ]

    await query.edit_message_text(
        message_text,
        reply_markup=InlineKeyboardMarkup(keyboard),
        parse_mode='HTML'
    )


async def cancel_subscription_execute_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Executing subscription cancellation using new system"""
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return
    query = update.callback_query
    await query.answer()

    user_id = query.from_user.id
    session = Session()

    try:
        user = session.query(User).filter(User.telegram_id == user_id).first()
        if not user:
            await query.edit_message_text(
                "Error: user not found.",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🏠 Main Menu", callback_data="main_menu")]])
            )
            return

        # Get subscription information
        subscription_info = get_user_subscription_info(user)

        if not subscription_info['can_cancel']:
            await query.edit_message_text(
                "❌ This subscription cannot be canceled.\n\n"
                f"Subscription type: {subscription_info['source']}",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🏠 Main Menu", callback_data="main_menu")]])
            )
            return

        success = False
        message = "This subscription type does not support cancellation"

        if success:
            # Update subscription type
            update_user_subscription_type(user, session)
            session.commit()

            # Log cancellation
            security_logger.log_payment_event(user_id, "SUBSCRIPTION_CANCELLED_BY_USER", 0, user.prodamus_subscription_id or "manual")

            await query.edit_message_text(
                f"✅ <b>Subscription cancelled</b>\n\n"
                f"Type: {subscription_info['source']}\n"
                f"Status: Cancelled\n\n"
                f"You can subscribe again at any time.",
                reply_markup=InlineKeyboardMarkup([
                    [InlineKeyboardButton("🛒 Get New Subscription", callback_data="buy_access")],
                    [InlineKeyboardButton("🏠 Main Menu", callback_data="main_menu")]
                ]),
                parse_mode='HTML'
            )
        else:
            await query.edit_message_text(
                f"❌ Error cancelling subscription.\n\n"
                f"Reason: {message}\n\n"
                f"Contact support if the problem persists.",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🏠 Main Menu", callback_data="main_menu")]])
            )

    except Exception as e:
        logger.error(f"Error cancelling subscription: {e}")
        await query.edit_message_text(
            "An error occurred. Please try again later or contact support.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🏠 Main Menu", callback_data="main_menu")]])
        )

    finally:
        session.close()


async def upgrade_tariff_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Shows available tariff upgrade options"""
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return
    query = update.callback_query
    await query.answer()

    user_id = query.from_user.id
    session = Session()

    try:
        user = session.query(User).filter(User.telegram_id == user_id).first()
        if not user:
            await query.edit_message_text(
                "User not found.",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🏠 Main Menu", callback_data="main_menu")]])
            )
            return

        # Get information about current subscription
        subscription_info = get_user_subscription_info(user)
        
        if not subscription_info['active'] or subscription_info['type'] != 'demo':
            await query.edit_message_text(
                "Upgrades are not available in demo mode.",
                reply_markup=InlineKeyboardMarkup([
                    [InlineKeyboardButton("💎 Choose a demo plan", callback_data="buy_access")],
                    [InlineKeyboardButton("🏠 Main Menu", callback_data="main_menu")]
                ])
            )
            return

        await query.edit_message_text(
            "Upgrades are not available in demo mode.\n\nChoose a different demo plan if you want to change it.",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("💎 Choose a demo plan", callback_data="buy_access")],
                [InlineKeyboardButton("🏠 Main Menu", callback_data="main_menu")]
            ])
        )

    except Exception as e:
        logger.error(f"Error showing upgrade options: {e}")
        await query.edit_message_text(
            "An error occurred while loading upgrade options.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🏠 Main Menu", callback_data="main_menu")]])
        )
    finally:
        session.close()


# ===== IMPORTS & DEPENDENCIES NEEDED =====
# - get_user_subscription_info() from subscription utilities
# - check_subscription_expiry()
# - update_user_subscription_type()
# - BASIC_GENERATIONS, BASIC_IMAGES, STANDARD_*, PREMIUM_*
# - security_logger
# - asyncio, Session
