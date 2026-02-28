"""
Modular Helpers and Utility Functions
"""

import uuid
import logging
import asyncio
import time
import os
import json
import re
import unicodedata
from datetime import datetime, timedelta, timezone
from typing import Optional, Union, List, Tuple, Dict, Any, TYPE_CHECKING
from functools import partial

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, Bot, ChatMember
from telegram.constants import ChatType
from telegram.error import TelegramError, BadRequest

if TYPE_CHECKING:
    from telegram.ext import ContextTypes
else:
    try:
        from telegram.ext import ContextTypes
    except ImportError:
        ContextTypes = Any

# Modular imports
from config.settings import (
    ADMIN_IDS, CHANNEL_ID, CHANNEL_ID_2, ADMIN_ID,
    BASIC_GENERATIONS, STANDARD_GENERATIONS, PREMIUM_GENERATIONS,
    BASIC_IMAGES, STANDARD_IMAGES, PREMIUM_IMAGES,
    INITIAL_FREE_GENERATIONS, ENABLE_CHANNEL_SUBSCRIPTION_CHECK
)
from models.db import Session
from models.user import User, Invite, ChannelMember
from models.content import Generation, Image
from models.referral import ReferralBonus
from models.db_manager import db_operation
from security.validators import validator
from security.security_logger import centralized_security_logger as security_logger
from utils.formatters import (
    is_logographic_language,
    format_to_markdown_v2,
    format_text_for_telegram,
    clean_html_tags,
    clean_markdown_symbols,
    format_text_simple,
    validate_markdown_pairs,
    clean_response,
    fix_formatting_issues,
    clean_obvious_asterisks,
)
from services.llm_services import (
    get_api_keys,
    call_cloudflare_via_outline,
    call_cloudflare_worker_direct,
    smart_function_call,
    smart_function_call_async_polling,
    smart_function_call_with_outline,
)

logger = logging.getLogger(__name__)

# --- User Management ---

async def get_or_create_user(session, user):
    """DEPRECATED: Use create_or_update_user instead of this function"""
    try:
        # Use the new safe function
        return create_or_update_user(telegram_user=user)
    except Exception as e:
        logger.error(f"Error in get_or_create_user for user {user.id}: {e}")
        # Fallback to the old method if the new one doesn't work
        db_user = session.query(User).filter(User.telegram_id == user.id).first()
        if not db_user:
            db_user = User(
                telegram_id=user.id,
                username=user.username,
                first_name=user.first_name,
                last_name=user.last_name,
                invite_code=str(uuid.uuid4())[:8],
                invite_code_generated_at=datetime.utcnow()
            )
            session.add(db_user)
            await asyncio.to_thread(session.commit)
        return db_user

@db_operation()
def create_or_update_user(session, telegram_user):
    """Creating or updating user"""
    try:
        user = session.query(User).filter(User.telegram_id == telegram_user.id).first()

        if not user:
            user = User(
                telegram_id=telegram_user.id,
                username=telegram_user.username,
                first_name=telegram_user.first_name,
                last_name=telegram_user.last_name,
                invite_code=str(uuid.uuid4())[:8],
                invite_code_generated_at=datetime.utcnow()
            )
            session.add(user)
            logger.info(f"Created new user: {telegram_user.id}")
        else:
            # Update user information
            user.username = telegram_user.username
            user.first_name = telegram_user.first_name
            user.last_name = telegram_user.last_name
            logger.debug(f"Updated user information: {telegram_user.id}")

        return user
    except Exception as e:
        logger.error(f"Error creating/updating user {telegram_user.id}: {e}")
        raise


# --- Subscription Management Functions ---

async def show_user_subscription_info(update: Update, user: User):
    """Shows user subscription information"""
    try:
        # Prodamus is no longer used

        subscription_info = get_user_subscription_info(user)

        message = f"👤 <b>User Information</b>\n\n"
        message += f"🆔 Telegram ID: `{user.telegram_id}`\n"
        message += f"👤 Username: @{user.username or 'Not specified'}\n"
        message += f"📝 Name: {user.first_name or ''} {user.last_name or ''}\n\n"

        message += f"💳 <b>Subscription:</b>\n"
        if subscription_info['active']:
            message += f"✅ Status: Active\n"
            message += f"📦 Type: {subscription_info['type']}\n"
            message += f"💎 Tariff: {subscription_info['tariff']}\n"
            if subscription_info['expires_at']:
                message += f"📅 Expires: {subscription_info['expires_at'].strftime('%d.%m.%Y')}\n"
        else:
            message += f"❌ Status: Inactive\n"

        keyboard = []

        keyboard.append([InlineKeyboardButton("🔙 Back", callback_data='admin_subscription_management')])

        await update.message.reply_text(
            message,
            reply_markup=InlineKeyboardMarkup(keyboard),
            parse_mode='HTML'
        )

    except Exception as e:
        logger.error(f"Error showing subscription information: {e}")
        await update.message.reply_text(
            "❌ Error getting subscription information.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data='admin_subscription_management')]])
        )


async def deactivate_user_subscription(update: Update, user: User):
    """Deactivates user subscription"""
    try:
        # Deactivate subscription directly through the database
        success = True  # Always successful for local operations

        if success:
            # Update status in the database
            session = Session()
            try:
                user.payment_status = 'cancelled'
                user.prodamus_subscription_status = 'cancelled'
                session.commit()

                message = f"✅ <b>Subscription deactivated</b>\n\n"
                message += f"👤 User: @{user.username or user.telegram_id}\n"
                message += f"📅 Time: {datetime.now().strftime('%d.%m.%Y %H:%M')}\n"
                message += f"👨‍💼 Administrator: @{update.effective_user.username or update.effective_user.id}"

                await update.message.reply_text(
                    message,
                    reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data='admin_subscription_management')]]),
                    parse_mode='HTML'
                )

                # Notify the user
                try:
                    await update.get_bot().send_message(
                        chat_id=user.telegram_id,
                        text="❌ Your subscription has been deactivated by the administrator."
                    )
                except Exception as e:
                    logger.warning(f"Failed to notify user {user.telegram_id}: {e}")

            finally:
                session.close()
        else:
            await update.message.reply_text(
                "❌ Error deactivating subscription.",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data='admin_subscription_management')]])
            )

    except Exception as e:
        logger.error(f"Error deactivating subscription: {e}")
        await update.message.reply_text(
            "❌ An error occurred while deactivating the subscription.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data='admin_subscription_management')]])
        )


async def activate_user_subscription(update: Update, user: User):
    """Activates user subscription"""
    try:
        # Activate subscription directly through the database
        success = True  # Always successful for local operations

        if success:
            # Update status in the database
            session = Session()
            try:
                user.payment_status = 'paid'
                user.prodamus_subscription_status = 'active'
                session.commit()

                message = f"✅ <b>Subscription activated</b>\n\n"
                message += f"👤 User: @{user.username or user.telegram_id}\n"
                message += f"📅 Time: {datetime.now().strftime('%d.%m.%Y %H:%M')}\n"
                message += f"👨‍💼 Administrator: @{update.effective_user.username or update.effective_user.id}"

                await update.message.reply_text(
                    message,
                    reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data='admin_subscription_management')]]),
                    parse_mode='HTML'
                )

                # Notify the user
                try:
                    await update.get_bot().send_message(
                        chat_id=user.telegram_id,
                        text="✅ Your subscription has been activated by the administrator!"
                    )
                except Exception as e:
                    logger.warning(f"Failed to notify user {user.telegram_id}: {e}")

            finally:
                session.close()
        else:
            await update.message.reply_text(
                "❌ Error activating subscription.",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data='admin_subscription_management')]])
            )

    except Exception as e:
        logger.error(f"Error activating subscription: {e}")
        await update.message.reply_text(
            "❌ An error occurred while activating the subscription.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data='admin_subscription_management')]])
        )

@db_operation()
def get_user_by_telegram_id(session, telegram_id: int):
    """Safe user retrieval by Telegram ID"""
    try:
        return session.query(User).filter(User.telegram_id == telegram_id).first()
    except Exception as e:
        logger.error(f"Error getting user {telegram_id}: {e}")
        return None

async def get_or_create_user_with_flag(session, user):
    """Returns the user and a flag indicating whether they are new"""
    try:
        # First check if the user exists
        existing_user = get_user_by_telegram_id(telegram_id=user.id)
        is_new_user = existing_user is None

        # Create or update the user
        db_user = create_or_update_user(telegram_user=user)

        return db_user, is_new_user
    except Exception as e:
        logger.error(f"Error in get_or_create_user_with_flag for user {user.id}: {e}")
        # Fallback to the old method
        db_user = session.query(User).filter(User.telegram_id == user.id).first()
        is_new_user = False

        if not db_user:
            is_new_user = True
            db_user = User(
                telegram_id=user.id,
                username=user.username,
                first_name=user.first_name,
                last_name=user.last_name,
                invite_code=str(uuid.uuid4())[:8],
                invite_code_generated_at=datetime.utcnow()
            )
            session.add(db_user)
            await asyncio.to_thread(session.commit)

        return db_user, is_new_user

# --- Subscription Logic ---

async def is_fully_subscribed(user_id: int, bot: Bot) -> bool:
    """
    Checks if the user is subscribed to both required channels
    """
    if not ENABLE_CHANNEL_SUBSCRIPTION_CHECK:
        return True
    start_time = time.time()
    sub1, sub2 = await check_both_subscriptions(user_id, bot)
    is_subscribed = sub1 and sub2

    # Log subscription check result
    if is_subscribed:
        security_logger.log_authentication_attempt(user_id, True, {"subscription_check": "both_channels"})
    else:
        security_logger.log_authorization_failure(user_id, "access_bot", {"missing_subscriptions": {"channel1": not sub1, "channel2": not sub2}})

    elapsed = (time.time() - start_time) * 1000
    logger.info(f"⏱️ is_fully_subscribed({user_id}): {elapsed:.1f}ms -> {is_subscribed}")
    return is_subscribed

async def check_subscription(user_id: int, channel_id: Union[str, int], bot: Bot) -> bool:
    if not ENABLE_CHANNEL_SUBSCRIPTION_CHECK:
        return True
    start_time = time.time()
    try:
        chat_member = await bot.get_chat_member(chat_id=channel_id, user_id=user_id)
        result = chat_member.status in [ChatMember.MEMBER, ChatMember.ADMINISTRATOR, ChatMember.OWNER]
        elapsed = (time.time() - start_time) * 1000
        logger.info(f"⏱️ check_subscription({user_id}, {channel_id}): {elapsed:.1f}ms -> {result}")
        return result
    except BadRequest as e:
        elapsed = (time.time() - start_time) * 1000
        logger.warning(f"⏱️ check_subscription({user_id}, {channel_id}): {elapsed:.1f}ms -> ERROR: {e}")
        if "user not found" in str(e).lower():
            logger.error(f"User {user_id} not found in channel {channel_id}")
        elif "chat not found" in str(e).lower():
            logger.error(f"Channel {channel_id} not found")
        else:
            logger.error(f"Invalid request when checking member: {e}")
    except TelegramError as e:
        elapsed = (time.time() - start_time) * 1000
        logger.warning(f"⏱️ check_subscription({user_id}, {channel_id}): {elapsed:.1f}ms -> TELEGRAM_ERROR: {e}")
        logger.error(f"Telegram error when checking subscription: {e}")
    except Exception as e:
        elapsed = (time.time() - start_time) * 1000
        logger.warning(f"⏱️ check_subscription({user_id}, {channel_id}): {elapsed:.1f}ms -> EXCEPTION: {e}")
        logger.error(f"Unexpected error when checking subscription: {e}")
    return False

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

async def check_both_subscriptions(user_id: int, bot: Bot) -> tuple[bool, bool]:
    """
    Checks user subscription to both channels
    Returns tuple (subscribed_to_first_channel, subscribed_to_second_channel)
    """
    if not ENABLE_CHANNEL_SUBSCRIPTION_CHECK:
        return True, True
    start_time = time.time()
    subscription_1 = await check_subscription(user_id, CHANNEL_ID, bot)
    subscription_2 = await check_subscription(user_id, CHANNEL_ID_2, bot)
    elapsed = (time.time() - start_time) * 1000
    logger.info(f"⏱️ check_both_subscriptions({user_id}): {elapsed:.1f}ms -> ({subscription_1}, {subscription_2})")
    return subscription_1, subscription_2

