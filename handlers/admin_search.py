"""Admin search and user query handlers"""
# Handlers for admin user search, subscription queries, and payment searches

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.constants import ChatType
from telegram.ext import ContextTypes
from models import Session, User
from config.settings import ADMIN_IDS
from utils.decorators import admin_only
from utils.helpers import get_user_subscription_info
from security.security_logger import centralized_security_logger as security_logger
import logging
from datetime import datetime
from sqlalchemy import or_, and_

logger = logging.getLogger(__name__)


@admin_only
async def admin_search_user_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Search for user to manage subscription"""
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return
    query = update.callback_query
    await query.answer()

    keyboard = [
        [InlineKeyboardButton("🔍 By Telegram ID", callback_data='admin_search_by_id')],
        [InlineKeyboardButton("👤 By username", callback_data='admin_search_by_username')],
        [InlineKeyboardButton("🔙 Back", callback_data='admin_subscription_management')]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)

    message_text = (
        "🔍 <b>Search user</b>\n\n"
        "Select user search method to manage subscription:"
    )

    await query.edit_message_text(message_text, reply_markup=reply_markup, parse_mode='HTML')


@admin_only
async def admin_search_by_username_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handler for searching user by username"""
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return
    query = update.callback_query
    await query.answer()

    await query.edit_message_text(
        "👤 <b>Search by username</b>\n\n"
        "Enter username (without @):",
        parse_mode='HTML'
    )

    context.user_data['search_method'] = 'username'
    context.user_data['waiting_for_search_input'] = True

@admin_only
async def admin_search_by_id_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handler for searching user by Telegram ID"""
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return
    query = update.callback_query
    await query.answer()

    await query.edit_message_text(
        "🔍 <b>Search by Telegram ID</b>\n\n"
        "Enter user's Telegram ID:",
        parse_mode='HTML'
    )

    context.user_data['search_method'] = 'id'
    context.user_data['waiting_for_search_input'] = True


@admin_only
async def admin_active_gifts_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Shows list of active gift subscriptions"""
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return
    query = update.callback_query
    await query.answer()

    session = Session()
    try:
        # Get users with active gift subscriptions
        active_gifts = session.query(User).filter(
            User.subscription_type == 'admin_gift',
            User.admin_gift_expires_at > datetime.utcnow()
        ).order_by(User.admin_gift_expires_at.desc()).limit(20).all()

        if not active_gifts:
            message_text = (
                "🎁 <b>Active gifts</b>\n\n"
                "❌ No active gift subscriptions"
            )
        else:
            message_text = f"🎁 <b>Active gifts</b> ({len(active_gifts)})\n\n"

            for user in active_gifts:
                username_display = f"@{user.username}" if user.username else "No username"
                name_display = f"{user.first_name or ''} {user.last_name or ''}".strip() or "No name"
                expires_str = user.admin_gift_expires_at.strftime('%d.%m.%Y %H:%M') if user.admin_gift_expires_at else "Not specified"
                tariff_display = user.tariff.upper() if user.tariff else "Not specified"

                message_text += (
                    f"👤 {name_display}\n"
                    f"🆔 {user.telegram_id} | {username_display}\n"
                    f"💎 {tariff_display} | ⏰ until {expires_str}\n\n"
                )

        keyboard = [
            [InlineKeyboardButton("🔄 Refresh", callback_data='admin_active_gifts')],
            [InlineKeyboardButton("🔙 Back", callback_data='admin_subscription_management')]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)

        await query.edit_message_text(message_text, reply_markup=reply_markup, parse_mode='HTML')

    except Exception as e:
        logger.error(f"Error getting active gifts: {e}")
        await query.edit_message_text(
            "❌ Error getting list of active gifts.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data='admin_subscription_management')]])
        )
    finally:
        session.close()


