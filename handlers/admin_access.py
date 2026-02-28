"""Admin access management callbacks"""
# This module contains admin callbacks for managing user access
# Including gift subscriptions and tariff activation

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.constants import ChatType
from telegram.ext import ContextTypes
import asyncio
from datetime import datetime, timedelta
from models import Session, User
from config.settings import ADMIN_IDS
from utils.decorators import admin_only
from core.keyboards import main_menu_keyboard
from utils.helpers import grant_admin_gift_subscription, check_admin_gift_conflicts
from security.security_logger import centralized_security_logger as security_logger
from security.ddos_protection import ddos_protection
import logging

logger = logging.getLogger(__name__)

@admin_only
async def admin_activate_access_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """New admin panel for gift subscriptions"""
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return
    query = update.callback_query
    await query.answer()

    keyboard = [
        [InlineKeyboardButton("💎 Basic", callback_data='admin_gift_basic')],
        [InlineKeyboardButton("⭐ Standard", callback_data='admin_gift_standard')],
        [InlineKeyboardButton("🔥 Premium", callback_data='admin_gift_premium')],
        [InlineKeyboardButton("🔙 Back", callback_data='admin_menu')]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)

    message_text = (
        "🎁 <b>Gift Subscriptions</b>\n\n"
        "Choose a tariff for the gift:\n\n"
        "💎 <b>Basic</b> - 8 generations, 4 images\n"
        "⭐ <b>Standard</b> - 16 generations, 8 images\n"
        "🔥 <b>Premium</b> - 25 generations, 15 images\n\n"
        "⚠️ Cannot gift to users with an active paid subscription"
    )

    await query.edit_message_text(message_text, reply_markup=reply_markup, parse_mode='HTML')

    context.user_data['admin_action'] = 'gift_subscription'


@admin_only
async def admin_gift_tariff_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handler for selecting tariff for gift subscription"""
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return
    query = update.callback_query
    await query.answer()

    # Extract tariff from callback_data
    tariff = query.data.split('_')[2]  # admin_gift_basic -> basic

    if tariff not in ['basic', 'standard', 'premium']:
        await query.edit_message_text("Invalid tariff. Please try again.")
        return

    context.user_data['gift_tariff'] = tariff

    # Select subscription duration
    keyboard = [
        [InlineKeyboardButton("1 month", callback_data='gift_duration_1')],
        [InlineKeyboardButton("2 months", callback_data='gift_duration_2')],
        [InlineKeyboardButton("3 months", callback_data='gift_duration_3')],
        [InlineKeyboardButton("🔙 Back", callback_data='admin_activate_access')]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)

    tariff_names = {
        "basic": "💎 Basic",
        "standard": "⭐ Standard",
        "premium": "🔥 Premium"
    }
    tariff_name = tariff_names.get(tariff, tariff.title())

    message_text = (
        f"🎁 <b>Gift Subscription</b>\n\n"
        f"<b>Selected tariff:</b> {tariff_name}\n\n"
        f"Select subscription duration:"
    )

    await query.edit_message_text(message_text, reply_markup=reply_markup, parse_mode='HTML')


@admin_only
async def admin_gift_duration_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handler for selecting gift subscription duration"""
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return
    query = update.callback_query
    await query.answer()

    # Extract duration from callback_data
    duration = int(query.data.split('_')[2])  # gift_duration_1 -> 1

    if duration not in [1, 2, 3]:
        await query.edit_message_text("Invalid duration. Please try again.")
        return

    context.user_data['gift_duration'] = duration

    # Select user search method
    keyboard = [
        [InlineKeyboardButton("By username", callback_data='gift_by_username')],
        [InlineKeyboardButton("By Telegram ID", callback_data='gift_by_telegram_id')],
        [InlineKeyboardButton("🔙 Back", callback_data=f'admin_gift_{context.user_data["gift_tariff"]}')]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)

    tariff_names = {
        "basic": "💎 Basic",
        "standard": "⭐ Standard",
        "premium": "🔥 Premium"
    }
    tariff_name = tariff_names.get(context.user_data['gift_tariff'], context.user_data['gift_tariff'].title())

    message_text = (
        f"🎁 <b>Gift Subscription</b>\n\n"
        f"<b>Tariff:</b> {tariff_name}\n"
        f"<b>Duration:</b> {duration} months\n\n"
        f"Select user search method:"
    )

    await query.edit_message_text(message_text, reply_markup=reply_markup, parse_mode='HTML')