async def check_user_access_with_channels(user_id: int, db_user: User, bot: Bot) -> tuple[bool, str]:
    """
    Comprehensive user access check with mandatory channel subscription verification.
    
    Returns:
        tuple[bool, str]: (has_access, access_source_info)
    """
    # First check channel subscription (REQUIRED for all except admins)
    if ENABLE_CHANNEL_SUBSCRIPTION_CHECK and user_id not in ADMIN_IDS:
        is_subscribed = await is_fully_subscribed(user_id, bot)
        if not is_subscribed:
            return False, "Subscription to channels required"
    
    # If subscribed to channels (or admin), check additional limits
    generation_limit = get_generation_limit(db_user)
    image_limit = get_image_limit(db_user)
    subscription_info = get_user_subscription_info(db_user)
    
    # Determine access source for information
    if subscription_info['active']:
        if subscription_info['type'] == 'demo':
            tariff_name = subscription_info['tariff'].title()
            expires_date = subscription_info['expires_at'].strftime('%d.%m.%Y') if subscription_info['expires_at'] else "unknown"
            access_info = f"Demo access: {tariff_name} 🚀\nUntil: {expires_date}\n\n📝 Generations: {generation_limit}\n🖼️ Images: {image_limit}"
        elif subscription_info['type'] == 'admin_gift':
            tariff_name = subscription_info['tariff'].title()
            expires_date = subscription_info['expires_at'].strftime('%d.%m.%Y') if subscription_info['expires_at'] else "unknown"
            access_info = f"Gift: {tariff_name} 🎁\nUntil: {expires_date}\n\n📝 Generations: {generation_limit}\n🖼️ Images: {image_limit}"
        elif subscription_info['type'] == 'referral_bonus':
            access_info = f"Referral bonuses 🎁\n\n📝 Generations: {generation_limit}\n🖼️ Images: {image_limit}\n\n💡 Bonuses are used first!"
        else:
            access_info = f"Active subscription\n\n📝 Generations: {generation_limit}\n🖼️ Images: {image_limit}"
    elif generation_limit > 0 or image_limit > 0:
        # Check limit source
        free_generations = get_initial_free_generations_remaining(db_user)
        if free_generations > 0:
            access_info = f"Free generations! 🆓\n\n📝 Generations: {generation_limit}\n🖼️ Images: {image_limit}\n\n💡 Free generations are used first!"
        else:
            access_info = f"Bonuses from invitations! 🎁\n\n📝 Generations: {generation_limit}\n🖼️ Images: {image_limit}\n\n💡 Bonuses are used first!"
    else:
        return False, "No available limits"
    
    has_access = subscription_info['active'] or generation_limit > 0 or image_limit > 0
    return has_access, access_info

def get_user_subscription_info(user: User) -> dict:
    """
    Returns complete information about the user's subscription, taking priorities into account

    Returns:
        dict: {
            'type': str,  # 'demo', 'admin_gift', 'referral_bonus', 'free'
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

    if (user.subscription_type == 'demo' and
        user.payment_status == 'demo' and
        user.tariff and
        user.subscription_expires_at and
        user.subscription_expires_at > current_time):

        return {
            'type': 'demo',
            'tariff': user.tariff,
            'active': True,
            'expires_at': user.subscription_expires_at,
            'source': f'Demo access ({user.tariff.title()})',
            'priority': 90,
            'auto_renewal': False,
            'can_cancel': False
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

# --- Limits and Usage ---

def get_remaining_limits(user: User) -> dict:
    """Returns detailed information about the user's limits for today, taking into account the new subscription system"""
    session = Session()
    try:
        today = datetime.now(timezone.utc).date()

        # Count used generations
        used_generations = session.query(Generation).filter(
            Generation.user_id == user.id,
            Generation.created_at >= today
        ).count()

        # Count used images
        used_images = session.query(Image).filter(
            Image.user_id == user.id,
            Image.created_at >= today
        ).count()

        # Get subscription information
        subscription_info = get_user_subscription_info(user)

        # Get base limits from subscription
        base_generation_limit = 0
        base_image_limit = 0
        if subscription_info['active'] and subscription_info['tariff']:
            if subscription_info['tariff'] == "premium":
                base_generation_limit = PREMIUM_GENERATIONS
                base_image_limit = PREMIUM_IMAGES
            elif subscription_info['tariff'] == "standard":
                base_generation_limit = STANDARD_GENERATIONS
                base_image_limit = STANDARD_IMAGES
            elif subscription_info['tariff'] == "basic":
                base_generation_limit = BASIC_GENERATIONS
                base_image_limit = BASIC_IMAGES

        # Get bonus limits (used second)
        bonus_generation_limit = get_referral_bonus_limit(user, 'generation')
        bonus_image_limit = get_referral_bonus_limit(user, 'image')
        
        # Get free generations (used first)
        free_generations = get_initial_free_generations_remaining(user)

        # Total limits
        total_generation_limit = base_generation_limit + bonus_generation_limit + free_generations
        total_image_limit = base_image_limit + bonus_image_limit + free_generations

        # Calculate remaining
        remaining_generations = max(0, total_generation_limit - used_generations)
        remaining_images = max(0, total_image_limit - used_images)

        return {
            'remaining_generations': remaining_generations,
            'total_generations': total_generation_limit,
            'used_generations': used_generations,
            'base_generation_limit': base_generation_limit,
            'bonus_generation_limit': bonus_generation_limit,
            'free_generations': free_generations,
            'remaining_images': remaining_images,
            'total_images': total_image_limit,
            'used_images': used_images,
            'base_image_limit': base_image_limit,
            'bonus_image_limit': bonus_image_limit,
            'subscription_info': subscription_info  # Adding subscription information
        }
    finally:
        session.close()

def check_user_limits(user: User, content_type: str) -> bool:
    """DEPRECATED: Use check_and_record_generation_atomic for atomic operations"""
    if user.telegram_id in ADMIN_IDS:
        security_logger.log_security_event("ADMIN_BYPASS_LIMITS", user.telegram_id, {"content_type": content_type}, "INFO")
        return True

    # Check access for unsubscribed users through new subscription system
    if user.unsubscribed_at:
        subscription_info = get_user_subscription_info(user)
        if not subscription_info['active']:
            security_logger.log_authorization_failure(user.telegram_id, f"access_{content_type}", {"reason": "unsubscribed_no_active_subscription"})
            return False

    session = Session()
    try:
        today = datetime.now(timezone.utc).date()
        if content_type == "generation":
            count = session.query(Generation).filter(Generation.user_id == user.id,
                                                     Generation.created_at >= today).count()
            limit = get_generation_limit(user)
        elif content_type == "image":
            count = session.query(Image).filter(Image.user_id == user.id, Image.created_at >= today).count()
            limit = get_image_limit(user)
        else:
            raise ValueError(f"Invalid content type: {content_type}")

        has_access = count < limit

        # Log the result of limit checking
        if has_access:
            security_logger.log_security_event("LIMIT_CHECK_PASSED", user.telegram_id,
                                             {"content_type": content_type, "count": count, "limit": limit}, "INFO")
        else:
            security_logger.log_authorization_failure(user.telegram_id, f"access_{content_type}",
                                                    {"reason": "limit_exceeded", "count": count, "limit": limit})

        return has_access
    finally:
        session.close()

def get_referral_bonus_limit(user: User, bonus_type: str) -> int:
    """Returns the number of available referral bonuses for the user"""
    session = Session()
    try:
        # Bonuses are valid for 30 days from creation
        thirty_days_ago = datetime.now(timezone.utc) - timedelta(days=30)

        # Get all active user bonuses
        bonuses = session.query(ReferralBonus).filter(
            ReferralBonus.user_id == user.id,
            ReferralBonus.bonus_type == bonus_type,
            ReferralBonus.created_at >= thirty_days_ago,
            ReferralBonus.used_count < ReferralBonus.amount
        ).all()

        total_available = 0
        for bonus in bonuses:
            available = bonus.amount - bonus.used_count
            total_available += available

        return total_available
    finally:
        session.close()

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

# --- Security and Validation ---

def validate_callback_data(data, user_id: Optional[int] = None):
    """
    Safe validation of callback_data with suspicious activity logging

    Args:
        data: Data to validate
        user_id: User ID for logging

    Returns:
        bool: True if data is valid
    """
    if not data:
        if user_id:
            security_logger.log_suspicious_activity(user_id, "EMPTY_CALLBACK_DATA")
        return False

    # Basic validation - callback data should not be empty and should be a string
    # Allow all callback data for now since the validator module doesn't exist
    # This is a fallback to avoid breaking the application
    try:
        # Ensure data is a string and not too long
        if not isinstance(data, str):
            return False
        
        # Reject suspicious patterns
        suspicious_patterns = [
            '<script>', 'javascript:', 'onerror=', 'onload=',
            'onclick=', '<iframe', '<object', '<embed'
        ]
        data_lower = data.lower()
        for pattern in suspicious_patterns:
            if pattern in data_lower:
                if user_id:
                    security_logger.log_suspicious_activity(
                        user_id,
                        "SUSPICIOUS_CALLBACK_PATTERN",
                        {"callback_data": data[:100]}
                    )
                return False
        
        return True
    except Exception as e:
        if user_id:
            logger.error(f"Error validating callback data: {e}")
        return False

def check_content_safety(content: str, content_type: str = "user_prompt", user_id: Optional[int] = None) -> dict:
    """
    Checks content safety before generation

    Args:
        content: Text to check
        content_type: Content type ("user_prompt" or "assistant_response")
        user_id: User ID for logging

    Returns:
        dict: Moderation check result
    """
    try:
        # Create content hash for safe logging
        content_hash = validator.create_content_hash(content)

        # Sanitize content
        sanitized_content = validator.sanitize_text(content)

        # Check for SQL injections
        if validator.check_sql_injection(content):
            security_logger.log_suspicious_activity(
                user_id,
                "SQL_INJECTION_ATTEMPT",
                {"content_hash": content_hash, "content_type": content_type}
            )
            return {"is_safe": False, "category": "sql_injection", "reason": "Potential SQL injection detected", "confidence": 1.0}

        # Skip moderation if groq_moderation is not available
        try:
            from services.moderation import groq_moderation
            if groq_moderation.is_available():
                logger.info(f"Checking content safety: {content_hash}")
                result = groq_moderation.moderate_content(sanitized_content, content_type)

                # Log moderation result
                security_logger.log_moderation_result(
                    user_id,
                    content_hash,
                    result["is_safe"],
                    result["category"],
                    result["confidence"]
                )

                if not result["is_safe"]:
                    logger.warning(f"Content failed moderation: {result['reason']}")
                    security_logger.log_suspicious_activity(
                        user_id,
                        "UNSAFE_CONTENT",
                        {"content_hash": content_hash, "category": result["category"]}
                    )
                else:
                    logger.info("Content passed safety check")

                return result
        except (ImportError, AttributeError) as mod_err:
            logger.warning(f"Groq Moderation unavailable: {mod_err}")
        
        # If moderation is unavailable, consider content safe
        logger.warning("Groq Moderation unavailable, skipping check")
        security_logger.log_security_event(
            "MODERATION_UNAVAILABLE",
            user_id,
            {"content_hash": content_hash},
            "WARNING"
        )
        return {"is_safe": True, "category": "unchecked", "reason": "Moderation unavailable", "confidence": 0.0}

    except Exception as e:
        # Safe error logging
        logger.error(f"Error in content safety check: {e}")
        # In case of error, consider content safe
        return {"is_safe": True, "category": "error", "reason": "Moderation error", "confidence": 0.0}

