# NOTE: Functions copied 1:1 from legacy 0898_3.py without modifications.
# Only imports were added to satisfy references. Do not edit function bodies.

import logging
from datetime import datetime, timedelta
import uuid
import os
from io import BytesIO
import asyncio

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.error import BadRequest
from telegram.constants import ChatType
from telegram.ext import ContextTypes

from models import Session, User, ReferralBonus, ScheduledMessage, Generation, Image, Invite, ChannelMember
from models.payments import RefundsHistory
from sqlalchemy import func
from telegram.ext import ConversationHandler
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

from utils.helpers import admin_menu_keyboard, send_message_safe, safe_edit_message_text

# Import handlers for admin_model_stats_callback
from services import gemini_handler, cloudflare_sdxl_handler, llm7_handler, groq_moderation
from utils.helpers import add_referral_bonus, get_generation_limit, get_image_limit, use_referral_bonus, get_referral_bonus_limit
from utils.limits_and_subscriptions import send_subscription_notification
from config.settings import ADMIN_IDS
from utils.helpers import admin_menu_keyboard, send_message_safe, safe_edit_message_text
from security.ddos_protection import ddos_protection
from security.security_logger import centralized_security_logger as security_logger
from security.error_handler import AdvancedErrorHandler
from security.validators import rate_limit_decorator, block_check_decorator
from utils.decorators_extra import limit_message_length

logger = logging.getLogger(__name__)

# --- Copied functions start (do not modify bodies) ---

from core.keyboards import calendar_keyboard, time_keyboard
from utils.helpers import get_user_subscription_info
from security.ddos_protection import ddos_protection
from security.security_logger import centralized_security_logger
from models.payments import RefundsHistory  # matches legacy references

# admin_menu (from 0898_3.py lines 207-218)
async def admin_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Shows main admin menu"""
    try:
        query = update.callback_query
        await query.answer()

        if query.message.chat.type != ChatType.PRIVATE:
            return

        await safe_edit_message_text(
            query,
            "🛠️ <b>Admin Panel</b>\n\nSelect an action:",
            reply_markup=admin_menu_keyboard(),
            parse_mode='HTML'
        )
    except Exception as e:
        logger.error(f"Error in admin_menu: {e}")


# admin_stats (from 0898_3.py lines 227-257)
from utils.decorators import admin_only

@admin_only
async def admin_stats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return
    session = Session()
    try:
        total_users = session.query(User).count()
        users_with_access = session.query(User).filter_by(has_access=True).count()
        users_with_paid_access = session.query(User).filter_by(payment_status='paid').count()

        invite_counts = session.query(User.invites_count, func.count(User.id).label('user_count')) \
            .group_by(User.invites_count).order_by(User.invites_count).all()

        total_invited_users = session.query(func.sum(User.invites_count)).scalar() or 0

        stats_message = f"Total number of users: {total_users}\n"
        stats_message += f"Users with access: {users_with_access}\n"
        stats_message += f"Users with paid access: {users_with_paid_access}\n\n"

        stats_message += f"Total users invited to the channel: {total_invited_users}\n\n"

        stats_message += "Invitation statistics:\n"
        for invite_count, user_count in invite_counts:
            stats_message += f"{user_count} users invited {invite_count} people\n"

        await update.message.reply_text(stats_message)
    except Exception as e:
        logger.error(f"Error getting statistics: {e}")
        await update.message.reply_text("An error occurred while getting statistics.")
    finally:
        session.close()


# safe_edit_or_send_message (from 0898_3.py lines 263-333)
async def safe_edit_or_send_message(context, update, text, reply_markup=None, delete_user_message=False):
    last_bot_message_id = context.user_data.get('last_bot_message_id')
    logger.info(f"[SAFE_EDIT] last_bot_message_id: {last_bot_message_id}")

    # Delete user message if required
    if delete_user_message and update.message:
        try:
            await context.bot.delete_message(
                chat_id=update.effective_chat.id,
                message_id=update.message.message_id
            )
            logger.info(f"[SAFE_EDIT] Deleted user message")
        except Exception as e:
            logger.warning(f"[SAFE_EDIT] Failed to delete user message: {e}")

    # Try to edit existing message
    if last_bot_message_id:
        try:
            logger.info(f"[SAFE_EDIT] Trying to edit message {last_bot_message_id}")
            message = await context.bot.edit_message_text(
                chat_id=update.effective_chat.id,
                message_id=last_bot_message_id,
                text=text,
                reply_markup=reply_markup,
                parse_mode='HTML'
            )
            logger.info(f"[SAFE_EDIT] Successfully edited message")
            return message
        except BadRequest as e:
            logger.error(f"[SAFE_EDIT] Editing error: {e}")

            # If message not found, try to find last bot message in chat
            if "Message to edit not found" in str(e) or "Message_id_invalid" in str(e):
                try:
                    # Get last messages from chat
                    chat_id = update.effective_chat.id

                    # Find last message from bot (simple way)
                    # Try to edit messages with IDs close to current
                    current_msg_id = update.message.message_id if update.message else last_bot_message_id

                    for offset in range(1, 10):  # Check 9 previous messages
                        try_msg_id = current_msg_id - offset
                        try:
                            message = await context.bot.edit_message_text(
                                chat_id=chat_id,
                                message_id=try_msg_id,
                                text=text,
                                reply_markup=reply_markup,
                                parse_mode='HTML'
                            )
                            logger.info(f"[SAFE_EDIT] Found and edited message {try_msg_id}")
                            context.user_data['last_bot_message_id'] = try_msg_id
                            return message
                        except:
                            continue

                    logger.warning(f"[SAFE_EDIT] Could not find message to edit")
                except Exception as e2:
                    logger.error(f"[SAFE_EDIT] Message search error: {e2}")

    # If all editing attempts failed, create new message as last resort
    logger.warning(f"[SAFE_EDIT] Creating new message as last resort")
    message = await context.bot.send_message(
        chat_id=update.effective_chat.id,
        text=text,
        reply_markup=reply_markup,
        parse_mode='HTML'
    )
    logger.info(f"[SAFE_EDIT] Created new message {message.message_id}")
    return message


# test_referral_system (from 0898_3.py lines 336-425)
@admin_only
async def test_referral_system(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Tests referral system (admins only)"""
    if update.message.chat.type != ChatType.PRIVATE:
        return

    user_id = update.effective_user.id
    if user_id not in ADMIN_IDS:
        await update.message.reply_text("You don't have permission to execute this command.")
        return

    session = Session()
    try:
        # Create test inviting user
        test_inviter = User(
            telegram_id=999999001,
            username="test_inviter",
            first_name="Test",
            last_name="Inviter",
            invite_code=str(uuid.uuid4())[:8],
            invite_code_generated_at=datetime.utcnow(),
            tariff="basic"
        )
        session.add(test_inviter)

        # Create test invited user
        test_invited = User(
            telegram_id=999999002,
            username="test_invited",
            first_name="Test",
            last_name="Invited",
            invite_code=str(uuid.uuid4())[:8],
            invite_code_generated_at=datetime.utcnow()
        )
        session.add(test_invited)
        session.commit()

        # Test bonus allocation
        add_referral_bonus(test_inviter.id, 'generation', 5, 'invited_user', test_invited.id)
        add_referral_bonus(test_inviter.id, 'image', 5, 'invited_user', test_invited.id)
        add_referral_bonus(test_invited.id, 'generation', 10, 'was_invited', test_inviter.id)
        add_referral_bonus(test_invited.id, 'image', 3, 'was_invited', test_inviter.id)

        # Check limits
        inviter_gen_limit = get_generation_limit(test_inviter)
        inviter_img_limit = get_image_limit(test_inviter)
        invited_gen_limit = get_generation_limit(test_invited)
        invited_img_limit = get_image_limit(test_invited)

        # Test bonus usage
        bonus_used_gen = use_referral_bonus(test_invited.id, 'generation')
        bonus_used_img = use_referral_bonus(test_invited.id, 'image')

        # Generate report
        report = f"🧪 <b>Referral System Test</b>\n\n"
        report += f"<b>Inviting User (basic tariff):</b>\n"
        report += f"• Generations: {inviter_gen_limit} (8 basic + 5 bonus)\n"
        report += f"• Images: {inviter_img_limit} (4 basic + 5 bonus)\n\n"
        report += f"<b>Invited User (no tariff):</b>\n"
        report += f"• Generations: {invited_gen_limit} (0 basic + 10 bonus)\n"
        report += f"• Images: {invited_img_limit} (0 basic + 3 bonus)\n\n"
        report += f"<b>Bonus Usage Test:</b>\n"
        report += f"• Generation bonus used: {'✅' if bonus_used_gen else '❌'}\n"
        report += f"• Image bonus used: {'✅' if bonus_used_img else '❌'}\n\n"

        # Check remaining bonuses after usage
        remaining_gen = get_referral_bonus_limit(test_invited, 'generation')
        remaining_img = get_referral_bonus_limit(test_invited, 'image')
        report += f"<b>After Usage:</b>\n"
        report += f"• Remaining bonus generations: {remaining_gen}\n"
        report += f"• Remaining bonus images: {remaining_img}\n\n"

        # Clean up test data
        session.query(ReferralBonus).filter(
            ReferralBonus.user_id.in_([test_inviter.id, test_invited.id])
        ).delete()
        session.delete(test_inviter)
        session.delete(test_invited)
        session.commit()

        report += "✅ Test completed, test data cleared"

        await update.message.reply_text(report, parse_mode='HTML')

    except Exception as e:
        session.rollback()
        logger.error(f"Error testing referral system: {e}")
        await update.message.reply_text(f"Error during testing: {e}")
    finally:
        session.close()


