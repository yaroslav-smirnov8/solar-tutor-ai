"""Admin subscription and payment management callbacks"""
# Comprehensive admin panel management for subscriptions, payments, and Prodamus
# All functions extracted with 100% logic and naming preservation

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.constants import ChatType
from telegram.ext import ContextTypes, ConversationHandler
from models import Session, User, ScheduledMessage
from config.settings import ADMIN_IDS, IMAGES_FOLDER
from utils.decorators import admin_only
from core.keyboards import main_menu_keyboard
from utils.helpers import get_user_subscription_info, show_user_subscription_info, deactivate_user_subscription, activate_user_subscription, safe_edit_message_text, admin_menu_keyboard
from security.security_logger import centralized_security_logger as security_logger
import logging
import asyncio
import os
from datetime import datetime
from sqlalchemy import or_, and_

logger = logging.getLogger(__name__)


@admin_only
async def admin_subscription_management_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Main subscription management menu for admins"""
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return
    query = update.callback_query
    await query.answer()

    keyboard = [
        [InlineKeyboardButton("👤 User Search", callback_data='admin_search_user')],
        [InlineKeyboardButton("📊 Subscription Stats", callback_data='admin_subscription_stats')],
        [InlineKeyboardButton("🎁 Active Gifts", callback_data='admin_active_gifts')],
        [InlineKeyboardButton("🔙 Back", callback_data='admin_menu')]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)

    message_text = (
        "💳 <b>Subscription Management</b>\n\n"
        "Select an action:\n\n"
        "👤 <b>User Search</b> - find and manage subscription\n"
        "📊 <b>Statistics</b> - general subscription statistics\n"
        "🎁 <b>Gifts</b> - active gift subscriptions"
    )

    await query.edit_message_text(message_text, reply_markup=reply_markup, parse_mode='HTML')


# === TELEGRAM PAYMENTS MANAGEMENT ===

@admin_only
async def admin_telegram_payments_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Main Telegram Payments management menu"""
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return
    query = update.callback_query
    await query.answer()

    reply_markup = InlineKeyboardMarkup([
        [InlineKeyboardButton("🔙 Back", callback_data='admin_subscription_management')]
    ])

    await query.edit_message_text(
        "Demo mode: payments are disabled.",
        reply_markup=reply_markup
    )


# === PRODAMUS SUBSCRIPTION MANAGEMENT (DEPRECATED) ===

@admin_only
async def admin_prodamus_management_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Main Prodamus subscription management menu (deprecated)"""
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return
    query = update.callback_query
    await query.answer()

    reply_markup = InlineKeyboardMarkup([
        [InlineKeyboardButton("🔙 Back", callback_data='admin_menu')]
    ])

    await query.edit_message_text(
        "Demo mode: subscription payments are disabled.",
        reply_markup=reply_markup
    )


@admin_only
async def admin_rest_api_management_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """REST API subscription management menu"""
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return
    query = update.callback_query
    await query.answer()

    reply_markup = InlineKeyboardMarkup([
        [InlineKeyboardButton("🔙 Back", callback_data='admin_subscription_management')]
    ])

    await query.edit_message_text(
        "Demo mode: subscription payments are disabled.",
        reply_markup=reply_markup
    )


@admin_only
async def admin_create_rest_subscription_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Creating subscription via REST API"""
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return
    query = update.callback_query
    await query.answer()

    await query.edit_message_text(
        "👤 <b>Creating REST API subscription</b>\n\n"
        "Enter user's Telegram ID:",
        parse_mode='HTML'
    )

    context.user_data['admin_action'] = 'create_rest_subscription'
    context.user_data['admin_step'] = 'user_id'


@admin_only
async def admin_manage_rest_subscription_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Managing existing REST API subscription"""
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return
    query = update.callback_query
    await query.answer()

    action = query.data.split('_')[-1]  # activate, deactivate, info, etc.

    action_names = {
        'activate': 'Activating',
        'deactivate': 'Deactivating',
        'info': 'Subscription information for'
    }
    action_name = action_names.get(action, 'Subscription')

    await query.edit_message_text(
        f"👤 <b>{action_name} subscription</b>\n\n"
        "Enter user's Telegram ID:",
        parse_mode='HTML'
    )

    context.user_data['admin_action'] = f'rest_{action}_subscription'
    context.user_data['admin_step'] = 'user_id'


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
        [InlineKeyboardButton("🔙 Back", callback_data='admin_subscription_management')]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)

    await query.edit_message_text(
        "🔍 <b>Find subscription</b>\n\nSelect search method:",
        reply_markup=reply_markup,
        parse_mode='HTML'
    )

    context.user_data['prodamus_action'] = 'find'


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
        [InlineKeyboardButton("🔙 Back", callback_data='admin_subscription_management')]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)

    await query.edit_message_text(
        "✅ <b>Activate subscription</b>\n\nSelect user search method:",
        reply_markup=reply_markup,
        parse_mode='HTML'
    )

    context.user_data['prodamus_action'] = 'activate'



@admin_only
async def admin_menu_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Shows main admin menu"""
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return
    query = update.callback_query
    await query.answer()

    message_text = "🛠️ <b>Admin Panel</b>\n\nSelect an action:"

    await safe_edit_message_text(
        query,
        message_text,
        reply_markup=admin_menu_keyboard(),
        parse_mode='HTML'
    )