@admin_only
async def gift_by_username_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handler for selecting username search for gift subscription"""
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return
    query = update.callback_query
    await query.answer()

    context.user_data['gift_search_method'] = 'username'

    await query.edit_message_text("Enter username (without @):")

    context.user_data['gift_step'] = 'input'


@admin_only
async def gift_by_telegram_id_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handler for selecting Telegram ID search for gift subscription"""
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return
    query = update.callback_query
    await query.answer()

    context.user_data['gift_search_method'] = 'telegram_id'

    await query.edit_message_text("Enter Telegram ID:")

    context.user_data['gift_step'] = 'input'


@admin_only
async def activate_tariff_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return
    query = update.callback_query
    await query.answer()

    tariff = query.data.split('_')[2]

    # Check tariff validity
    valid_tariffs = ['basic', 'standard', 'premium']
    if tariff not in valid_tariffs:
        await query.edit_message_text("Invalid tariff. Please try again.")
        return

    context.user_data['activate_access_tariff'] = tariff

    keyboard = [
        [InlineKeyboardButton("By username", callback_data='activate_by_username')],
        [InlineKeyboardButton("By Telegram ID", callback_data='activate_by_telegram_id')],
        [InlineKeyboardButton("🔙 Back", callback_data='admin_activate_access')]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)

    await query.edit_message_text(
        f"Selected tariff: {tariff.title()}\n\nSelect access activation method:",
        reply_markup=reply_markup
    )

    context.user_data['activate_access_step'] = 'method'


@admin_only
async def activate_by_username_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return
    query = update.callback_query
    await query.answer()

    context.user_data['activate_access_method'] = 'username'

    await query.edit_message_text("Enter username (without @):")

    context.user_data['activate_access_step'] = 'input'



@admin_only
async def activate_by_telegram_id_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return
    query = update.callback_query
    await query.answer()

    context.user_data['activate_access_method'] = 'telegram_id'

    await query.edit_message_text("Enter Telegram ID:")

    context.user_data['activate_access_step'] = 'input'


