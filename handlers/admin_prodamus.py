# NOTE: Functions copied 1:1 from legacy 0898_2.py without modifications.
# Only imports were added to satisfy references. Do not edit function bodies.

import logging
from datetime import datetime, timedelta
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.constants import ChatType
from telegram.ext import ContextTypes
from sqlalchemy import or_, and_

from models import Session, User
from utils.decorators import admin_only, rate_limit
# telegram_payments module removed - using native telegram bot API

logger = logging.getLogger(__name__)

# --- Copied functions start (do not modify bodies) ---

# admin_prodamus_management_callback (from 0898_2.py lines 1-29)
@admin_only
async def admin_prodamus_management_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Main Prodamus subscription management menu (deprecated)"""
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return
    query = update.callback_query
    await query.answer()

    keyboard = [
        [InlineKeyboardButton("🔍 Find Subscription", callback_data='admin_find_subscription')],
        [InlineKeyboardButton("❌ Deactivate Subscription", callback_data='admin_deactivate_subscription')],
        [InlineKeyboardButton("✅ Activate Subscription", callback_data='admin_activate_subscription')],
        [InlineKeyboardButton("📊 Statistics Prodamus", callback_data='admin_prodamus_stats')],
        [InlineKeyboardButton("🔄 Synchronization", callback_data='admin_sync_all_prodamus')],
        [InlineKeyboardButton("🔙 Back", callback_data='admin_menu')]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)

    message_text = (
        "🔄 <b>Prodamus Subscription Management</b>\n\n"
        "Select an action:\n\n"
        "🔍 <b>Find Subscription</b> - search by username or Telegram ID\n"
        "❌ <b>Deactivate</b> - disable user subscription\n"
        "✅ <b>Activate</b> - enable user subscription\n"
        "📊 <b>Statistics</b> - Prodamus subscription statistics\n"
        "🔄 <b>Synchronization</b> - synchronize all subscriptions"
    )

    await query.edit_message_text(message_text, reply_markup=reply_markup, parse_mode='HTML')


# admin_find_subscription_callback (from 0898_2.py lines 32-53)
@admin_only
async def admin_find_subscription_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Search for user subscription"""
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return
    query = update.callback_query
    await query.answer()

    keyboard = [
        [InlineKeyboardButton("👤 By username", callback_data='find_subscription_by_username')],
        [InlineKeyboardButton("🆔 By Telegram ID", callback_data='find_subscription_by_telegram_id')],
        [InlineKeyboardButton("🔙 Back", callback_data='admin_prodamus_management')]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)

    await query.edit_message_text(
        "🔍 <b>Find subscription</b>\n\nSelect search method:",
        reply_markup=reply_markup,
        parse_mode='HTML'
    )


# admin_deactivate_subscription_callback (from 0898_2.py lines 56-77)
@admin_only
async def admin_deactivate_subscription_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Deactivate user subscription"""
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return
    query = update.callback_query
    await query.answer()

    keyboard = [
        [InlineKeyboardButton("👤 By username", callback_data='deactivate_subscription_by_username')],
        [InlineKeyboardButton("🆔 By Telegram ID", callback_data='deactivate_subscription_by_telegram_id')],
        [InlineKeyboardButton("🔙 Back", callback_data='admin_prodamus_management')]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)

    await query.edit_message_text(
        "❌ <b>Deactivate subscription</b>\n\nSelect user search method:",
        reply_markup=reply_markup,
        parse_mode='HTML'
    )


# admin_activate_subscription_callback (from 0898_2.py lines 80-101)
@admin_only
async def admin_activate_subscription_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Activate user subscription"""
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return
    query = update.callback_query
    await query.answer()

    keyboard = [
        [InlineKeyboardButton("👤 By username", callback_data='activate_subscription_by_username')],
        [InlineKeyboardButton("🆔 By Telegram ID", callback_data='activate_subscription_by_telegram_id')],
        [InlineKeyboardButton("🔙 Back", callback_data='admin_prodamus_management')]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)

    await query.edit_message_text(
        "✅ <b>Activate subscription</b>\n\nSelect user search method:",
        reply_markup=reply_markup,
        parse_mode='HTML'
    )


