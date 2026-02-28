"""
Navigation and subscription callback handlers for menu flows and user state transitions
"""

import uuid
import logging
from datetime import datetime, timedelta, timezone
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.constants import ChatType
from telegram.ext import ContextTypes, ConversationHandler

from config import ADMIN_IDS, CHANNEL_ID, CHANNEL_ID_2, REQUIRED_INVITES
from config import BASIC_GENERATIONS, BASIC_IMAGES, STANDARD_GENERATIONS, STANDARD_IMAGES, PREMIUM_GENERATIONS, PREMIUM_IMAGES
from models import Session, User, Invite, ReferralBonus

from utils.helpers import (
    get_or_create_user,
    get_or_create_user_with_flag,
    is_fully_subscribed,
    check_both_subscriptions,
    check_user_access_with_channels,
    send_message_safe,
    check_subscription_expiry,
    get_remaining_limits,
    get_user_subscription_info,
    add_referral_bonus,
    safe_edit_message_text,
)
from .commands import start
from security.security_logger import centralized_security_logger as security_logger
from handlers.join_and_invites import send_protected_images

logger = logging.getLogger(__name__)
from utils.decorators import rate_limit
from models import Session, User

# Constants for conversation states
LANGUAGE = 'LANGUAGE'
TOPIC = 'TOPIC'