# unblock_user_command (from 0898_3.py lines 428-483)
@admin_only
async def unblock_user_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Command to unblock user from DDoS protection (admins only)"""
    try:
        if update.message.chat.type != ChatType.PRIVATE:
            return

        user_id = update.effective_user.id
        if user_id not in ADMIN_IDS:
            await update.message.reply_text("You don't have permission to execute this command.")
            return

        # Get command arguments
        args = context.args
        if not args:
            await update.message.reply_text(
                "Usage: /unblock_user <user_id>\n"
                "Example: /unblock_user 1068750649"
            )
            return

        try:
            target_user_id = int(args[0])
        except ValueError:
            await update.message.reply_text("Error: User ID must be a number.")
            return

        try:
            # Unblock user
            ddos_protection.unblock_user(target_user_id)

            # Clear all patterns for this user
            with ddos_protection.lock:
                patterns_to_remove = [key for key in ddos_protection.pattern_detection.keys() if key.startswith(f"{target_user_id}_")]
                for pattern_key in patterns_to_remove:
                    del ddos_protection.pattern_detection[pattern_key]

            # Also unblock from old security systems
            if hasattr(security_protection, 'unblock_user'):
                security_protection.unblock_user(target_user_id)

            if hasattr(centralized_security_logger, 'unblock_user'):
                centralized_security_logger.unblock_user(target_user_id)

            await update.message.reply_text(
                f"✅ User {target_user_id} successfully unblocked!\n"
                f"• Removed from DDoS block\n"
                f"• Cleared all request patterns\n"
                f"• Cleared request history\n"
                f"• Unblocked in all security systems"
            )

            logger.info(f"Admin {user_id} unblocked user {target_user_id}")

        except Exception as e:
            logger.error(f"Error unblocking user {target_user_id}: {e}")
            await update.message.reply_text(f"Error unblocking user: {e}")
    except Exception as e:
        logger.error(f"Error in unblock_user_command: {e}")


# give_trial_generations_command (from 0898_3.py lines 486-611)
async def give_trial_generations_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Command to grant free generations to existing users (admins only)"""
    try:
        if update.message.chat.type != ChatType.PRIVATE:
            return

        user_id = update.effective_user.id
        if user_id not in ADMIN_IDS:
            await update.message.reply_text("You don't have permission to execute this command.")
            return

        # Get command arguments
        args = context.args
        if not args:
            await update.message.reply_text(
                "Usage: /give_trial_generations <user_id_or_username>\n\n"
                "Examples:\n"
                "• /give_trial_generations 1068750649\n"
                "• /give_trial_generations @username\n\n"
                "This command resets the counter of used free generations,\n"
                "allowing the user to use 3 free generations of any type again."
            )
            return

        session = Session()
        try:
            # Determine what to search user by
            search_param = args[0].strip()
            target_user = None
            
            if search_param.startswith('@'):
                # Search by username
                username = search_param[1:]  # Remove @
                target_user = session.query(User).filter(User.username == username).first()
                if not target_user:
                    await update.message.reply_text(f"❌ User with username @{username} not found.")
                    return
            else:
                # Search by Telegram ID
                try:
                    telegram_id = int(search_param)
                    target_user = session.query(User).filter(User.telegram_id == telegram_id).first()
                    if not target_user:
                        await update.message.reply_text(f"❌ User with ID {telegram_id} not found.")
                        return
                except ValueError:
                    await update.message.reply_text("❌ Invalid user ID format. Use a number or @username.")
                    return

            # Check if user has active subscription
            subscription_info = get_user_subscription_info(target_user)
            if subscription_info['active']:
                await update.message.reply_text(
                    f"⚠️ User {target_user.username or target_user.telegram_id} already has an active subscription:\n"
                    f"Type: {subscription_info['type']}\n"
                    f"Tariff: {subscription_info['tariff']}\n\n"
                    f"Issuing free generations is not required."
                )
                return

            # Reset used free generations counter
            old_used = target_user.initial_free_generations_used or 0
            target_user.initial_free_generations_used = 0
            session.commit()

            # Log the action
            logger.info(
                f"Admin {user_id} granted free generations to user {target_user.telegram_id} "
                f"(previously used: {old_used}/{INITIAL_FREE_GENERATIONS})"
            )
            
            security_logger.log_security_event(
                "ADMIN_GRANT_TRIAL_GENERATIONS",
                user_id,
                {
                    "target_user_id": target_user.telegram_id,
                    "target_username": target_user.username,
                    "previous_used": old_used,
                    "granted_generations": INITIAL_FREE_GENERATIONS
                },
                "INFO"
            )

            # Send confirmation to admin
            user_display = f"@{target_user.username}" if target_user.username else f"ID {target_user.telegram_id}"
            name_display = f"{target_user.first_name or ''} {target_user.last_name or ''}".strip()
            if name_display:
                user_display += f" ({name_display})"

            await update.message.reply_text(
                f"✅ Free generations successfully granted!\n\n"
                f"👤 User: {user_display}\n"
                f"🎁 Granted: {INITIAL_FREE_GENERATIONS} free generations\n"
                f"📝 Previously used: {old_used}/{INITIAL_FREE_GENERATIONS}\n\n"
                f"User can now use any {INITIAL_FREE_GENERATIONS} generations:\n"
                f"• Lesson Plan\n"
                f"• Exercises\n"
                f"• Images"
            )

            # Notify user
            try:
                await context.bot.send_message(
                    chat_id=target_user.telegram_id,
                    text=(
                        f"🎁 <b>Great news!</b>\n\n"
                        f"You received {INITIAL_FREE_GENERATIONS} free generations from the administrator!\n\n"
                        f"Now you can:\n"
                        f"📝 Create a lesson plan\n"
                        f"✏️ Create Exercises\n"
                        f"🖼️ Generate images\n\n"
                        f"After using {INITIAL_FREE_GENERATIONS} generations, you can receive "
                        f"additional free generations by inviting friends!"
                    ),
                    parse_mode='HTML'
                )
            except Exception as notify_error:
                logger.warning(f"Failed to notify user {target_user.telegram_id}: {notify_error}")
                await update.message.reply_text(
                    f"⚠️ Generations granted, but failed to notify user (possibly blocked the bot)."
                )

        except Exception as e:
            logger.error(f"Error granting free generations: {e}")
            await update.message.reply_text(f"❌ Error granting free generations: {e}")
        finally:
            session.close()
    except Exception as e:
        logger.error(f"Error in give_trial_generations_command: {e}")


# admin_security_stats_callback (from 0898_3.py lines 613-687)
@rate_limit_decorator(max_calls=5, time_frame=60)
@block_check_decorator
@admin_only
async def admin_security_stats_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Shows security statistics"""
    try:
        if update.callback_query.message.chat.type != ChatType.PRIVATE:
            return

        query = update.callback_query
        await query.answer()

        try:
            # Get security statistics from new systems
            centralized_stats = centralized_security_logger.get_security_stats()
            ddos_stats = ddos_protection.get_stats()

            message = "🛡️ <b>EXTENDED SECURITY STATISTICS</b>\n\n"

            # DDoS protection statistics
            message += "🚫 <b>DDoS PROTECTION:</b>\n"
            message += f"• Blocked users: {ddos_stats.get('blocked_users', 0)}\n"
            message += f"• Blocked IPs: {ddos_stats.get('blocked_ips', 0)}\n"
            message += f"• Active users: {ddos_stats.get('active_users', 0)}\n"
            message += f"• Tracked requests: {ddos_stats.get('total_requests_tracked', 0)}\n"
            message += f"• Detected patterns: {ddos_stats.get('detected_patterns', 0)}\n\n"

            # Centralized logging
            message += "📊 <b>CENTRALIZED LOGGING:</b>\n"
            message += f"• Total events: {centralized_stats.get('total_events', 0)}\n"
            message += f"• Events in last hour: {centralized_stats.get('recent_events_1h', 0)}\n"
            message += f"• Queue size: {centralized_stats.get('queue_size', 0)}\n"
            message += f"• Pending alerts: {centralized_stats.get('pending_alerts', 0)}\n\n"

            # Old system (for compatibility)
            message += "⚠️ <b>LEGACY SYSTEMS:</b>\n"
            # Legacy systems may not be available in modular version, using 0 as fallback
            message += f"• Blocked (legacy): 0\n"
            message += f"• Rate limit violations: 0\n"
            message += f"• Events (legacy logger): 0\n\n"

            # Event counters
            event_counters = centralized_stats.get('event_counters', {})
            if event_counters:
                message += "📈 <b>TOP EVENTS:</b>\n"
                for event_type, count in sorted(event_counters.items(), key=lambda x: x[1], reverse=True)[:5]:
                    message += f"• {event_type}: {count}\n"
                message += "\n"

            message += "📝 Detailed logs: security.log, security_critical.log"

            keyboard = [
                [InlineKeyboardButton("🔓 Unblock User", callback_data='admin_unblock_user')],
                [InlineKeyboardButton("📋 Blocked Users", callback_data='admin_blocked_users')],
                [InlineKeyboardButton("📋 Recent Events", callback_data='admin_recent_events')],
                [InlineKeyboardButton("🔄 Refresh", callback_data='admin_security_stats')],
                [InlineKeyboardButton("🏠 Admin Menu", callback_data='admin_menu')]
            ]
            reply_markup = InlineKeyboardMarkup(keyboard)

            await query.edit_message_text(
                message,
                reply_markup=reply_markup,
                parse_mode='HTML'
            )

        except Exception as e:
            logger.error(f"Error getting security statistics: {e}")
            await query.edit_message_text(
                "An error occurred while getting security statistics.",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🏠 Admin Menu", callback_data='admin_menu')]])
            )
    except Exception as e:
        logger.error(f"Error in admin_security_stats_callback: {e}")


# admin_recent_events_callback (from 0898_3.py lines 690-748)
@admin_only
async def admin_recent_events_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Shows recent security events"""
    try:
        if update.callback_query.message.chat.type != ChatType.PRIVATE:
            return

        query = update.callback_query
        await query.answer()

        try:
            # Get recent events from centralized logger
            recent_events = centralized_security_logger.get_recent_events(limit=20)

            message = "📋 <b>RECENT SECURITY EVENTS</b>\n\n"

            if recent_events:
                for event in recent_events[-10:]:  # Show last 10 events
                    timestamp = event.get('timestamp', 'N/A')
                    event_type = event.get('event_type', 'UNKNOWN')
                    user_id = event.get('user_id', 'N/A')
                    severity = event.get('severity', 'INFO')

                    # Format time
                    if isinstance(timestamp, str):
                        time_str = timestamp[:19]  # Take only date and time without microseconds
                    else:
                        time_str = str(timestamp)[:19]

                    # Emojis for different event types
                    emoji = {
                        'CRITICAL': '🔴',
                        'ERROR': '🟠',
                        'WARNING': '🟡',
                        'INFO': '🟢'
                    }.get(severity, '⚪')

                    message += f"{emoji} <code>{time_str}</code>\n"
                    message += f"   {event_type} | User: {user_id}\n\n"
            else:
                message += "📭 No recent security events"

            keyboard = [
                [InlineKeyboardButton("🔄 Refresh", callback_data='admin_recent_events')],
                [InlineKeyboardButton("🛡️ Back to Security", callback_data='admin_security_stats')]
            ]
            reply_markup = InlineKeyboardMarkup(keyboard)

            await query.edit_message_text(
                message,
                reply_markup=reply_markup,
                parse_mode='HTML'
            )

        except Exception as e:
            logger.error(f"Error getting recent events: {e}")
            await query.edit_message_text(
                "❌ Error getting recent security events",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🛡️ Back to Security", callback_data='admin_security_stats')]])
            )
    except Exception as e:
        logger.error(f"Error in admin_recent_events_callback: {e}")


