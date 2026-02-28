"""
Core Telegram bot command handlers for /start, /help, /privacy, /terms, /image_guide, /gmenu, /cancel, /start_game_generation
"""

import re
import logging
import asyncio
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.constants import ChatType
from telegram.ext import ContextTypes, ConversationHandler

from config.settings import ADMIN_IDS, CHANNEL_ID, CHANNEL_ID_2, ADMIN_ID
from models import Session, User
from core.keyboards import main_menu_keyboard

# Modular imports
from utils.decorators import rate_limit, debounce, admin_only
from utils.decorators_extra import advanced_security_check, enhanced_rate_limit, security_audit_log
from utils.helpers import (
    get_or_create_user_with_flag,
    is_fully_subscribed,
    check_both_subscriptions,
    check_user_access_with_channels,
    admin_menu_keyboard,
    process_referral_code,
    generate_game_async_with_fallback,
    send_long_message,
    get_user_subscription_info
)
from security.validators import validator
from security.security_logger import centralized_security_logger as security_logger

logger = logging.getLogger(__name__)

# Constants for conversation states
AGE = 'AGE'
STUDENT_LEVEL = 'STUDENT_LEVEL'
TOPIC = 'TOPIC'
PREVIOUS_LESSON = 'PREVIOUS_LESSON'
LESSON_FOCUS = 'LESSON_FOCUS'
INDIVIDUAL_GROUP = 'INDIVIDUAL_GROUP'

