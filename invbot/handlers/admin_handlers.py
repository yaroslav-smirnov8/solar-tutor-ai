# Admin command handlers
from telegram import Update
from telegram.constants import ChatType
from telegram.ext import ContextTypes
from ..models.user import User
from ..models.database import Session
from ..config.settings import ADMIN_IDS
from ..utils.decorators import admin_only
from ..utils.keyboards import admin_menu_keyboard
import logging

logger = logging.getLogger(__name__)


@admin_only
async def admin_menu_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Main admin menu handler"""
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return
    query = update.callback_query
    await query.answer()

    message_text = (
        "🔐 <b>Administrator Panel</b>\n\n"
        "Select action:\n\n"
        "📊 <b>Statistics</b>\n"
        "• General statistics\n"
        "• Payment statistics\n"
        "• Subscription statistics\n\n"
        "💳 <b>Subscription Management</b>\n"
        "• Activate access\n"
        "• Check payments\n"
        "• Manage subscriptions\n\n"
        "🛡️ <b>Security</b>\n"
        "• Security statistics\n"
        "• Blocked users\n"
        "• Error monitoring\n\n"
        "⚙️ <b>System</b>\n"
        "• System settings\n"
        "• API key management\n"
        "• Performance monitoring"
    )

    await query.edit_message_text(
        message_text,
        reply_markup=admin_menu_keyboard(),
        parse_mode='HTML'
    )


def register_admin_handlers(application):
    """Register admin command handlers"""
    from telegram.ext import CommandHandler, CallbackQueryHandler
    from ..handlers.admin_handlers import admin_menu_handler
    
    # Register admin command
    application.add_handler(CommandHandler('admin', admin_menu_handler))
    
    # Register callback handlers for admin menu
    application.add_handler(CallbackQueryHandler(admin_menu_handler, pattern='^admin_menu$'))
    # Other admin callbacks would be added here