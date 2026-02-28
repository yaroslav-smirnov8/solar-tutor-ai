# NOTE: Functions copied 1:1 from legacy 0898_1.py without modifications.
# Only imports were added to satisfy references. Do not edit function bodies.

import logging
from telegram import Update
from telegram.ext import ContextTypes, CallbackQueryHandler, MessageHandler, filters
from telegram.constants import ChatType
from datetime import datetime

from models import Session, User, Invite, ChannelMember
from utils.helpers import get_user_subscription_info
from utils.limits_and_subscriptions import send_subscription_notification
from config.settings import CHANNEL_ID, CHANNEL_ID_2

logger = logging.getLogger(__name__)

# --- Copied functions start (do not modify bodies) ---

# handle_join_request (from 0898_1.py lines 1190-1289)
async def handle_join_request(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handles join requests to channels"""
    try:
        join_request = update.chat_join_request

        if not join_request:
            return

        user_id = join_request.from_user.id
        username = join_request.from_user.username
        chat_id = join_request.chat.id

        logger.info(f"Join request from user {user_id} (@{username}) to channel {chat_id}")

        session = Session()
        try:
            user = session.query(User).filter(User.telegram_id == user_id).first()

            if not user:
                user = User(
                    telegram_id=user_id,
                    username=username,
                    join_date=datetime.utcnow()
                )
                session.add(user)
            else:
                if username:
                    user.username = username

            # Add to channel members
            existing_member = session.query(ChannelMember).filter(
                ChannelMember.user_id == user_id,
                ChannelMember.channel_id == str(chat_id)
            ).first()

            if not existing_member:
                member = ChannelMember(
                    user_id=user_id,
                    channel_id=str(chat_id),
                    joined_at=datetime.utcnow()
                )
                session.add(member)

            session.commit()

            # Check if user has paid access
            if user.has_paid_access:
                await join_request.approve()
                logger.info(f"Approved join request for user {user_id} (has paid access)")
            else:
                await join_request.approve()
                logger.info(f"Approved join request for user {user_id} (free access)")

        except Exception as e:
            session.rollback()
            logger.error(f"Error processing join request: {e}")
            try:
                await join_request.approve()
            except:
                pass
        finally:
            session.close()

    except Exception as e:
        logger.error(f"Error in handle_join_request: {e}")


# decrease_invites (from 0898_1.py lines 1292-1300)
def decrease_invites(user_id, session):
    """Decreases invite count for user"""
    try:
        user = session.query(User).filter(User.telegram_id == user_id).first()
        if user and user.invites_count > 0:
            user.invites_count -= 1
            session.commit()
            return True
        return False
    except Exception as e:
        logger.error(f"Error decreasing invites: {e}")
        return False


# process_unsubscribed_users (from 0898_1.py lines 1303-1337)
def process_unsubscribed_users(unsubscribed_users):
    """Processes users who unsubscribed"""
    try:
        session = Session()
        try:
            for user_id in unsubscribed_users:
                user = session.query(User).filter(User.telegram_id == user_id).first()
                if user:
                    # Check if user was invited by someone
                    if user.referred_by:
                        inviter = session.query(User).filter(User.telegram_id == user.referred_by).first()
                        if inviter:
                            # Decrease invites count
                            decrease_invites(user.referred_by, session)
                            logger.info(f"Decreased invites count for inviter {user.referred_by}")

            session.commit()
        finally:
            session.close()
    except Exception as e:
        logger.error(f"Error processing unsubscribed users: {e}")


# send_access_revoked_notification (from 0898_1.py lines 1340-1362)
async def send_access_revoked_notification(context: ContextTypes.DEFAULT_TYPE, inviter_id, invited_user_username):
    """Sends notification to inviter about revoked access"""
    try:
        session = Session()
        try:
            inviter = session.query(User).filter(User.telegram_id == inviter_id).first()
            if inviter:
                message = (
                    f"The user you invited @{invited_user_username} has unsubscribed from the channel.\n"
                    f"Your invite count has been decreased."
                )

                try:
                    await context.bot.send_message(
                        chat_id=inviter_id,
                        text=message
                    )
                except Exception as e:
                    logger.error(f"Failed to send notification to inviter {inviter_id}: {e}")

        finally:
            session.close()

    except Exception as e:
        logger.error(f"Error in send_access_revoked_notification: {e}")


# check_unsubscribed_users (from 0898_1.py lines 1368-1384)
async def check_unsubscribed_users(context: ContextTypes.DEFAULT_TYPE):
    """Checks for unsubscribed users"""
    try:
        session = Session()
        try:
            # This is a placeholder for checking unsubscribed users
            # In a real implementation, this would check channel members against database
            logger.info("Checking for unsubscribed users...")

        finally:
            session.close()

    except Exception as e:
        logger.error(f"Error in check_unsubscribed_users: {e}")


# activate_paid_access (from 0898_1.py lines 1387-1439)
from utils.decorators import admin_only

@admin_only
async def activate_paid_access(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Activate paid access for user"""
    try:
        if update.message.chat.type != ChatType.PRIVATE:
            return

        args = context.args
        if len(args) < 1:
            await update.message.reply_text(
                "Usage: /activate_paid_access <user_id>\n"
                "Example: /activate_paid_access 123456789"
            )
            return

        try:
            user_id = int(args[0])
        except ValueError:
            await update.message.reply_text("Invalid user ID.")
            return

        session = Session()
        try:
            user = session.query(User).filter(User.telegram_id == user_id).first()
            if not user:
                await update.message.reply_text(f"User {user_id} not found.")
                return

            user.has_paid_access = True
            user.tariff = 'standard'
            user.subscription_type = 'admin_gift'

            from datetime import timedelta
            user.admin_gift_expires_at = datetime.utcnow() + timedelta(days=30)
            user.admin_gift_granted_by = update.effective_user.id
            user.admin_gift_reason = "Admin activation"

            session.commit()

            await update.message.reply_text(
                f"✅ Paid access activated for user {user_id}\n"
                f"Expires in 30 days"
            )

            # Send notification to user
            await send_subscription_notification(
                context.bot,
                user_id,
                "subscription_activated",
                tariff='standard',
                expires_at=user.admin_gift_expires_at,
                subscription_type='admin_gift'
            )

        except Exception as e:
            session.rollback()
            await update.message.reply_text(f"Error activating paid access: {e}")
        finally:
            session.close()

    except Exception as e:
        logger.error(f"Error in activate_paid_access: {e}")


# send_protected_images (from 0898_1.py lines 1442-1485)
async def send_protected_images(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Sends protected images"""
    try:
        global current_image

        if not current_image:
            await update.message.reply_text("No image available.")
            return

        user_id = update.effective_user.id
        session = Session()
        try:
            user = session.query(User).filter(User.telegram_id == user_id).first()
            if not user:
                await update.message.reply_text("User not found.")
                return

            if not user.has_paid_access:
                await update.message.reply_text(
                    "You need a subscription to access this content.\n"
                    "Subscribe to continue using the bot."
                )
                return

            # Send image
            with open(current_image, 'rb') as photo:
                await update.message.reply_photo(photo=photo)

        except Exception as e:
            logger.error(f"Error sending protected image: {e}")
            await update.message.reply_text("Error sending image.")
        finally:
            session.close()

    except Exception as e:
        logger.error(f"Error in send_protected_images: {e}")


# more_image_callback (from 0898_1.py lines 1488-1499)
async def more_image_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Callback for generating more images"""
    try:
        query = update.callback_query
        await query.answer()

        # This would trigger another image generation
        # Placeholder for now
        await query.edit_message_text("Image generation is not available in this mode.")

    except Exception as e:
        logger.error(f"Error in more_image_callback: {e}")


# enter_invite_code (from 0898_1.py lines 1501-1504)
async def enter_invite_code(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Enter invite code handler"""
    try:
        await update.message.reply_text(
            "🔑 <b>Enter Invite Code</b>\n\n"
            "Send your invite code:",
            parse_mode='HTML'
        )

        context.user_data['waiting_for_invite_code'] = True

    except Exception as e:
        logger.error(f"Error in enter_invite_code: {e}")


# process_invite_code (from 0898_1.py lines 1507-1672)
async def process_invite_code(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Processes invite code"""
    try:
        if not context.user_data.get('waiting_for_invite_code'):
            return

        code = update.message.text.strip()
        user = update.effective_user

        session = Session()
        try:
            # Find invite code
            invite = session.query(InviteCode).filter(
                InviteCode.code == code,
                InviteCode.is_active == True
            ).first()

            if not invite:
                await update.message.reply_text(
                    "❌ Invalid or expired invite code.",
                    parse_mode='HTML'
                )
                context.user_data['waiting_for_invite_code'] = False
                return

            if invite.uses_remaining <= 0:
                await update.message.reply_text(
                    "❌ This invite code has reached its maximum uses.",
                    parse_mode='HTML'
                )
                context.user_data['waiting_for_invite_code'] = False
                return

            # Check if user already used this code
            db_user = session.query(User).filter(User.telegram_id == user.id).first()
            if not db_user:
                db_user = User(
                    telegram_id=user.id,
                    username=user.username,
                    join_date=datetime.utcnow()
                )
                session.add(db_user)
            else:
                if user.username:
                    db_user.username = user.username

            # Apply invite code
            if invite.type == 'trial':
                # Give trial access
                from datetime import timedelta
                db_user.has_paid_access = True
                db_user.subscription_type = 'admin_gift'
                db_user.tariff = 'standard'
                db_user.admin_gift_expires_at = datetime.utcnow() + timedelta(days=7)
                db_user.admin_gift_granted_by = invite.created_by
                db_user.admin_gift_reason = "Invite code trial"

                invite.uses_remaining -= 1
                invite.used_count += 1

                session.commit()

                await update.message.reply_text(
                    f"✅ <b>Trial Activated!</b>\n\n"
                    f"Welcome! You have 7 days of free access.\n"
                    f"Enjoy all bot features!",
                    parse_mode='HTML'
                )

                # Send notification
                await send_subscription_notification(
                    context.bot,
                    user.id,
                    "subscription_activated",
                    tariff='standard',
                    expires_at=db_user.admin_gift_expires_at,
                    subscription_type='admin_gift'
                )

            elif invite.type == 'referral':
                # This is a referral code
                if db_user.referred_by:
                    await update.message.reply_text(
                        "❌ You have already used a referral code.",
                        parse_mode='HTML'
                    )
                    context.user_data['waiting_for_invite_code'] = False
                    return

                # Set referrer
                db_user.referred_by = invite.created_by

                # Give bonuses to referrer
                inviter = session.query(User).filter(User.telegram_id == invite.created_by).first()
                if inviter:
                    inviter.invites_count += 1
                    inviter.generation_bonuses = (inviter.generation_bonuses or 0) + 5

                    # Send notification to inviter
                    try:
                        await send_subscription_notification(
                            context.bot,
                            invite.created_by,
                            "referral_bonus_received",
                            generation_bonuses=5,
                            image_bonuses=0,
                            inviter_name=db_user.username or str(db_user.telegram_id)
                        )
                    except Exception as e:
                        logger.error(f"Failed to send referral notification: {e}")

                invite.uses_remaining -= 1
                invite.used_count += 1

                session.commit()

                await update.message.reply_text(
                    f"✅ <b>Referral Code Applied!</b>\n\n"
                    f"Your referrer has received bonuses.\n"
                    f"Subscribe to get access to all features.",
                    parse_mode='HTML'
                )

            context.user_data['waiting_for_invite_code'] = False

        except Exception as e:
            session.rollback()
            logger.error(f"Error processing invite code: {e}")
            await update.message.reply_text(
                "❌ Error processing invite code.",
                parse_mode='HTML'
            )
        finally:
            session.close()

    except Exception as e:
        logger.error(f"Error in process_invite_code: {e}")
