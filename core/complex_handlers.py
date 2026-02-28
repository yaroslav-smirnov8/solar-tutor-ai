"""
CORE Module - Phase 4: Complex Generation Handlers
Comprehensive callback handlers for lesson plans, exercises, games, and images.
Source: 0898.py (Logic and naming 100% preserved)
"""

import asyncio
import logging
import os
import re
import traceback
from datetime import datetime, timezone
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.constants import ChatType
from telegram.ext import ContextTypes, ConversationHandler

from config.settings import (
    ADMIN_IDS, CHANNEL_ID, CHANNEL_ID_2,
    BASIC_GENERATIONS, STANDARD_GENERATIONS, PREMIUM_GENERATIONS,
    BASIC_IMAGES, STANDARD_IMAGES, PREMIUM_IMAGES
)
from models import Session, User, Generation, Image
from core.keyboards import (
    main_menu_keyboard, get_skip_keyboard,
    age_keyboard, student_level_keyboard, language_keyboard,
    individual_group_keyboard, online_offline_keyboard,
    exercise_type_keyboard, exercise_difficulty_keyboard, exercise_focus_keyboard,
    game_type_keyboard, game_focus_keyboard, lesson_focus_keyboard
)
from core.commands import start
from services.llm_providers import cloudflare_sdxl_handler
from services.llm_services import call_netlify_function, get_api_keys

# Modular imports
from utils.helpers import (
    validate_callback_data,
    get_remaining_limits,
    get_user_subscription_info,
    check_user_limits,
    check_subscription_expiry,
    clean_image_prompt,
    check_content_safety,
    generate_lesson_plan_async_with_fallback,
    generate_exercises_async_with_fallback,
    generate_game_async_with_fallback,
    send_long_message,
    check_and_record_generation_atomic,
    safe_edit_message_text
)
from security.security_logger import centralized_security_logger as security_logger
from utils.decorators import safe_external_api_call, safe_telegram_operation, limit_message_length, debounce, rate_limit
from utils.decorators_extra import advanced_security_check, enhanced_rate_limit, security_audit_log

# Admin imports
from handlers.admin_stats import admin_stats_callback, admin_hourly_report_callback, admin_daily_report_callback, admin_payment_stats_callback
from handlers.admin_management import admin_menu_callback, admin_edit_messages_callback, delete_message_callback, confirm_delete_message_callback
from handlers.admin_access import admin_activate_access_callback, gift_by_username_callback, gift_by_telegram_id_callback
from handlers.admin_search import admin_search_by_username_callback, admin_search_by_id_callback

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