@advanced_security_check(max_burst=5, max_sustained=10, check_patterns=True)
@enhanced_rate_limit(max_calls=5, time_frame=60, strict_mode=False)
@security_audit_log("USER_START", include_content=False)
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.message and update.message.chat.type != ChatType.PRIVATE:
        return

    # Validate user
    user = update.effective_user
    if not user or not validator.validate_telegram_id(user.id):
        centralized_security_logger.log_suspicious_activity(
            user.id if user else None,
            "INVALID_USER_DATA",
            {"user_data": str(user), "function": "start"}
        )
        return

    context.user_data['user_id'] = user.id
    if not update.callback_query and not update.message:
        return

    session = Session()

    try:
        if update.message and context.args and len(context.args) > 0:
            # Process referral code from start parameter
            invite_code = context.args[0]

            # Validate referral code
            if not invite_code or len(invite_code) > 50 or not re.match(r'^[a-zA-Z0-9_-]+$', invite_code):
                security_logger.log_suspicious_activity(user.id, "INVALID_REFERRAL_CODE", {"code": invite_code[:20]})
                await update.message.reply_text("Invalid referral code format.")
                return

            logger.info(f"Received referral code via start: {invite_code}")

            # Automatically process invitation code
            await process_referral_code(update, context, invite_code)
            return

        db_user, is_new_user = await get_or_create_user_with_flag(session, user)

        # Check if user is administrator
        if user.id in ADMIN_IDS:
            await context.bot.send_message(chat_id=user.id, text="Administrator menu:", reply_markup=admin_menu_keyboard())
            return

        is_fully_subscribed_user = await is_fully_subscribed(user.id, context.bot)
        if not is_fully_subscribed_user:
            sub1, sub2 = await check_both_subscriptions(user.id, context.bot)

            keyboard = []
            missing_channels = []

            if not sub1:
                keyboard.append([InlineKeyboardButton("Subscribe to first channel", url=f"https://t.me/{CHANNEL_ID[1:]}")])
                missing_channels.append(CHANNEL_ID)
            if not sub2:
                keyboard.append([InlineKeyboardButton("Subscribe to second channel", url=f"https://t.me/{CHANNEL_ID_2[1:]}")])
                missing_channels.append(CHANNEL_ID_2)

            keyboard.append([InlineKeyboardButton("Check subscription", callback_data='check_subscription')])
            reply_markup = InlineKeyboardMarkup(keyboard)

            channels_text = " and ".join(missing_channels)
            await context.bot.send_message(
                chat_id=user.id,
                text=f"Please subscribe to our channels {channels_text} to use the bot.",
                reply_markup=reply_markup,
                parse_mode='HTML'
            )
            return

        if db_user.unsubscribed_at:
            keyboard = [
                [InlineKeyboardButton("Get Access", callback_data=f"buy_access")]
            ]
            reply_markup = InlineKeyboardMarkup(keyboard)
            await context.bot.send_message(
                chat_id=user.id,
                text="You have already unsubscribed from the channel before. Now you can only get access to the bot by purchasing it.",
                reply_markup=reply_markup
            )
            return

        # Check access with mandatory channel subscription verification
        has_access, access_info = await check_user_access_with_channels(user.id, db_user, context.bot)

        if has_access:
            keyboard = [
                [InlineKeyboardButton("Lesson Plan", callback_data='lesson_plan')],
                [InlineKeyboardButton("Create Exercises", callback_data='exercises')],
                [InlineKeyboardButton("Create Games", callback_data='games')],
                [InlineKeyboardButton("Generate Image", callback_data='generate_image')],
                [InlineKeyboardButton("📊 My Limits", callback_data='check_limits')],
                [InlineKeyboardButton("🎁 Invite Friend", callback_data='get_invite_code'),
                 InlineKeyboardButton("👥 My Invitations", callback_data='check_invites')]
            ]

            # Add subscription management button for users with active subscription
            subscription_info = get_user_subscription_info(db_user)
            if subscription_info['active'] and subscription_info['type'] in ['demo', 'admin_gift', 'referral_bonus']:
                keyboard.append([InlineKeyboardButton("💳 My Subscription", callback_data='my_subscription')])

            reply_markup = InlineKeyboardMarkup(keyboard)

            await context.bot.send_message(
                chat_id=user.id,
                text=f"👋 Welcome to SolarTutor!\n\n"
                     f"🤖 *What the bot can do:*\n"
                     f"📝 Creating lesson plans on any topic\n"
                     f"📚 Generating exercises for language learning\n"
                     f"🎮 Creating educational games and activities\n"
                     f"🖼️ Generating images for lessons\n\n"
                     f"{access_info}\n\n"
                     f"Choose an action:",
                reply_markup=reply_markup,
                parse_mode='Markdown'
            )
            return ConversationHandler.END
        else:
            # User without tariff and without bonuses - show purchase menu and referral opportunities
            keyboard = [
                [InlineKeyboardButton("🛒 Get Access", callback_data="buy_access")],
                [InlineKeyboardButton("🎁 Invite Friend", callback_data='get_invite_code'),
                 InlineKeyboardButton("👥 My Invitations", callback_data='check_invites')]
            ]
            reply_markup = InlineKeyboardMarkup(keyboard)

            await context.bot.send_message(
                chat_id=user.id,
                text="👋 Welcome to SolarTutor!\n\n"
                     "🤖 *What the bot can do:*\n"
                     "📝 Creating lesson plans on any topic\n"
                     "📚 Generating exercises for language learning\n"
                     "🎮 Creating educational games and activities\n"
                     "🖼️ Generating images for lessons\n\n"
                     "🌟 *Teacher reviews:*\n"
                     "📋 [Methodically verified lesson plan](https://t.me/ai_for_teachers/1136)\n"
                     "👩‍🏫 [Detailed review from teacher](https://t.me/ai_for_teachers/1137)\n"
                     "🎯 [User reviews](https://t.me/ai_for_teachers/1158)\n"
                     "💬 [More reviews](https://t.me/ai_for_teachers/1156)\n"
                     "📺 [Broadcast with detailed breakdown of bot features from creator](https://t.me/ai_for_teachers/1155)\n\n"
                     "🎯 To start using the bot, choose one of the options:\n\n"
                     "🛒 *Buy tariff* - permanent access to generations\n\n"
                     "🎁 *Invite friends* - get free generations:\n"
                     "• For each invited person: 5 text generations + 5 images\n"
                     "• Your friend gets: 10 text generations + 3 images\n\n"
                     "Choose a suitable option:",
                reply_markup=reply_markup,
                parse_mode='Markdown'
            )

        # Notify admin only about new users
        if is_new_user:
            asyncio.create_task(
                notify_admin(context.bot, f"{db_user.first_name} {db_user.last_name} (@{db_user.username})"))

    except Exception as e:
        logger.error(f"Error in start function: {e}")
        if update.message or update.callback_query:
            await context.bot.send_message(
                chat_id=user.id,
                text="An error occurred while processing your request. Please try again later."
            )

    finally:
        session.close()