def clean_image_prompt(text: str, user_id: Optional[int] = None) -> str:
    """
    Special cleaning for image generation prompts
    Preserves apostrophes for artistic descriptions
    
    Args:
        text: Prompt to clean
        user_id: User ID for logging
        
    Returns:
        str: Cleaned prompt
    """
    if not text:
        return ""
    
    # Limit length
    text = text[:500]
    
    # Allowed characters for artistic descriptions
    # Include apostrophes for words like "cat's", "don't"
    # Add Cyrillic (\u0400-\u04FF) to support Russian characters
    allowed_pattern = re.compile(r"[a-zA-Z0-9\s\-_,.''()!?:;/\u00C0-\u017F\u0400-\u04FF]")
    cleaned = ''.join(char for char in text if allowed_pattern.match(char))
    
    # Log suspicious activity if too many invalid characters
    removed_chars = len(text) - len(cleaned)
    if removed_chars > 10 and user_id:  # More than 10 characters removed
        security_logger.log_suspicious_activity(
            user_id, "EXCESSIVE_SPECIAL_CHARS_IN_IMAGE_PROMPT",
            {"removed_count": removed_chars, "original_length": len(text)}
        )
    
    # Remove HTML tags and JavaScript (main threats)
    html_js_patterns = [
        re.compile(r'<[^>]*>', re.IGNORECASE),  # HTML tags
        re.compile(r'javascript:', re.IGNORECASE),
        re.compile(r'on\w+\s*=', re.IGNORECASE)
    ]
    
    for pattern in html_js_patterns:
        cleaned = pattern.sub('', cleaned)
    
    return cleaned.strip()

def escape_incompatible_characters(text):
    """
    Safe processing of Unicode characters to support all languages.
    Removes only truly problematic characters, preserving characters of all supported languages.
    """
    if text is None:
        return None

    # Instead of removing all non-ASCII characters, we remove only truly problematic ones
    # Preserve characters of all supported languages:
    # - Latin characters (English, French, German, Spanish, Italian, Portuguese, Turkish)
    # - Cyrillic characters (Russian)
    # - Arabic characters
    # - Chinese hieroglyphs (CJK)
    # - Japanese characters (hiragana, katakana, kanji)
    # - Korean characters (hangul)

    # Remove only control characters and other potentially problematic characters
    # Save all printable Unicode characters
    import unicodedata

    # Filter only truly problematic characters
    filtered_chars = []
    for char in text:
        # Save all printable characters and spaces
        if char.isprintable() or char.isspace():
            # Additionally check that this is not a control character
            category = unicodedata.category(char)
            if not category.startswith('C'):  # Not a control character
                filtered_chars.append(char)
            elif category in ['Cc', 'Cf']:  # Control characters - replace with space if it's a delimiter
                if char in ['\t', '\n', '\r']:
                    filtered_chars.append(' ')

    result = ''.join(filtered_chars)

    # Remove multiple spaces
    result = re.sub(r'\s+', ' ', result).strip()

    return result

async def generate_lesson_plan_with_timeout_handling(user_data, bot, chat_id, query=None, status_msg=None):
    """Lesson plan generation wrapper with status handling (ported from 0898.py)"""
    # Resolve user from user_data
    from models.user import User
    session = Session()
    user = None
    try:
        user = session.query(User).filter(User.telegram_id == user_data.get('user_id')).first()
    except Exception as e:
        logger.error(f"Error retrieving user for generation: {e}")
    finally:
        session.close()

    # Access check and atomic record (simplified): record after success
    # In 0898.py there is check_and_record_user_limits_atomic; here we rely on existing checks earlier in flow.

    # Compose status message
    if status_msg:
        status_message = status_msg
        try:
            await bot.edit_message_text(chat_id=chat_id, message_id=status_message.message_id, text="✨ Crafting wonderful lesson plan...")
        except Exception as e:
            logger.warning(f"[LESSON_PLAN_WRAP] Could not edit status message: {e}")
    elif query and getattr(query, 'message', None):
        status_message = query.message
    else:
        status_message = await bot.send_message(chat_id=chat_id, text="⏳ Generating lesson plan... Please wait.")

    try:
        # Call async generator with fallback (already exists)
        logger.info(f"[LESSON_PLAN_WRAP] Start generation | user_id={user_data.get('user_id')} | chat_id={chat_id} | has_query={'yes' if query else 'no'} | status_msg_id={getattr(status_message, 'message_id', None)}")
        plan = await generate_lesson_plan_async_with_fallback(user_data, bot, chat_id, status_message, query)
        logger.info(f"[LESSON_PLAN_WRAP] Generation finished | success={'yes' if bool(plan) else 'no'}")
        if plan:
            # Delete status message
            try:
                await bot.delete_message(chat_id=chat_id, message_id=status_message.message_id)
            except Exception:
                pass
            await send_long_message(bot, chat_id, f"Here is your lesson plan:\n\n{plan}")
        else:
            await bot.edit_message_text(chat_id=chat_id, message_id=status_message.message_id, text="❌ Failed to generate lesson plan. Please try again.")
    except Exception as e:
        logger.error(f"Error generating lesson plan: {e}")
        # Fallback error text similar to 0898.py
        await bot.edit_message_text(chat_id=chat_id, message_id=status_message.message_id, text="❌ An error occurred while generating the lesson plan. Please try again.")

# --- Messaging Utilities ---

async def send_message_safe(bot, chat_id, text, parse_mode=None):
    """Safe message sending with long text handling"""
    try:
        # Check message length
        if len(text) <= 4096:
            await bot.send_message(chat_id=chat_id, text=text, parse_mode=parse_mode)
        else:
            # If the message is too long, split into parts
            logger.info(f"Message too long ({len(text)} characters), splitting into parts")

            # Split text into parts of 3800 characters (leave more margin for part header)
            parts = []
            current_part = ""
            lines = text.split('\n')
            max_part_length = 3800  # Reduce limit to account for part header

            for line in lines:
                # If adding the line won't exceed the limit
                if len(current_part) + len(line) + 1 <= max_part_length:
                    if current_part:
                        current_part += '\n' + line
                    else:
                        current_part = line
                else:
                    # Save the current part and start a new one
                    if current_part:
                        parts.append(current_part)
                    current_part = line

                    # If one line is too long, truncate it
                    if len(current_part) > max_part_length:
                        parts.append(current_part[:max_part_length-3] + "...")
                        current_part = ""

            # Add the last part
            if current_part:
                parts.append(current_part)

            # Send parts sequentially
            for i, part in enumerate(parts):
                try:
                    part_header = f"📄 Part {i+1}/{len(parts)}\n\n" if len(parts) > 1 else ""
                    final_message = part_header + part

                    # Additional length check before sending
                    if len(final_message) > 4096:
                        logger.warning(f"Part {i+1} is still too long ({len(final_message)} characters), truncating")
                        max_content_length = 4096 - len(part_header) - 10  # 10 characters margin
                        truncated_part = part[:max_content_length] + "..."
                        final_message = part_header + truncated_part

                    await bot.send_message(chat_id=chat_id, text=final_message, parse_mode=parse_mode)
                except TelegramError as part_error:
                    if "Message is too long" in str(part_error):
                        logger.error(f"Part {i+1} is still too long, sending as file")
                        # Send this part as a file
                        with tempfile.NamedTemporaryFile(mode='w+', encoding='utf-8', suffix='.txt', delete=False) as temp_file:
                            temp_file.write(f"Part {i+1}/{len(parts)}:\n\n{part}")
                            temp_file.flush()
                            await bot.send_document(
                                chat_id=chat_id,
                                document=open(temp_file.name, 'rb'),
                                filename=f"part_{i+1}.txt",
                                caption=f"Part {i+1}/{len(parts)} (file)"
                            )
                        os.unlink(temp_file.name)
                    else:
                        raise part_error

    except TelegramError as e:
        if "Message text is empty" in str(e):
            logger.error(f"Error sending message: {e}. Attempting to send as file.")
            with tempfile.NamedTemporaryFile(mode='w+', encoding='utf-8', suffix='.txt', delete=False) as temp_file:
                temp_file.write(text)
                temp_file.flush()
                await bot.send_document(chat_id=chat_id, document=open(temp_file.name, 'rb'))
            os.unlink(temp_file.name)
        elif "Message is too long" in str(e):
            logger.error(f"Message still too long after splitting: {e}")
            # Send as file
            with tempfile.NamedTemporaryFile(mode='w+', encoding='utf-8', suffix='.txt', delete=False) as temp_file:
                temp_file.write(text)
                temp_file.flush()
                await bot.send_document(
                    chat_id=chat_id,
                    document=open(temp_file.name, 'rb'),
                    filename="message.txt",
                    caption="Message (file)"
                )
            os.unlink(temp_file.name)
        else:
            raise

async def safe_edit_message_text(query, text, reply_markup=None, parse_mode=None):
    try:
        # If parse_mode is not specified, use HTML by default
        if parse_mode is None:
            parse_mode = 'HTML'
        return await query.edit_message_text(text, reply_markup=reply_markup, parse_mode=parse_mode)
    except BadRequest as e:
        error_str = str(e)
        # Handle both old and new error message formats
        if (error_str.startswith("Message is not modified") or
            "specified new message content and reply markup are exactly the same" in error_str):
            # Ignore this error
            return query.message
        else:
            # If this is another BadRequest error, log it
            logger.debug(f"BadRequest error in safe_edit_message_text: {e}")
            return None
    except Exception as e:
        # Log all other exceptions
        logger.exception(f"Exception in safe_edit_message_text: {e}")
        return None

