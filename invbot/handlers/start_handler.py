import re
import logging
from telegram import Update
from telegram.constants import ChatType  # Fixed import
from telegram.ext import ContextTypes, InlineKeyboardButton, InlineKeyboardMarkup, ConversationHandler
from ..models.user import User
from ..models.database import Session
from config.settings import ADMIN_IDS, CHANNEL_ID, CHANNEL_ID_2  # Fixed import path
from ..utils.validators import validator
from ..security.security_logger import centralized_security_logger, security_logger
from ..utils.decorators import rate_limit, debounce
from ..utils.keyboards import main_menu_keyboard

logger = logging.getLogger(__name__)

# Import utility functions
try:
    from ..utils.user_utils import get_or_create_user_with_flag
    from ..utils.subscription_utils import is_fully_subscribed, check_both_subscriptions, check_user_access_with_channels
    from ..utils.telegram_utils import check_both_subscriptions, is_fully_subscribed
    from ..utils.referral_utils import process_referral_code
    from ..utils.security import admin_menu_keyboard
except ImportError as e:
    logger.error(f"Error importing utility functions: {e}")
    raise


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    /start command handler - Entry point for the bot
    Handles referral codes and subscription checks
    """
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
            reply_markup = InlineKeyboardMarkup(keyboard)
            await update.message.reply_text(
                "Welcome back! What would you like to do?",
                reply_markup=reply_markup
            )
        else:
            # User without access
            keyboard = [
                [InlineKeyboardButton("🛒 Get Access", callback_data="buy_access")],
                [InlineKeyboardButton("🎁 Invite Friend", callback_data='get_invite_code'),
                 InlineKeyboardButton("👥 My Invitations", callback_data='check_invites')]
            ]
            reply_markup = InlineKeyboardMarkup(keyboard)
            await update.message.reply_text(
                "Welcome! To use the generation features, get access by inviting friends or purchasing.",
                reply_markup=reply_markup
            )

    except Exception as e:
        logger.error(f"Error in start command: {e}")
        await update.message.reply_text("An error occurred. Please try again.")
    finally:
        session.close()


# Rest of the file continues with the same functions but with corrected imports...
# [The rest of the functions would continue here, but I'll just show the key change]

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
        is_fully_subscribed_user = await is_fully_subscribed(user.id, context.bot)

        if not is_fully_subscribed_user:
            sub1, sub2 = await check_both_subscriptions(user.id, context.bot)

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

            channels_text = " and ".join(missing_channels)
            await update.message.reply_text(
                f"📢 To access the generation menu, subscribe to our channels:\n" +
                "\n".join([f"• {channel}" for channel in missing_channels]),
                reply_markup=reply_markup,
                parse_mode='HTML'
            )
            return

        # Check access with mandatory channel subscription verification
        has_access, access_info = await check_user_access_with_channels(user.id, db_user, context.bot)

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
        await update.message.reply_text("An error occurred while processing the command. Please try again later.")
    finally:
        session.close()


# Other functions remain the same with the corrected imports...