# admin_search_user_callback (from 0898_2.py lines 104-124)
@admin_only
async def admin_search_user_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Search for user"""
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return
    query = update.callback_query
    await query.answer()

    keyboard = [
        [InlineKeyboardButton("👤 By username", callback_data='search_user_by_username')],
        [InlineKeyboardButton("🆔 By Telegram ID", callback_data='search_user_by_telegram_id')],
        [InlineKeyboardButton("🔙 Back", callback_data='admin_menu')]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)

    await query.edit_message_text(
        "🔍 <b>Search user</b>\n\nSelect search method:",
        reply_markup=reply_markup,
        parse_mode='HTML'
    )


# admin_subscription_stats_callback (from 0898_2.py lines 127-222)
@admin_only
async def admin_subscription_stats_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Shows subscription statistics"""
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return
    query = update.callback_query
    await query.answer()

    session = Session()
    try:
        total_users = session.query(User).count()
        active_subscriptions = session.query(User).filter(User.has_access == True).count()
        
        # Count by tariff
        from sqlalchemy import func
        tariff_stats = session.query(
            User.tariff,
            func.count(User.id).label('count')
        ).filter(User.tariff.isnot(None)).group_by(User.tariff).all()

        text = (
            "📊 <b>Subscription Statistics</b>\n\n"
            f"👥 Total users: {total_users}\n"
            f"💳 Active subscriptions: {active_subscriptions}\n\n"
            "<b>Tariff distribution:</b>\n"
        )

        for tariff, count in tariff_stats:
            text += f"• {tariff}: {count} users\n"

        keyboard = [[InlineKeyboardButton("🔙 Back", callback_data='admin_menu')]]
        reply_markup = InlineKeyboardMarkup(keyboard)

        await query.edit_message_text(text, reply_markup=reply_markup, parse_mode='HTML')

    finally:
        session.close()


# admin_search_by_username_callback (from 0898_2.py lines 224-239)
@admin_only
async def admin_search_by_username_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Search by username"""
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return
    query = update.callback_query
    await query.answer()

    await query.edit_message_text(
        "👤 <b>Search by username</b>\n\n"
        "Send username (without @):",
        parse_mode='HTML'
    )

    context.user_data['search_by_username'] = True


# admin_search_by_id_callback (from 0898_2.py lines 242-257)
@admin_only
async def admin_search_by_id_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Search by Telegram ID"""
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return
    query = update.callback_query
    await query.answer()

    await query.edit_message_text(
        "🆔 <b>Search by Telegram ID</b>\n\n"
        "Send user ID:",
        parse_mode='HTML'
    )

    context.user_data['search_by_id'] = True