async def send_long_message(bot, chat_id, text, max_length=3800):
    """
    Sends a long message with Markdown formatting, splitting it into parts if necessary
    """
    # Apply HTML tag cleaning, but keep Markdown
    formatted_text = format_text_for_telegram(text)

    if len(formatted_text) <= max_length:
        try:
            # Validate markdown before sending
            validated_text = validate_markdown_pairs(formatted_text)
            if validated_text is not None:
                await bot.send_message(chat_id=chat_id, text=validated_text, parse_mode='Markdown')
            else:
                # If validation failed, send without markdown
                logger.warning("[MARKDOWN_VALIDATOR] Message validation failed, sending without markdown")
                await bot.send_message(chat_id=chat_id, text=formatted_text)
        except Exception as e:
            logger.error(f"Error sending message with markdown: {e}")

            # Check if this is an entity parsing error
            if "Can't parse entities" in str(e):
                logger.info("Entity parsing error detected, cleaning from HTML tags")
                try:
                    # Clean from HTML tags and send as plain text
                    cleaned_text = clean_html_tags(text)
                    await bot.send_message(chat_id=chat_id, text=cleaned_text)
                    return
                except Exception as e_clean:
                    logger.error(f"Error sending cleaned message: {e_clean}")
                    
                    # If HTML cleaning didn't help and this is also an entity parsing error, try cleaning markdown
                    if "Can't parse entities" in str(e_clean):
                        logger.info("HTML cleaning didn't help, additionally clean from markdown symbols")
                        try:
                            # Clean from markdown symbols and send as plain text
                            markdown_cleaned_text = clean_markdown_symbols(cleaned_text)
                            await bot.send_message(chat_id=chat_id, text=markdown_cleaned_text)
                            return
                        except Exception as e_markdown:
                            logger.error(f"Error sending message after markdown cleaning: {e_markdown}")

            # If not a parsing error or cleaning didn't help, try simple formatting
            try:
                simple_text = format_text_simple(text)
                await bot.send_message(chat_id=chat_id, text=simple_text)
            except Exception as e2:
                logger.error(f"Error sending simple message: {e2}")
                await bot.send_message(chat_id=chat_id, text="❌ An error occurred while sending the result.")
        return

    # Split text into parts
    parts = []
    current_part = ""

    # Account for space for part prefix (approximately 50 characters with reserve)
    effective_max_length = max_length - 50

    # Split by paragraphs
    paragraphs = formatted_text.split('\n\n')

    for paragraph in paragraphs:
        # If adding this paragraph exceeds the limit
        if len(current_part) + len(paragraph) + 2 > effective_max_length:
            if current_part:
                parts.append(current_part.strip())
                current_part = paragraph
            else:
                # If one paragraph is too long, split it by sentences
                sentences = paragraph.split('. ')
                for sentence in sentences:
                    if len(current_part) + len(sentence) + 2 > effective_max_length:
                        if current_part:
                            parts.append(current_part.strip())
                            current_part = sentence
                        else:
                            # If one sentence is too long, truncate
                            parts.append(sentence[:effective_max_length-3] + "...")
                    else:
                        current_part += sentence + ". " if sentence != sentences[-1] else sentence
        else:
            current_part += "\n\n" + paragraph if current_part else paragraph

    if current_part:
        parts.append(current_part.strip())

    # Send parts
    for i, part in enumerate(parts):
        try:
            prefix = f"📄 Part {i+1}/{len(parts)}:\n\n" if len(parts) > 1 else ""
            final_text = prefix + part

            # Additional length check before sending
            if len(final_text) > 4096:
                logger.warning(f"Part {i+1} is still too long ({len(final_text)} characters), truncating")
                # Truncate accounting for prefix
                max_part_length = 4096 - len(prefix) - 10  # 10 characters reserve
                truncated_part = part[:max_part_length] + "..."
                final_text = prefix + truncated_part

            # Validate markdown before sending
            validated_text = validate_markdown_pairs(final_text)
            if validated_text is not None:
                await bot.send_message(chat_id=chat_id, text=validated_text, parse_mode='Markdown')
            else:
                # If validation failed, send without markdown
                logger.warning(f"[MARKDOWN_VALIDATOR] Validation of part {i+1} failed, sending without markdown")
                await bot.send_message(chat_id=chat_id, text=final_text)
        except Exception as e:
            logger.error(f"Error sending part {i+1} with markdown: {e}")
            
            # Additional logging for debugging
            if "byte offset" in str(e):
                # Extract byte number from error
                import re as re_debug
                offset_match = re_debug.search(r'byte offset (\d+)', str(e))
                if offset_match:
                    byte_offset = int(offset_match.group(1))
                    logger.error(f"[MARKDOWN_DEBUG] Error at byte {byte_offset} in part {i+1}")
                    # Show context around the problematic location
                    if byte_offset < len(final_text):
                        start = max(0, byte_offset - 50)
                        end = min(len(final_text), byte_offset + 50)
                        context = final_text[start:end]
                        logger.error(f"[MARKDOWN_DEBUG] Context: ...{context}...")

            # Check if this is an entity parsing error
            if "Can't parse entities" in str(e):
                logger.info(f"Entity parsing error detected in part {i+1}, cleaning from HTML tags")
                try:
                    # Clean from HTML tags and send as plain text
                    cleaned_part = clean_html_tags(part)
                    prefix = f"📄 Part {i+1}/{len(parts)}:\n\n" if len(parts) > 1 else ""
                    final_text = prefix + cleaned_part

                    # Additional length check for cleaned text
                    if len(final_text) > 4096:
                        logger.warning(f"Cleaned part {i+1} is still too long ({len(final_text)} characters), truncating")
                        max_part_length = 4096 - len(prefix) - 10
                        truncated_part = cleaned_part[:max_part_length] + "..."
                        final_text = prefix + truncated_part

                    await bot.send_message(chat_id=chat_id, text=final_text)
                    continue  # Move to the next part
                except Exception as e_clean:
                    logger.error(f"Error sending cleaned part {i+1}: {e_clean}")
                    
                    # If HTML cleaning didn't help and this is also an entity parsing error, try cleaning markdown
                    if "Can't parse entities" in str(e_clean):
                        logger.info(f"HTML cleaning of part {i+1} didn't help, additionally clean from markdown symbols")
                        try:
                            # Clean from markdown symbols and send as plain text
                            markdown_cleaned_part = clean_markdown_symbols(cleaned_part)
                            prefix = f"📄 Part {i+1}/{len(parts)}:\n\n" if len(parts) > 1 else ""
                            final_text = prefix + markdown_cleaned_part
                            
                            # Additional length check for text after markdown cleaning
                            if len(final_text) > 4096:
                                logger.warning(f"Part {i+1} after markdown cleaning is still too long ({len(final_text)} characters), truncating")
                                max_part_length = 4096 - len(prefix) - 10
                                truncated_part = markdown_cleaned_part[:max_part_length] + "..."
                                final_text = prefix + truncated_part
                            
                            await bot.send_message(chat_id=chat_id, text=final_text)
                            continue  # Move to the next part
                        except Exception as e_markdown:
                            logger.error(f"Error sending part {i+1} after markdown cleaning: {e_markdown}")

            # If not a parsing error or cleaning didn't help, try simple formatting
            try:
                simple_part = format_text_simple(part)
                prefix = f"📄 Part {i+1}/{len(parts)}:\n\n" if len(parts) > 1 else ""
                final_text = prefix + simple_part

                # Additional length check for simple text
                if len(final_text) > 4096:
                    logger.warning(f"Simple part {i+1} is still too long ({len(final_text)} characters), truncating")
                    max_part_length = 4096 - len(prefix) - 10
                    truncated_part = simple_part[:max_part_length] + "..."
                    final_text = prefix + truncated_part

                await bot.send_message(chat_id=chat_id, text=final_text)
            except Exception as e2:
                logger.error(f"Error sending simple part {i+1}: {e2}")
                # As a last resort, send as a file
                try:
                    with tempfile.NamedTemporaryFile(mode='w+', encoding='utf-8', suffix='.txt', delete=False) as temp_file:
                        temp_file.write(f"Part {i+1}/{len(parts)}:\n\n{part}")
                        temp_file.flush()
                        await bot.send_document(
                            chat_id=chat_id,
                            document=open(temp_file.name, 'rb'),
                            filename=f"part_{i+1}.txt",
                            caption=f"Part {i+1}/{len(parts)} (file)"
                        )
                    os.unlink(temp_file.name)
                except Exception as e3:
                    logger.error(f"Error sending part {i+1} as file: {e3}")
                    await bot.send_message(chat_id=chat_id, text=f"❌ Error sending part {i+1}")
# --- Keyboards ---

def admin_menu_keyboard():
    keyboard = [
        [InlineKeyboardButton("🔓 Activate Access", callback_data='admin_activate_access')],
        [InlineKeyboardButton("💳 Manage Subscriptions", callback_data='admin_subscription_management')],
        [InlineKeyboardButton("💰 Refund & Cancel", callback_data='admin_refund_management')],
        [InlineKeyboardButton("📈 Refund Stats", callback_data='admin_refund_stats')],
        [InlineKeyboardButton("📊 Statistics", callback_data='admin_stats')],
        [InlineKeyboardButton("⏰ Hourly Report", callback_data='admin_hourly_report')],
        [InlineKeyboardButton("📅 Daily Report", callback_data='admin_daily_report')],
        [InlineKeyboardButton("💰 Payment Stats", callback_data='admin_payment_stats')],
        [InlineKeyboardButton("🛡️ Security", callback_data='admin_security_stats')],
        [InlineKeyboardButton("🤖 Model Stats", callback_data='admin_model_stats')],
        [InlineKeyboardButton("🔑 API Key Check", callback_data='admin_check_api_keys')],
        [InlineKeyboardButton("📅 Scheduled Broadcast", callback_data='admin_broadcast')],
        [InlineKeyboardButton("📣 Instant Broadcast", callback_data='admin_instant_broadcast')],
        [InlineKeyboardButton("🔄 Update Channel Members", callback_data='admin_update_members')],
        [InlineKeyboardButton("📝 Excel Report", callback_data='admin_report')],
        [InlineKeyboardButton("✏️ Edit Messages", callback_data='admin_edit_messages')],
        [InlineKeyboardButton("🤖 Generation Menu", callback_data='generation_menu')]
    ]
    return InlineKeyboardMarkup(keyboard)

# --- Content Generation ---