# admin_unblock_user_callback (from 0898_3.py lines 751-778)
@admin_only
async def admin_unblock_user_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Shows interface for unblocking user"""
    try:
        if update.callback_query.message.chat.type != ChatType.PRIVATE:
            return

        query = update.callback_query
        await query.answer()

        message = "🔓 <b>UNBLOCK USER</b>\n\n"
        message += "Enter user ID to unblock:\n"
        message += "Example: <code>123456789</code>\n\n"
        message += "💡 <i>You can find ID in the blocked users list</i>"

        keyboard = [
            [InlineKeyboardButton("📋 Blocked List", callback_data='admin_blocked_users')],
            [InlineKeyboardButton("🛡️ Back to Security", callback_data='admin_security_stats')]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)

        await query.edit_message_text(
            message,
            reply_markup=reply_markup,
            parse_mode='HTML'
        )

        # Set user ID waiting state
        context.user_data['waiting_for_unblock_user_id'] = True
    except Exception as e:
        logger.error(f"Error in admin_unblock_user_callback: {e}")


# admin_blocked_users_callback (from 0898_3.py lines 781-847)
@admin_only
async def admin_blocked_users_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Shows list of blocked users"""
    try:
        if update.callback_query.message.chat.type != ChatType.PRIVATE:
            return

        query = update.callback_query
        await query.answer()

        try:
            # Get blocked users from DDoS protection
            blocked_users = ddos_protection.get_blocked_users()

            message = "📋 <b>BLOCKED USERS</b>\n\n"

            if blocked_users:
                message += f"🔒 Total blocked: <b>{len(blocked_users)}</b>\n\n"

                for user_id, block_info in list(blocked_users.items())[:20]:  # Show first 20
                    block_time = block_info.get('blocked_until', 'N/A')
                    reason = block_info.get('reason', 'Unknown')

                    # Format block time
                    if isinstance(block_time, (int, float)):
                        import time
                        remaining = block_time - time.time()
                        if remaining > 0:
                            hours = int(remaining // 3600)
                            minutes = int((remaining % 3600) // 60)
                            time_str = f"{hours}h {minutes}m"
                        else:
                            time_str = "Expired"
                    else:
                        time_str = str(block_time)

                    message += f"👤 <code>{user_id}</code>\n"
                    message += f"   ⏰ {time_str} | 📝 {reason}\n\n"

                if len(blocked_users) > 20:
                    message += f"... and {len(blocked_users) - 20} more users"
            else:
                message += "✅ No blocked users"

            keyboard = [
                [InlineKeyboardButton("🔓 Unblock User", callback_data='admin_unblock_user')],
                [InlineKeyboardButton("🔄 Refresh", callback_data='admin_blocked_users')],
                [InlineKeyboardButton("🛡️ Back to Security", callback_data='admin_security_stats')]
            ]
            reply_markup = InlineKeyboardMarkup(keyboard)

            # Check if new message differs from current
            current_text = query.message.text if query.message.text else ""
            if current_text != message:
                await query.edit_message_text(
                    message,
                    reply_markup=reply_markup,
                    parse_mode='HTML'
                )
            else:
                logger.debug("Blocked users list message hasn't changed, skipping update")

        except Exception as e:
            logger.error(f"Error getting blocked users list: {e}")
            await query.edit_message_text(
                "❌ Error getting blocked users list",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🛡️ Back to Security", callback_data='admin_security_stats')]])
            )
    except Exception as e:
        logger.error(f"Error in admin_blocked_users_callback: {e}")


# admin_model_stats_callback (from 0898_3.py lines 850-904)
@admin_only
async def admin_model_stats_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Shows AI model usage statistics"""
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return

    query = update.callback_query
    await query.answer()

    try:
        # Get Gemini statistics
        gemini_stats = gemini_handler.get_usage_stats() if gemini_handler.is_available() else "❌ Gemini unavailable"

        # Get Cloudflare SDXL statistics
        cloudflare_stats = f"""🎨 Cloudflare AI SDXL Statistics:
• Available: {'✅' if cloudflare_sdxl_handler.is_available() else '❌'}
• Model: Stable Diffusion XL Base 1.0
"""

        # Get LLM7 statistics
        llm7_stats = f"""🧠 LLM7 Statistics:
• API key: {'✅ Present' if llm7_handler.api_key else '❌ Missing'}
• Availability: {'✅' if llm7_handler.is_available() else '❌'}
• Priority models: {', '.join(llm7_handler.priority_models[:2])}...
"""

        # Get Groq Moderation statistics
        groq_stats = f"""🛡️ Groq Moderation Statistics:
• Available keys: {len(groq_moderation.api_keys)}
• Clients: {len(groq_moderation.clients)}
• Current key: #{groq_moderation.current_key_index + 1}
• Availability: {'✅' if groq_moderation.is_available() else '❌'}
• Main model: {groq_moderation.default_model}
"""

        full_stats = f"""{gemini_stats}

{cloudflare_stats}

{llm7_stats}

{groq_stats}

🔄 Last update: {datetime.now().strftime('%H:%M:%S')}"""

        await send_message_safe(context.bot, query.message.chat_id, full_stats)

        # Return to admin menu
        await query.edit_message_text("Model statistics sent above ⬆️", reply_markup=admin_menu_keyboard())

    except Exception as e:
        logger.error(f"Error getting model statistics: {e}")
        await query.edit_message_text("An error occurred while getting model statistics.",
                                     reply_markup=admin_menu_keyboard())


# admin_check_api_keys_callback (from 0898_3.py lines 907-933)
@admin_only
async def admin_check_api_keys_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handler for checking API key status"""
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return
    
    query = update.callback_query
    await query.answer()
    
    # Show key check menu
    keyboard = [
        [InlineKeyboardButton("📋 Show Key Status", callback_data='admin_show_key_status')],
        [InlineKeyboardButton("🔍 Check All Keys", callback_data='admin_validate_all_keys')],
        [InlineKeyboardButton("🔙 Back", callback_data='admin_menu')]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    message_text = (
        "🔑 **Gemini API Key Management**\n\n"
        "📋 **Show Key Status** - view current status of all keys\n"
        "🔍 **Check All Keys** - perform full validation of all keys\n\n"
        f"📊 Total keys in system: {len(gemini_handler.api_keys)}\n"
        f"✅ Valid: {len(gemini_handler.get_valid_keys())}\n"
        f"🕒 Last check: {gemini_handler.last_validation_date.strftime('%d.%m.%Y %H:%M') if gemini_handler.last_validation_date else 'Not performed'}"
    )
    
    await safe_edit_message_text(query, message_text, reply_markup=reply_markup, parse_mode='Markdown')


# admin_show_key_status_callback (from 0898_3.py lines 935-962)
@admin_only
async def admin_show_key_status_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Shows status of all API keys"""
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return
    
    query = update.callback_query
    await query.answer()
    
    try:
        # Get key status report
        status_report = gemini_handler.get_key_status_report()
        
        keyboard = [
            [InlineKeyboardButton("🔍 Check All Keys", callback_data='admin_validate_all_keys')],
            [InlineKeyboardButton("🔙 Back", callback_data='admin_check_api_keys')]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)
        
        await safe_edit_message_text(query, status_report, reply_markup=reply_markup, parse_mode='Markdown')
        
    except Exception as e:
        logger.error(f"Error showing key status: {e}")
        await safe_edit_message_text(
            query,
            f"❌ Error getting key status: {e}",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data='admin_check_api_keys')]])
        )


# admin_validate_all_keys_callback (from 0898_3.py lines 964-1018)
@admin_only
async def admin_validate_all_keys_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Performs validation of all API keys"""
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return
    
    query = update.callback_query
    await query.answer()
    
    try:
        await safe_edit_message_text(query, "🔍 Checking all Gemini API keys...\n\nThis may take up to a minute. Please wait.")
        
        # Perform validation in separate thread
        import asyncio
        
        def validate_keys():
            return gemini_handler.validate_all_keys_with_db()
        
        loop = asyncio.get_event_loop()
        results = await loop.run_in_executor(None, validate_keys)
        
        # Generate results report
        report = f"✅ **API key check completed!**\n\n"
        report += f"📊 **Results:**\n"
        report += f"• Total keys: {results['total']}\n"
        report += f"• ✅ Valid: {results['valid']}\n"
        report += f"• ⚠️ Quota exceeded: {results['quota_exceeded']}\n"
        report += f"• ❌ Invalid: {results['invalid']}\n\n"
        
        if results['errors']:
            report += f"❌ **Errors:**\n"
            for error in results['errors'][:5]:  # Show only first 5 errors
                report += f"• {error}\n"
            if len(results['errors']) > 5:
                report += f"• ... and {len(results['errors']) - 5} more errors\n"
        
        report += f"\n🕒 Check time: {datetime.now().strftime('%d.%m.%Y %H:%M')}"
        
        keyboard = [
            [InlineKeyboardButton("📋 Show Detailed Status", callback_data='admin_show_key_status')],
            [InlineKeyboardButton("🔙 Back", callback_data='admin_check_api_keys')]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)
        
        await safe_edit_message_text(query, report, reply_markup=reply_markup, parse_mode='Markdown')
        
        logger.info(f"Admin {query.from_user.id} performed API key check: {results['valid']}/{results['total']} valid")
        
    except Exception as e:
        logger.error(f"Error checking API keys: {e}")
        await safe_edit_message_text(
            query,
            f"❌ Error checking keys: {e}",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data='admin_check_api_keys')]])
        )