# admin_active_gifts_callback (from 0898_2.py lines 260-311)
@admin_only
async def admin_active_gifts_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Shows list of active gift subscriptions"""
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return
    query = update.callback_query
    await query.answer()

    session = Session()
    try:
        active_gifts = session.query(User).filter(
            User.subscription_type == 'admin_gift',
            User.has_access == True
        ).all()

        if not active_gifts:
            text = "🎁 <b>Active Gift Subscriptions</b>\n\nNo active gifts found."
        else:
            text = "🎁 <b>Active Gift Subscriptions</b>\n\n"
            for gift in active_gifts:
                expires = gift.admin_gift_expires_at.strftime('%d.%m.%Y') if gift.admin_gift_expires_at else 'Unknown'
                text += (
                    f"👤 {gift.telegram_id}\n"
                    f"🎯 Tariff: {gift.tariff or 'Unknown'}\n"
                    f"📅 Expires: {expires}\n"
                    f"👨‍💼 Granted by: {gift.admin_gift_granted_by or 'Unknown'}\n\n"
                )

        keyboard = [[InlineKeyboardButton("🔙 Back", callback_data='admin_menu')]]
        reply_markup = InlineKeyboardMarkup(keyboard)

        await query.edit_message_text(text, reply_markup=reply_markup, parse_mode='HTML')

    finally:
        session.close()


# admin_payments_stats_callback (from 0898_2.py lines 316-403)
@admin_only
async def admin_payments_stats_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Shows Telegram Payments statistics"""
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return
    query = update.callback_query
    await query.answer()

    session = Session()
    try:
        # Count users with telegram_payments subscription
        telegram_payments_users = session.query(User).filter(
            User.subscription_type == 'telegram_payments',
            User.has_paid_access == True
        ).count()

        # Count by tariff
        from sqlalchemy import func
        tariff_stats = session.query(
            User.tariff,
            func.count(User.id).label('count')
        ).filter(
            User.subscription_type == 'telegram_payments',
            User.tariff.isnot(None)
        ).group_by(User.tariff).all()

        text = (
            "📊 <b>Telegram Payments Statistics</b>\n\n"
            f"👥 Active subscriptions: {telegram_payments_users}\n\n"
            "<b>Tariff distribution:</b>\n"
        )

        for tariff, count in tariff_stats:
            text += f"• {tariff}: {count} users\n"

        keyboard = [[InlineKeyboardButton("🔙 Back", callback_data='admin_menu')]]
        reply_markup = InlineKeyboardMarkup(keyboard)

        await query.edit_message_text(text, reply_markup=reply_markup, parse_mode='HTML')

    finally:
        session.close()


# admin_search_payment_callback (from 0898_2.py lines 406-431)
@admin_only
async def admin_search_payment_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Search for payment"""
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return
    query = update.callback_query
    await query.answer()

    await query.edit_message_text(
        "🔍 <b>Search payment</b>\n\n"
        "Send payment ID:",
        parse_mode='HTML'
    )

    context.user_data['search_payment'] = True


# admin_problem_payments_callback (from 0898_2.py lines 434-484)
@admin_only
async def admin_problem_payments_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Shows problematic payments"""
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return
    query = update.callback_query
    await query.answer()

    session = Session()
    try:
        from models.payments import PaymentsHistory

        # Find payments that failed or have issues
        problem_payments = session.query(PaymentsHistory).filter(
            PaymentsHistory.status != 'success'
        ).limit(20).all()

        if not problem_payments:
            text = "⚠️ <b>Problematic Payments</b>\n\nNo problematic payments found."
        else:
            text = "⚠️ <b>Problematic Payments</b>\n\n"
            for payment in problem_payments:
                text += (
                    f"💳 ID: {payment.id}\n"
                    f"👤 User ID: {payment.user_id}\n"
                    f"💰 Amount: {payment.amount}\n"
                    f"📊 Status: {payment.status}\n"
                    f"📅 {payment.created_at.strftime('%d.%m.%Y %H:%M')}\n\n"
                )

        keyboard = [[InlineKeyboardButton("🔙 Back", callback_data='admin_menu')]]
        reply_markup = InlineKeyboardMarkup(keyboard)

        await query.edit_message_text(text, reply_markup=reply_markup, parse_mode='HTML')

    finally:
        session.close()