async def main_menu_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Returns the user to the main menu"""
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return
    query = update.callback_query
    await query.answer()

    # Call the start function to display the main menu
    await start(update, context)


async def check_invites_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    user = query.from_user
    session = Session()

    try:
        db_user = await get_or_create_user(session, user)
        active_invites = session.query(Invite).filter(Invite.inviter_id == db_user.id,
                                                      Invite.status == "subscribed").count()

        # Get information about referral bonuses (valid for 30 days)
        thirty_days_ago = datetime.now(timezone.utc) - timedelta(days=30)
        generation_bonuses = session.query(ReferralBonus).filter(
            ReferralBonus.user_id == db_user.id,
            ReferralBonus.bonus_type == 'generation',
            ReferralBonus.created_at >= thirty_days_ago,
            ReferralBonus.used_count < ReferralBonus.amount
        ).all()

        image_bonuses = session.query(ReferralBonus).filter(
            ReferralBonus.user_id == db_user.id,
            ReferralBonus.bonus_type == 'image',
            ReferralBonus.created_at >= thirty_days_ago,
            ReferralBonus.used_count < ReferralBonus.amount
        ).all()

        total_gen_bonuses = sum(bonus.amount - bonus.used_count for bonus in generation_bonuses)
        total_img_bonuses = sum(bonus.amount - bonus.used_count for bonus in image_bonuses)

        keyboard = [
            [InlineKeyboardButton("Check subscription", callback_data="check_subscription")],
            [InlineKeyboardButton("My Invites", callback_data="check_invites")],
            [InlineKeyboardButton("Menu", callback_data="main_menu")]  # Add "Menu" button
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)

        message = f"📊 <b>Your invitations and bonuses</b>\n\n"
        message += f"👥 Active invitations: {active_invites}\n"
        message += f"🎉 Total invited: {db_user.invites_count}\n"
        message += f"🔓 Access status: {'Available' if db_user.has_access else 'Not available'}\n\n"

        if total_gen_bonuses > 0 or total_img_bonuses > 0:
            message += f"🎁 <b>Today's referral bonuses:</b>\n"
            if total_gen_bonuses > 0:
                message += f"• Bonus text generations: {total_gen_bonuses}\n"
            if total_img_bonuses > 0:
                message += f"• Bonus image generations: {total_img_bonuses}\n"
            message += "\n💡 Bonuses are used automatically first!\n\n"

        message += f"ℹ️ <b>How the referral system works:</b>\n"
        message += f"• For each invited person, you get 5 generations + 5 images\n"
        message += f"• The invited person gets 10 generations + 3 images\n"
        message += f"• Bonuses are valid only on the day of invitation\n"
        message += f"• Each user can be invited only once"

        current_text = query.message.text or ""
        logger.info(
            f"check_invites: user_id={user.id} active_invites={active_invites} "
            f"total_invited={db_user.invites_count} bonuses_gen={total_gen_bonuses} bonuses_img={total_img_bonuses} "
            f"same_text={current_text == message}"
        )
        if current_text == message:
            sent_message = await context.bot.send_message(
                chat_id=user.id,
                text=message,
                reply_markup=reply_markup,
                parse_mode='HTML'
            )
            logger.info(f"check_invites: sent_new_message message_id={sent_message.message_id}")
        else:
            edit_result = await safe_edit_message_text(
                query,
                message,
                reply_markup=reply_markup,
                parse_mode='HTML'
            )
            if not edit_result:
                sent_message = await context.bot.send_message(
                    chat_id=user.id,
                    text=message,
                    reply_markup=reply_markup,
                    parse_mode='HTML'
                )
                logger.info(f"check_invites: edit_failed_sent_new message_id={sent_message.message_id}")
            else:
                logger.info(f"check_invites: edited_message message_id={edit_result.message_id}")

    except Exception as e:
        logger.error(f"Error checking invites: {e}", exc_info=True)
        await query.edit_message_text("An error occurred while checking your invites. Please try again later.")

    finally:
        session.close()


async def get_invite_code_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Shows the user their invitation code"""
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return
    query = update.callback_query
    await query.answer()

    user = query.from_user
    session = Session()

    try:
        db_user = await get_or_create_user(session, user)

        # Generate a new code if it doesn't exist or is expired
        if not db_user.invite_code or not db_user.invite_code_generated_at or \
           datetime.utcnow() - db_user.invite_code_generated_at > timedelta(days=7):
            db_user.invite_code = str(uuid.uuid4())[:8]
            db_user.invite_code_generated_at = datetime.utcnow()
            session.commit()

        # Create an invitation link
        # Use the correct bot name with underscores
        bot_username = "SolarTutor_Bot"  # IMPORTANT: with underscores!
        invite_link = f"https://t.me/{bot_username}?start={db_user.invite_code}"
        logger.info(f"Generated link: {invite_link}")

        # Get information about current user bonuses (valid for 30 days)
        thirty_days_ago = datetime.now(timezone.utc) - timedelta(days=30)
        generation_bonuses = session.query(ReferralBonus).filter(
            ReferralBonus.user_id == db_user.id,
            ReferralBonus.bonus_type == 'generation',
            ReferralBonus.created_at >= thirty_days_ago,
            ReferralBonus.used_count < ReferralBonus.amount
        ).all()

        image_bonuses = session.query(ReferralBonus).filter(
            ReferralBonus.user_id == db_user.id,
            ReferralBonus.bonus_type == 'image',
            ReferralBonus.created_at >= thirty_days_ago,
            ReferralBonus.used_count < ReferralBonus.amount
        ).all()

        total_gen_bonuses = sum(bonus.amount - bonus.used_count for bonus in generation_bonuses)
        total_img_bonuses = sum(bonus.amount - bonus.used_count for bonus in image_bonuses)

        keyboard = [
            [InlineKeyboardButton("👥 My Invitations", callback_data='check_invites')],
            [InlineKeyboardButton("🏠 Main Menu", callback_data='main_menu')]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)

        message = f"🎁 <b>Your referral link</b>\n\n"
        message += f"<b>Link for friends:</b>\n{invite_link}\n\n"

        if total_gen_bonuses > 0 or total_img_bonuses > 0:
            message += f"🎉 <b>Your current bonuses:</b>\n"
            if total_gen_bonuses > 0:
                message += f"• Bonus text generations: {total_gen_bonuses}\n"
            if total_img_bonuses > 0:
                message += f"• Bonus image generations: {total_img_bonuses}\n"
            message += "\n"

        message += f"💰 <b>What you'll get for each invited person:</b>\n"
        message += f"• 5 free text generations\n"
        message += f"• 5 free image generations\n\n"

        message += f"🎁 <b>What your friend will get:</b>\n"
        message += f"• 10 free text generations\n"
        message += f"• 3 free image generations\n\n"

        message += f"📊 <b>Total invited:</b> {db_user.invites_count}\n\n"

        message += f"ℹ️ <b>How it works:</b>\n"
        message += f"1. Share the link with friends\n"
        message += f"2. Friend clicks the link\n"
        message += f"3. You both get bonuses automatically!\n"
        message += f"4. Bonuses are valid on the day of invitation\n\n"

        message += f"⏰ Link updates automatically every 24 hours"

        # Check if the new message differs from the current one
        current_text = query.message.text if query.message.text else ""
        if current_text != message:
            await query.edit_message_text(
                message,
                reply_markup=reply_markup,
                parse_mode='HTML'
            )
        else:
            logger.debug(f"Message for user {user.id} hasn't changed, skipping update")

    except Exception as e:
        # Ignore "Message is not modified" error - this is normal
        if "Message is not modified" in str(e):
            logger.info(f"Message unchanged for user {user.id} - this is normal")
        else:
            logger.error(f"Error getting invitation code: {e}")
            try:
                await query.edit_message_text("An error occurred while getting the invitation code. Please try again later.")
            except:
                pass  # Ignore errors when sending error message

    finally:
        session.close()