async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    help_text = f"""
👋 Welcome to SolarTutor! Here's what you can do:

1️⃣ Subscribe to our channels:
• {CHANNEL_ID}
• {CHANNEL_ID_2}
2️⃣ Invite friends using your unique invitation link.
3️⃣ Or subscribe for permanent access to generations.

🤖 Bot Features:
- 📝 Create lesson plans on any topic
- 📚 Generate language learning exercises
- 🎮 Create educational games and activities
- 🖼️ Generate images for lessons

💎 Subscription rates with auto-renewal (AUTO-RENEWAL MODE):
- 💎 Basic: 400/30days - 8 texts + 4 images per day
- ⭐ Standard: 550/30days - 16 texts + 8 images per day
- 🔥 Premium: 750/30days - 25 texts + 15 images per day

📈 Subscription Management:
- Use the "💳 My Subscription" button in the main menu
- Upgrading to a higher tariff is available at any time
- When upgrading, new limits are activated immediately
- The old subscription is automatically replaced with the new one
- Auto-renewal can be disabled in the personal cabinet

ℹ️ Available Commands:
/start - Start using the bot
/help - Show this help message
/privacy - Privacy Policy
/terms - Terms of Use (Offer)
/image_guide - Image Generation Guide
/cancel - Cancel current operation
/gmenu - Main menu with buttons

❗️ If you have a subscription but no access, try checking the status in the "My Subscription" section.

💬 If you have any problems or questions, contact the administrator: @yaroslav_english
    """

    await update.message.reply_text(help_text)

async def privacy_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Command to show privacy policy"""
    privacy_url = "https://drive.google.com/file/d/1cpDMw5pNwogJJovFSztI0HOzzjqg07sM/view?usp=sharing"
    
    await update.message.reply_text(
        "📄 **PRIVACY POLICY**\n\n"
        "SolarTutor Privacy Policy is available at the link:\n"
        f"{privacy_url}\n\n"
        "The document describes the terms of processing your personal data, "
        "user rights and operator obligations in accordance with the Law.\n\n"
        "💬 Questions: @admin",
        disable_web_page_preview=False
    )


async def terms_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Command to show offer (terms of use)"""
    terms_url = "test_url"
    
    await update.message.reply_text(
        "📋 **TERMS OF USE (OFFER)**\n\n"
        "SolarTutor Public Offer is available at the link:\n"
        f"{terms_url}\n\n"
        "The document describes commercial terms, tariffs, rights and obligations of the parties, "
        "payment and refund procedures.\n\n"
        "💬 Questions: @admin",
        disable_web_page_preview=False
    )

async def image_guide_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Command to show the image generation guide"""
    guide_text = """🎨 **IMAGE GENERATION GUIDE**

🎯 **HOW TO WRITE PROMPTS:**

**✅ GOOD PROMPTS:**
• `a beautiful cat with green eyes sitting on a windowsill`
• `watercolor painting of mountains at sunset`
• `portrait of a smiling teacher in a classroom`
• `colorful illustration of children playing in a park`
• `modern office with computers and plants`