async def conversation_timeout(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Conversation timeout handler."""
    context.user_data.clear()
    user_id = update.effective_user.id if update.effective_user else None
    if user_id:
        await context.bot.send_message(
            chat_id=user_id,
            text="The waiting time has expired. Please start over by selecting an action in the main menu."
        )
    return ConversationHandler.END

# Conversation state constants (Matching 0898.py)
LANGUAGE = 'LANGUAGE'
AGE = 'AGE'
STUDENT_LEVEL = 'STUDENT_LEVEL'
TOPIC = 'TOPIC'
GRAMMAR = 'GRAMMAR'
VOCABULARY = 'VOCABULARY'
PREVIOUS_LESSON = 'PREVIOUS_LESSON'
INDIVIDUAL_GROUP = 'INDIVIDUAL_GROUP'
ONLINE_OFFLINE = 'ONLINE_OFFLINE'
EXERCISE_TYPE = 'EXERCISE_TYPE'
EXERCISE_DIFFICULTY = 'EXERCISE_DIFFICULTY'
EXERCISE_QUANTITY = 'EXERCISE_QUANTITY'
EXERCISE_FOCUS = 'EXERCISE_FOCUS'
GAME_TYPE = 'GAME_TYPE'
GAME_DURATION = 'GAME_DURATION'
GAME_FOCUS = 'GAME_FOCUS'
LESSON_FOCUS = 'LESSON_FOCUS'
SKILL = 'SKILL'
EXAM = 'EXAM'
STYLE = 'STYLE'
IMAGE_GENERATION = 'IMAGE_GENERATION'



@rate_limit(max_calls=15, time_frame=60)
@debounce(wait=1)
async def student_level_callback(update: Update, context):
    """
    Handles student level selection and proceeds to the next stage
    depending on the generation type (lesson plan, exercises, games)
    """
    query = update.callback_query
    context.user_data['user_id'] = query.from_user.id
    await query.answer()

    current_state = context.user_data.get('conversation_state')
    if current_state != STUDENT_LEVEL:
        logger.warning(f"Unexpected state in student_level_callback: {current_state}")
        await safe_edit_message_text(query, "Something went wrong. Try pressing /start to return to the main menu.")
        return ConversationHandler.END

    # Save the selected level
    context.user_data['student_level'] = query.data
    action = context.user_data.get('action')

    try:
        if action == 'lesson_plan':
            # For lesson plans, proceed to lesson focus selection
            await safe_edit_message_text(query, "Select lesson focus:", reply_markup=lesson_focus_keyboard())
            context.user_data['conversation_state'] = LESSON_FOCUS
            print(f"State updated to: {LESSON_FOCUS}")
            return LESSON_FOCUS
        elif action == 'exercises':
            # For exercises, proceed to topic entry (same as for lesson plans)
            await safe_edit_message_text(query, "📝 Enter exercise topic:\n\n💡 <b>What to write:</b>\n• One specific topic\n• DO NOT write long descriptions\n• DO NOT list multiple topics\n\n✅ <b>Good examples:</b> \"Present Simple\", \"Animals\", \"Shopping\"\n❌ <b>Bad examples:</b> \"Animals, Legal contracts\", \"children's toys and taxes\"\n💡 Do not mix different difficulty levels and styles")
            context.user_data['conversation_state'] = TOPIC
            print(f"State updated to: {TOPIC}")
            return TOPIC
        elif action == 'games':
            # For games, proceed to topic entry (same as for lesson plans and exercises)
            await safe_edit_message_text(query, "🎮 Enter game topic:\n\n💡 <b>What to write:</b>\n• One specific topic\n• DO NOT write long descriptions\n• DO NOT list multiple topics\n\n✅ <b>Good examples:</b> \"Animals\", \"Colors\", \"Weather\"\n❌ <b>Bad examples:</b> \"Animals, Colors\", \"studying animals\"")
            context.user_data['conversation_state'] = TOPIC
            print(f"State updated to: {TOPIC}")
            return TOPIC
        else:
            logger.error(f"Unexpected action in student_level_callback: {action}")
            await safe_edit_message_text(query, "❌ Something went wrong\n\n🔄 Try:\n• Press /start to return to menu\n• Check internet connection\n• Try again in a minute")
            return ConversationHandler.END
    except Exception as e:
        logger.error(f"Error in student_level_callback: {e}")
        await query.message.reply_text("❌ Something went wrong\n\n🔄 Try:\n• Press /start to return to menu\n• Check internet connection\n• Try again in a minute")
        return ConversationHandler.END


@safe_external_api_call(retry_attempts=2, timeout_retry=True)
@safe_telegram_operation(retry_attempts=2, suppress_forbidden=True)
@advanced_security_check(max_burst=3, max_sustained=10, check_patterns=True)
@enhanced_rate_limit(max_calls=10, time_frame=60, strict_mode=True)
@security_audit_log("IMAGE_GENERATION", include_content=True)
@limit_message_length(max_length=500)
async def generate_image(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    logger.info(f"IMAGE_GEN: Starting image generation for user {user_id}")

    # Get user for atomic limit checking
    session = Session()
    try:
        user = session.query(User).filter(User.telegram_id == user_id).first()
        if not user:
            await update.message.reply_text("User not found. Please start with /start command.")
            return ConversationHandler.END
    finally:
        session.close()

    # Atomic limit check and recording (DO NOT record here, only check access)
    # Only check access, recording will be done later after successful generation
    if user_id not in ADMIN_IDS:
        logger.info(f"IMAGE_GEN: Checking limits for user {user_id}")
        # Check access for unsubscribed users
        if user.unsubscribed_at:
            subscription_info = get_user_subscription_info(user)
            if not subscription_info['active']:
                logger.warning(f"IMAGE_GEN: User {user_id} has unsubscribed and does not have an active subscription")
                await update.message.reply_text(
                    "You have already unsubscribed from the channel. You can now access the bot only by purchasing it."
                )
                context.user_data.clear()
                return ConversationHandler.END
        
        # Check limits without recording
        if not check_user_limits(user, "image"):
            logger.warning(f"IMAGE_GEN: User {user_id} has reached image generation limit")
            await update.message.reply_text(
                "You have reached the limit for image generations today. Please try again tomorrow or upgrade your plan."
            )
            context.user_data.clear()
            return ConversationHandler.END

    current_state = context.user_data.get('conversation_state')
    if current_state != IMAGE_GENERATION:
        logger.warning(f"IMAGE_GEN: Unexpected state in generate_image: {current_state}")
        await update.message.reply_text("Something went wrong. Try pressing /start to return to the main menu.")
        return ConversationHandler.END

    prompt = clean_image_prompt(update.message.text, user_id)
    logger.info(f"IMAGE_GEN: Prompt for generation: '{prompt}'")

    # Check prompt safety via Llama Guard
    logger.info(f"IMAGE_GEN: Checking prompt safety: '{prompt[:50]}...'")
    safety_check = check_content_safety(prompt, "user_prompt", user_id)
    if not safety_check["is_safe"]:
        logger.warning(f"IMAGE_GEN: Prompt failed moderation: {safety_check['reason']}")
        await update.message.reply_text(
            f"❌ Your image generation request contains inappropriate content and cannot be processed.\n"
            f"Reason: {safety_check['category']}\n\n"
            f"Please change the image description and try again.\n\n"
            f"💡 Reminder: This is an educational bot for creating teaching materials."
        )
        context.user_data.clear()
        return ConversationHandler.END

    waiting_message = await update.message.reply_text("Please wait. Your image is being generated...")
    logger.info("IMAGE_GEN: Sent waiting message")

    try:
        # Translate prompt to English BEFORE sending
        english_prompt = cloudflare_sdxl_handler.translate_prompt_to_english(prompt)
        logger.info(f"[IMAGES] Original prompt: '{prompt}'")
        logger.info(f"[IMAGES] Translated prompt: '{english_prompt}'")

        # Use Cloudflare AI SDXL for image generation
        logger.info("[IMAGES] Using Cloudflare AI SDXL for image generation")

        # Generate image using Cloudflare SDXL
        image_path = await cloudflare_sdxl_handler.generate_image(english_prompt, width=1024, height=1024)

        if image_path:
            logger.info("[IMAGES] Deleting waiting message")
            await waiting_message.delete()

            logger.info("[IMAGES] Sending image to user")
            with open(image_path, 'rb') as image_file:
                await update.message.reply_photo(photo=image_file, caption="Here is the generated image:")

            # Atomic recording of image usage
            logger.info("[IMAGES] Atomically recording generation usage")
            try:
                success, error_msg = check_and_record_generation_atomic(user_id=user_id, content_type="image")
                if success:
                    logger.info("[IMAGES] Generation counter atomically updated")
                else:
                    logger.warning(f"[IMAGES] Failed to record usage: {error_msg}")
            except Exception as e:
                logger.error(f"[IMAGES] Error during atomic recording of image generation: {e}")

            context.user_data.clear()
            logger.info("[IMAGES] Generation completed successfully via Cloudflare SDXL")
            return ConversationHandler.END
        else:
            raise Exception("Empty image path from Cloudflare SDXL")

    except Exception as e:
        logger.error(f"IMAGE_GEN: General image generation error: {e}")
        import traceback
        logger.error(f"IMAGE_GEN: Full general error traceback: {traceback.format_exc()}")

        try:
            await waiting_message.delete()
        except Exception as delete_error:
            logger.error(f"IMAGE_GEN: Error deleting waiting message: {delete_error}")

        await update.message.reply_text(f"An error occurred during image generation: {str(e)}")
        context.user_data.clear()
        return ConversationHandler.END

    context.user_data.clear()
    logger.info("IMAGE_GEN: User data cleared")
    return ConversationHandler.END


async def my_subscription_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Shows information about the current subscription taking into account the new system"""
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

        subscription_info = get_user_subscription_info(user)

        if not subscription_info['active']:
            await query.edit_message_text(
                "Demo access is not active.",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🛒 Choose a demo plan", callback_data="buy_access")]])
            )
            return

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
            tariff_names = {
                "basic": "💎 Basic",
                "standard": "⭐ Standard",
                "premium": "🔥 Premium"
            }
            tariff_name = tariff_names.get(subscription_info['tariff'], subscription_info['tariff'].title())

            message_text += f"📋 <b>Plan:</b> {tariff_name} 🎁\n"
            message_text += f"💝 <b>Type:</b> Gift from administrator\n"

            if subscription_info['expires_at']:
                expires_date = subscription_info['expires_at'].strftime('%d.%m.%Y')
                message_text += f"📅 <b>Valid until:</b> {expires_date}\n"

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
            message_text += f"🎁 <b>Type:</b> Referral bonuses\n"
            message_text += f"📝 <b>Available:</b> {subscription_info['source']}\n"
            message_text += f"\n💡 Bonuses are used first!"

        keyboard = []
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


async def check_limits_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Shows the user their current limits and usage"""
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
                "User not found. Please start with the /start command.",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🏠 Main Menu", callback_data="main_menu")]])
            )
            return

        limits = get_remaining_limits(user)
        subscription_info = limits['subscription_info']

        message = f"📊 <b>Your limits</b>\n\n"

        if subscription_info['active']:
            tariff_names = {
                "basic": "💎 Basic",
                "standard": "⭐ Standard",
                "premium": "🔥 Premium"
            }

            if subscription_info['type'] == 'demo':
                tariff_name = tariff_names.get(subscription_info['tariff'], subscription_info['tariff'])
                message += f"<b>Demo:</b> {tariff_name} 🚀\n"
                if subscription_info['expires_at']:
                    expires_date = subscription_info['expires_at'].strftime('%d.%m.%Y')
                    message += f"<b>Valid until:</b> {expires_date}\n\n"
                else:
                    message += "\n"

            elif subscription_info['type'] == 'admin_gift':
                tariff_name = tariff_names.get(subscription_info['tariff'], subscription_info['tariff'])
                message += f"<b>Gift:</b> {tariff_name} 🎁\n"
                if subscription_info['expires_at']:
                    expires_date = subscription_info['expires_at'].strftime('%d.%m.%Y')
                    message += f"<b>Valid until:</b> {expires_date}\n\n"
                else:
                    message += "\n"

            elif subscription_info['type'] == 'referral_bonus':
                message += f"<b>Status:</b> 🎁 Referral bonuses\n\n"

        else:
            message += f"<b>Status:</b> No active subscription\n\n"

        message += f"📝 <b>Text generations:</b>\n"
        message += f"• Remaining: {limits['remaining_generations']}\n"
        message += f"• Used: {limits['used_generations']}\n"
        message += f"• Total per day: {limits['total_generations']}\n"

        limit_sources = []
        if limits['free_generations'] > 0:
            limit_sources.append(f"🆓 Free: {limits['free_generations']}")
        if limits['bonus_generation_limit'] > 0:
            limit_sources.append(f"🎁 Bonuses: {limits['bonus_generation_limit']}")
        if limits['base_generation_limit'] > 0:
            limit_sources.append(f"Tariff: {limits['base_generation_limit']}")
        
        if limit_sources:
            for i, source in enumerate(limit_sources):
                if i == len(limit_sources) - 1:
                    message += f"  └ {source}\n"
                else:
                    message += f"  ├ {source}\n"
        message += "\n"

        message += f"🖼️ <b>Image generations:</b>\n"
        message += f"• Remaining: {limits['remaining_images']}\n"
        message += f"• Used: {limits['used_images']}\n"
        message += f"• Total per day: {limits['total_images']}\n"

        image_limit_sources = []
        if limits['free_generations'] > 0:
            image_limit_sources.append(f"🆓 Free: {limits['free_generations']}")
        if limits['bonus_image_limit'] > 0:
            image_limit_sources.append(f"🎁 Bonuses: {limits['bonus_image_limit']}")
        if limits['base_image_limit'] > 0:
            image_limit_sources.append(f"Tariff: {limits['base_image_limit']}")
        
        if image_limit_sources:
            for i, source in enumerate(image_limit_sources):
                if i == len(image_limit_sources) - 1:
                    message += f"  └ {source}\n"
                else:
                    message += f"  ├ {source}\n"
        message += "\n"

        if limits['free_generations'] > 0:
            if limits['bonus_generation_limit'] > 0 or limits['bonus_image_limit'] > 0:
                message += f"💡 <b>Usage priority:</b> Free → Bonuses → Tariff\n\n"
            else:
                message += f"💡 Free generations are used first!\n\n"
        elif limits['bonus_generation_limit'] > 0 or limits['bonus_image_limit'] > 0:
            message += f"💡 Bonuses are used first!\n\n"

        message += f"🕐 Limits are updated every day at 00:00"

        keyboard = []
        if user.tariff:
            # Если есть тариф, показываем кнопку управления подпиской
            keyboard.append([InlineKeyboardButton("💳 My Subscription", callback_data="my_subscription")])
        else:
            # Если нет тарифа, показываем кнопку покупки
            keyboard.append([InlineKeyboardButton("🛒 Get Access", callback_data="buy_access")])
        keyboard.append([InlineKeyboardButton("🏠 Main Menu", callback_data="main_menu")])
        reply_markup = InlineKeyboardMarkup(keyboard)

        await query.edit_message_text(
            message,
            reply_markup=reply_markup,
            parse_mode='HTML'
        )

    except Exception as e:
        logger.error(f"Error checking limits: {e}")
        await query.edit_message_text("An error occurred while retrieving limit information.")

    finally:
        session.close()



async def buy_tariff_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return
    query = update.callback_query
    await query.answer()

    tariff = query.data.split("_")[2]  # basic, standard, premium
    user_id = query.from_user.id

    logger.info(f"Attempting to activate demo plan: user {user_id}, plan {tariff}")

    session = Session()
    try:
        user = session.query(User).filter(User.telegram_id == user_id).first()
        if not user:
            await query.edit_message_text("User not found.")
            return

        subscription_info = get_user_subscription_info(user)
        current_tariff = (subscription_info.get('tariff') or '').lower()
        requested_tariff = tariff.lower()

        if subscription_info['active'] and current_tariff == requested_tariff:
            await query.edit_message_text(
                f"Demo access is already active: {requested_tariff.title()}",
                reply_markup=InlineKeyboardMarkup([
                    [InlineKeyboardButton("📊 My Subscription", callback_data="my_subscription")],
                    [InlineKeyboardButton("🏠 Main Menu", callback_data="main_menu")]
                ])
            )
            return

        user.tariff = requested_tariff
        user.payment_status = 'demo'
        user.subscription_type = 'demo'
        user.subscription_expires_at = datetime.utcnow() + timedelta(days=365 * 10)
        session.commit()

        tariff_config = TARIFF_CONFIGS.get(requested_tariff, {})
        tariff_name = tariff_config.get('name', requested_tariff.title())

        await query.edit_message_text(
            f"Demo access activated!\n\n"
            f"Plan: {tariff_name}\n"
            f"All bot features are now available.",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("🏠 Main Menu", callback_data="main_menu")]
            ])
        )

    except Exception as e:
        logger.error(f"Error in buy_tariff_callback: {e}")
        await query.edit_message_text(
            "❌ An error occurred while processing payment. Please try again later.",
            parse_mode='HTML'
        )


async def upgrade_tariff_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Shows available plan upgrade options"""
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

        await query.edit_message_text(
            "Upgrades are not available in demo mode.\n\nChoose a different demo plan if you want to change it.",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("🛒 Choose a demo plan", callback_data="buy_access")],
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


@advanced_security_check(max_burst=5, max_sustained=10, check_patterns=True)
@enhanced_rate_limit(max_calls=5, time_frame=60, strict_mode=False)
@security_audit_log("USER_START", include_content=False)
async def main_menu_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Main menu handler - routes user to appropriate actions"""
    user_id = update.effective_user.id if update.effective_user else None
    if not user_id:
        return
    
    # Route to main menu via start command
    await start(update, context)