async def activate_access_input_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handler for all text messages, checks activation access context"""
    if update.message.chat.type != ChatType.PRIVATE:
        return

    user_id = update.effective_user.id

    # Check if the user is in the process of searching for a refund
    if (user_id in ADMIN_IDS and
        'refund_search_step' in context.user_data and
        context.user_data['refund_search_step'] == 'input'):
        await handle_refund_search_input(update, context)

    # Check if the user is in the process of activating access
    elif (user_id in ADMIN_IDS and
        'activate_access_step' in context.user_data and
        context.user_data['activate_access_step'] == 'input'):
        await activate_access_input(update, context)

    # Check if the user is in the process of gift subscription
    elif (user_id in ADMIN_IDS and
          'gift_step' in context.user_data and
          context.user_data['gift_step'] == 'input'):
        await gift_subscription_input(update, context)

    # Check if the user is in the process of Prodamus management
    elif (user_id in ADMIN_IDS and
          'waiting_for_prodamus_input' in context.user_data and
          context.user_data['waiting_for_prodamus_input']):
        await prodamus_input_handler(update, context)

    # Check if the user is in the process of unblocking a user
    elif (user_id in ADMIN_IDS and
          'waiting_for_unblock_user_id' in context.user_data and
          context.user_data['waiting_for_unblock_user_id']):
        await unblock_user_input_handler(update, context)
        return

    # Check if the user is in the process of searching by username
    elif (user_id in ADMIN_IDS and
          'waiting_for_search_input' in context.user_data and
          context.user_data['waiting_for_search_input']):
        await search_user_input_handler(update, context)
        return


@admin_only
async def activate_access_input(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.message.chat.type != ChatType.PRIVATE:
        return

    user_input = update.message.text.strip()
    user_id = update.effective_user.id

    if user_id not in ADMIN_IDS:
        await update.message.reply_text("You don't have permission to execute this command.")
        return

    session = Session()
    try:
        if 'activate_access_tariff' not in context.user_data or 'activate_access_method' not in context.user_data:
            await update.message.reply_text("An error occurred. Please start the activation process again.")
            return

        tariff = context.user_data['activate_access_tariff']
        method = context.user_data['activate_access_method']

        if method == 'username':
            # Remove @ if present
            username = user_input.lstrip('@')
            user = await asyncio.to_thread(lambda: session.query(User).filter(User.username == username).first())
        else:
            try:
                telegram_id = int(user_input)
                user = await asyncio.to_thread(lambda: session.query(User).filter(User.telegram_id == telegram_id).first())
            except ValueError:
                await update.message.reply_text("Invalid Telegram ID format. Please enter a number.")
                return

        if not user:
            await update.message.reply_text("User not found.")
            return

        # Use the new tariff system
        user.tariff = tariff
        user.payment_status = 'paid'
        user.subscription_expires_at = datetime.utcnow() + timedelta(days=30)  # TESTING: 30 days instead of 30 days
        await asyncio.to_thread(session.commit)

        await update.message.reply_text(
            f"✅ User {user.username or user.telegram_id} activated!\n"
            f"Tariff: {tariff.title()}\n"
            f"Valid until: {user.subscription_expires_at.strftime('%d.%m.%Y')}"
        )

        # Notify the user
        try:
            await context.bot.send_message(
                chat_id=user.telegram_id,
                text=f"🎉 Your tariff has been activated!\n\n"
                     f"Tariff: {tariff.title()}\n"
                     f"Valid until: {user.subscription_expires_at.strftime('%d.%m.%Y')}\n\n"
                     f"Now you can use all bot features!",
                reply_markup=main_menu_keyboard()
            )
        except Exception as e:
            logger.error(f"Error notifying user {user.telegram_id}: {e}")

    except Exception as e:
        logger.error(f"Error activating paid access: {e}")
        await update.message.reply_text("An error occurred while activating access.")

    finally:
        await asyncio.to_thread(session.close)
        context.user_data.clear()


@admin_only
async def gift_subscription_input(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handler for entering gift subscription data"""
    if update.message.chat.type != ChatType.PRIVATE:
        return

    user_input = update.message.text.strip()
    user_id = update.effective_user.id

    if user_id not in ADMIN_IDS:
        await update.message.reply_text("You don't have permission to execute this command.")
        return

    session = Session()
    try:
        if ('gift_tariff' not in context.user_data or
            'gift_duration' not in context.user_data or
            'gift_search_method' not in context.user_data):
            await update.message.reply_text("An error occurred. Please start the gift process again.")
            return

        tariff = context.user_data['gift_tariff']
        duration = context.user_data['gift_duration']
        method = context.user_data['gift_search_method']

        # Search for user
        if method == 'username':
            username = user_input.lstrip('@')
            user = await asyncio.to_thread(lambda: session.query(User).filter(User.username == username).first())
        else:
            try:
                telegram_id = int(user_input)
                user = await asyncio.to_thread(lambda: session.query(User).filter(User.telegram_id == telegram_id).first())
            except ValueError:
                await update.message.reply_text("Invalid Telegram ID format. Please enter a number.")
                return

        if not user:
            await update.message.reply_text("User not found.")
            return

        # Check for conflicts
        conflict_check = check_admin_gift_conflicts(user)

        if not conflict_check['can_grant']:
            await update.message.reply_text(f"❌ Cannot provide gift:\n{conflict_check['reason']}")
            return

        # Provide gift subscription using current session
        success = grant_admin_gift_subscription(
            user.id, tariff, duration, user_id, f"Gift from administrator for {duration} months", session
        )

        if success:
            # Update user object after database changes
            await asyncio.to_thread(session.refresh, user)

            # Calculate expiration date for display
            expires_date = user.admin_gift_expires_at.strftime('%d.%m.%Y') if user.admin_gift_expires_at else 'Unknown'

            await update.message.reply_text(
                f"✅ Gift subscription provided!\n\n"
                f"👤 User: {user.username or user.telegram_id}\n"
                f"💎 Tariff: {tariff.title()}\n"
                f"📅 Duration: {duration} months\n"
                f"🎁 Valid until: {expires_date}"
            )

            # Notify the user
            try:
                await context.bot.send_message(
                    chat_id=user.telegram_id,
                    text=f"🎁 You have been provided with a gift subscription!\n\n"
                         f"💎 Tariff: {tariff.title()}\n"
                         f"📅 Duration: {duration} months\n"
                         f"🎉 Valid until: {expires_date}\n\n"
                         f"Now you can use all bot features!",
                    reply_markup=main_menu_keyboard()
                )
            except Exception as e:
                logger.error(f"Error notifying user {user.telegram_id}: {e}")
        else:
            await update.message.reply_text("❌ An error occurred while providing the gift subscription.")

    except Exception as e:
        logger.error(f"Error providing gift subscription: {e}")
        await update.message.reply_text("An error occurred while providing the gift subscription.")

    finally:
        await asyncio.to_thread(session.close)
        context.user_data.clear()