@admin_only
async def admin_edit_messages_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    session = Session()
    try:
        scheduled_messages = session.query(ScheduledMessage).filter(ScheduledMessage.is_sent == False).all()

        if scheduled_messages:
            message_text = "📋 <b>List of scheduled messages:</b>\n\n"
            for i, message in enumerate(scheduled_messages, start=1):
                # Show more information about message
                text_preview = message.message_text[:50] + "..." if len(message.message_text) > 50 else message.message_text
                has_image = "📷" if message.message_photo_path else ""
                message_text += f"{i}. {message.scheduled_at.strftime('%d.%m.%Y %H:%M')} {has_image}\n"
                message_text += f"   {text_preview}\n\n"

            # Create keyboard with edit and delete buttons for each message
            keyboard = []
            for i, message in enumerate(scheduled_messages, start=1):
                # Add row with edit and delete buttons for each message
                keyboard.append([
                    InlineKeyboardButton(f"✏️ Edit {i}", callback_data=f"edit_message_{message.id}"),
                    InlineKeyboardButton(f"🗑️ Delete {i}", callback_data=f"delete_message_{message.id}")
                ])

            # Add "Back" button
            keyboard.append([InlineKeyboardButton("🔙 Back", callback_data='admin_menu')])
            reply_markup = InlineKeyboardMarkup(keyboard)

            new_message = await query.message.reply_text(message_text, reply_markup=reply_markup)
            await query.message.delete()
            context.user_data['admin_message_id'] = new_message.message_id
        else:
            await query.message.reply_text("No scheduled messages.", reply_markup=admin_menu_keyboard())
            await query.message.delete()

    except Exception as e:
        logger.error(f"Error getting list of scheduled messages: {e}")
        await query.message.reply_text("An error occurred while getting the message list.",
                                       reply_markup=admin_menu_keyboard())
        await query.message.delete()

    finally:
        session.close()


@admin_only
async def delete_message_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Deletes a scheduled message"""
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return
    query = update.callback_query
    await query.answer()

    # Safely extract message_id with validation
    try:
        parts = query.data.split("_")
        if len(parts) < 3:
            raise ValueError("Invalid callback data format")
        message_id = int(parts[2])
        if message_id <= 0:
            raise ValueError("Invalid message ID")
    except (ValueError, IndexError) as e:
        logger.warning(f"Incorrect callback data for deletion: {query.data}, error: {e}")
        await safe_edit_message_text(query, "Invalid request.", reply_markup=admin_menu_keyboard())
        return

    session = Session()
    try:
        message = session.query(ScheduledMessage).filter(ScheduledMessage.id == message_id).first()
        if message:
            # Show message information before deletion
            delete_text = f"🗑️ <b>Delete Confirmation</b>\n\n"
            delete_text += f"<b>Message to delete:</b>\n"

            if message.message_text:
                delete_text += f"📝 <b>Text:</b> {message.message_text[:100]}{'...' if len(message.message_text) > 100 else ''}\n"

            if message.message_photo_path:
                delete_text += f"📷 <b>Image:</b> Attached\n"
                if message.message_photo_caption:
                    delete_text += f"<b>Caption:</b> {message.message_photo_caption[:50]}{'...' if len(message.message_photo_caption) > 50 else ''}\n"

            delete_text += f"🕐 <b>Scheduled time:</b> {message.scheduled_at.strftime('%d.%m.%Y at %H:%M')}\n\n"
            delete_text += "⚠️ <b>Warning:</b> This action cannot be undone!"

            # Create confirmation keyboard
            keyboard = [
                [InlineKeyboardButton("✅ Yes, Delete", callback_data=f"confirm_delete_{message_id}")],
                [InlineKeyboardButton("❌ Cancel", callback_data='admin_edit_messages')]
            ]
            reply_markup = InlineKeyboardMarkup(keyboard)

            await safe_edit_message_text(query, delete_text, reply_markup=reply_markup, parse_mode='HTML')
        else:
            await safe_edit_message_text(query, "Message not found.", reply_markup=admin_menu_keyboard())

    except Exception as e:
        logger.error(f"Error preparing message deletion: {e}")
        await safe_edit_message_text(query, "An error occurred while preparing message deletion.", reply_markup=admin_menu_keyboard())

    finally:
        session.close()


@admin_only
async def confirm_delete_message_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Confirms and executes deletion of a scheduled message"""
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return
    query = update.callback_query
    await query.answer()

    # Safely extract message_id with validation
    try:
        parts = query.data.split("_")
        if len(parts) < 3:
            raise ValueError("Invalid callback data format")
        message_id = int(parts[2])
        if message_id <= 0:
            raise ValueError("Invalid message ID")
    except (ValueError, IndexError) as e:
        logger.warning(f"Incorrect callback data for confirming deletion: {query.data}, error: {e}")
        await safe_edit_message_text(query, "Invalid request.", reply_markup=admin_menu_keyboard())
        return

    session = Session()
    try:
        message = session.query(ScheduledMessage).filter(ScheduledMessage.id == message_id).first()
        if message:
            # Safe deletion of image file
            if message.message_photo_path:
                # Check that the path is in the allowed directory
                safe_path = os.path.abspath(message.message_photo_path)
                images_folder = os.path.abspath(IMAGES_FOLDER)

                if safe_path.startswith(images_folder) and os.path.exists(safe_path):
                    try:
                        os.remove(safe_path)
                        logger.info(f"Deleted image file: {safe_path}")
                    except Exception as e:
                        logger.warning(f"Failed to delete image file {safe_path}: {e}")
                else:
                    logger.warning(f"Attempt to delete file outside allowed directory: {message.message_photo_path}")

            # Delete message from database
            session.delete(message)
            session.commit()

            await safe_edit_message_text(
                query,
                "✅ <b>Message successfully deleted!</b>\n\nScheduled message has been completely removed from the system.",
                reply_markup=admin_menu_keyboard(),
                parse_mode='HTML'
            )
            logger.info(f"Deleted scheduled message with ID: {message_id}")
        else:
            await safe_edit_message_text(query, "Message not found.", reply_markup=admin_menu_keyboard())

    except Exception as e:
        logger.error(f"Error deleting message: {e}")
        await safe_edit_message_text(query, "An error occurred while deleting the message.", reply_markup=admin_menu_keyboard())

    finally:
        session.close()


