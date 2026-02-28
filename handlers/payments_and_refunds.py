# NOTE: Functions copied 1:1 from legacy 0898_3.py without modifications.
# Only imports were added to satisfy references. Do not edit function bodies.

import logging
from datetime import datetime
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes
from telegram.constants import ChatType

logger = logging.getLogger(__name__)

# --- Copied functions start (do not modify bodies) ---
from models import Session, User
from models.payments import RefundsHistory
from config.settings import ADMIN_IDS
from utils.helpers import get_user_subscription_info

# telegram_payments_pre_checkout (from 0898_3.py lines 1900-1963)
async def telegram_payments_pre_checkout(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Pre-checkout payment handler"""
    try:
        query = update.pre_checkout_query
        if not query:
            return

        await query.answer(ok=False, error_message="Demo mode: payments are disabled.")
        return

    except Exception as e:
        logger.error(f"💥 Error in pre_checkout handler: {e}", exc_info=True)
        try:
            query = update.pre_checkout_query
            if query:
                await query.answer(ok=False, error_message="Demo mode: payments are disabled.")
        except:
            logger.error("Failed to answer pre-checkout query with error")


# telegram_payments_successful_payment (from 0898_3.py lines 1966-2081)
async def telegram_payments_successful_payment(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Successful payment handler"""
    try:
        if not update.message:
            return

        await update.message.reply_text("Demo mode: payments are disabled.")
        return

    except Exception as e:
        logger.error(f"💥 Error in successful payment handler: {e}")


# admin_refund_management_callback (from 0898_3.py lines 2806-2830)
from utils.decorators import admin_only

@admin_only
async def admin_refund_management_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Shows refund management menu"""
    try:
        if update.callback_query.message.chat.type != 'private':
            return

        query = update.callback_query
        await query.answer()

        reply_markup = InlineKeyboardMarkup([
            [InlineKeyboardButton("🔙 Back", callback_data='admin_menu')]
        ])
        await query.edit_message_text(
            "Demo mode: refunds are not available.",
            reply_markup=reply_markup
        )
        return

        keyboard = [
            [InlineKeyboardButton("🔍 Search for refund", callback_data='admin_search_for_refund')],
            [InlineKeyboardButton("📊 Refund statistics", callback_data='admin_refund_stats')],
            [InlineKeyboardButton("📜 Refund history", callback_data='admin_refund_history')],
            [InlineKeyboardButton("🔙 Back", callback_data='admin_menu')]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)

        text = (
            "💰 <b>Refund Management</b>\n\n"
            "Select an action:\n\n"
            "🔍 <b>Search</b> - find payment for refund\n"
            "📊 <b>Statistics</b> - refund statistics\n"
            "📜 <b>History</b> - refund history"
        )

        await query.edit_message_text(text, reply_markup=reply_markup, parse_mode='HTML')
    except Exception as e:
        logger.error(f"Error in admin_refund_management_callback: {e}")


# admin_search_for_refund_callback (from 0898_3.py lines 2832-2852)
@admin_only
async def admin_search_for_refund_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Shows search for refund menu"""
    try:
        if update.callback_query.message.chat.type != 'private':
            return

        query = update.callback_query
        await query.answer()

        await query.edit_message_text(
            "Demo mode: refunds are not available.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data='admin_menu')]])
        )
        return

        text = (
            "🔍 <b>Search for Refund</b>\n\n"
            "Send payment ID or user ID to search:\n"
            "Example: 1234567890 or user_123456789"
        )

        context.user_data['searching_for_refund'] = True

        await query.edit_message_text(text, parse_mode='HTML')
    except Exception as e:
        logger.error(f"Error in admin_search_for_refund_callback: {e}")


# handle_refund_search_input (from 0898_3.py lines 2853-2970)
async def handle_refund_search_input(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handles input data for user search for refund"""
    try:
        if not context.user_data.get('searching_for_refund'):
            return

        context.user_data['searching_for_refund'] = False
        await update.message.reply_text("Demo mode: refunds are not available.")
        return

        search_term = update.message.text.strip()
        query = None

        session = Session()
        try:
            # Try to find by payment ID first
            refund = session.query(RefundsHistory).filter(
                RefundsHistory.payment_id == search_term
            ).first()

            if refund:
                query = refund
            else:
                # Try to find by user ID
                try:
                    user_id = int(search_term.replace('user_', ''))
                    user = session.query(User).filter(User.telegram_id == user_id).first()
                    if user:
                        refunds = session.query(RefundsHistory).filter(
                            RefundsHistory.user_id == user_id
                        ).all()
                        if refunds:
                            query = refunds
                except ValueError:
                    pass

            if query:
                # Format result
                if isinstance(query, list):
                    text = "📋 <b>Search Results</b>\n\n"
                    for refund in query[:10]:  # Show first 10
                        text += (
                            f"💳 Payment ID: {refund.payment_id}\n"
                            f"👤 User ID: {refund.user_id}\n"
                            f"💰 Amount: {refund.amount}\n"
                            f"📅 Date: {refund.created_at}\n"
                            f"📊 Status: {refund.status}\n\n"
                        )
                else:
                    text = (
                        f"💳 <b>Refund Found</b>\n\n"
                        f"Payment ID: {query.payment_id}\n"
                        f"User ID: {query.user_id}\n"
                        f"Amount: {query.amount}\n"
                        f"Date: {query.created_at}\n"
                        f"Status: {query.status}\n"
                        f"Reason: {query.reason}\n"
                    )
            else:
                text = "❌ No refunds found for this search term."

            await update.message.reply_text(text, parse_mode='HTML')

        except Exception as e:
            logger.error(f"Error searching for refund: {e}")
            await update.message.reply_text("Error searching for refund.")
        finally:
            session.close()

        context.user_data['searching_for_refund'] = False

    except Exception as e:
        logger.error(f"Error in handle_refund_search_input: {e}")


# admin_confirm_refund_callback (from 0898_3.py lines 2971-3046)
@admin_only
async def admin_confirm_refund_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Shows refund confirmation"""
    try:
        if update.callback_query.message.chat.type != 'private':
            return

        query = update.callback_query
        await query.answer()

        await query.edit_message_text(
            "Demo mode: refunds are not available.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data='admin_menu')]])
        )
        return

        # Extract payment ID from callback data
        payment_id = query.data.split('_')[-1]

        session = Session()
        try:
            refund = session.query(RefundsHistory).filter(
                RefundsHistory.payment_id == payment_id
            ).first()

            if not refund:
                await query.edit_message_text("Refund not found.", parse_mode='HTML')
                return

            text = (
                f"💰 <b>Refund Confirmation</b>\n\n"
                f"Payment ID: {refund.payment_id}\n"
                f"User ID: {refund.user_id}\n"
                f"Amount: {refund.amount}\n\n"
                f"⚠️ <b>Warning:</b> This action will:\n"
                f"- Cancel the subscription\n"
                f"- Revoke access for the user\n"
                f"- Process the refund\n\n"
                f"Are you sure you want to proceed?"
            )

            keyboard = [
                [InlineKeyboardButton("✅ Confirm Refund", callback_data=f'admin_execute_refund_{refund.payment_id}')],
                [InlineKeyboardButton("❌ Cancel", callback_data='admin_refund_management')]
            ]
            reply_markup = InlineKeyboardMarkup(keyboard)

            await query.edit_message_text(text, reply_markup=reply_markup, parse_mode='HTML')

        finally:
            session.close()

    except Exception as e:
        logger.error(f"Error in admin_confirm_refund_callback: {e}")


# admin_execute_refund_callback (from 0898_3.py lines 3048-3191)
@admin_only
async def admin_execute_refund_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Executes refund with subscription cancellation"""
    try:
        if update.callback_query.message.chat.type != 'private':
            return

        query = update.callback_query
        await query.answer()

        await query.edit_message_text(
            "Demo mode: refunds are not available.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data='admin_menu')]])
        )
        return

        # Extract payment ID from callback data
        payment_id = query.data.split('_')[-1]

        session = Session()
        try:
            refund = session.query(RefundsHistory).filter(
                RefundsHistory.payment_id == payment_id
            ).first()

            if not refund:
                await query.edit_message_text("Refund not found.", parse_mode='HTML')
                return

            # Find user
            user = session.query(User).filter(User.telegram_id == refund.user_id).first()
            if user:
                # Cancel subscription
                user.has_paid_access = False
                user.tariff = None
                user.subscription_type = 'free'
                user.subscription_expires_at = None

            # Update refund status
            refund.status = 'processed'
            refund.processed_at = datetime.utcnow()
            refund.processed_by = update.effective_user.id

            session.commit()

            # Send notification to user
            if user:
                from utils.limits_and_subscriptions import send_subscription_notification
                await send_subscription_notification(
                    context.bot,
                    user.telegram_id,
                    "subscription_cancelled",
                    expires_at=datetime.utcnow(),
                    reason="Refund processed by administrator"
                )

            # Notify all admins
            notify_all_admins_about_refund(context.bot, {
                'payment_id': payment_id,
                'user_id': refund.user_id,
                'amount': refund.amount
            }, update.effective_user.id)

            text = (
                f"✅ <b>Refund Processed</b>\n\n"
                f"Payment ID: {payment_id}\n"
                f"User ID: {refund.user_id}\n"
                f"Amount: {refund.amount}\n\n"
                f"Subscription has been cancelled and access revoked."
            )

            keyboard = [[InlineKeyboardButton("🔙 Back", callback_data='admin_refund_management')]]
            reply_markup = InlineKeyboardMarkup(keyboard)

            await query.edit_message_text(text, reply_markup=reply_markup, parse_mode='HTML')

        except Exception as e:
            session.rollback()
            logger.error(f"Error executing refund: {e}")
            await query.edit_message_text("Error processing refund.", parse_mode='HTML')
        finally:
            session.close()

    except Exception as e:
        logger.error(f"Error in admin_execute_refund_callback: {e}")


# notify_all_admins_about_refund (from 0898_3.py lines 3193-3237)
async def notify_all_admins_about_refund(bot, refund_result: dict, initiator_admin_id: int):
    """Notifies all admins about completed refund"""
    return
    try:
        payment_id = refund_result.get('payment_id', 'Unknown')
        user_id = refund_result.get('user_id', 'Unknown')
        amount = refund_result.get('amount', 'Unknown')

        text = (
            f"💰 <b>Refund Processed</b>\n\n"
            f"Payment ID: {payment_id}\n"
            f"User ID: {user_id}\n"
            f"Amount: {amount}\n"
            f"Initiated by: {initiator_admin_id}"
        )

        for admin_id in ADMIN_IDS:
            try:
                await bot.send_message(
                    chat_id=admin_id,
                    text=text,
                    parse_mode='HTML'
                )
            except Exception as e:
                logger.error(f"Failed to notify admin {admin_id}: {e}")

    except Exception as e:
        logger.error(f"Error notifying admins about refund: {e}")


# admin_refund_stats_callback (from 0898_3.py lines 3239-3284)
@admin_only
async def admin_refund_stats_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Shows refund statistics"""
    try:
        if update.callback_query.message.chat.type != 'private':
            return

        query = update.callback_query
        await query.answer()

        await query.edit_message_text(
            "Demo mode: refunds are not available.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data='admin_menu')]])
        )
        return

        session = Session()
        try:
            total_refunds = session.query(RefundsHistory).count()
            processed_refunds = session.query(RefundsHistory).filter(
                RefundsHistory.refund_status == 'succeeded'
            ).count()

            # Calculate total amount
            from sqlalchemy import func
            total_amount = session.query(func.sum(RefundsHistory.refund_amount)).scalar() or 0

            text = (
                "📊 <b>Refund Statistics</b>\n\n"
                f"📋 Total refunds: {total_refunds}\n"
                f"✅ Processed: {processed_refunds}\n"
                f"⏳ Pending: {total_refunds - processed_refunds}\n"
                f"💰 Total amount: {total_amount}₽\n\n"
                "Select period for detailed statistics:"
            )

            keyboard = [
                [InlineKeyboardButton("📅 This Month", callback_data='admin_refund_stats_month')],
                [InlineKeyboardButton("📅 Last 3 Months", callback_data='admin_refund_stats_quarter')],
                [InlineKeyboardButton("📅 All Time", callback_data='admin_refund_stats_all')],
                [InlineKeyboardButton("🔙 Back", callback_data='admin_refund_management')]
            ]
            reply_markup = InlineKeyboardMarkup(keyboard)

            await query.edit_message_text(text, reply_markup=reply_markup, parse_mode='HTML')

        finally:
            session.close()

    except Exception as e:
        logger.error(f"Error in admin_refund_stats_callback: {e}")


# admin_refund_stats_period_callback (from 0898_3.py lines 3287-3349)
@admin_only
async def admin_refund_stats_period_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Shows refund statistics for a specific period"""
    try:
        if update.callback_query.message.chat.type != 'private':
            return

        query = update.callback_query
        await query.answer()

        await query.edit_message_text(
            "Demo mode: refunds are not available.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data='admin_menu')]])
        )
        return

        period = query.data.replace('admin_refund_stats_', '')

        from datetime import datetime, timedelta
        now = datetime.utcnow()

        if period == 'month':
            start_date = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
            period_text = "This Month"
        elif period == 'quarter':
            start_date = now - timedelta(days=90)
            period_text = "Last 3 Months"
        else:
            start_date = datetime(2020, 1, 1)
            period_text = "All Time"

        session = Session()
        try:
            refunds = session.query(RefundsHistory).filter(
                RefundsHistory.created_at >= start_date
            ).all()

            total_refunds = len(refunds)
            total_amount = sum(r.refund_amount for r in refunds if r.refund_amount)

            text = (
                f"📊 <b>Refund Statistics - {period_text}</b>\n\n"
                f"📋 Total refunds: {total_refunds}\n"
                f"💰 Total amount: {total_amount}₽\n"
                f"📅 Period: {start_date.strftime('%d.%m.%Y')} - {now.strftime('%d.%m.%Y')}\n\n"
            )

            keyboard = [[InlineKeyboardButton("🔙 Back", callback_data='admin_refund_stats')]]
            reply_markup = InlineKeyboardMarkup(keyboard)

            await query.edit_message_text(text, reply_markup=reply_markup, parse_mode='HTML')

        finally:
            session.close()

    except Exception as e:
        logger.error(f"Error in admin_refund_stats_period_callback: {e}")


# admin_refund_history_callback (from 0898_3.py lines 3352-3401)
@admin_only
async def admin_refund_history_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Shows refund history"""
    try:
        if update.callback_query.message.chat.type != 'private':
            return

        query = update.callback_query
        await query.answer()

        await query.edit_message_text(
            "Demo mode: refunds are not available.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data='admin_menu')]])
        )
        return

        session = Session()
        try:
            refunds = session.query(RefundsHistory).order_by(
                RefundsHistory.created_at.desc()
            ).limit(20).all()

            if not refunds:
                text = "📜 <b>Refund History</b>\n\nNo refunds found."
            else:
                text = "📜 <b>Refund History (Last 20)</b>\n\n"
                for refund in refunds:
                    text += (
                        f"💳 {refund.payment_id}\n"
                        f"👤 {refund.user_id}\n"
                        f"💰 {refund.refund_amount}₽\n"
                        f"📅 {refund.created_at.strftime('%d.%m.%Y %H:%M')}\n"
                        f"📊 {refund.refund_status}\n\n"
                    )

            keyboard = [[InlineKeyboardButton("🔙 Back", callback_data='admin_refund_management')]]
            reply_markup = InlineKeyboardMarkup(keyboard)

            await query.edit_message_text(text, reply_markup=reply_markup, parse_mode='HTML')

        finally:
            session.close()

    except Exception as e:
        logger.error(f"Error in admin_refund_history_callback: {e}")