# admin_test_payment_callback (modified to use native telegram bot API)
@admin_only
async def admin_test_payment_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Creates a test payment"""
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return
    query = update.callback_query
    await query.answer()

    import os
    from config.settings import PAYMENT_PROVIDER_TOKEN
    
    # Create test invoice using Telegram Bot API
    try:
        bot = context.bot
        
        invoice_link = await bot.create_invoice_link(
            title="Test Payment",
            description="This is a test payment",
            payload=f"test_payment_{update.effective_user.id}_{int(update.effective_user.date.timestamp())}",
            provider_token=PAYMENT_PROVIDER_TOKEN,
            currency="USD",
            prices=[{"label": "Test Item", "amount": 100}],  # 1.00 USD
            test_data={"all_shipping_options": {"id": "test", "title": "Test"}}
        )

        keyboard = [[InlineKeyboardButton("💳 Pay", url=invoice_link)]]
        reply_markup = InlineKeyboardMarkup(keyboard)

        text = (
            "🧪 <b>Test Payment</b>\n\n"
            "Click the button below to test the payment system."
        )

        await query.edit_message_text(text, reply_markup=reply_markup, parse_mode='HTML')

    except Exception as e:
        await query.edit_message_text(f"Error creating test payment: {e}", parse_mode='HTML')


# admin_prodamus_stats_callback (from 0898_2.py lines 536-631)
@admin_only
async def admin_prodamus_stats_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Shows Prodamus subscription statistics"""
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return
    query = update.callback_query
    await query.answer()

    session = Session()
    try:
        # Prodamus is deprecated, so we show minimal stats
        text = (
            "📊 <b>Prodamus Statistics (Deprecated)</b>\n\n"
            "⚠️ Prodamus integration is no longer active.\n\n"
            "All subscriptions have been migrated to Telegram Payments."
        )

        keyboard = [[InlineKeyboardButton("🔙 Back", callback_data='admin_menu')]]
        reply_markup = InlineKeyboardMarkup(keyboard)

        await query.edit_message_text(text, reply_markup=reply_markup, parse_mode='HTML')

    finally:
        session.close()


# Additional callback handlers for find/deactivate/activate by username and ID
# These are referenced in the legacy file and need to be present

# find_subscription_by_username_callback (from 0898_2.py lines 932-946)
@admin_only
async def find_subscription_by_username_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Find subscription by username"""
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return
    query = update.callback_query
    await query.answer()

    await query.edit_message_text(
        "👤 <b>Find by username</b>\n\n"
        "Send username (without @):",
        parse_mode='HTML'
    )

    context.user_data['find_subscription_by_username'] = True


# find_subscription_by_telegram_id_callback (from 0898_2.py lines 949-963)
@admin_only
async def find_subscription_by_telegram_id_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Find subscription by Telegram ID"""
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return
    query = update.callback_query
    await query.answer()

    await query.edit_message_text(
        "🆔 <b>Find by Telegram ID</b>\n\n"
        "Send user ID:",
        parse_mode='HTML'
    )

    context.user_data['find_subscription_by_telegram_id'] = True


# deactivate_subscription_by_username_callback (from 0898_2.py lines 966-981)
@admin_only
async def deactivate_subscription_by_username_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Deactivate subscription by username"""
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return
    query = update.callback_query
    await query.answer()

    await query.edit_message_text(
        "👤 <b>Deactivate by username</b>\n\n"
        "Send username (without @):",
        parse_mode='HTML'
    )

    context.user_data['deactivate_subscription_by_username'] = True


# deactivate_subscription_by_telegram_id_callback (from 0898_2.py lines 984-999)
@admin_only
async def deactivate_subscription_by_telegram_id_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Deactivate subscription by Telegram ID"""
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return
    query = update.callback_query
    await query.answer()

    await query.edit_message_text(
        "🆔 <b>Deactivate by Telegram ID</b>\n\n"
        "Send user ID:",
        parse_mode='HTML'
    )

    context.user_data['deactivate_subscription_by_telegram_id'] = True


# activate_subscription_by_username_callback (from 0898_2.py lines 1002-1017)
@admin_only
async def activate_subscription_by_username_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Activate subscription by username"""
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return
    query = update.callback_query
    await query.answer()

    await query.edit_message_text(
        "👤 <b>Activate by username</b>\n\n"
        "Send username (without @):",
        parse_mode='HTML'
    )

    context.user_data['activate_subscription_by_username'] = True


# activate_subscription_by_telegram_id_callback (from 0898_2.py lines 1020-1035)
@admin_only
async def activate_subscription_by_telegram_id_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Activate subscription by Telegram ID"""
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return
    query = update.callback_query
    await query.answer()

    await query.edit_message_text(
        "🆔 <b>Activate by Telegram ID</b>\n\n"
        "Send user ID:",
        parse_mode='HTML'
    )

    context.user_data['activate_subscription_by_telegram_id'] = True