@admin_only
async def admin_search_payment_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Search payment by ID"""
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return
    query = update.callback_query
    await query.answer()

    message_text = (
        "🔍 <b>Payment Search</b>\n\n"
        "Enter one of the following parameters:\n"
        "• Telegram user ID\n"
        "• Telegram payment ID\n"
        "• Provider payment ID\n\n"
        "Example: <code>123456789</code>"
    )

    keyboard = [
        [InlineKeyboardButton("🔙 Back", callback_data='admin_telegram_payments')]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)

    await query.edit_message_text(message_text, reply_markup=reply_markup, parse_mode='HTML')

    # Set waiting for input state
    context.user_data['waiting_for_payment_search'] = True



@admin_only
async def admin_problem_payments_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Shows problematic payments"""
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return
    query = update.callback_query
    await query.answer()

    session = Session()
    try:
        # Search for users with problematic payments
        problem_users = session.query(User).filter(
            User.subscription_type == 'telegram_payments',
            or_(
                User.telegram_payments_status == 'pending',
                and_(User.payment_status == 'paid', User.telegram_payments_status != 'active')
            )
        ).limit(20).all()

        if not problem_users:
            message_text = "✅ <b>No problematic payments found</b>\n\nAll Telegram Payments are processed correctly."
        else:
            message_text = f"⚠️ <b>Problematic payments ({len(problem_users)})</b>\n\n"

            for user in problem_users:
                name_display = f"{user.first_name or ''} {user.last_name or ''}".strip() or "No name"
                username_display = f"@{user.username}" if user.username else "No username"

                message_text += (
                    f"👤 {name_display}\n"
                    f"🆔 {user.telegram_id} | {username_display}\n"
                    f"💳 Status: {user.telegram_payments_status or 'Not specified'}\n"
                    f"💰 Payment: {user.payment_status or 'Not specified'}\n\n"
                )

        keyboard = [
            [InlineKeyboardButton("🔄 Refresh", callback_data='admin_problem_payments')],
            [InlineKeyboardButton("🔙 Back", callback_data='admin_telegram_payments')]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)

        await query.edit_message_text(message_text, reply_markup=reply_markup, parse_mode='HTML')

    except Exception as e:
        logger.error(f"Error getting problematic payments: {e}")
        await query.edit_message_text(
            "❌ Error getting list of problematic payments.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data='admin_telegram_payments')]])
        )
    finally:
        session.close()


@admin_only
async def admin_test_payment_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Creates a test payment"""
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return
    query = update.callback_query
    await query.answer()

    try:
        user_id = update.effective_user.id

        # Create test invoice
        invoice_result = await create_invoice(
            bot=context.bot,
            chat_id=query.message.chat_id,
            tariff='basic',
            user_id=user_id,
            test_mode=True
        )

        if invoice_result['success']:
            message_text = (
                f"🧪 <b>Test payment created!</b>\n\n"
                f"💳 Tariff: Basic\n"
                f"💰 Amount: 400₽ \n"
                f"🔗 Payload: <code>{invoice_result['payload']}</code>\n\n"
                f"Invoice sent to chat. Use test card for payment."
            )
        else:
            message_text = (
                f"❌ <b>Error creating test payment</b>\n\n"
                f"Error: {invoice_result.get('error', 'Unknown error')}"
            )

        keyboard = [
            [InlineKeyboardButton("🔙 Back", callback_data='admin_telegram_payments')]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)

        await query.edit_message_text(message_text, reply_markup=reply_markup, parse_mode='HTML')

    except Exception as e:
        logger.error(f"Error creating test payment: {e}")
        await query.edit_message_text(
            f"❌ Error creating test payment: {e}",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data='admin_telegram_payments')]])
        )


@admin_only
async def search_user_input_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handler for entering username to search for user"""
    if update.message.chat.type != ChatType.PRIVATE:
        return

    user_input = update.message.text.strip()
    search_method = context.user_data.get('search_method', 'username')

    session = Session()
    try:
        if search_method == 'username':
            # Remove @ if user added it
            username = user_input.lstrip('@')
            target_user = session.query(User).filter(User.username == username).first()

            if not target_user:
                await update.message.reply_text(
                    f"❌ User with username @{username} not found.",
                    reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data='admin_subscription_management')]])
                )
                return
        elif search_method == 'id':
            # Search by Telegram ID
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

        # Show information about the found user
        await show_user_subscription_info(update, target_user)

    except Exception as e:
        logger.error(f"Error searching for user: {e}")
        await update.message.reply_text(
            "❌ An error occurred while searching for the user.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data='admin_subscription_management')]])
        )
    finally:
        session.close()
        # Clear search state
        context.user_data.pop('waiting_for_search_input', None)
        context.user_data.pop('search_method', None)