async def generate_lesson_plan_async_with_fallback(user_data, bot, chat_id, status_message, query=None):
    """
    Lesson plan generation with fallback logic:
    1. Cloudflare Workers via infrastructure gateway (first priority)
    2. Infrastructure gateway fallback (second priority)
    3. Netlify Functions
    4. Direct Cloudflare Workers call
    """
    import time

    # Get API keys
    api_keys = get_api_keys()

    # Set default values for lesson plans if they are missing
    if 'topic' not in user_data:
        user_data['topic'] = 'general topic'
    if 'grammar' not in user_data:
        user_data['grammar'] = 'not specified'
    if 'vocabulary' not in user_data:
        user_data['vocabulary'] = 'not specified'
    if 'previous_lesson' not in user_data:
        user_data['previous_lesson'] = 'not specified'
    if 'age' not in user_data:
        user_data['age'] = 'not specified'
    if 'student_level' not in user_data:
        user_data['student_level'] = 'not specified'
    if 'individual_group' not in user_data:
        user_data['individual_group'] = 'not specified'
    if 'online_offline' not in user_data:
        user_data['online_offline'] = 'not specified'

    # Create prompt
    exam = user_data.get('exam', 'not specified')

    # Add debug information to check data
    logger.info(f"[LESSON_PLAN_GENERATION] Generating lesson plan with data:")
    logger.info(f"[LESSON_PLAN_GENERATION] Language: '{user_data.get('language', 'not specified')}'")
    logger.info(f"[LESSON_PLAN_GENERATION] Age: '{user_data.get('age', 'not specified')}'")
    logger.info(f"[LESSON_PLAN_GENERATION] Student level: '{user_data.get('student_level', 'not specified')}'")
    logger.info(f"[LESSON_PLAN_GENERATION] Topic: '{user_data.get('topic', 'not specified')}'")
    logger.info(f"[LESSON_PLAN_GENERATION] Previous lesson: '{user_data.get('previous_lesson', 'not specified')}'")
    logger.info(f"[LESSON_PLAN_GENERATION] Grammar: '{user_data.get('grammar', 'not specified')}'")
    logger.info(f"[LESSON_PLAN_GENERATION] Vocabulary: '{user_data.get('vocabulary', 'not specified')}'")
    logger.info(f"[LESSON_PLAN_GENERATION] Format: '{user_data.get('individual_group', 'not specified')} {user_data.get('online_offline', 'not specified')}'")
    logger.info(f"[LESSON_PLAN_GENERATION] Exam: '{exam}'")

    prompt = f"""You are an experienced methodologist and {user_data['language']} language teacher with 15 years of experience. Create a detailed, practical lesson plan that can be used immediately in your work.

LESSON PARAMETERS:
• Language: {user_data['language']}
• Age group: {user_data.get('age', 'not specified')}
• Student level: {user_data.get('student_level', 'not specified')}
• Lesson topic: {user_data.get('topic', 'general topic')}
• Previous lesson material: {user_data.get('previous_lesson', 'not specified')}
• Grammar focus: {user_data.get('grammar', 'not specified')}
• Vocabulary focus: {user_data.get('vocabulary', 'not specified')}
• Format: {user_data.get('individual_group', 'not specified')} {user_data.get('online_offline', 'not specified')} lesson
• Preparation goal: {exam}

PLAN REQUIREMENTS:

1. LESSON STRUCTURE (45-60 minutes):
   - Warm-up (5-7 min)
   - Review of previous lesson material (8-10 min)
   - Introduction of new grammar (12-15 min)
   - Practice of new vocabulary (10-12 min)
   - Practical exercises (10-15 min)
   - Conclusion and homework (3-5 min)

2. FOR EACH STAGE SPECIFY:
   - Specific time
   - Detailed activity description
   - Specific phrases and expressions to study
   - Complete exercises with answers (not just examples!)
   - Materials and resources

3. READY MATERIALS (create completely, don't just describe):
   - Full texts for reading (if needed)
   - Ready-made dialogues for role-plays
   - Specific cases with full situation description
   - Lists of questions for discussions
   - Task cards (full text)
   - Scripts for listening

4. MUST INCLUDE:
   - Specific vocabulary from the topic "{user_data['vocabulary']}" (minimum 10-15 words/phrases)
   - Detailed explanation of grammar "{user_data['grammar']}" with examples
   - Connection to previous lesson material: "{user_data['previous_lesson']}"
   - Practical consolidation exercises (complete, ready to use)
   - Homework with specific tasks

5. "TAKE AND USE" PRINCIPLE:
   - DON'T write "give students a text to read" - WRITE THE FULL TEXT
   - DON'T write "conduct a role-play" - CREATE READY ROLES AND DIALOGUES
   - DON'T write "discuss a case" - CREATE A COMPLETE CASE WITH DETAILS
   - DON'T write "ask questions" - WRITE SPECIFIC QUESTIONS
   - All materials must be ready to copy and use

4. EXERCISE REQUIREMENTS IN THE PLAN:
   - Create 2-3 complete exercises for the practical part of the lesson
   - Exercises should contain enough material for 10-15 minutes of work
   - For grammar focus "{user_data['grammar']}": include 8-10 sentences for practice
   - For vocabulary focus "{user_data['vocabulary']}": include 6-8 tasks for using new words
   - Each exercise should be ready to use without additions
   - Provide answer keys for all exercises

5. EXAMPLES OF READY CONTENT:
   ✅ CORRECT: "Reading text: 'John works in marketing department. He is responsible for social media campaigns...'" (full text)
   ❌ INCORRECT: "Give students a text about office work"

   ✅ CORRECT: "Role-play - Role A: You are a manager, dissatisfied with employee's tardiness. Start the conversation: 'We need to talk about your punctuality...'"
   ❌ INCORRECT: "Conduct a role-play about workplace problems"

   ✅ CORRECT: "Case: TechStart company lost 30% of clients in the last quarter. Reasons: competitors reduced prices by 20%, product quality deteriorated..."
   ❌ INCORRECT: "Analyze a case about business problems"

6. RESPONSE FORMAT:
   - Use clear structure with headings
   - Add specific examples and dialogues
   - Indicate time for each stage
   - Suggest alternative exercise options

CREATE A COMPLETELY READY "TAKE AND USE" LESSON PLAN - ALL TEXTS, DIALOGUES, CASES AND TASKS MUST BE WRITTEN IN FULL!

IMPORTANT FOR GAP-FILL EXERCISES IN THE LESSON PLAN:
- When creating any "fill in the blanks" or "gap-fill" exercises, ALWAYS use underscores: _______
- Gaps should be clearly visible: _______ (5-10 underscore characters)
- Example: "She _______ to the store yesterday" (instead of the missing word "went")
- NEVER create gap exercises without visual underscores
- All fill-in exercises must contain clear gaps ___"""

    # Add special instructions for logographic languages
    language = user_data.get('language', 'english')
    if is_logographic_language(language):
        if language == 'chinese':
            prompt += """

SPECIAL INSTRUCTIONS FOR CHINESE LANGUAGE IN LESSON PLAN:
- When creating gap exercises in the lesson plan, MUST use underscores: _______
- For hieroglyphs, make gaps wide enough: _______ (7-10 underscore characters)
- Example exercise in plan: "我 _______ 学生" (instead of the missing hieroglyph "是")
- IMPORTANT: In each fill-in exercise in the lesson plan, there must be visible gaps ___
- All "fill in the blanks" exercises must contain clear visual gaps"""
        elif language == 'japanese':
            prompt += """

SPECIAL INSTRUCTIONS FOR JAPANESE LANGUAGE IN LESSON PLAN:
- When creating gap exercises in the lesson plan, MUST use underscores: _______
- For Japanese characters, make gaps wide enough: _______ (7-10 underscore characters)
- Example exercise in plan: "私は _______ です" (instead of the missing word)
- IMPORTANT: In each fill-in exercise in the lesson plan, there must be visible gaps ___
- All "fill in the blanks" exercises must contain clear visual gaps"""
        elif language == 'korean':
            prompt += """

SPECIAL INSTRUCTIONS FOR KOREAN LANGUAGE IN LESSON PLAN:
- When creating gap exercises in the lesson plan, MUST use underscores: _______
- For Korean words, make gaps wide enough: _______ (7-10 underscore characters)
- Example exercise in plan: "저는 _______ 입니다" (instead of the missing word)
- IMPORTANT: In each fill-in exercise in the lesson plan, there must be visible gaps ___
- All "fill in the blanks" exercises must contain clear visual gaps"""
        elif language == 'arabic':
            prompt += """

SPECIAL INSTRUCTIONS FOR ARABIC LANGUAGE IN LESSON PLAN:
- When creating gap exercises in the lesson plan, MUST use underscores: _______
- For Arabic words, make gaps wide enough: _______ (7-10 underscore characters)
- Example exercise in plan: "أنا _______ طالب" (instead of the missing word)
- IMPORTANT: In each fill-in exercise in the lesson plan, there must be visible gaps ___
- All "fill in the blanks" exercises must contain clear visual gaps"""

    # Log prompt for debugging
    logger.info(f"[LESSON_PLAN_DEBUG] Sending prompt of length {len(prompt)} characters")
    logger.info(f"[LESSON_PLAN_DEBUG] First 500 characters of prompt: {prompt[:500]}")

    data = {
        'prompt': prompt,
        'temperature': 0.7,
        'maxTokens': 15000  # Increased for full lesson plans
    }

    # Stage 1: Direct Cloudflare first priority
    try:
        logger.info("[LESSON_PLAN_MAIN] Stage 1: Direct Cloudflare Workers call")

        result = call_cloudflare_via_outline('bot-lesson-plan', data, api_keys, timeout=300)

        if result.get('success') and result.get('text'):
            logger.info("[LESSON_PLAN_MAIN] Successfully generated plan via infrastructure gateway")
            lesson_plan = result.get('text', '')
            lesson_plan = format_to_markdown_v2(lesson_plan)
            lesson_plan = clean_response(lesson_plan)
            lesson_plan = fix_formatting_issues(lesson_plan)  # Fix formatting issues
            lesson_plan = clean_obvious_asterisks(lesson_plan)  # Remove lone asterisks

            # Additional cleaning of HTML tags that AI might have generated
            lesson_plan = re.sub(r'<i>\s*#\s*<b>(.*?)</b>\s*</i>', r'**\1**', lesson_plan)
            lesson_plan = re.sub(r'<i>(.*?)</i>', r'*\1*', lesson_plan)
            lesson_plan = re.sub(r'<b>(.*?)</b>', r'**\1**', lesson_plan)
            lesson_plan = re.sub(r'<i>\s*(.*?)\s*</i>', r'*\1*', lesson_plan)
            lesson_plan = re.sub(r'<b>\s*(.*?)\s*</b>', r'**\1**', lesson_plan)
            lesson_plan = re.sub(r'</?[^>]+>', '', lesson_plan)
            return lesson_plan

    except Exception as proxy_error:
        logger.warning(f"[LESSON_PLAN_MAIN] Proxy server failed: {proxy_error}")

    # Stage 2: Fallback to infrastructure gateway
    try:
        logger.info("[LESSON_PLAN_MAIN] Stage 2: Infrastructure gateway call")

        logger.info("[LESSON_PLAN_STEPS] call_cloudflare_via_outline(bot-lesson-plan)...")
        try:
            result = call_cloudflare_via_outline('bot-lesson-plan', data, api_keys, timeout=300)
            logger.info(f"[LESSON_PLAN_STEPS] Gateway result keys: {list(result.keys()) if isinstance(result, dict) else type(result)}")
        except Exception as e:
            logger.error(f"[LESSON_PLAN_STEPS] Gateway error: {e}")
            result = {}

        if result.get('success') and result.get('text'):
            logger.info("[LESSON_PLAN_MAIN] Successfully generated plan via infrastructure gateway")
            lesson_plan = result.get('text', '')
            lesson_plan = format_to_markdown_v2(lesson_plan)
            lesson_plan = clean_response(lesson_plan)
            lesson_plan = fix_formatting_issues(lesson_plan)  # Fix formatting issues
            lesson_plan = clean_obvious_asterisks(lesson_plan)  # Remove lone asterisks

            # Additional cleaning of HTML tags that AI might have generated
            lesson_plan = re.sub(r'<i>\s*#\s*<b>(.*?)</b>\s*</i>', r'**\1**', lesson_plan)
            lesson_plan = re.sub(r'<i>(.*?)</i>', r'*\1*', lesson_plan)
            lesson_plan = re.sub(r'<b>(.*?)</b>', r'**\1**', lesson_plan)
            return lesson_plan

    except Exception as outline_error:
        logger.warning(f"[LESSON_PLAN_MAIN] Infrastructure gateway failed: {outline_error}")

    # Stage 3: Fallback to Netlify Functions
    try:
        logger.info("[LESSON_PLAN_MAIN] Stage 3: Skipped (Netlify disabled for text)")

        # Netlify async step skipped for text
        try:
            result = await smart_function_call_async_polling('bot-lesson-plan-async', data, api_keys, timeout=300)
            logger.info(f"[LESSON_PLAN_STEPS] Async polling result keys: {list(result.keys()) if isinstance(result, dict) else type(result)}")
        except Exception as e:
            logger.error(f"[LESSON_PLAN_STEPS] Async polling error: {e}")
            result = {}

        if result.get('success') and result.get('text'):
            logger.info("[LESSON_PLAN_MAIN] Successfully generated plan via Netlify Functions")
            lesson_plan = result.get('text', '')
            lesson_plan = format_to_markdown_v2(lesson_plan)
            lesson_plan = clean_response(lesson_plan)
            lesson_plan = fix_formatting_issues(lesson_plan)  # Fix formatting issues
            lesson_plan = clean_obvious_asterisks(lesson_plan)  # Remove lone asterisks

            # Additional cleaning of HTML tags that AI might have generated
            lesson_plan = re.sub(r'<i>\s*#\s*<b>(.*?)</b>\s*</i>', r'**\1**', lesson_plan)
            lesson_plan = re.sub(r'<i>(.*?)</i>', r'*\1*', lesson_plan)
            lesson_plan = re.sub(r'<b>(.*?)</b>', r'**\1**', lesson_plan)
            return lesson_plan

    except Exception as netlify_error:
        logger.warning(f"[LESSON_PLAN_MAIN] Netlify Functions failed: {netlify_error}")

    # Stage 4: Last fallback to direct Cloudflare Workers call
    try:
        logger.info("[LESSON_PLAN_MAIN] Stage 4: (unused)")

        logger.info("[LESSON_PLAN_STEPS] call_cloudflare_worker_direct(bot-lesson-plan)...")
        try:
            result = call_cloudflare_worker_direct('bot-lesson-plan', data, api_keys, timeout=300)
            logger.info(f"[LESSON_PLAN_STEPS] CF direct result keys: {list(result.keys()) if isinstance(result, dict) else type(result)}")
        except Exception as e:
            logger.error(f"[LESSON_PLAN_STEPS] CF direct error: {e}")
            result = {}

        if result.get('success') and result.get('text'):
            logger.info("[LESSON_PLAN_MAIN] Successfully generated plan via direct call")
            lesson_plan = result.get('text', '')
            lesson_plan = format_to_markdown_v2(lesson_plan)
            lesson_plan = clean_response(lesson_plan)
            lesson_plan = fix_formatting_issues(lesson_plan)  # Fix formatting issues
            lesson_plan = clean_obvious_asterisks(lesson_plan)  # Remove lone asterisks

            # Additional cleaning of HTML tags that AI might have generated
            lesson_plan = re.sub(r'<i>\s*#\s*<b>(.*?)</b>\s*</i>', r'**\1**', lesson_plan)
            lesson_plan = re.sub(r'<i>(.*?)</i>', r'*\1*', lesson_plan)
            lesson_plan = re.sub(r'<b>(.*?)</b>', r'**\1**', lesson_plan)
            return lesson_plan

    except Exception as direct_error:
        logger.error(f"[LESSON_PLAN_MAIN] Direct call failed: {direct_error}")

    # If all methods failed
    logger.error("[LESSON_PLAN_MAIN] All lesson plan generation methods failed")
    raise Exception("All lesson plan generation methods failed")