**❌ AVOID:**
• Too complex descriptions (more than 100 words)
• Multiple characters in one scene
• Very specific brands or logos
• Abstract concepts without visual description

🎨 **STYLES AND TECHNIQUES:**
• `watercolor style` - watercolor style
• `digital art` - digital art  
• `cartoon style` - cartoon style
• `realistic photo` - realistic photo
• `sketch drawing` - sketch drawing
• `vintage poster` - vintage poster

🌈 **COLORS AND LIGHTING:**
• `bright colors` - bright colors
• `soft pastel colors` - soft pastel colors
• `golden hour lighting` - golden hour lighting
• `dramatic shadows` - dramatic shadows
• `natural daylight` - natural daylight

📚 **FOR EDUCATIONAL MATERIALS:**
• `educational diagram of...` - educational diagram
• `simple illustration for kids` - simple illustration for kids
• `textbook style drawing` - textbook style drawing
• `infographic about...` - infographic about...
• `classroom poster design` - classroom poster design

🎭 **COMPOSITION:**
• `close-up` - close-up
• `wide shot` - wide shot
• `bird's eye view` - bird's eye view
• `side view` - side view
• `centered composition` - centered composition

💡 **TIPS:**
1. **Be specific** - instead of "beautiful" use "elegant", "graceful"
2. **Describe details** - textures, materials, emotions
3. **Specify style** - this greatly affects the result
4. **Use commas** to separate elements
5. **Start with the main object**, then add details

⚡ **QUICK FORMULAS:**
• `[object] + [style] + [lighting] + [colors]`
• `[action] + [place] + [mood] + [technique]`

🔥 **EXAMPLES FOR LESSONS:**
• `friendly robot teacher explaining math, cartoon style`
• `ancient Egyptian pyramid with hieroglyphs, educational illustration`
• `DNA double helix structure, scientific diagram style`
• `solar system with planets, colorful space art`
• `world map with country flags, textbook illustration`

❗ **REMEMBER:**
• Every word matters - they affect the result
• Experiment with different styles
• Simple prompts often work better than complex ones
• Generation takes 10-30 seconds

🚫 **NEGATIVE PROMPTS:**
You can add at the end with a space what should NOT be there:
• `no text` - no text on the image
• `no distortion` - no distortion
• `no bad anatomy` - no anatomical errors
• `no blurry` - no blur
• `no dark` - no dark tones

**Example:** `smiling teacher in classroom, cartoon style, bright colors no text no distortion`

This helps to get higher quality and more suitable images for your lessons!