@admin_only
async def edit_message_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return
    query = update.callback_query
    await query.answer()

    # Safely extract message_id with validation
    try:
        parts = query.data.split("_")
        if len(parts) < 3:
            raise ValueError("Invalid callback data format")
        message_id = int(parts[2])
        if message_id <= 0:
            raise ValueError("Invalid message ID")
    except (ValueError, IndexError) as e:
        logger.warning(f"Incorrect callback data for editing: {query.data}, error: {e}")
        await safe_edit_message_text(query, "Invalid request.", reply_markup=admin_menu_keyboard())
        return ConversationHandler.END

    context.user_data['editing_message_id'] = message_id

    session = Session()
    try:
        message = session.query(ScheduledMessage).filter(ScheduledMessage.id == message_id).first()
        if message:
            # Form message for editing
            edit_text = f"📝 <b>Edit Message</b>\n\n"

            # Show current text
            if message.message_text:
                edit_text += f"<b>Current text:</b>\n{message.message_text}\n\n"

            # Show image information
            if message.message_photo_path:
                edit_text += f"📷 <b>Image:</b> Attached\n"
                if message.message_photo_caption:
                    edit_text += f"<b>Image caption:</b> {message.message_photo_caption}\n"
                edit_text += "\n⚠️ <b>Important:</b> Image will remain unchanged. Only text will be edited.\n\n"

            edit_text += "✏️ <b>Enter new message text:</b>"

            await safe_edit_message_text(query, edit_text, parse_mode='HTML')
            return 'WAITING_EDITED_MESSAGE'
        else:
            await safe_edit_message_text(query, "Message not found.")
            return ConversationHandler.END

    except Exception as e:
        logger.error(f"Error getting message for editing: {e}")
        await safe_edit_message_text(query, "An error occurred while getting the message.")
        return ConversationHandler.END

    finally:
        session.close()


async def save_edited_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    edited_message_text = update.message.text
    message_id = context.user_data.get('editing_message_id')

    if not message_id:
        await update.message.reply_text("An error occurred while saving the message.")
        return ConversationHandler.END

    session = Session()
    try:
        message = session.query(ScheduledMessage).filter(ScheduledMessage.id == message_id).first()
        if message:
            # Save only text, image remains unchanged
            message.message_text = edited_message_text
            session.commit()

            # Form informative message about successful editing
            success_text = "✅ <b>Message successfully edited!</b>\n\n"
            success_text += f"<b>New text:</b> {edited_message_text}\n\n"

            if message.message_photo_path:
                success_text += "📷 <b>Image:</b> Saved without changes\n"
                if message.message_photo_caption:
                    success_text += f"<b>Caption:</b> {message.message_photo_caption}\n"

            success_text += f"\n🕐 <b>Sending time:</b> {message.scheduled_at.strftime('%d.%m.%Y at %H:%M')}"

            await update.message.reply_text(success_text, reply_markup=admin_menu_keyboard(), parse_mode='HTML')
        else:
            await update.message.reply_text("Message not found.", reply_markup=admin_menu_keyboard())

    except Exception as e:
        logger.error(f"Error saving edited message: {e}")
        await update.message.reply_text("An error occurred while saving the message.",
                                        reply_markup=admin_menu_keyboard())

    finally:
        session.close()
        context.user_data.clear()

    return ConversationHandler.END