async def generate_exercises_async_with_fallback(user_data, bot, chat_id, status_message):
    """
    Asynchronous exercise generation with fallback logic:
    1. Try asynchronous function (bot-exercises-async)
    2. Fallback to synchronous function (bot-exercises)
    3. Fallback to direct worker call
    """
    # ATOMIC LIMIT CHECK AND RECORDING
    user_id = user_data.get('user_id')
    if user_id:
        success, error_msg = check_and_record_generation_atomic(user_id=user_id, content_type="generation")
        if not success:
            logger.warning(f"[EXERCISES_ASYNC] Limit exceeded for user {user_id}: {error_msg}")
            raise Exception(f"Limit exceeded: {error_msg}")
        logger.info(f"[EXERCISES_ASYNC] Limits atomically checked and recorded for user {user_id}")

    # Get API keys
    api_keys = get_api_keys()

    # Set default values for exercises if missing
    if 'topic' not in user_data:
        user_data['topic'] = 'general topic'
    if 'grammar' not in user_data:
        user_data['grammar'] = 'general grammar'
    if 'vocabulary' not in user_data:
        user_data['vocabulary'] = 'general vocabulary'
    if 'previous_lesson' not in user_data:
        user_data['previous_lesson'] = 'not specified'
    if 'age' not in user_data:
        user_data['age'] = 'not specified'
    if 'student_level' not in user_data:
        user_data['student_level'] = 'not specified'

    skill = user_data.get('skill', 'not specified')
    exam = user_data.get('exam', 'not specified')
    style = user_data.get('style', 'neutral')
    quantity = user_data.get('exercise_quantity', '1')

    # Add debug information for data verification
    logger.info(f"[EXERCISES_GENERATION] Generating exercises with data:")
    logger.info(f"[EXERCISES_GENERATION] Language: '{user_data.get('language', 'not specified')}'")
    logger.info(f"[EXERCISES_GENERATION] Age group: '{user_data.get('age', 'not specified')}'")
    logger.info(f"[EXERCISES_GENERATION] Student level: '{user_data.get('student_level', 'not specified')}'")
    logger.info(f"[EXERCISES_GENERATION] Topic: '{user_data.get('topic', 'not specified')}'")
    logger.info(f"[EXERCISES_GENERATION] Grammar: '{user_data.get('grammar', 'not specified')}'")
    logger.info(f"[EXERCISES_GENERATION] Vocabulary: '{user_data.get('vocabulary', 'not specified')}'")
    logger.info(f"[EXERCISES_GENERATION] Exercise type: '{user_data.get('exercise_type', 'not specified')}'")
    logger.info(f"[EXERCISES_GENERATION] Difficulty: '{user_data.get('exercise_difficulty', 'not specified')}'")
    logger.info(f"[EXERCISES_GENERATION] Quantity: '{quantity}'")
    logger.info(f"[EXERCISES_GENERATION] Skill: '{skill}'")
    logger.info(f"[EXERCISES_GENERATION] Exam: '{exam}'")
    logger.info(f"[EXERCISES_GENERATION] Style: '{style}'")

    # Create prompt
    prompt = f"""You are an experienced {user_data.get('language', 'English')} language methodologist. Create {quantity} high-quality exercises for practical material practice.

PARAMETERS:
• Language: {user_data.get('language', 'English')}
• Age group: {user_data.get('age', 'not specified')}
• Student level: {user_data.get('student_level', 'not specified')}
• Topic: {user_data.get('topic', 'general topic')}
• Grammar focus: {user_data.get('grammar', 'general grammar')}
• Vocabulary material: {user_data.get('vocabulary', 'general vocabulary')}
• Exercise type: {user_data.get('exercise_type', 'not specified')}
• Difficulty level: {user_data.get('exercise_difficulty', 'medium')}
• Skill to develop: {skill}
• Preparation goal: {exam}
• Presentation style: {style}

EXERCISE REQUIREMENTS:

1. STRUCTURE OF EACH EXERCISE:
   - Clear title and objective
   - Detailed instructions for student
   - Specific tasks with examples
   - Correct answers or sample solutions
   - Assessment criteria (if applicable)

2. CONTENT:
   - Use specific vocabulary from "{user_data['vocabulary']}"
   - Practice grammar "{user_data['grammar']}" in context
   - Connect with topic "{user_data.get('topic', 'general topic')}"
   - Match difficulty level "{user_data['exercise_difficulty']}"

3. TASK TYPES (depending on type "{user_data['exercise_type']}"):
   - Grammar: transformations, gap-filling, error correction
   - Vocabulary: matching, synonyms/antonyms, contextual usage
   - Reading: text comprehension, analysis, information extraction
   - Listening: audio comprehension, gap-filling, answering questions

UNIVERSAL INSTRUCTIONS FOR GAP-FILLING EXERCISES:
- When creating ANY gap-filling exercises, ALWAYS use underscores: _______
- Make gaps sufficiently wide and visible: _______ (5-7 underscore characters)
- Examples of correct formatting:
  * Grammar: "She _______ to school every day" (instead of "goes")
  * Vocabulary: "The weather is very _______ today" (instead of "sunny")
  * Listening: "Listen and fill in the gaps: I _______ my homework yesterday"
- IMPORTANT: Each gap-filling exercise must have clearly visible gaps ___
- For audio dictations: create text with gaps every 3-5 words to train listening comprehension"""

    # Add special instructions for logographic languages
    language = user_data.get('language', 'english')
    if is_logographic_language(language):
        if language == 'chinese':
            prompt += """

SPECIAL INSTRUCTIONS FOR CHINESE LANGUAGE:
- When creating gap-filling exercises, ALWAYS use underscores: _______
- For characters, make gaps sufficiently wide: _______ (7-10 underscore characters)
- Example: "我 _______ 学生" (instead of missing character "是")
- For tone exercises: "má (tone ___)"
- Additional types: choosing correct character, stroke order, tone exercises
- IMPORTANT: Each gap-filling exercise must have visible gaps ___"""
        elif language == 'japanese':
            prompt += """

SPECIAL INSTRUCTIONS FOR JAPANESE LANGUAGE:
- When creating gap-filling exercises, ALWAYS use underscores: _______
- For Japanese symbols, make gaps sufficiently wide: _______ (7-10 underscore characters)
- Example: "私は _______ です" (instead of missing word)
- For kanji: "漢字の読み方: 学___" (gap for reading)
- Additional types: hiragana/katakana/kanji exercises, kanji reading
- IMPORTANT: Each gap-filling exercise must have visible gaps ___"""
        elif language == 'korean':
            prompt += """

SPECIAL INSTRUCTIONS FOR KOREAN LANGUAGE:
- When creating gap-filling exercises, ALWAYS use underscores: _______
- For Korean words, make gaps sufficiently wide: _______ (7-10 underscore characters)
- Example: "저는 _______ 입니다" (instead of missing word)
- For Hangeul: "한글: ㄱ + ㅏ = ___" (gap for syllable)
- Additional types: Hangeul exercises, stroke order
- IMPORTANT: Each gap-filling exercise must have visible gaps ___"""
        elif language == 'arabic':
            prompt += """

SPECIAL INSTRUCTIONS FOR ARABIC LANGUAGE:
- When creating gap-filling exercises, ALWAYS use underscores: _______
- For Arabic words, make gaps sufficiently wide: _______ (7-10 underscore characters)
- Example: "أنا _______ طالب" (instead of missing word)
- For diacritic exercises: "كَتَ___" (gap for diacritic)
- Additional types: diacritic exercises, root systems, connected writing
- IMPORTANT: Each gap-filling exercise must have visible gaps ___"""

    prompt += f"""

4. QUANTITY REQUIREMENTS (for type "{user_data['exercise_type']}"):
   - Grammar exercises: create minimum 10-15 sentences to practice grammar structure "{user_data['grammar']}"
   - Vocabulary exercises: create minimum 8-12 tasks for using vocabulary "{user_data['vocabulary']}"
   - Reading exercises: create full text (150-200 words) + 5-8 questions of different types
   - Listening exercises: create full dialogue/text for listening + 6-10 tasks with answers

5. FORMAT:
   - Number the exercises
   - Specify completion time
   - Add answer keys
   - Suggest variations for complexity increase/decrease

IMPORTANT: Create full-fledged exercises with sufficient material for practice, not just examples! Exercises should be ready to use without additions.

DO NOT use tables in response, as Telegram does not support table formatting. Use lists, paragraphs and other text formats."""

    data = {
        'prompt': prompt,
        'temperature': 0.7,
        'maxTokens': 12000  # Increased for full exercises
    }

    # Use asynchronous function with polling
    try:
        logger.info("[EXERCISES_ASYNC] Starting asynchronous function bot-exercises-async")
        await bot.edit_message_text(
            chat_id=chat_id,
            message_id=status_message.message_id,
            text="✨ Crafting engaging exercises..."
        )

        result = await smart_function_call_async_polling('bot-exercises-async', data, api_keys,
                                                         timeout=240)  # Increased timeout for large exercises

        if result.get('success') and result.get('text'):
            logger.info("[EXERCISES_ASYNC] Successfully generated exercises via asynchronous function")
            exercises = result.get('text', '')
            exercises = format_to_markdown_v2(exercises)
            exercises = clean_response(exercises)
            exercises = fix_formatting_issues(exercises)  # Fix formatting issues
            exercises = clean_obvious_asterisks(exercises)  # Remove lonely asterisks

            # Additional cleaning of HTML tags that AI might have generated
            exercises = re.sub(r'<i>\s*#\s*<b>(.*?)</b>\s*</i>', r'**\1**', exercises)
            exercises = re.sub(r'<i>(.*?)</i>', r'*\1*', exercises)
            exercises = re.sub(r'<b>(.*?)</b>', r'**\1**', exercises)

            # Moderation
            try:
                moderation_data = {
                    'text': exercises,
                    'conversationType': 'assistant_response'
                }
                moderation_result = await smart_function_call_async_polling('bot-moderation', moderation_data, api_keys,
                                                                            timeout=30)

                if moderation_result.get('success') and moderation_result.get('moderation'):
                    moderation = moderation_result['moderation']
                    if not moderation.get('safe', True):
                        logger.warning(f"Generated exercises did not pass moderation: {moderation.get('reason')}")
                        return f"❌ Generated content does not meet safety standards.\nReason: {moderation.get('categories', ['unknown'])}\n\nPlease try changing the exercise parameters."
            except Exception as mod_error:
                logger.warning(f"Moderation error (skipping): {mod_error}")

            return exercises
        else:
            raise Exception("Asynchronous function did not return result")

    except Exception as async_error:
        logger.error(f"[EXERCISES_ASYNC] Asynchronous function failed: {async_error}")

    # Stage 2: Fallback to synchronous function
    try:
        logger.info("[EXERCISES] Fallback: trying synchronous function bot-exercises")
        # Don't show user technical switching details

        result = await smart_function_call('bot-exercises', data, api_keys, timeout=120)

        if result.get('success') and result.get('text'):
            logger.info("[EXERCISES] Synchronous function executed successfully")
            exercises = result.get('text', '')
            exercises = format_to_markdown_v2(exercises)
            exercises = clean_response(exercises)
            exercises = fix_formatting_issues(exercises)  # Fix formatting issues
            exercises = clean_obvious_asterisks(exercises)  # Remove lonely asterisks

            # Additional cleaning of HTML tags that AI might have generated
            exercises = re.sub(r'<i>\s*#\s*<b>(.*?)</b>\s*</i>', r'**\1**', exercises)
            exercises = re.sub(r'<i>(.*?)</i>', r'*\1*', exercises)
            exercises = re.sub(r'<b>(.*?)</b>', r'**\1**', exercises)

            # Moderation
            try:
                moderation_data = {
                    'text': exercises[:1000],  # First 1000 characters for moderation
                    'user_id': chat_id
                }
                moderation = await smart_function_call('bot-moderation', moderation_data, api_keys, timeout=30)
                if moderation.get('flagged'):
                    logger.warning(f"Content blocked by moderation: {moderation}")
                    return f"❌ Generated content does not meet safety standards.\nReason: {moderation.get('categories', ['unknown'])}\n\nPlease try changing the exercise parameters."
            except Exception as mod_error:
                logger.warning(f"Moderation error (skipping): {mod_error}")

            return exercises

    except Exception as sync_error:
        logger.error(f"[EXERCISES] Synchronous function failed: {sync_error}")

    # Stage 3: Fallback to infrastructure gateway
    try:
        logger.info("[EXERCISES] Fallback: trying via infrastructure gateway")
        # Don't show user technical switching details

        result = await smart_function_call_with_outline('bot-exercises', data, api_keys, timeout=120)

        if result.get('success') and result.get('text'):
            logger.info("[EXERCISES] Infrastructure gateway executed successfully")
            exercises = result.get('text', '')
            exercises = format_to_markdown_v2(exercises)
            exercises = clean_response(exercises)
            exercises = fix_formatting_issues(exercises)  # Fix formatting issues
            exercises = clean_obvious_asterisks(exercises)  # Remove lonely asterisks

            # Additional cleaning of HTML tags that AI might have generated
            exercises = re.sub(r'<i>\s*#\s*<b>(.*?)</b>\s*</i>', r'**\1**', exercises)
            exercises = re.sub(r'<i>(.*?)</i>', r'*\1*', exercises)
            exercises = re.sub(r'<b>(.*?)</b>', r'**\1**', exercises)

            # Moderation
            try:
                moderation_data = {
                    'text': exercises[:1000],  # First 1000 characters for moderation
                    'user_id': chat_id
                }
                moderation = await smart_function_call_with_outline('bot-moderation', moderation_data, api_keys,
                                                                    timeout=30)
                if moderation.get('flagged'):
                    logger.warning(f"Content blocked by moderation: {moderation}")
                    return f"❌ Generated content does not meet safety standards.\nReason: {moderation.get('categories', ['unknown'])}\n\nPlease try changing the exercise parameters."
            except Exception as mod_error:
                logger.warning(f"Moderation error (skipping): {mod_error}")

            return exercises

    except Exception as outline_error:
        logger.error(f"[EXERCISES] Infrastructure gateway failed: {outline_error}")

    # If all methods failed
    raise Exception("All exercise generation methods failed")

