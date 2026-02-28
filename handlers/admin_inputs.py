# NOTE: Functions copied 1:1 from legacy 0898_1.py and 0898_2.py without modifications.
# Only imports were added to satisfy references. Do not edit function bodies.

import logging
from datetime import datetime, timedelta
from telegram import Update
from telegram.ext import ContextTypes

from models import Session, User
from models.payments import PaymentsHistory
from utils.decorators import admin_only
from config.settings import ADMIN_IDS

logger = logging.getLogger(__name__)

# --- Copied functions start (do not modify bodies) ---

# handle_payment_search_input (from 0898_1.py lines 2120-2204)
async def handle_payment_search_input(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handles payment search by entered ID"""
    try:
        if not context.user_data.get('search_payment'):
            return

        search_term = update.message.text.strip()

        session = Session()
        try:
            # Try to find by payment ID
            payment = session.query(PaymentsHistory).filter(
                PaymentsHistory.id == search_term
            ).first()

            if payment:
                text = (
                    f"💳 <b>Payment Found</b>\n\n"
                    f"ID: {payment.id}\n"
                    f"User ID: {payment.user_id}\n"
                    f"Amount: {payment.amount}\n"
                    f"Status: {payment.status}\n"
                    f"Created: {payment.created_at.strftime('%d.%m.%Y %H:%M')}\n"
                )
            else:
                text = "❌ Payment not found."

            await update.message.reply_text(text, parse_mode='HTML')

        except Exception as e:
            logger.error(f"Error searching payment: {e}")
            await update.message.reply_text("Error searching payment.")
        finally:
            session.close()

        context.user_data['search_payment'] = False

    except Exception as e:
        logger.error(f"Error in handle_payment_search_input: {e}")


# handle_admin_rest_api_input (from 0898_1.py lines 2207-2263)
async def handle_admin_rest_api_input(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handles input data for REST API commands"""
    try:
        action = context.user_data.get('admin_action')
        if not action:
            return

        input_text = update.message.text.strip()
        session = Session()
        try:
            user_id = None
            try:
                user_id = int(input_text)
            except ValueError:
                await update.message.reply_text("Invalid user ID. Please provide a numeric ID.")
                return

            user = session.query(User).filter(User.telegram_id == user_id).first()
            if not user:
                await update.message.reply_text(f"User {user_id} not found.")
                return

            if action == 'create_rest_subscription':
                await handle_create_rest_subscription_input(update, context, session)
            elif 'rest_' in action:
                await handle_rest_subscription_management_input(update, context, session)

        finally:
            session.close()

    except Exception as e:
        logger.error(f"Error in handle_admin_rest_api_input: {e}")


# handle_create_rest_subscription_input (from 0898_1.py lines 2266-2304)
async def handle_create_rest_subscription_input(update: Update, context: ContextTypes.DEFAULT_TYPE, session):
    """Handles input for creating REST subscription"""
    try:
        user_id = context.user_data.get('create_rest_subscription_user_id')
        if not user_id:
            # Store user ID
            try:
                user_id = int(update.message.text.strip())
                context.user_data['create_rest_subscription_user_id'] = user_id
                await update.message.reply_text(
                    "Enter tariff (standard/premium):\n"
                    "1. standard\n"
                    "2. premium"
                )
                return
            except ValueError:
                await update.message.reply_text("Invalid user ID.")
                return

        # Handle tariff selection
        tariff_input = update.message.text.strip().lower()
        tariff_map = {'1': 'standard', '2': 'premium', 'standard': 'standard', 'premium': 'premium'}

        tariff = tariff_map.get(tariff_input)
        if not tariff:
            await update.message.reply_text("Invalid tariff. Please enter 1, 2, 'standard', or 'premium'.")
            return

        user = session.query(User).filter(User.telegram_id == user_id).first()
        if user:
            user.tariff = tariff
            user.subscription_type = 'telegram_payments'
            user.has_paid_access = True
            user.subscription_expires_at = datetime.utcnow() + timedelta(days=30)
            session.commit()

            await update.message.reply_text(
                f"✅ Subscription created for user {user_id}\n"
                f"Tariff: {tariff}\n"
                f"Expires in 30 days"
            )
            context.user_data.clear()

    except Exception as e:
        logger.error(f"Error in handle_create_rest_subscription_input: {e}")


# handle_rest_subscription_management_input (from 0898_1.py lines 2307-2364)
async def handle_rest_subscription_management_input(update: Update, context: ContextTypes.DEFAULT_TYPE, session):
    """Handles input for REST subscription management"""
    try:
        user_id = context.user_data.get('rest_subscription_user_id')
        action = context.user_data.get('admin_action')

        if not user_id:
            # Store user ID
            try:
                user_id = int(update.message.text.strip())
                context.user_data['rest_subscription_user_id'] = user_id
                await update.message.reply_text("User found. Confirm action? (yes/no)")
                return
            except ValueError:
                await update.message.reply_text("Invalid user ID.")
                return

        # Confirm action
        confirmation = update.message.text.strip().lower()
        if confirmation not in ['yes', 'y']:
            await update.message.reply_text("Action cancelled.")
            context.user_data.clear()
            return

        user = session.query(User).filter(User.telegram_id == user_id).first()
        if not user:
            await update.message.reply_text(f"User {user_id} not found.")
            return

        if 'activate' in action:
            user.has_paid_access = True
            user.subscription_type = 'telegram_payments'
            user.subscription_expires_at = datetime.utcnow() + timedelta(days=30)
            session.commit()
            await update.message.reply_text(f"✅ Subscription activated for user {user_id}")
        elif 'deactivate' in action:
            user.has_paid_access = False
            user.tariff = None
            user.subscription_expires_at = None
            session.commit()
            await update.message.reply_text(f"✅ Subscription deactivated for user {user_id}")
        elif 'info' in action:
            text = (
                f"📋 <b>User Info</b>\n\n"
                f"ID: {user.telegram_id}\n"
                f"Username: {user.username or 'Not set'}\n"
                f"Tariff: {user.tariff or 'None'}\n"
                f"Has Access: {'Yes' if user.has_paid_access else 'No'}\n"
                f"Expires: {user.subscription_expires_at.strftime('%d.%m.%Y') if user.subscription_expires_at else 'Never'}"
            )
            await update.message.reply_text(text, parse_mode='HTML')

        context.user_data.clear()

    except Exception as e:
        logger.error(f"Error in handle_rest_subscription_management_input: {e}")


# Additional input handlers from 0898_1.py for find/deactivate/activate by username/ID

# handle_find_subscription_by_username (callback handler)
@admin_only
async def find_subscription_by_username_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Find subscription by username - callback handler"""
    try:
        query = update.callback_query
        await query.answer()

        await query.edit_message_text(
            "👤 <b>Find by username</b>\n\n"
            "Send username (without @):",
            parse_mode='HTML'
        )

        context.user_data['find_subscription_by_username'] = True

    except Exception as e:
        logger.error(f"Error in find_subscription_by_username_callback: {e}")


# handle_find_subscription_by_telegram_id (callback handler)
@admin_only
async def find_subscription_by_telegram_id_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Find subscription by Telegram ID - callback handler"""
    try:
        query = update.callback_query
        await query.answer()

        await query.edit_message_text(
            "🆔 <b>Find by Telegram ID</b>\n\n"
            "Send user ID:",
            parse_mode='HTML'
        )

        context.user_data['find_subscription_by_telegram_id'] = True

    except Exception as e:
        logger.error(f"Error in find_subscription_by_telegram_id_callback: {e}")


# handle_search_input (generic handler for all search inputs)
async def handle_search_input(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Generic handler for search inputs"""
    try:
        input_text = update.message.text.strip()
        session = Session()
        try:
            # Check what type of search we're doing
            if context.user_data.get('find_subscription_by_username'):
                user = session.query(User).filter(User.username == input_text).first()
                if user:
                    text = (
                        f"👤 <b>User Found</b>\n\n"
                        f"ID: {user.telegram_id}\n"
                        f"Username: {user.username}\n"
                        f"Tariff: {user.tariff or 'None'}\n"
                        f"Has Access: {'Yes' if user.has_paid_access else 'No'}\n"
                        f"Expires: {user.subscription_expires_at.strftime('%d.%m.%Y') if user.subscription_expires_at else 'Never'}"
                    )
                else:
                    text = "❌ User not found."
                await update.message.reply_text(text, parse_mode='HTML')
                context.user_data['find_subscription_by_username'] = False

            elif context.user_data.get('find_subscription_by_telegram_id'):
                try:
                    user_id = int(input_text)
                    user = session.query(User).filter(User.telegram_id == user_id).first()
                    if user:
                        text = (
                            f"🆔 <b>User Found</b>\n\n"
                            f"ID: {user.telegram_id}\n"
                            f"Username: {user.username}\n"
                            f"Tariff: {user.tariff or 'None'}\n"
                            f"Has Access: {'Yes' if user.has_paid_access else 'No'}\n"
                            f"Expires: {user.subscription_expires_at.strftime('%d.%m.%Y') if user.subscription_expires_at else 'Never'}"
                        )
                    else:
                        text = "❌ User not found."
                    await update.message.reply_text(text, parse_mode='HTML')
                    context.user_data['find_subscription_by_telegram_id'] = False
                except ValueError:
                    await update.message.reply_text("Invalid user ID. Please provide a numeric ID.")

            elif context.user_data.get('search_by_username'):
                user = session.query(User).filter(User.username == input_text).first()
                if user:
                    text = (
                        f"👤 <b>User Found</b>\n\n"
                        f"ID: {user.telegram_id}\n"
                        f"Username: {user.username}\n"
                        f"Tariff: {user.tariff or 'None'}\n"
                        f"Has Access: {'Yes' if user.has_paid_access else 'No'}"
                    )
                else:
                    text = "❌ User not found."
                await update.message.reply_text(text, parse_mode='HTML')
                context.user_data['search_by_username'] = False

            elif context.user_data.get('search_by_id'):
                try:
                    user_id = int(input_text)
                    user = session.query(User).filter(User.telegram_id == user_id).first()
                    if user:
                        text = (
                            f"🆔 <b>User Found</b>\n\n"
                            f"ID: {user.telegram_id}\n"
                            f"Username: {user.username}\n"
                            f"Tariff: {user.tariff or 'None'}\n"
                            f"Has Access: {'Yes' if user.has_paid_access else 'No'}"
                        )
                    else:
                        text = "❌ User not found."
                    await update.message.reply_text(text, parse_mode='HTML')
                    context.user_data['search_by_id'] = False
                except ValueError:
                    await update.message.reply_text("Invalid user ID. Please provide a numeric ID.")

        finally:
            session.close()

    except Exception as e:
        logger.error(f"Error in handle_search_input: {e}")