# admin_broadcast_prompt (from 0898_3.py lines 1020-1030)
@admin_only
async def admin_broadcast_prompt(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Shows broadcast prompt"""
    try:
        if update.callback_query.message.chat.type != ChatType.PRIVATE:
            return

        query = update.callback_query
        await query.answer()

        context.user_data['broadcast_state'] = 'select_date'

        current_date = datetime.utcnow()
        keyboard = calendar_keyboard(current_date.year, current_date.month)

        text = (
            "📢 <b>Broadcast Message</b>\n\n"
            "Select date for broadcast:"
        )

        await safe_edit_message_text(query, text, reply_markup=keyboard, parse_mode='HTML')
    except Exception as e:
        logger.error(f"Error in admin_broadcast_prompt: {e}")


# prev_month_selected (from 0898_3.py lines 1033-1039)
async def prev_month_selected(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Previous month selection"""
    try:
        query = update.callback_query
        await query.answer()

        year, month = map(int, query.data.split('_')[2:4])

        if month == 1:
            month = 12
            year -= 1
        else:
            month -= 1

        keyboard = calendar_keyboard(year, month)
        await query.edit_message_reply_markup(reply_markup=keyboard)
    except Exception as e:
        logger.error(f"Error in prev_month_selected: {e}")


# next_month_selected (from 0898_3.py lines 1042-1048)
async def next_month_selected(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Next month selection"""
    try:
        query = update.callback_query
        await query.answer()

        year, month = map(int, query.data.split('_')[2:4])

        if month == 12:
            month = 1
            year += 1
        else:
            month += 1

        keyboard = calendar_keyboard(year, month)
        await query.edit_message_reply_markup(reply_markup=keyboard)
    except Exception as e:
        logger.error(f"Error in next_month_selected: {e}")


# broadcast_date_selected (from 0898_3.py lines 1051-1061)
async def broadcast_date_selected(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Date selection for broadcast"""
    try:
        query = update.callback_query
        await query.answer()

        date_str = query.data.replace('date_', '')
        context.user_data['broadcast_date'] = date_str
        context.user_data['broadcast_state'] = 'select_time'

        keyboard = time_keyboard()

        text = (
            f"📅 Selected date: {date_str}\n\n"
            "Select time for broadcast:"
        )

        await safe_edit_message_text(query, text, reply_markup=keyboard, parse_mode='HTML')
    except Exception as e:
        logger.error(f"Error in broadcast_date_selected: {e}")


# broadcast_time_selected (from 0898_3.py lines 1064-1075)
async def broadcast_time_selected(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Time selection for broadcast"""
    try:
        query = update.callback_query
        await query.answer()

        time_str = query.data.replace('time_', '')
        context.user_data['broadcast_time'] = time_str
        context.user_data['broadcast_state'] = 'enter_message'

        date_str = context.user_data.get('broadcast_date', 'Unknown')

        text = (
            f"📅 Date: {date_str}\n"
            f"🕐 Time: {time_str}\n\n"
            "Enter your broadcast message:"
        )

        await safe_edit_message_text(query, text, parse_mode='HTML')
    except Exception as e:
        logger.error(f"Error in broadcast_time_selected: {e}")


# send_scheduled_message (from 0898_3.py lines 1078-1178)
async def send_scheduled_message(context: ContextTypes.DEFAULT_TYPE):
    scheduled_message_id = context.job.data

    session = Session()
    try:
        # Get scheduled message
        scheduled_message = session.query(ScheduledMessage).filter(
            ScheduledMessage.id == scheduled_message_id
        ).first()

        if not scheduled_message:
            logger.error(f"Scheduled message with ID {scheduled_message_id} not found")
            return

        if scheduled_message.is_sent:
            logger.info(f"Message {scheduled_message_id} has already been sent")
            return

        logger.info(f"Starting to send scheduled message {scheduled_message_id}")

        # Check image file if specified
        photo_file_data = None
        if scheduled_message.message_photo_path:
            if os.path.exists(scheduled_message.message_photo_path):
                try:
                    with open(scheduled_message.message_photo_path, 'rb') as photo_file:
                        photo_file_data = photo_file.read()
                    logger.info(f"Image file loaded: {scheduled_message.message_photo_path}")
                except Exception as file_error:
                    logger.error(f"Error reading image file {scheduled_message.message_photo_path}: {file_error}")
                    photo_file_data = None
            else:
                logger.warning(f"Image file not found: {scheduled_message.message_photo_path}")

        # Get active users in batches for memory optimization
        batch_size = 100
        offset = 0
        total_sent = 0
        total_errors = 0

        while True:
            # Get user batch
            users_batch = session.query(User).offset(offset).limit(batch_size).all()

            if not users_batch:
                break  # No more users

            logger.info(f"Processing user batch: {offset + 1}-{offset + len(users_batch)}")

            # Send messages to users in batch
            for user in users_batch:
                try:
                    # Send image if present (create new BytesIO for each user)
                    if photo_file_data:
                        photo_io = BytesIO(photo_file_data)
                        photo_io.name = 'image.jpg'

                        if scheduled_message.message_photo_caption:
                            await context.bot.send_photo(
                                chat_id=user.telegram_id,
                                photo=photo_io,
                                caption=scheduled_message.message_photo_caption
                            )
                        else:
                            await context.bot.send_photo(
                                chat_id=user.telegram_id,
                                photo=photo_io
                            )

                    # Send text message if present
                    if scheduled_message.message_text:
                        await context.bot.send_message(
                            chat_id=user.telegram_id,
                            text=scheduled_message.message_text
                        )

                    total_sent += 1

                except Exception as user_error:
                    total_errors += 1
                    logger.error(f"Error sending message to user {user.telegram_id}: {user_error}")
                    continue

            offset += batch_size

            # Small pause between batches to reduce API load
            if users_batch and len(users_batch) == batch_size:
                await asyncio.sleep(0.5)

        # Mark message as sent
        scheduled_message.is_sent = True
        session.commit()

        logger.info(f"Sending scheduled message {scheduled_message_id} completed. "
                   f"Success: {total_sent}, Errors: {total_errors}")

    except Exception as e:
        logger.error(f"Error sending scheduled message {scheduled_message_id}: {e}")
        session.rollback()
    finally:
        session.close()


async def admin_instant_broadcast_prompt(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Shows instant broadcast prompt"""
    query = update.callback_query
    await query.answer()
    await safe_edit_message_text(query, "Send a message for instant broadcast (text, emojis, pictures):")
    return 'WAITING_INSTANT_BROADCAST_MESSAGE'

@rate_limit_decorator(max_calls=2, time_frame=300)
@block_check_decorator
@limit_message_length(max_length=5000)
@admin_only
async def admin_instant_broadcast_send(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Sends instant broadcast to all users"""
    logger.info("Starting admin_instant_broadcast_send execution")

    broadcast_message = update.message.text
    broadcast_photo = await update.message.photo[-1].get_file() if update.message.photo else None
    broadcast_photo_caption = update.message.caption

    logger.info(f"Message text: {broadcast_message}")

    session = Session()
    photo_file_data = None
    
    try:
        # Load image into memory once, if it exists
        if broadcast_photo:
            try:
                photo_file_data = await broadcast_photo.download_as_bytearray()
                logger.info("Image loaded into memory for instant broadcast")
            except Exception as photo_error:
                logger.error(f"Error loading image: {photo_error}")
                await update.message.reply_text("Error processing image.")
                return ConversationHandler.END
        
        users = session.query(User).all()
        
        for user in users:
            try:
                # Send image, if available
                if photo_file_data:
                    photo_io = BytesIO(photo_file_data)
                    photo_io.name = 'image.jpg'
                    
                    if broadcast_photo_caption:
                        await context.bot.send_photo(
                            chat_id=user.telegram_id,
                            photo=photo_io,
                            caption=broadcast_photo_caption
                        )
                    else:
                        await context.bot.send_photo(chat_id=user.telegram_id, photo=photo_io)
                
                # Send text message, if available
                if broadcast_message:
                    await context.bot.send_message(chat_id=user.telegram_id, text=broadcast_message)
                    
            except Exception as e:
                logger.error(f"Error sending message to user {user.telegram_id}: {e}")
        
        await update.message.reply_text("Instant broadcast completed.", reply_markup=admin_menu_keyboard())
    
    except Exception as e:
        logger.error(f"Error during instant broadcast: {e}")
        await update.message.reply_text("An error occurred during instant broadcast.")
    
    finally:
        session.close()
    
    logger.info("Finishing admin_instant_broadcast_send execution")
    return ConversationHandler.END

# ===== Excel Report Helper Functions =====

def collect_comprehensive_statistics():
    """Собирает всю доступную статистику для расширенного Excel отчёта"""
    session = Session()
    try:
        now = datetime.utcnow()
        today = now.date()
        week_ago = now - timedelta(days=7)
        month_ago = now - timedelta(days=30)

        stats = {}

        # === ОБЩАЯ СТАТИСТИКА ===
        stats['general'] = {
            'total_users': session.query(User).count(),
            'active_users_week': session.query(User).filter(User.first_join >= week_ago).count(),
            'active_users_month': session.query(User).filter(User.first_join >= month_ago).count(),
            'users_with_access': session.query(User).filter(User.has_access == True).count(),
            'total_generations': session.query(Generation).count(),
            'total_images': session.query(Image).count(),
            'total_referrals': session.query(User).filter(User.invited_by.isnot(None)).count(),
            'generation_date': now.strftime('%Y-%m-%d %H:%M:%S')
        }

        # === СТАТИСТИКА ПОДПИСОК ===
        stats['subscriptions'] = {
            'telegram_payments_active': session.query(User).filter(
                User.subscription_type == 'telegram_payments',
                User.telegram_payments_status == 'active',
                User.payment_status == 'paid',
                User.subscription_expires_at > now
            ).count(),
            'prodamus_active': 0,  # Prodamus больше не используется
            'admin_gifts_active': session.query(User).filter(
                User.has_access == True,
                User.payment_status.is_(None)  # Подарочные без платежей
            ).count(),
            'free_users': session.query(User).filter(
                User.has_access == False
            ).count(),
            'basic_users': session.query(User).filter(User.tariff == 'basic').count(),
            'standard_users': session.query(User).filter(User.tariff == 'standard').count(),
            'premium_users': session.query(User).filter(User.tariff == 'premium').count(),
        }

        # === СТАТИСТИКА АКТИВНОСТИ ===
        stats['activity'] = {
            'generations_today': session.query(Generation).filter(
                Generation.created_at >= today
            ).count(),
            'generations_week': session.query(Generation).filter(
                Generation.created_at >= week_ago
            ).count(),
            'generations_month': session.query(Generation).filter(
                Generation.created_at >= month_ago
            ).count(),
            'images_today': session.query(Image).filter(
                Image.created_at >= today
            ).count(),
            'images_week': session.query(Image).filter(
                Image.created_at >= week_ago
            ).count(),
            'images_month': session.query(Image).filter(
                Image.created_at >= month_ago
            ).count(),
        }

        # === СТАТИСТИКА ПО ТИПАМ КОНТЕНТА ===
        try:
            content_types = session.query(
                Generation.generation_type,
                func.count(Generation.id).label('count')
            ).filter(
                Generation.generation_type.isnot(None)
            ).group_by(Generation.generation_type).all()

            stats['content_types'] = {
                content_type: count for content_type, count in content_types
            }

            # Статистика по языкам
            languages = session.query(
                Generation.language,
                func.count(Generation.id).label('count')
            ).filter(
                Generation.language.isnot(None)
            ).group_by(Generation.language).all()

            stats['languages'] = {
                language: count for language, count in languages
            }
        except Exception as e:
            logger.warning(f"Не удалось собрать статистику по типам контента: {e}")
            stats['content_types'] = {}
            stats['languages'] = {}

        # === СТАТИСТИКА РЕФЕРАЛОВ ===
        stats['referrals'] = {
            'total_bonuses': session.query(ReferralBonus).count(),
            'active_bonuses': session.query(ReferralBonus).filter(
                ReferralBonus.used_count < ReferralBonus.amount
            ).count(),
            'generation_bonuses': session.query(ReferralBonus).filter(
                ReferralBonus.bonus_type == 'generation'
            ).count(),
            'image_bonuses': session.query(ReferralBonus).filter(
                ReferralBonus.bonus_type == 'image'
            ).count(),
        }

        # === ВРЕМЕННАЯ СТАТИСТИКА (по дням за последний месяц) ===
        daily_stats = []
        for i in range(30):
            day = today - timedelta(days=i)
            day_start = datetime.combine(day, datetime.min.time())
            day_end = day_start + timedelta(days=1)

            daily_data = {
                'date': day.strftime('%Y-%m-%d'),
                'new_users': session.query(User).filter(
                    User.first_join >= day_start,
                    User.first_join < day_end
                ).count(),
                'generations': session.query(Generation).filter(
                    Generation.created_at >= day_start,
                    Generation.created_at < day_end
                ).count(),
                'images': session.query(Image).filter(
                    Image.created_at >= day_start,
                    Image.created_at < day_end
                ).count(),
            }
            daily_stats.append(daily_data)

        stats['daily_trends'] = daily_stats

        # === ТОП ПОЛЬЗОВАТЕЛИ ===
        top_inviters = session.query(User).filter(
            User.invites_count > 0
        ).order_by(User.invites_count.desc()).limit(10).all()

        stats['top_inviters'] = [
            {
                'username': user.username or f"ID{user.telegram_id}",
                'invites_count': user.invites_count,
                'first_name': user.first_name or '',
                'last_name': user.last_name or ''
            }
            for user in top_inviters
        ]

        return stats

    except Exception as e:
        logger.error(f"Ошибка при сборе статистики: {e}")
        return {}
    finally:
        session.close()


def migrate_and_update_user_data():
    """Обновляет кэши пользователей и заполняет недостающие данные"""
    session = Session()
    try:
        logger.info("Начинаем миграцию данных пользователей...")

        users = session.query(User).all()
        updated_count = 0

        for user in users:
            updated = False

            # Обновляем кэш генераций
            if user.total_generations is None:
                user.total_generations = session.query(Generation).filter(Generation.user_id == user.id).count()
                updated = True

            # Обновляем кэш изображений
            if user.total_images is None:
                user.total_images = session.query(Image).filter(Image.user_id == user.id).count()
                updated = True

            # Устанавливаем последнюю активность если не установлена
            if user.last_activity is None:
                # Ищем последнюю генерацию или изображение
                last_generation = session.query(Generation).filter(
                    Generation.user_id == user.id
                ).order_by(Generation.created_at.desc()).first()

                last_image = session.query(Image).filter(
                    Image.user_id == user.id
                ).order_by(Image.created_at.desc()).first()

                last_activity = user.first_join  # По умолчанию дата регистрации

                if last_generation and last_generation.created_at > last_activity:
                    last_activity = last_generation.created_at

                if last_image and last_image.created_at > last_activity:
                    last_activity = last_image.created_at

                user.last_activity = last_activity
                updated = True

            # Устанавливаем invited_by из таблицы invites
            if user.invited_by is None:
                invite_record = session.query(Invite).filter(Invite.invited_user_id == user.id).first()
                if invite_record:
                    user.invited_by = invite_record.inviter_id
                    updated = True

            if updated:
                updated_count += 1

        session.commit()
        logger.info(f"Миграция завершена. Обновлено пользователей: {updated_count}")
        return True

    except Exception as e:
        logger.error(f"Ошибка при миграции данных: {e}")
        session.rollback()
        return False
    finally:
        session.close()


def add_channel_members_sheet(workbook):
    sheet = workbook.create_sheet(title="Пользователи канала")
    headers = ["ID", "User ID", "Username", "Имя", "Фамилия", "Статус", "Дата присоединения",
               "Последнее изменение статуса"]
    for col, header in enumerate(headers, start=1):
        cell = sheet.cell(row=1, column=col, value=header)
        cell.font = Font(bold=True)

    session = Session()
    try:
        members = session.query(ChannelMember).all()
        for row, member in enumerate(members, start=2):
            sheet.cell(row=row, column=1, value=member.id)
            sheet.cell(row=row, column=2, value=member.user_id)
            sheet.cell(row=row, column=3, value=member.username)
            sheet.cell(row=row, column=4, value=member.first_name)
            sheet.cell(row=row, column=5, value=member.last_name)
            sheet.cell(row=row, column=6, value=member.status)
            sheet.cell(row=row, column=7,
                       value=member.joined_date.strftime("%Y-%m-%d %H:%M:%S") if member.joined_date else "")
            sheet.cell(row=row, column=8, value=member.last_status_change.strftime(
                "%Y-%m-%d %H:%M:%S") if member.last_status_change else "")
    finally:
        session.close()


def add_refunds_analysis_sheet(workbook):
    """Создаёт лист с анализом возвратов"""
    from openpyxl.styles import PatternFill, Alignment, Border, Side, Font
    
    sheet = workbook.create_sheet(title="🔄 Refunds", index=6)
    
    # Стили
    header_fill = PatternFill(start_color="FF6B73", end_color="FF6B73", fill_type="solid")
    subheader_fill = PatternFill(start_color="FFE66D", end_color="FFE66D", fill_type="solid")
    border = Border(left=Side(style='thin'), right=Side(style='thin'),
                   top=Side(style='thin'), bottom=Side(style='thin'))
    header_font = Font(bold=True, color="FFFFFF")
    
    # Заголовок
    sheet['A1'] = "🔄 АНАЛИЗ ВОЗВРАТОВ"
    sheet['A1'].font = Font(bold=True, size=16)
    sheet['A1'].fill = header_fill
    sheet['A1'].alignment = Alignment(horizontal='center')
    sheet.merge_cells('A1:H1')
    
    # Получаем данные о возвратах
    session = Session()
    try:
        # Общая статистика возвратов
        total_refunds = session.query(RefundsHistory).count()
        successful_refunds = session.query(RefundsHistory).filter(RefundsHistory.refund_success == True).count()
        failed_refunds = session.query(RefundsHistory).filter(RefundsHistory.refund_success == False).count()
        total_refund_amount = session.query(func.sum(RefundsHistory.refund_amount)).filter(
            RefundsHistory.refund_success == True).scalar() or 0
        
        # Заголовки общей статистики
        sheet['A3'] = "📊 ОБЩАЯ СТАТИСТИКА"
        sheet['A3'].font = Font(bold=True, size=12)
        sheet['A3'].fill = subheader_fill
        sheet.merge_cells('A3:D3')
        
        # Общие показатели
        stats_data = [
            ("Всего возвратов:", total_refunds),
            ("Успешных возвратов:", successful_refunds),
            ("Неудачных возвратов:", failed_refunds),
            ("Общая сумма возвратов:", f"{total_refund_amount:.2f} ₽"),
            ("Процент успешности:", f"{(successful_refunds/total_refunds*100):.1f}%" if total_refunds > 0 else "0%")
        ]
        
        for i, (label, value) in enumerate(stats_data, 4):
            sheet[f'A{i}'] = label
            sheet[f'B{i}'] = value
            sheet[f'A{i}'].font = Font(bold=True)
            for col in ['A', 'B']:
                sheet[f'{col}{i}'].border = border
        
        # Детальная таблица возвратов
        sheet['A10'] = "📋 ДЕТАЛЬНАЯ ИСТОРИЯ ВОЗВРАТОВ"
        sheet['A10'].font = Font(bold=True, size=12)
        sheet['A10'].fill = subheader_fill
        sheet.merge_cells('A10:H10')
        
        # Заголовки таблицы
        headers = ['Дата', 'User ID', 'Payment ID', 'Refund ID', 'Сумма', 'Статус', 'Админ ID', 'Причина']
        for i, header in enumerate(headers, 1):
            cell = sheet.cell(row=11, column=i, value=header)
            cell.font = header_font
            cell.fill = header_fill
            cell.border = border
            cell.alignment = Alignment(horizontal='center')
        
        # Получаем последние 100 возвратов
        refunds = session.query(RefundsHistory).order_by(RefundsHistory.created_at.desc()).limit(100).all()
        
        for i, refund in enumerate(refunds, 12):
            row_data = [
                refund.created_at.strftime('%Y-%m-%d %H:%M') if refund.created_at else 'N/A',
                refund.user_id,
                refund.payment_id or 'N/A',
                refund.refund_id or 'N/A',
                f"{refund.refund_amount:.2f} ₽" if refund.refund_amount else 'N/A',
                '✅ Успешно' if refund.refund_success else '❌ Неудачно',
                refund.admin_id,
                refund.reason[:50] + '...' if refund.reason and len(refund.reason) > 50 else (refund.reason or 'N/A')
            ]
            
            for j, value in enumerate(row_data, 1):
                cell = sheet.cell(row=i, column=j, value=value)
                cell.border = border
                if j == 6:  # Статус
                    if refund.refund_success:
                        cell.fill = PatternFill(start_color="C8E6C9", end_color="C8E6C9", fill_type="solid")
                    else:
                        cell.fill = PatternFill(start_color="FFCDD2", end_color="FFCDD2", fill_type="solid")
        
        # Автоширина колонок
        for column in sheet.columns:
            max_length = 0
            column_letter = column[0].column_letter
            for cell in column:
                try:
                    if len(str(cell.value)) > max_length:
                        max_length = len(str(cell.value))
                except:
                    pass
            adjusted_width = min(max_length + 2, 50)
            sheet.column_dimensions[column_letter].width = adjusted_width
            
    except Exception as e:
        sheet['A3'] = f"Ошибка при загрузке данных о возвратах: {e}"
    finally:
        session.close()


def add_dashboard_sheet(workbook, stats):
    """Создаёт лист с общей статистикой (Dashboard)"""
    from openpyxl.styles import PatternFill, Alignment, Border, Side, GradientFill
    from openpyxl.formatting.rule import ColorScaleRule, DataBarRule

    sheet = workbook.create_sheet(title="📊 Dashboard", index=0)

    # Расширенные стили
    header_fill = PatternFill(start_color="1F4E79", end_color="1F4E79", fill_type="solid")
    metric_fill = PatternFill(start_color="2E86AB", end_color="2E86AB", fill_type="solid")
    value_fill = PatternFill(start_color="F18F01", end_color="F18F01", fill_type="solid")
    success_fill = PatternFill(start_color="70AD47", end_color="70AD47", fill_type="solid")
    warning_fill = PatternFill(start_color="FFC000", end_color="FFC000", fill_type="solid")

    border = Border(
        left=Side(style='thin', color='000000'),
        right=Side(style='thin', color='000000'),
        top=Side(style='thin', color='000000'),
        bottom=Side(style='thin', color='000000')
    )

    # Заголовок с градиентом
    sheet.merge_cells('A1:F1')
    title_cell = sheet['A1']
    title_cell.value = f"📊 ОТЧЁТ ПО БОТУ - {stats['general']['generation_date']}"
    title_cell.fill = header_fill
    title_cell.font = Font(bold=True, size=18, color="FFFFFF")
    title_cell.alignment = Alignment(horizontal='center', vertical='center')
    title_cell.border = border

    # Устанавливаем высоту строки заголовка
    sheet.row_dimensions[1].height = 30

    # KPI метрики с улучшенным форматированием
    row = 3
    kpi_data = [
        ("👥 Всего пользователей", stats['general']['total_users'], "info"),
        ("✅ Пользователи с доступом", stats['general']['users_with_access'], "success"),
        ("📝 Всего генераций", stats['general']['total_generations'], "info"),
        ("🖼️ Всего изображений", stats['general']['total_images'], "info"),
        ("🔗 Всего рефералов", stats['general']['total_referrals'], "warning"),
        ("📈 Новых за неделю", stats['general']['active_users_week'], "success"),
    ]

    for metric, value, style_type in kpi_data:
        # Название метрики
        metric_cell = sheet.cell(row=row, column=1, value=metric)
        metric_cell.fill = metric_fill
        metric_cell.font = Font(bold=True, color="FFFFFF", size=11)
        metric_cell.border = border
        metric_cell.alignment = Alignment(horizontal='left', vertical='center')

        # Значение с условным форматированием
        value_cell = sheet.cell(row=row, column=2, value=value)

        if style_type == "success":
            value_cell.fill = success_fill
        elif style_type == "warning":
            value_cell.fill = warning_fill
        else:
            value_cell.fill = value_fill

        value_cell.font = Font(bold=True, size=14, color="FFFFFF")
        value_cell.alignment = Alignment(horizontal='center', vertical='center')
        value_cell.border = border

        # Устанавливаем высоту строки
        sheet.row_dimensions[row].height = 25

        row += 1

    # Статистика подписок
    row += 2
    sheet.cell(row=row, column=1, value="💳 СТАТИСТИКА ПОДПИСОК").font = Font(bold=True, size=14)
    row += 1

    subscription_data = [
        ("💳 Telegram Payments активные", stats['subscriptions']['telegram_payments_active']),
        ("🎁 Подарочные активные", stats['subscriptions']['admin_gifts_active']),
        ("🆓 Бесплатные", stats['subscriptions']['free_users']),
        ("🥉 Basic", stats['subscriptions']['basic_users']),
        ("🥈 Standard", stats['subscriptions']['standard_users']),
        ("🥇 Premium", stats['subscriptions']['premium_users']),
    ]

    for metric, value in subscription_data:
        sheet.cell(row=row, column=1, value=metric)
        sheet.cell(row=row, column=2, value=value)
        row += 1

    # Улучшенная автоширина колонок
    column_widths = {
        'A': 35,  # Метрики
        'B': 20,  # Значения
        'C': 15,  # Дополнительные данные
        'D': 15,  # Данные для графиков
        'E': 15,  # Данные для графиков
        'F': 15,  # Данные для графиков
    }

    for column_letter, width in column_widths.items():
        sheet.column_dimensions[column_letter].width = width

    # Замораживаем панели (первые 2 строки)
    sheet.freeze_panes = 'A3'

    # Добавляем фильтры для данных
    if sheet.max_row > 2:
        max_col_letter = get_column_letter(sheet.max_column)
        sheet.auto_filter.ref = f"A1:{max_col_letter}{sheet.max_row}"


def add_users_detailed_sheet(workbook):
    """Создаёт расширенный лист с пользователями"""
    sheet = workbook.create_sheet(title="👥 Пользователи")

    # Расширенные заголовки
    headers = [
        "ID", "Telegram ID", "Username", "Имя", "Фамилия", "Код приглашения",
        "Приглашен кем", "Количество приглашений", "Имеет доступ", "Тип подписки",
        "Тариф", "Статус платежа", "Дата истечения", "Дата отписки",
        "Дата первого присоединения", "Всего генераций", "Всего изображений"
    ]

    # Улучшенные стили заголовков
    header_fill = PatternFill(start_color="1F4E79", end_color="1F4E79", fill_type="solid")
    border = Border(
        left=Side(style='thin'), right=Side(style='thin'),
        top=Side(style='thin'), bottom=Side(style='thin')
    )

    for col, header in enumerate(headers, start=1):
        cell = sheet.cell(row=1, column=col, value=header)
        cell.font = Font(bold=True, color="FFFFFF", size=10)
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal='center', wrap_text=True, vertical='center')
        cell.border = border

    # Устанавливаем высоту строки заголовка
    sheet.row_dimensions[1].height = 40

    session = Session()
    try:
        users = session.query(User).all()
        for row, user in enumerate(users, start=2):
            # Подсчитываем генерации и изображения для каждого пользователя
            user_generations = session.query(Generation).filter(Generation.user_id == user.id).count()
            user_images = session.query(Image).filter(Image.user_id == user.id).count()

            # Находим инвайтера через таблицу invites
            invite_record = session.query(Invite).filter(Invite.invited_user_id == user.id).first()
            inviter = None
            if invite_record:
                inviter = session.query(User).filter(User.id == invite_record.inviter_id).first()

            # Заполняем данные
            sheet.cell(row=row, column=1, value=user.id)
            sheet.cell(row=row, column=2, value=user.telegram_id)
            sheet.cell(row=row, column=3, value=user.username)
            sheet.cell(row=row, column=4, value=user.first_name)
            sheet.cell(row=row, column=5, value=user.last_name)
            sheet.cell(row=row, column=6, value=user.invite_code)
            sheet.cell(row=row, column=7, value=inviter.username if inviter else "")
            sheet.cell(row=row, column=8, value=user.invites_count)
            sheet.cell(row=row, column=9, value="Да" if user.has_access else "Нет")
            sheet.cell(row=row, column=10, value=user.subscription_type or "free")
            sheet.cell(row=row, column=11, value=user.tariff or "")
            sheet.cell(row=row, column=12, value=user.payment_status or "")
            sheet.cell(row=row, column=13, value=user.subscription_expires_at.strftime("%Y-%m-%d") if user.subscription_expires_at else "")
            sheet.cell(row=row, column=14, value=user.unsubscribed_at.strftime("%Y-%m-%d %H:%M:%S") if user.unsubscribed_at else "")
            sheet.cell(row=row, column=15, value=user.first_join.strftime("%Y-%m-%d %H:%M:%S"))
            sheet.cell(row=row, column=16, value=user_generations)
            sheet.cell(row=row, column=17, value=user_images)

            # Расширенное условное форматирование
            # Статус доступа
            access_cell = sheet.cell(row=row, column=9)
            if user.has_access:
                access_cell.fill = PatternFill(start_color="70AD47", end_color="70AD47", fill_type="solid")
                access_cell.font = Font(bold=True, color="FFFFFF")
            else:
                access_cell.fill = PatternFill(start_color="C55A5A", end_color="C55A5A", fill_type="solid")
                access_cell.font = Font(bold=True, color="FFFFFF")

            # Тип подписки
            subscription_cell = sheet.cell(row=row, column=10)
            if user.subscription_type == 'prodamus':
                subscription_cell.fill = PatternFill(start_color="2E86AB", end_color="2E86AB", fill_type="solid")
                subscription_cell.font = Font(color="FFFFFF")
            elif user.subscription_type == 'admin_gift':
                subscription_cell.fill = PatternFill(start_color="F18F01", end_color="F18F01", fill_type="solid")
                subscription_cell.font = Font(color="FFFFFF")

            # Тариф
            tariff_cell = sheet.cell(row=row, column=11)
            if user.tariff == 'premium':
                tariff_cell.fill = PatternFill(start_color="FFD700", end_color="FFD700", fill_type="solid")
                tariff_cell.font = Font(bold=True)
            elif user.tariff == 'standard':
                tariff_cell.fill = PatternFill(start_color="C0C0C0", end_color="C0C0C0", fill_type="solid")
                tariff_cell.font = Font(bold=True)
            elif user.tariff == 'basic':
                tariff_cell.fill = PatternFill(start_color="CD7F32", end_color="CD7F32", fill_type="solid")
                tariff_cell.font = Font(bold=True, color="FFFFFF")

            # Активность (генерации и изображения)
            gen_cell = sheet.cell(row=row, column=16)
            img_cell = sheet.cell(row=row, column=17)

            if user_generations > 50:
                gen_cell.fill = PatternFill(start_color="70AD47", end_color="70AD47", fill_type="solid")
            elif user_generations > 10:
                gen_cell.fill = PatternFill(start_color="FFC000", end_color="FFC000", fill_type="solid")

            if user_images > 20:
                img_cell.fill = PatternFill(start_color="70AD47", end_color="70AD47", fill_type="solid")
            elif user_images > 5:
                img_cell.fill = PatternFill(start_color="FFC000", end_color="FFC000", fill_type="solid")

    finally:
        session.close()

    # Оптимизированная ширина колонок для пользователей
    column_widths = {
        'A': 8,   # ID
        'B': 12,  # Telegram ID
        'C': 15,  # Username
        'D': 15,  # Имя
        'E': 15,  # Фамилия
        'F': 25,  # Код приглашения
        'G': 15,  # Приглашен кем
        'H': 12,  # Количество приглашений
        'I': 12,  # Имеет доступ
        'J': 15,  # Тип подписки
        'K': 10,  # Тариф
        'L': 12,  # Статус платежа
        'M': 12,  # Дата истечения
        'N': 18,  # Дата отписки
        'O': 18,  # Дата присоединения
        'P': 12,  # Всего генераций
        'Q': 12,  # Всего изображений
    }

    for column_letter, width in column_widths.items():
        sheet.column_dimensions[column_letter].width = width

    # Замораживаем панели (заголовок)
    sheet.freeze_panes = 'A2'

    # Добавляем фильтры
    if sheet.max_row > 1:
        max_col_letter = get_column_letter(sheet.max_column)
        sheet.auto_filter.ref = f"A1:{max_col_letter}{sheet.max_row}"


def add_activity_sheet(workbook, stats):
    """Создаёт лист с анализом активности"""
    sheet = workbook.create_sheet(title="📈 Активность")

    # Заголовок
    sheet.merge_cells('A1:D1')
    title_cell = sheet['A1']
    title_cell.value = "📈 АНАЛИЗ АКТИВНОСТИ ПОЛЬЗОВАТЕЛЕЙ"
    title_cell.font = Font(bold=True, size=14)
    title_cell.alignment = Alignment(horizontal='center')

    # Общая статистика активности
    row = 3
    activity_data = [
        ("📝 Генерации сегодня", stats['activity']['generations_today']),
        ("📝 Генерации за неделю", stats['activity']['generations_week']),
        ("📝 Генерации за месяц", stats['activity']['generations_month']),
        ("🖼️ Изображения сегодня", stats['activity']['images_today']),
        ("🖼️ Изображения за неделю", stats['activity']['images_week']),
        ("🖼️ Изображения за месяц", stats['activity']['images_month']),
    ]

    for metric, value in activity_data:
        sheet.cell(row=row, column=1, value=metric).font = Font(bold=True)
        sheet.cell(row=row, column=2, value=value)
        row += 1

    # Добавляем статистику по типам контента
    if 'content_types' in stats and stats['content_types']:
        row += 2
        sheet.cell(row=row, column=1, value="📝 СТАТИСТИКА ПО ТИПАМ КОНТЕНТА").font = Font(bold=True, size=12)
        row += 1

        for content_type, count in stats['content_types'].items():
            type_name = {
                'lesson': '📚 Планы уроков',
                'exercise': '✏️ Упражнения',
                'game': '🎮 Игры',
                'other': '📄 Другое'
            }.get(content_type, content_type)

            sheet.cell(row=row, column=1, value=type_name)
            sheet.cell(row=row, column=2, value=count)
            row += 1

    # Добавляем статистику по языкам
    if 'languages' in stats and stats['languages']:
        row += 2
        sheet.cell(row=row, column=1, value="🌍 СТАТИСТИКА ПО ЯЗЫКАМ").font = Font(bold=True, size=12)
        row += 1

        for language, count in stats['languages'].items():
            language_name = {
                'english': '🇺🇸 Английский',
                'spanish': '🇪🇸 Spanish',
                'french': '🇫🇷 French',
                'german': '🇩🇪 German',
                'italian': '🇮🇹 Italian',
                'russian': '🇷🇺 Russian'
            }.get(language, f"🌐 {language.title()}")

            sheet.cell(row=row, column=1, value=language_name)
            sheet.cell(row=row, column=2, value=count)
            row += 1

    # Тренды по дням (последние 30 дней)
    row += 2
    sheet.cell(row=row, column=1, value="📊 ТРЕНДЫ ПО ДНЯМ (последние 30 дней)").font = Font(bold=True, size=12)
    row += 1

    # Заголовки для трендов
    trend_headers = ["Дата", "Новые пользователи", "Генерации", "Изображения"]
    for col, header in enumerate(trend_headers, start=1):
        cell = sheet.cell(row=row, column=col, value=header)
        cell.font = Font(bold=True)
        cell.fill = PatternFill(start_color="E6E6FA", end_color="E6E6FA", fill_type="solid")

    row += 1

    # Данные трендов
    for day_data in stats['daily_trends']:
        sheet.cell(row=row, column=1, value=day_data['date'])
        sheet.cell(row=row, column=2, value=day_data['new_users'])
        sheet.cell(row=row, column=3, value=day_data['generations'])
        sheet.cell(row=row, column=4, value=day_data['images'])
        row += 1

    # Автоширина колонок
    for column in sheet.columns:
        max_length = 0
        column_letter = get_column_letter(column[0].column)

        for cell in column:
            try:
                if hasattr(cell, 'value') and len(str(cell.value)) > max_length:
                    max_length = len(str(cell.value))
            except:
                pass
        adjusted_width = min(max_length + 2, 25)
        sheet.column_dimensions[column_letter].width = adjusted_width


def add_subscription_analysis_sheet(workbook, stats):
    """Создаёт лист с анализом подписок и доходов (обновленная версия с реальными данными)"""
    from openpyxl.styles import PatternFill, Alignment, Border, Side, Font
    
    sheet = workbook.create_sheet(title="💰 Подписки")
    
    # Стили
    header_fill = PatternFill(start_color="4CAF50", end_color="4CAF50", fill_type="solid")
    subheader_fill = PatternFill(start_color="81C784", end_color="81C784", fill_type="solid")
    border = Border(left=Side(style='thin'), right=Side(style='thin'),
                   top=Side(style='thin'), bottom=Side(style='thin'))
    header_font = Font(bold=True, color="FFFFFF")

    # Заголовок
    sheet.merge_cells('A1:F1')
    title_cell = sheet['A1']
    title_cell.value = "💰 АНАЛИЗ ПОДПИСОК И РЕАЛЬНЫХ ДОХОДОВ"
    title_cell.font = Font(bold=True, size=16)
    title_cell.fill = header_fill
    title_cell.alignment = Alignment(horizontal='center')

    # Получаем реальные данные из базы данных
    session = Session()
    try:
        # Статистика по типам подписок
        row = 3
        sheet.cell(row=row, column=1, value="📊 СТАТИСТИКА ПОДПИСОК").font = Font(bold=True, size=12)
        sheet.cell(row=row, column=1).fill = subheader_fill
        sheet.merge_cells(f'A{row}:D{row}')
        row += 1
        
        subscription_details = [
            ("💳 Платные подписки", stats['subscriptions']['telegram_payments_active']),
            ("🎁 Подарочные подписки", stats['subscriptions']['admin_gifts_active']),
            ("🆓 Бесплатные пользователи", stats['subscriptions']['free_users']),
            ("", ""),  # Пустая строка
            ("🥉 Basic тариф", stats['subscriptions']['basic_users']),
            ("🥈 Standard тариф", stats['subscriptions']['standard_users']),
            ("🥇 Premium тариф", stats['subscriptions']['premium_users']),
        ]

        for metric, value in subscription_details:
            if metric:  # Пропускаем пустые строки
                sheet.cell(row=row, column=1, value=metric).font = Font(bold=True)
                sheet.cell(row=row, column=2, value=value)
                for col in ['A', 'B']:
                    sheet.cell(row=row, column=ord(col) - ord('A') + 1).border = border
            row += 1

        # РЕАЛЬНЫЕ ДОХОДЫ НА ОСНОВЕ ПЛАТЕЖНЫХ ДАННЫХ
        row += 2
        sheet.cell(row=row, column=1, value="💰 РЕАЛЬНЫЕ ДОХОДЫ").font = Font(bold=True, size=12)
        sheet.cell(row=row, column=1).fill = subheader_fill
        sheet.merge_cells(f'A{row}:F{row}')
        row += 1

        # Получаем реальные суммы платежей из базы данных
        # Общая сумма всех успешных платежей (в копейках, конвертируем в рубли)
        total_payments_kopecks = session.query(func.sum(User.payment_amount)).filter(
            User.payment_amount.isnot(None),
            User.payment_status == 'paid'
        ).scalar() or 0
        total_payments_rubles = total_payments_kopecks / 100

        # Суммы по подпискам (subscription_amount)
        total_subscription_amount = session.query(func.sum(User.subscription_amount)).filter(
            User.subscription_amount.isnot(None),
            User.has_access == True
        ).scalar() or 0

        # Средняя сумма платежа
        avg_payment = session.query(func.avg(User.payment_amount)).filter(
            User.payment_amount.isnot(None),
            User.payment_status == 'paid'
        ).scalar() or 0
        avg_payment_rubles = avg_payment / 100 if avg_payment else 0

        # Количество платных пользователей
        paid_users_count = session.query(User).filter(
            User.payment_status == 'paid',
            User.has_access == True
        ).count()

        # Доходы по тарифам на основе реальных данных
        basic_real_revenue = session.query(func.sum(User.payment_amount)).filter(
            User.tariff == 'basic',
            User.payment_amount.isnot(None),
            User.payment_status == 'paid'
        ).scalar() or 0
        basic_real_revenue = basic_real_revenue / 100

        standard_real_revenue = session.query(func.sum(User.payment_amount)).filter(
            User.tariff == 'standard',
            User.payment_amount.isnot(None),
            User.payment_status == 'paid'
        ).scalar() or 0
        standard_real_revenue = standard_real_revenue / 100

        premium_real_revenue = session.query(func.sum(User.payment_amount)).filter(
            User.tariff == 'premium',
            User.payment_amount.isnot(None),
            User.payment_status == 'paid'
        ).scalar() or 0
        premium_real_revenue = premium_real_revenue / 100

        # Показываем реальные доходы
        real_revenue_data = [
            ("Общая сумма платежей:", f"{total_payments_rubles:.2f} ₽", "💳"),
            ("Сумма активных подписок:", f"{total_subscription_amount:.2f} ₽", "📊"),
            ("Средний платеж:", f"{avg_payment_rubles:.2f} ₽", "📈"),
            ("Количество платящих:", f"{paid_users_count} чел.", "👥"),
            ("", "", ""),  # Пустая строка
            ("Basic доходы (реальные):", f"{basic_real_revenue:.2f} ₽", "🥉"),
            ("Standard доходы (реальные):", f"{standard_real_revenue:.2f} ₽", "🥈"),
            ("Premium доходы (реальные):", f"{premium_real_revenue:.2f} ₽", "🥇"),
        ]

        for metric, value, icon in real_revenue_data:
            if metric:  # Пропускаем пустые строки
                sheet.cell(row=row, column=1, value=f"{icon} {metric}").font = Font(bold=True)
                sheet.cell(row=row, column=2, value=value)
                if "доходы" in metric or "сумма" in metric.lower():
                    sheet.cell(row=row, column=2).font = Font(bold=True, color="2E7D32")
                for col in ['A', 'B']:
                    sheet.cell(row=row, column=ord(col) - ord('A') + 1).border = border
            row += 1

        # Анализ скидок
        users_with_discounts = session.query(User).filter(
            User.subscription_discount.isnot(None),
            User.subscription_discount > 0
        ).count()
        
        if users_with_discounts > 0:
            row += 1
            sheet.cell(row=row, column=1, value="🏷️ СКИДКИ").font = Font(bold=True, size=12)
            sheet.cell(row=row, column=1).fill = PatternFill(start_color="FFB74D", end_color="FFB74D", fill_type="solid")
            sheet.merge_cells(f'A{row}:D{row}')
            row += 1
            
            avg_discount = session.query(func.avg(User.subscription_discount)).filter(
                User.subscription_discount.isnot(None),
                User.subscription_discount > 0
            ).scalar() or 0
            
            max_discount = session.query(func.max(User.subscription_discount)).filter(
                User.subscription_discount.isnot(None)
            ).scalar() or 0
            
            discount_data = [
                ("Пользователей со скидками:", f"{users_with_discounts} чел.", "👥"),
                ("Средняя скидка:", f"{avg_discount:.1f}%", "📊"),
                ("Максимальная скидка:", f"{max_discount:.1f}%", "🔥"),
            ]
            
            for metric, value, icon in discount_data:
                sheet.cell(row=row, column=1, value=f"{icon} {metric}").font = Font(bold=True)
                sheet.cell(row=row, column=2, value=value)
                for col in ['A', 'B']:
                    sheet.cell(row=row, column=ord(col) - ord('A') + 1).border = border
                row += 1

        # Возвраты (если есть)
        total_refunds = session.query(func.sum(RefundsHistory.refund_amount)).filter(
            RefundsHistory.refund_success == True
        ).scalar() or 0

        if total_refunds > 0:
            row += 1
            sheet.cell(row=row, column=1, value="🔄 ВОЗВРАТЫ").font = Font(bold=True, size=12)
            sheet.cell(row=row, column=1).fill = PatternFill(start_color="FF6B73", end_color="FF6B73", fill_type="solid")
            sheet.merge_cells(f'A{row}:D{row}')
            row += 1
            
            sheet.cell(row=row, column=1, value="❌ Общая сумма возвратов:").font = Font(bold=True)
            sheet.cell(row=row, column=2, value=f"{total_refunds:.2f} ₽").font = Font(bold=True, color="D32F2F")
            for col in ['A', 'B']:
                sheet.cell(row=row, column=ord(col) - ord('A') + 1).border = border
            row += 1
            
            # Чистый доход
            net_revenue = total_payments_rubles - total_refunds
            sheet.cell(row=row, column=1, value="💰 ЧИСТЫЙ ДОХОД:").font = Font(bold=True, size=12)
            sheet.cell(row=row, column=2, value=f"{net_revenue:.2f} ₽").font = Font(bold=True, size=12, color="2E7D32")
            for col in ['A', 'B']:
                sheet.cell(row=row, column=ord(col) - ord('A') + 1).border = border

        # Автоширина колонок
        for column in sheet.columns:
            max_length = 0
            column_letter = column[0].column_letter
            for cell in column:
                try:
                    if len(str(cell.value)) > max_length:
                        max_length = len(str(cell.value))
                except:
                    pass
            adjusted_width = min(max_length + 2, 40)
            sheet.column_dimensions[column_letter].width = adjusted_width
            
    except Exception as e:
        sheet.cell(row=3, column=1, value=f"Ошибка при загрузке реальных данных о доходах: {e}")
    finally:
        session.close()


def add_referrals_sheet(workbook, stats):
    """Создаёт лист с анализом реферальной системы"""
    sheet = workbook.create_sheet(title="🔗 Рефералы")

    # Заголовок
    sheet.merge_cells('A1:D1')
    title_cell = sheet['A1']
    title_cell.value = "🔗 АНАЛИЗ РЕФЕРАЛЬНОЙ СИСТЕМЫ"
    title_cell.font = Font(bold=True, size=14)
    title_cell.alignment = Alignment(horizontal='center')

    # Общая статистика рефералов
    row = 3
    referral_data = [
        ("🎁 Всего бонусов", stats['referrals']['total_bonuses']),
        ("✅ Активные бонусы", stats['referrals']['active_bonuses']),
        ("📝 Бонусы генераций", stats['referrals']['generation_bonuses']),
        ("🖼️ Бонусы изображений", stats['referrals']['image_bonuses']),
        ("👥 Всего рефералов", stats['general']['total_referrals']),
    ]

    for metric, value in referral_data:
        sheet.cell(row=row, column=1, value=metric).font = Font(bold=True)
        sheet.cell(row=row, column=2, value=value)
        row += 1

    # Топ инвайтеры
    row += 2
    sheet.cell(row=row, column=1, value="🏆 ТОП-10 ИНВАЙТЕРОВ").font = Font(bold=True, size=12)
    row += 1

    # Заголовки для топа
    top_headers = ["Место", "Username", "Имя", "Количество приглашений"]
    for col, header in enumerate(top_headers, start=1):
        cell = sheet.cell(row=row, column=col, value=header)
        cell.font = Font(bold=True)
        cell.fill = PatternFill(start_color="FFD700", end_color="FFD700", fill_type="solid")

    row += 1

    # Данные топа
    for i, inviter in enumerate(stats['top_inviters'], 1):
        sheet.cell(row=row, column=1, value=f"#{i}")
        sheet.cell(row=row, column=2, value=inviter['username'])
        sheet.cell(row=row, column=3, value=f"{inviter['first_name']} {inviter['last_name']}".strip())
        sheet.cell(row=row, column=4, value=inviter['invites_count'])

        # Выделяем топ-3
        if i <= 3:
            for col in range(1, 5):
                cell = sheet.cell(row=row, column=col)
                if i == 1:
                    cell.fill = PatternFill(start_color="FFD700", end_color="FFD700", fill_type="solid")  # Золото
                elif i == 2:
                    cell.fill = PatternFill(start_color="C0C0C0", end_color="C0C0C0", fill_type="solid")  # Серебро
                elif i == 3:
                    cell.fill = PatternFill(start_color="CD7F32", end_color="CD7F32", fill_type="solid")  # Бронза

        row += 1

    # Автоширина колонок
    for column in sheet.columns:
        max_length = 0
        column_letter = get_column_letter(column[0].column)
        for cell in column:
            try:
                if len(str(cell.value)) > max_length:
                    max_length = len(str(cell.value))
            except:
                pass
        adjusted_width = min(max_length + 2, 25)
        sheet.column_dimensions[column_letter].width = adjusted_width


def add_charts_to_dashboard(sheet, stats):
    """Добавляет графики на Dashboard лист"""
    try:
        from openpyxl.chart import PieChart, LineChart, BarChart, Reference

        # === КРУГОВАЯ ДИАГРАММА ПОДПИСОК ===
        # Данные для диаграммы подписок
        subscription_data = [
            ["Тип подписки", "Количество"],
            ["Платные", stats['subscriptions']['telegram_payments_active']],
            ["Подарочные", stats['subscriptions']['admin_gifts_active']],
            ["Бесплатные", stats['subscriptions']['free_users']],
        ]

        # Размещаем данные на листе
        start_row = 15
        for row_idx, row_data in enumerate(subscription_data):
            for col_idx, value in enumerate(row_data):
                sheet.cell(row=start_row + row_idx, column=4 + col_idx, value=value)

        # Создаём круговую диаграмму
        pie_chart = PieChart()
        pie_chart.title = "Распределение по типам подписок"
        pie_chart.width = 15
        pie_chart.height = 10

        # Данные и категории
        data = Reference(sheet, min_col=5, min_row=start_row+1, max_row=start_row+3, max_col=5)
        categories = Reference(sheet, min_col=4, min_row=start_row+1, max_row=start_row+3, max_col=4)

        pie_chart.add_data(data, titles_from_data=False)
        pie_chart.set_categories(categories)

        # Размещаем диаграмму
        sheet.add_chart(pie_chart, "H3")

        # === ЛИНЕЙНЫЙ ГРАФИК АКТИВНОСТИ ===
        # Данные для графика активности (последние 14 дней)
        activity_data = [["Дата", "Генерации", "Изображения", "Новые пользователи"]]
        for day_data in stats['daily_trends'][:14]:  # Последние 14 дней
            activity_data.append([
                day_data['date'][-5:],  # Только месяц-день
                day_data['generations'],
                day_data['images'],
                day_data['new_users']
            ])

        # Размещаем данные
        start_row = 25
        for row_idx, row_data in enumerate(activity_data):
            for col_idx, value in enumerate(row_data):
                sheet.cell(row=start_row + row_idx, column=4 + col_idx, value=value)

        # Создаём линейный график
        line_chart = LineChart()
        line_chart.title = "Активность за последние 14 дней"
        line_chart.y_axis.title = "Количество"
        line_chart.x_axis.title = "Дата"
        line_chart.width = 20
        line_chart.height = 12

        # Данные для графика
        data = Reference(sheet, min_col=5, min_row=start_row, max_row=start_row+14, max_col=7)
        categories = Reference(sheet, min_col=4, min_row=start_row+1, max_row=start_row+14, max_col=4)

        line_chart.add_data(data, titles_from_data=True)
        line_chart.set_categories(categories)

        # Размещаем график
        sheet.add_chart(line_chart, "H18")

        # === СТОЛБЧАТАЯ ДИАГРАММА ТАРИФОВ ===
        # Данные для диаграммы тарифов
        tariff_data = [
            ["Тариф", "Пользователи"],
            ["Basic", stats['subscriptions']['basic_users']],
            ["Standard", stats['subscriptions']['standard_users']],
            ["Premium", stats['subscriptions']['premium_users']],
        ]

        # Размещаем данные
        start_row = 45
        for row_idx, row_data in enumerate(tariff_data):
            for col_idx, value in enumerate(row_data):
                sheet.cell(row=start_row + row_idx, column=4 + col_idx, value=value)

        # Создаём столбчатую диаграмму
        bar_chart = BarChart()
        bar_chart.title = "Распределение по тарифам"
        bar_chart.y_axis.title = "Количество пользователей"
        bar_chart.x_axis.title = "Тариф"
        bar_chart.width = 15
        bar_chart.height = 10

        # Данные для диаграммы
        data = Reference(sheet, min_col=5, min_row=start_row+1, max_row=start_row+3, max_col=5)
        categories = Reference(sheet, min_col=4, min_row=start_row+1, max_row=start_row+3, max_col=4)

        bar_chart.add_data(data, titles_from_data=False)
        bar_chart.set_categories(categories)

        # Размещаем диаграмму (сдвигаем вниз, чтобы не пересекалась с линейным графиком)
        sheet.add_chart(bar_chart, "A35")

    except ImportError:
        # Если модули для графиков недоступны, просто пропускаем
        logger.warning("Модули для создания графиков недоступны")
    except Exception as e:
        logger.error(f"Ошибка при создании графиков: {e}")


@admin_only
async def admin_report_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Генерирует расширенный Excel отчёт с подробной статистикой и графиками"""
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return
    query = update.callback_query
    await query.answer()

    try:
        # Уведомляем о начале генерации
        await safe_edit_message_text(query, "🔄 Обновляем данные...")

        # Запускаем миграцию данных (обновляем кэши)
        migrate_and_update_user_data()

        await safe_edit_message_text(query, "📊 Собираем статистику...")

        # Собираем всю статистику
        stats = collect_comprehensive_statistics()
        if not stats:
            await safe_edit_message_text(query, "❌ Ошибка при сборе статистики.", reply_markup=admin_menu_keyboard())
            return

        await safe_edit_message_text(query, "📊 Создаём листы отчёта...")

        # Создаём новый workbook
        workbook = openpyxl.Workbook()

        # Удаляем стандартный лист
        default_sheet = workbook.active
        workbook.remove(default_sheet)

        # === СОЗДАЁМ ВСЕ ЛИСТЫ ===

        # 1. Dashboard с общей статистикой и графиками
        add_dashboard_sheet(workbook, stats)

        # 2. Расширенный лист пользователей
        add_users_detailed_sheet(workbook)

        # 3. Анализ активности
        add_activity_sheet(workbook, stats)

        # 4. Анализ подписок и доходов
        add_subscription_analysis_sheet(workbook, stats)

        # 5. Анализ реферальной системы
        add_referrals_sheet(workbook, stats)

        # 6. Пользователи канала (существующий функционал)
        add_channel_members_sheet(workbook)

        # 7. Анализ возвратов
        add_refunds_analysis_sheet(workbook)

        await safe_edit_message_text(query, "📈 Добавляем графики...")

        # Добавляем графики на Dashboard
        dashboard_sheet = workbook["📊 Dashboard"]
        add_charts_to_dashboard(dashboard_sheet, stats)

        await safe_edit_message_text(query, "💾 Сохраняем файл...")

        # Сохраняем файл
        excel_file = BytesIO()
        workbook.save(excel_file)
        excel_file.seek(0)

        # Формируем название файла с датой
        current_date = datetime.now().strftime("%Y-%m-%d_%H-%M")
        filename = f"bot_analytics_report_{current_date}.xlsx"

        # Формируем подробное описание отчёта
        caption = f"""📊 <b>РАСШИРЕННЫЙ АНАЛИТИЧЕСКИЙ ОТЧЁТ</b>

📅 Дата: {stats['general']['generation_date']}
👥 Всего пользователей: {stats['general']['total_users']}
✅ С доступом: {stats['general']['users_with_access']}
📝 Генераций: {stats['general']['total_generations']}
🖼️ Изображений: {stats['general']['total_images']}

📋 <b>Листы отчёта:</b>
• 📊 Dashboard - общая статистика и графики
• 👥 Пользователи - детальная информация
• 📈 Активность - анализ использования
• 💰 Подписки - доходы и тарифы
• 🔗 Рефералы - реферальная система
• 📺 Пользователи канала - участники канала"""

        # Отправляем файл
        await context.bot.send_document(
            chat_id=query.message.chat_id,
            document=excel_file,
            filename=filename,
            caption=caption,
            parse_mode='HTML'
        )

        await safe_edit_message_text(
            query,
            "✅ Расширенный аналитический отчёт успешно сгенерирован и отправлен!",
            reply_markup=admin_menu_keyboard()
        )

        logger.info(f"Расширенный Excel отчёт успешно сгенерирован для админа {query.from_user.id}")

    except Exception as e:
        logger.error(f"Ошибка при создании расширенного отчета: {e}")
        await safe_edit_message_text(
            query,
            f"❌ Произошла ошибка при создании отчета: {str(e)[:100]}...",
            reply_markup=admin_menu_keyboard()
        )