async def generate_game_async_with_fallback(user_data, bot, chat_id, status_message):
    """
    Asynchronous game generation with fallback logic:
    1. Try asynchronous function (bot-games-async)
    2. Fallback to synchronous function (bot-games)
    3. Fallback to direct worker call
    """
    # ATOMIC CHECK AND RECORD LIMITS
    user_id = user_data.get('user_id')
    if user_id:
        success, error_msg = check_and_record_generation_atomic(user_id=user_id, content_type="generation")
        if not success:
            logger.warning(f"[GAMES_ASYNC] Limit exceeded for user {user_id}: {error_msg}")
            raise Exception(f"Limit exceeded: {error_msg}")
        logger.info(f"[GAMES_ASYNC] Limits atomically checked and recorded for user {user_id}")
    # Get API keys
    api_keys = get_api_keys()

    # Set default values for games if they are missing
    if 'topic' not in user_data:
        user_data['topic'] = 'general topic'
    if 'grammar' not in user_data:
        user_data['grammar'] = 'general grammar'
    if 'vocabulary' not in user_data:
        user_data['vocabulary'] = 'general vocabulary'
    if 'previous_lesson' not in user_data:
        user_data['previous_lesson'] = 'not specified'
    if 'individual_group' not in user_data:
        user_data['individual_group'] = 'group'
    if 'online_offline' not in user_data:
        user_data['online_offline'] = 'online'
    if 'age' not in user_data:
        user_data['age'] = 'not specified'
    if 'student_level' not in user_data:
        user_data['student_level'] = 'not specified'
    if 'game_type' not in user_data:
        user_data['game_type'] = 'language game'

    skill = user_data.get('skill', 'not specified')
    exam = user_data.get('exam', 'not specified')
    style = user_data.get('style', 'neutral')
    duration = user_data.get('game_duration', '5-30 minutes')

    # Add debug information to check data
    logger.info(f"[GAMES_GENERATION] Generate game with data:")
    logger.info(f"[GAMES_GENERATION] Language: '{user_data.get('language', 'not specified')}'")
    logger.info(f"[GAMES_GENERATION] Age group: '{user_data.get('age', 'not specified')}'")
    logger.info(f"[GAMES_GENERATION] Student level: '{user_data.get('student_level', 'not specified')}'")
    logger.info(f"[GAMES_GENERATION] Topic: '{user_data.get('topic', 'not specified')}'")
    logger.info(f"[GAMES_GENERATION] Grammar: '{user_data.get('grammar', 'not specified')}'")
    logger.info(f"[GAMES_GENERATION] Vocabulary: '{user_data.get('vocabulary', 'not specified')}'")
    logger.info(f"[GAMES_GENERATION] Game type: '{user_data.get('game_type', 'not specified')}'")
    logger.info(f"[GAMES_GENERATION] Format: '{user_data.get('individual_group', 'not specified')} {user_data.get('online_offline', 'not specified')}'")
    logger.info(f"[GAMES_GENERATION] Duration: '{duration}'")
    logger.info(f"[GAMES_GENERATION] Skill: '{skill}'")
    logger.info(f"[GAMES_GENERATION] Exam: '{exam}'")
    logger.info(f"[GAMES_GENERATION] Style: '{style}'")

    # Create prompt
    prompt = f"""You are a creative {user_data['language']} language methodologist. Create an engaging educational game that makes language learning interesting and effective.

GAME PARAMETERS:
• Language: {user_data['language']}
• Age group: {user_data.get('age', 'not specified')}
• Student level: {user_data.get('student_level', 'not specified')}
• Topic: {user_data.get('topic', 'general topic')}
• Grammar focus: {user_data['grammar']}
• Lexical material: {user_data['vocabulary']}
• Game type: {user_data['game_type']}
• Format: {user_data.get('individual_group', 'not specified')} {user_data.get('online_offline', 'not specified')} game
• Duration: {duration} minutes
• Developed skill: {skill}
• Preparation goal: {exam}
• Style: {style}

GAME REQUIREMENTS:

1. GAME STRUCTURE:
   - Title and brief description
   - Game objective (what we study/practice)
   - Number of participants and roles
   - Required materials
   - Detailed game rules
   - Step-by-step conduct instructions

2. CONTENT:
   - Use specific vocabulary from "{user_data['vocabulary']}"
   - Practice grammar "{user_data['grammar']}" in game form
   - Integrate the topic "{user_data.get('topic', 'general topic')}" into the game scenario
   - Match the duration of {duration} minutes

3. GAME ELEMENTS:
   - Clear rules and win conditions
   - Scoring system (if applicable)
   - Examples of game situations and dialogues
   - Options for increasing/decreasing difficulty
   - Teacher's role in the game

4. PRACTICAL VALUE:
   - Specific language skills that the game develops
   - Examples of phrases and expressions for use
   - Participant evaluation criteria
   - Summarizing and reflection

5. EXAM PREPARATION (if preparation goal: {exam}):
   - Practicing specific exam skills for {exam}
   - Evaluation criteria according to exam standards:
     * Fluency & Coherence (speech fluency and coherence)
     * Pronunciation (pronunciation and intonation)
     * Grammar & Accuracy (grammatical accuracy)
     * Vocabulary & Lexical Resource (vocabulary)
   - Specific requirements for {exam}:
     * IELTS: Part 1 (personal questions), Part 2 (2-minute monologue), Part 3 (discussion)
     * TOEFL: Independent/Integrated tasks, 15-30 sec preparation, 45-60 sec response
     * Cambridge: Interactive communication, collaborative tasks, long turn
     * OGE/EGE: Monologue, dialogue inquiry, thematic blocks
   - Typical exam tasks in game form
   - Time management practice (exact exam time frames)
   - Reducing exam stress through games
   - Simulating exam conditions in game format

6. RESPONSE FORMAT:
   - Structured description
   - Ready-to-use materials
   - Alternative implementation options
   - Tips for teachers
   - Exam evaluation criteria (if applicable)

Create a ready-to-use game with detailed instructions.
DO NOT use tables in the response, as Telegram does not support table formatting. Use lists, paragraphs, and other text formats."""

    data = {
        'prompt': prompt,
        'temperature': 0.7,
        'maxTokens': 10000  # Increased for full games
    }

    # Use asynchronous function with polling
    try:
        logger.info("[GAMES_ASYNC] Launching asynchronous function bot-games-async")
        await bot.edit_message_text(
            chat_id=chat_id,
            message_id=status_message.message_id,
            text="✨ Creating a magical game..."
        )

        result = await smart_function_call_async_polling('bot-games-async', data, api_keys, timeout=180)  # Increased timeout for large games

        if result.get('success') and result.get('text'):
            logger.info("[GAMES_ASYNC] Successfully generated game through asynchronous function")
            game = result.get('text', '')
            game = format_to_markdown_v2(game)
            game = clean_response(game)
            game = fix_formatting_issues(game)  # Fixing formatting issues
            game = clean_obvious_asterisks(game)  # Removing lone asterisks

            # Additional cleaning of HTML tags that AI might have generated
            game = re.sub(r'<i>\s*#\s*<b>(.*?)</b>\s*</i>', r'**\1**', game)
            game = re.sub(r'<i>(.*?)</i>', r'*\1*', game)
            game = re.sub(r'<b>(.*?)</b>', r'**\1**', game)

            # Moderation
            try:
                moderation_data = {
                    'text': game,
                    'conversationType': 'assistant_response'
                }
                moderation_result = await smart_function_call_async_polling('bot-moderation', moderation_data, api_keys, timeout=30)

                if moderation_result.get('success') and moderation_result.get('moderation'):
                    moderation = moderation_result['moderation']
                    if not moderation.get('safe', True):
                        logger.warning(f"Generated game did not pass moderation: {moderation.get('reason')}")
                        return f"❌ Generated content does not meet safety standards.\nReason: {moderation.get('categories', ['unknown'])}\n\nPlease try changing the game parameters."
            except Exception as mod_error:
                logger.warning(f"Moderation error (skipping): {mod_error}")

            return game
        else:
            raise Exception("Asynchronous function did not return a result")

    except Exception as async_error:
        logger.error(f"[GAMES_ASYNC] Asynchronous function failed: {async_error}")

    # Stage 2: Fallback to synchronous function
    try:
        logger.info("[GAMES] Fallback: trying synchronous function bot-games")
        # Don't show technical switching details to the user

        result = await smart_function_call('bot-games', data, api_keys, timeout=120)

        if result.get('success') and result.get('text'):
            logger.info("[GAMES] Synchronous function executed successfully")
            game = result.get('text', '')
            game = format_to_markdown_v2(game)
            game = clean_response(game)
            game = fix_formatting_issues(game)  # Fixing formatting issues
            game = clean_obvious_asterisks(game)  # Removing lone asterisks

            # Additional cleaning of HTML tags that AI might have generated
            game = re.sub(r'<i>\s*#\s*<b>(.*?)</b>\s*</i>', r'**\1**', game)
            game = re.sub(r'<i>(.*?)</i>', r'*\1*', game)
            game = re.sub(r'<b>(.*?)</b>', r'**\1**', game)

            # Moderation
            try:
                moderation_data = {
                    'text': game[:1000],  # First 1000 characters for moderation
                    'user_id': chat_id
                }
                moderation = await smart_function_call('bot-moderation', moderation_data, api_keys, timeout=30)
                if moderation.get('flagged'):
                    logger.warning(f"Content blocked by moderation: {moderation}")
                    return f"❌ Generated content does not meet safety standards.\nReason: {moderation.get('categories', ['unknown'])}\n\nPlease try changing the game parameters."
            except Exception as mod_error:
                logger.warning(f"Moderation error (skipping): {mod_error}")

            return game

    except Exception as sync_error:
        logger.error(f"[GAMES] Synchronous function failed: {sync_error}")

    # Stage 3: Fallback to infrastructure gateway
    try:
        logger.info("[GAMES] Fallback: trying through infrastructure gateway")
        # Don't show technical switching details to the user

        result = await smart_function_call_with_outline('bot-games', data, api_keys, timeout=120)

        if result.get('success') and result.get('text'):
            logger.info("[GAMES] Infrastructure gateway completed successfully")
            game = result.get('text', '')
            game = format_to_markdown_v2(game)
            game = clean_response(game)
            game = fix_formatting_issues(game)  # Fixing formatting issues
            game = clean_obvious_asterisks(game)  # Removing lone asterisks

            # Additional cleaning of HTML tags that AI might have generated
            game = re.sub(r'<i>\s*#\s*<b>(.*?)</b>\s*</i>', r'**\1**', game)
            game = re.sub(r'<i>(.*?)</i>', r'*\1*', game)
            game = re.sub(r'<b>(.*?)</b>', r'**\1**', game)

            # Moderation
            try:
                moderation_data = {
                    'text': game[:1000],  # First 1000 characters for moderation
                    'user_id': chat_id
                }
                moderation = await smart_function_call_with_outline('bot-moderation', moderation_data, api_keys, timeout=30)
                if moderation.get('flagged'):
                    logger.warning(f"Content blocked by moderation: {moderation}")
                    return f"❌ Generated content does not meet safety standards.\nReason: {moderation.get('categories', ['unknown'])}\n\nPlease try changing the game parameters."
            except Exception as mod_error:
                logger.warning(f"Moderation error (skipping): {mod_error}")

            return game

    except Exception as outline_error:
        logger.error(f"[GAMES] Infrastructure gateway failed: {outline_error}")

    # If all methods failed
    raise Exception("All game generation methods failed")