async def enter_invite_code_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Explains to the user that they should use referral links"""
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return
    query = update.callback_query
    await query.answer()

    keyboard = [
        [InlineKeyboardButton("🏠 Main Menu", callback_data='main_menu')]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)

    await query.edit_message_text(
        "🔗 <b>Referral Links</b>\n\n"
        "We now use referral links instead of codes!\n\n"
        "💡 <b>How to get bonuses:</b>\n"
        "1. Ask a friend to share their referral link\n"
        "2. Click the link\n"
        "3. Automatically receive bonuses!\n\n"
        "🎁 <b>What you'll get:</b>\n"
        "• 10 free text generations\n"
        "• 3 free image generations\n\n"
        "📱 Links work much more conveniently than codes!",
        reply_markup=reply_markup,
        parse_mode='HTML'
    )

    logger.info(f"User {update.effective_user.id} learned about referral links")
    return ConversationHandler.END


async def process_referral_code(update: Update, context: ContextTypes.DEFAULT_TYPE, invite_code: str):
    """Processes referral code received via link"""
    user = update.effective_user
    logger.info(f"User {user.id} is trying to activate referral code: {invite_code}")
    session = Session()

    try:
        db_user = await get_or_create_user(session, user)

        if db_user.unsubscribed_at:
            await update.message.reply_text(
                "You have already unsubscribed from the channel previously. Now you can only get access to the bot by purchasing it."
            )
            return

        inviter = session.query(User).filter(User.invite_code == invite_code).first()
        logger.info(f"Found inviter: {inviter.id if inviter else None}")

        if not inviter or inviter.id == db_user.id:
            logger.info(f"Invalid referral code for user {user.id}")
            await update.message.reply_text(
                "🔗 Invalid referral link.\n\n"
                "Perhaps the link has expired or was entered incorrectly."
            )
            return

        if datetime.utcnow() - inviter.invite_code_generated_at > timedelta(days=7):
            logger.info(f"Code expired for user {user.id}")
            await update.message.reply_text(
                "🕐 Referral link has expired.\n\n"
                "Links are valid for 7 days. Ask your friend to generate a new one."
            )
            return

        # FRAUD PROTECTION: Check if user has already used code from this inviter
        existing_invite = session.query(Invite).filter(
            Invite.invited_user_id == db_user.id,
            Invite.inviter_id == inviter.id
        ).first()

        if existing_invite:
            logger.info(f"User {user.id} has already used referral code from user {inviter.id}")
            await update.message.reply_text(
                "🚫 You have already used a referral link from this user."
            )
            return

        # FRAUD PROTECTION: Check if user has already used codes from other users
        any_existing_invite = session.query(Invite).filter(
            Invite.invited_user_id == db_user.id
        ).first()

        if any_existing_invite:
            logger.info(f"User {user.id} has already used a referral code before")
            await update.message.reply_text(
                "🚫 You have already used a referral link before.\n\n"
                "Each user can only be invited once."
            )
            return

        # ABUSE PROTECTION: Check account age (disabled for testing)
        # account_age_days = (datetime.utcnow() - db_user.first_join).days if db_user.first_join else 0
        # if account_age_days < 7:
        #     logger.warning(f"Attempt to use referral link by new account {user.id} (age: {account_age_days} days)"
        #     security_logger.log_suspicious_activity(
        #         user.id,
        #         "NEW_ACCOUNT_REFERRAL",
        #         {"account_age_days": account_age_days, "inviter_id": inviter.id}
        #     )
        #     await update.message.reply_text(
        #         "🚫 Referral bonuses are only available for accounts older than 7 days.\n\n"
        #         "This is protection against abuse of the invitation system."
        #     )
        #     return

        # PROTECTION: Invitation limit disabled for testing
        # today = datetime.utcnow().date()
        # daily_invites_count = session.query(Invite).filter(
        #     Invite.inviter_id == inviter.id,
        #     Invite.created_at >= today
        # ).count()
        #
        # if daily_invites_count >= 5:  # Maximum 5 invitations per day
        #     logger.warning(f"Daily invitation limit exceeded for user {inviter.id}")
        #     security_logger.log_suspicious_activity(
        #         inviter.id,
        #         "DAILY_INVITE_LIMIT_EXCEEDED",
        #         {"daily_invites": daily_invites_count, "invited_user": user.id}
        #     )
        #     await update.message.reply_text(
        #         "🚫 Daily invitation limit exceeded.\n\n"
        #         "Maximum 5 invitations per day to prevent abuse."
        #     )
        #     return

        # Create invitation record
        new_invite = Invite(inviter_id=inviter.id, invited_user_id=db_user.id, invite_code=invite_code)
        session.add(new_invite)

        if not inviter.unsubscribed_at:
            inviter.invites_count += 1
            logger.info(
                f"Increased invite count for user {inviter.id}. New value: {inviter.invites_count}")

            # In the new system, tariffs are purchased, not obtained through invitations
            if inviter.invites_count >= REQUIRED_INVITES:
                inviter.has_access = True
                logger.info(f"User {inviter.id} gained access")

            # Credit referral bonuses
            try:
                # Bonuses for inviter: 5 text generations + 5 images
                add_referral_bonus(inviter.id, 'generation', 5, 'invited_user', db_user.id)
                add_referral_bonus(inviter.id, 'image', 5, 'invited_user', db_user.id)

                # Bonuses for invited: 10 text generations + 3 images
                add_referral_bonus(db_user.id, 'generation', 10, 'was_invited', inviter.id)
                add_referral_bonus(db_user.id, 'image', 3, 'was_invited', inviter.id)

                logger.info(f"Referral bonuses credited: inviter {inviter.id}, invited {db_user.id}")
            except Exception as e:
                logger.error(f"Error crediting referral bonuses: {e}")

        # Generate new code for inviter
        inviter.invite_code = str(uuid.uuid4())[:8]
        inviter.invite_code_generated_at = datetime.utcnow()

        session.commit()
        logger.info(
            f"Changes saved to database. New invite count for user {inviter.id}: {inviter.invites_count}")

        await update.message.reply_text(
            "🎉 Referral link successfully activated!\n\n"
            "🎁 You received bonuses:\n"
            "• 10 free text generations\n"
            "• 3 free image generations\n\n"
            "💡 Bonuses are valid for 30 days and will be used first!\n\n"
            "Welcome! 👋"
        )
        logger.info(f"Referral link successfully applied by user {user.id}")

        # Notify inviter
        invite_message = (
            f"🎉 User {user.username or user.first_name} clicked your referral link!\n\n"
            f"🎁 You received bonuses:\n"
            f"• 5 free text generations\n"
            f"• 5 free image generations\n\n"
            f"📊 You now have {inviter.invites_count} invitations."
        )
        await context.bot.send_message(
            chat_id=inviter.telegram_id,
            text=invite_message
        )
        logger.info(f"Notification sent to inviter {inviter.id}")

        # Show generation menu to user after activating referral link
        # Get updated user from database
        updated_user = session.query(User).filter(User.telegram_id == user.id).first()

        # Check access with mandatory channel subscription verification
        has_access, access_info = await check_user_access_with_channels(user.id, updated_user, context.bot)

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

            await context.bot.send_message(
                chat_id=user.id,
                text=f"🎯 Now you can use the bot!\n\n{access_info}\n\nChoose an action:",
                reply_markup=reply_markup
            )
        else:
            # User received bonuses but is not subscribed to channels
            sub1, sub2 = await check_both_subscriptions(user.id, context.bot)
            
            keyboard = []
            missing_channels = []
            
            if not sub1:
                keyboard.append([InlineKeyboardButton("Subscribe to first channel", url=f"https://t.me/{CHANNEL_ID[1:]}")])
                missing_channels.append(CHANNEL_ID)
            if not sub2:
                keyboard.append([InlineKeyboardButton("Subscribe to second channel", url=f"https://t.me/{CHANNEL_ID_2[1:]}")])
                missing_channels.append(CHANNEL_ID_2)
                
            keyboard.append([InlineKeyboardButton("✅ Check subscription", callback_data="check_subscription")])
            reply_markup = InlineKeyboardMarkup(keyboard)
            
            channels_text = " and ".join(missing_channels)
            await context.bot.send_message(
                chat_id=user.id,
                text=f"🎉 Referral bonuses received!\n\n"
                     f"But to use the bot you need to subscribe to channels:\n{channels_text}\n\n"
                     f"After subscribing, your bonuses will be available:\n{access_info}",
                reply_markup=reply_markup
            )

    except Exception as e:
        logger.error(f"Error processing referral code: {e}", exc_info=True)
        session.rollback()
        await update.message.reply_text(
            "An error occurred while processing the referral link. Please try again later."
        )

    finally:
        session.close()
    logger.info(f"Processing of referral code completed for user {user.id}")


async def buy_access_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return
    query = update.callback_query
    await query.answer()

    keyboard = [
        [InlineKeyboardButton("💎 Basic - 400₽ ", callback_data="buy_tariff_basic")],
        [InlineKeyboardButton("⭐ Standard - 550₽ ", callback_data="buy_tariff_standard")],
        [InlineKeyboardButton("🔥 Premium - 750₽ ", callback_data="buy_tariff_premium")]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)

    tariff_description = (
        "📋 <b>Select a subscription plan (AUTORENEWAL MODE):</b>\n\n"
        "💎 <b>Basic </b> (400₽/30days)\n"
        f"• {BASIC_GENERATIONS} text generations per day\n"
        f"• {BASIC_IMAGES} images per day\n\n"
        "⭐ <b>Standard </b> (550₽/30days)\n"
        f"• {STANDARD_GENERATIONS} text generations per day\n"
        f"• {STANDARD_IMAGES} images per day\n\n"
        "🔥 <b>Premium </b> (750₽/30days)\n"
        f"• {PREMIUM_GENERATIONS} text generations per day\n"
        f"• {PREMIUM_IMAGES} images per day\n\n"
        "💳 <b>Secure card payment</b>\n"
        "🔄 <b>Automatic renewal every 30 days</b>\n"
        "❌ Cancel subscription at any time\n\n"
        "💎 <i>Subscription active for 30 days, autorenewal every 30 days.</i>\n\n"
        "Choose a suitable plan :"
    )

    await query.edit_message_text(
        tariff_description,
        reply_markup=reply_markup,
        parse_mode='HTML'
    )


async def use_cases_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return
    query = update.callback_query
    await query.answer()
    await send_protected_images(update, context)


__all__ = [
    'check_subscription_callback',
    'main_menu_callback',
    'check_invites_callback',
    'get_invite_code_callback',
    'enter_invite_code_callback',
    'process_referral_code',
    'buy_access_callback',
    'use_cases_callback',
]