🎨 Happy image generation!"""

    await update.message.reply_text(guide_text, parse_mode='Markdown')

@rate_limit(max_calls=10, time_frame=60)
async def gmenu_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/gmenu command - shows generation menu for admins and users with access"""
    if update.message.chat.type != ChatType.PRIVATE:
        return

    user = update.effective_user
    user_id = user.id

    session = Session()
    try:
        # Check if user is administrator
        if user_id in ADMIN_IDS:
            await update.message.reply_text(
                "🎯 <b>Generation Menu (Admin)</b>\n\nSelect an action:",
                reply_markup=main_menu_keyboard(),
                parse_mode='HTML'
            )
            return

        # For regular users, get or create DB record
        db_user, is_new_user = await get_or_create_user_with_flag(session, user)

        # Check channel subscription
        is_fully_subscribed_user = await is_fully_subscribed(user_id, context.bot)

        if not is_fully_subscribed_user:
            sub1, sub2 = await check_both_subscriptions(user_id, context.bot)

            missing_channels = []
            if not sub1:
                missing_channels.append(CHANNEL_ID)
            if not sub2:
                missing_channels.append(CHANNEL_ID_2)

            keyboard = []
            for channel in missing_channels:
                keyboard.append([InlineKeyboardButton(f"Subscribe to {channel}", url=f"https://t.me/{channel[1:]}")])

            keyboard.append([InlineKeyboardButton("✅ Check subscription", callback_data='check_subscription')])
            reply_markup = InlineKeyboardMarkup(keyboard)

            await update.message.reply_text(
                f"📢 To access the generation menu, subscribe to our channels:\n" +
                "\n".join([f"• {channel}" for channel in missing_channels]),
                reply_markup=reply_markup,
                parse_mode='HTML'
            )
            return

        # Check access with mandatory channel subscription verification
        has_access, access_info = await check_user_access_with_channels(user_id, db_user, context.bot)

        if has_access:
            # User has access - show generation menu
            await update.message.reply_text(
                "🎯 <b>Generation Menu</b>\n\nSelect an action:",
                reply_markup=main_menu_keyboard(),
                parse_mode='HTML'
            )
        else:
            # User without access - show purchase and invitation menu
            keyboard = [
                [InlineKeyboardButton("🛒 Get Access", callback_data="buy_access")],
                [InlineKeyboardButton("🎁 Invite Friend", callback_data='get_invite_code'),
                 InlineKeyboardButton("👥 My Invitations", callback_data='check_invites')]
            ]
            reply_markup = InlineKeyboardMarkup(keyboard)

            await update.message.reply_text(
                "🔒 <b>Access to the generation menu is limited</b>\n\n"
                "To use the generation functions, you need:\n"
                "• Get Access to the bot\n"
                "• Or invite friends to get free generations\n\n"
                "Select an action:",
                reply_markup=reply_markup,
                parse_mode='HTML'
            )

    except Exception as e:
        logger.error(f"Error in /gmenu command for user {user_id}: {e}")
        await update.message.reply_text(
            "An error occurred while processing the command. Please try again later."
        )

    finally:
        session.close()

async def global_cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if 'conversation_state' in context.user_data:
        del context.user_data['conversation_state']
    return ConversationHandler.END


async def start_game_generation(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    Starts game generation immediately after entering topic
    """
    # Set default values for games if they are missing
    if 'game_duration' not in context.user_data:
        context.user_data['game_duration'] = 15  # Default 15 minutes
    if 'individual_group' not in context.user_data:
        context.user_data['individual_group'] = 'group'
    if 'online_offline' not in context.user_data:
        context.user_data['online_offline'] = 'online'

    # Send a message to user about start of processing
    status_message = await update.message.reply_text("⏳ Generating game... Please wait.")

    try:
        # Use new asynchronous logic with fallback
        game = await generate_game_async_with_fallback(context.user_data, context.bot, update.effective_chat.id, status_message)

        if game:
            # Delete status message
            try:
                await context.bot.delete_message(chat_id=update.effective_chat.id, message_id=status_message.message_id)
            except:
                pass

            # Send result (split into parts if too long)
            await send_long_message(context.bot, update.effective_chat.id, f"Here is your game:\n\n{game}")
        else:
            await context.bot.edit_message_text(
                chat_id=update.effective_chat.id,
                message_id=status_message.message_id,
                text="❌ Failed to generate game. Please try again."
            )
    except Exception as e:
        logger.error(f"Error generating game: {e}")

        # Check if this is a timeout
        if "timeout" in str(e).lower() or "502" in str(e) or "Sandbox.Timedout" in str(e):
            await context.bot.edit_message_text(
                chat_id=update.effective_chat.id,
                message_id=status_message.message_id,
                text="⚠️ Generation is taking longer than usual. Please try again in a few minutes."
            )
        else:
            await context.bot.edit_message_text(
                chat_id=update.effective_chat.id,
                message_id=status_message.message_id,
                text="❌ An error occurred while generating game. Please try again."
            )

    return ConversationHandler.END


async def notify_admin(bot, user_info: str):
    """
    Sends a notification to the admin about new users or important events.
    """
    try:
        await bot.send_message(chat_id=ADMIN_ID, text=f"New user: {user_info}")
    except Exception as e:
        logger.error(f"Error sending notification to admin: {e}")