def get_api_keys_for_generation() -> dict:
    """Helper to get keys from various sources"""
    from services.llm_services import gemini_handler
    keys = gemini_handler.get_current_api_key()
    return {
        'gemini': keys,
        'groq': os.getenv('GROQ_API_KEY')
    }

@db_operation()
def check_and_record_generation_atomic(session, user_id: int, content_type: str) -> tuple[bool, str]:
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
        if user_id in ADMIN_IDS:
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
            subscription_info = get_user_subscription_info(user)
            if not subscription_info['active']:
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
        security_logger.log_security_event("GENERATION_RECORDED_ATOMIC", user_id,
                                         {"content_type": content_type, "free_generation_used": free_generation_used, "bonus_used": bonus_used, "count_after": count + 1, "limit": limit}, "INFO")
        
        usage_type = "free" if free_generation_used else ("bonus" if bonus_used else "regular")
        logger.info(f"Atomically recorded {content_type} usage for user {user_id}, type: {usage_type}, limit: {count + 1}/{limit}")
        return True, ""
        
    except Exception as e:
        logger.error(f"Error in atomic check and generation recording: {e}")
        raise

@db_operation()
def use_referral_bonus_safe(session, user_id: int, bonus_type: str) -> bool:
    """Safe usage of referral bonus"""
    try:
        # Bonuses are valid for 30 days from creation
        thirty_days_ago = datetime.now(timezone.utc) - timedelta(days=30)

        bonus = session.query(ReferralBonus).filter(
            ReferralBonus.user_id == user_id,
            ReferralBonus.bonus_type == bonus_type,
            ReferralBonus.used_count < ReferralBonus.amount,
            ReferralBonus.created_at >= thirty_days_ago
        ).first()

        if bonus:
            bonus.used_count += 1
            logger.info(f"Used referral bonus: user {user_id}, type {bonus_type}")
            return True

        return False
    except Exception as e:
        logger.error(f"Error using referral bonus: {e}")
        return False

@db_operation()
def add_referral_bonus_safe(session, user_id: int, bonus_type: str, amount: int, reason: str, referral_user_id: int):
    """Safe addition of referral bonus"""
    try:
        bonus = ReferralBonus(
            user_id=user_id,
            bonus_type=bonus_type,
            amount=amount,
            reason=reason,
            referral_user_id=referral_user_id
        )
        session.add(bonus)
        logger.info(f"Added referral bonus: user {user_id}, type {bonus_type}, amount {amount}")
        return True
    except Exception as e:
        logger.error(f"Error adding referral bonus: {e}")
        raise

def add_referral_bonus(user_id: int, bonus_type: str, amount: int, reason: str, referral_user_id: int):
    """DEPRECATED: Use add_referral_bonus_safe instead of this function"""
    try:
        # Use the new safe function
        return add_referral_bonus_safe(
            user_id=user_id,
            bonus_type=bonus_type,
            amount=amount,
            reason=reason,
            referral_user_id=referral_user_id
        )
    except Exception as e:
        logger.error(f"Error in add_referral_bonus for user {user_id}: {e}")
        # Fallback to the old method if the new one doesn't work
        session = Session()
        try:
            bonus = ReferralBonus(
                user_id=user_id,
                bonus_type=bonus_type,
                amount=amount,
                reason=reason,
                referral_user_id=referral_user_id
            )
            session.add(bonus)
            session.commit()
            logger.info(f"Added referral bonus: user {user_id}, type {bonus_type}, amount {amount}")
        except Exception as fallback_error:
            session.rollback()
            logger.error(f"Error adding referral bonus (fallback): {fallback_error}")
            raise
        finally:
            session.close()

def check_admin_gift_conflicts(user: User) -> dict:
    """
    Checks for conflicts when trying to provide a gift subscription

    Returns:
        dict: {
            'can_grant': bool,
            'reason': str,
            'current_subscription': dict
        }
    """
    subscription_info = get_user_subscription_info(user)

    if subscription_info['type'] == 'demo' and subscription_info['active']:
        return {
            'can_grant': True,
            'reason': f"Will replace current demo access {subscription_info['tariff'].title()} until {subscription_info['expires_at'].strftime('%d.%m.%Y')}",
            'current_subscription': subscription_info
        }

    if subscription_info['type'] == 'admin_gift' and subscription_info['active']:
        return {
            'can_grant': True,  # Can replace one gift with another
            'reason': f"Will replace current gift {subscription_info['tariff'].title()} until {subscription_info['expires_at'].strftime('%d.%m.%Y')}",
            'current_subscription': subscription_info
        }

    return {
        'can_grant': True,
        'reason': "Can provide gift subscription",
        'current_subscription': subscription_info
    }

def grant_admin_gift_subscription(user_id: int, tariff: str, duration_months: int, admin_id: int, reason: str = None, session=None) -> bool:
    """
    Provides a gift subscription from an administrator

    Args:
        user_id: User ID in the database (not telegram_id!)
        tariff: Tariff ('basic', 'standard', 'premium')
        duration_months: Duration in months (1, 2, 3)
        admin_id: Administrator's Telegram ID
        reason: Reason for providing the gift
        session: Existing DB session (optional)

    Returns:
        bool: True if successfully provided
    """
    should_close_session = session is None
    if session is None:
        session = Session()

    try:
        # Get the user
        user = session.query(User).filter(User.id == user_id).first()
        if not user:
            logger.error(f"User with ID {user_id} not found")
            return False

        subscription_info = get_user_subscription_info(user)
        if subscription_info['type'] == 'demo' and subscription_info['active']:
            logger.info(f"User {user.telegram_id} already has demo access, granting gift will override it")

        # Set the gift subscription
        current_time = datetime.utcnow()
        expires_at = current_time + timedelta(days=30 * duration_months)  # 30 days per month

        user.subscription_type = 'admin_gift'
        user.subscription_priority = 80
        user.tariff = tariff
        user.admin_gift_expires_at = expires_at
        user.admin_gift_granted_by = admin_id
        user.admin_gift_reason = reason or f"Gift from administrator for {duration_months} months"
        user.admin_gift_granted_at = current_time

        # Clear old payment data if this is a gift
        user.payment_status = None
        user.subscription_expires_at = None
        user.prodamus_subscription_id = None
        user.prodamus_subscription_status = None

        session.commit()

        logger.info(f"Gift subscription {tariff} for {duration_months} months provided to user {user.telegram_id}")
        return True

    except Exception as e:
        logger.error(f"Error providing gift subscription: {e}")
        session.rollback()
        return False
    finally:
        if should_close_session:
            session.close()

async def process_referral_code(update: Update, context: 'ContextTypes.DEFAULT_TYPE', invite_code: str):
    """
    Processes referral code received via start parameter link
    Validates invite code, creates invitation record, and awards bonuses
    """
    user = update.effective_user
    logger.info(f"User {user.id} is trying to activate referral code: {invite_code}")
    session = Session()

    try:
        db_user = await get_or_create_user(session, user)

        if db_user.unsubscribed_at:
            await update.message.reply_text(
                "You have already unsubscribed from the channel previously. Now you can only get access to the bot by purchasing it."
            )
            return

        # Find the inviter by invite code
        inviter = session.query(User).filter(User.invite_code == invite_code).first()
        logger.info(f"Found inviter: {inviter.id if inviter else None}")

        if not inviter or inviter.id == db_user.id:
            logger.info(f"Invalid referral code for user {user.id}")
            await update.message.reply_text(
                "🔗 Invalid referral link.\n\n"
                "Perhaps the link has expired or was entered incorrectly."
            )
            return

        # Check if invite code has expired (valid for 7 days)
        if datetime.utcnow() - inviter.invite_code_generated_at > timedelta(days=7):
            logger.info(f"Code expired for user {user.id}")
            await update.message.reply_text(
                "🕐 Referral link has expired.\n\n"
                "Links are valid for 7 days. Ask your friend to generate a new one."
            )
            return

        # FRAUD PROTECTION: Check if user has already used code from this inviter
        existing_invite = session.query(Invite).filter(
            Invite.invited_user_id == db_user.id,
            Invite.inviter_id == inviter.id
        ).first()

        if existing_invite:
            logger.info(f"User {user.id} has already used referral code from user {inviter.id}")
            await update.message.reply_text(
                "🚫 You have already used a referral link from this user."
            )
            return

        # FRAUD PROTECTION: Check if user has already used codes from other users
        any_existing_invite = session.query(Invite).filter(
            Invite.invited_user_id == db_user.id
        ).first()

        if any_existing_invite:
            logger.info(f"User {user.id} has already used a referral code before")
            await update.message.reply_text(
                "🚫 You have already used a referral link before.\n\n"
                "Each user can only be invited once."
            )
            return

        # Create invitation record with status "pending" (changes to "subscribed" after channel subscription)
        new_invite = Invite(inviter_id=inviter.id, invited_user_id=db_user.id, invite_code=invite_code)
        session.add(new_invite)
        session.commit()

        logger.info(f"Invitation created: {inviter.id} -> {db_user.id}")

        # Notify inviter about new invitation (pending subscription)
        await send_message_safe(
            context.bot,
            inviter.telegram_id,
            f"👤 New invitation: Someone clicked your referral link!\n"
            f"⏳ Waiting for subscription confirmation...\n"
            f"🎉 You'll get bonuses when they subscribe to our channels."
        )

        # Guide invited user to subscription
        await update.message.reply_text(
            "👋 Welcome! You were invited via referral link.\n\n"
            "To activate your bonuses:\n"
            "1. Subscribe to our channels\n"
            "2. Click \"Check subscription\" in the menu\n\n"
            "🎁 You'll get 10 text generations + 3 images!"
        )

    except Exception as e:
        logger.error(f"Error processing referral code {invite_code}: {e}")
        await update.message.reply_text(
            "❌ An error occurred while processing the referral link.\n\n"
            "Please try again later or contact support."
        )

    finally:
        session.close()


# ===== GENERATION AND IMAGE LIMIT CONSTANTS =====
# These constants define the limits for different subscription tiers
BASIC_GENERATIONS = 8
STANDARD_GENERATIONS = 16
PREMIUM_GENERATIONS = 25

BASIC_IMAGES = 4
STANDARD_IMAGES = 8
PREMIUM_IMAGES = 15

# Initial free generations system
INITIAL_FREE_GENERATIONS = 3  # Number of free generations for new users (any type)


# ===== GENERATION AND IMAGE LIMIT FUNCTIONS =====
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
    bonus_limit = get_referral_bonus_limit(user, 'image')
    
    # Free generations (used first)
    free_generations = get_initial_free_generations_remaining(user)

    return base_limit + bonus_limit + free_generations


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


def use_referral_bonus(user_id: int, bonus_type: str) -> bool:
    """
    Uses one referral bonus for the specified type
    
    Args:
        user_id: Telegram ID of the user
        bonus_type: Type of bonus ('generation' or 'image')
        
    Returns:
        bool: True if bonus was successfully used
    """
    try:
        session = Session()
        user = session.query(User).filter(User.telegram_id == user_id).first()
        
        if not user:
            logger.error(f"User not found: {user_id}")
            return False
            
        if bonus_type == 'generation':
            if user.referral_bonus_generations is None:
                user.referral_bonus_generations = 0
            if user.referral_bonus_generations <= 0:
                logger.info(f"No generation referral bonuses left for user {user_id}")
                return False
            user.referral_bonus_generations -= 1
        elif bonus_type == 'image':
            if user.referral_bonus_images is None:
                user.referral_bonus_images = 0
            if user.referral_bonus_images <= 0:
                logger.info(f"No image referral bonuses left for user {user_id}")
                return False
            user.referral_bonus_images -= 1
        else:
            logger.error(f"Invalid bonus type: {bonus_type}")
            return False
            
        session.commit()
        logger.info(f"Used referral bonus for user {user_id}: {bonus_type}")
        return True
        
    except Exception as e:
        logger.error(f"Error in use_referral_bonus for user {user_id}: {e}")
        return False
    finally:
        session.close()