@admin_only
async def prodamus_input_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handler for entering data to manage Prodamus subscriptions"""
    if update.message.chat.type != ChatType.PRIVATE:
        return

    user_input = update.message.text.strip()
    user_id = update.effective_user.id

    if user_id not in ADMIN_IDS:
        await update.message.reply_text("You don't have permission to execute this command.")
        return

    search_type = context.user_data.get('prodamus_search_type')
    action = context.user_data.get('prodamus_action', 'find')

    session = Session()
    try:
        # Search for user
        target_user = None

        if search_type == 'username':
            # Remove @ if present
            username = user_input.lstrip('@')
            target_user = session.query(User).filter(User.username == username).first()
            if not target_user:
                await update.message.reply_text(
                    f"❌ User with username @{username} not found.",
                    reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data='admin_subscription_management')]])
                )
                return

        elif search_type == 'telegram_id':
            try:
                telegram_id = int(user_input)
                target_user = session.query(User).filter(User.telegram_id == telegram_id).first()
                if not target_user:
                    await update.message.reply_text(
                        f"❌ User with Telegram ID {telegram_id} not found.",
                        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data='admin_subscription_management')]])
                    )
                    return
            except ValueError:
                await update.message.reply_text(
                    "❌ Invalid Telegram ID format. Please enter a number.",
                    reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data='admin_subscription_management')]])
                )
                return

        # Perform action
        if action == 'find':
            await show_user_subscription_info(update, target_user)
        elif action == 'deactivate':
            await deactivate_user_subscription(update, target_user)
        elif action == 'activate':
            await activate_user_subscription(update, target_user)

    except Exception as e:
        logger.error(f"Error processing Prodamus command: {e}")
        await update.message.reply_text(
            "❌ An error occurred while executing the command.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data='admin_subscription_management')]])
        )

    finally:
        session.close()
        context.user_data.clear()



@admin_only
async def unblock_user_input_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handler for entering user ID for unblocking"""
    if update.message.chat.type != ChatType.PRIVATE:
        return

    user_input = update.message.text.strip()
    user_id = update.effective_user.id

    if user_id not in ADMIN_IDS:
        await update.message.reply_text("You don't have permission to execute this command.")
        context.user_data.clear()
        return

    try:
        # Check that a valid ID was entered
        target_user_id = int(user_input)

        # Check if the user was blocked BEFORE unblocking
        blocked_users_before = ddos_protection.get_blocked_users()
        was_blocked = target_user_id in blocked_users_before

        # Unblock the user
        ddos_protection.unblock_user(target_user_id)
        
        if was_blocked:
            message = f"✅ <b>User unblocked</b>\n\n"
            message += f"🆔 ID: <code>{target_user_id}</code>\n"
            message += f"🔓 Status: Unblocked\n"
            message += f"👤 Admin: @{update.effective_user.username or 'Unknown'}"

            # Log the action
            security_logger.log_security_event(
                "ADMIN_USER_UNBLOCKED",
                user_id,
                {"target_user_id": target_user_id, "admin_username": update.effective_user.username},
                "INFO"
            )
        else:
            message = f"ℹ️ <b>User information</b>\n\n"
            message += f"🆔 ID: <code>{target_user_id}</code>\n"
            message += f"🔓 Status: Was not blocked\n"
            message += f"💡 User already has access"

        keyboard = [
            [InlineKeyboardButton("📋 Blocked List", callback_data='admin_blocked_users')],
            [InlineKeyboardButton("🛡️ Back to Security", callback_data='admin_security_stats')]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)

        await update.message.reply_text(
            message,
            reply_markup=reply_markup,
            parse_mode='HTML'
        )
        
        # Clear state after successful operation
        context.user_data.clear()

    except ValueError:
        await update.message.reply_text(
            "❌ <b>Input error</b>\n\n"
            "Please enter a valid numeric user ID.\n"
            "For example: <code>123456789</code>",
            parse_mode='HTML'
        )
        return  # Don't clear context.user_data so the user can try again

    except Exception as e:
        logger.error(f"Error unblocking user: {e}")
        await update.message.reply_text(
            "❌ An error occurred while unblocking the user.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🛡️ Back to Security", callback_data='admin_security_stats')]])
        )

    finally:
        # Clear state
        context.user_data.clear()

