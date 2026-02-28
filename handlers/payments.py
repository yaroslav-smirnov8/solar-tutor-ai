# ===== HANDLERS/PAYMENTS.PY - DEMO MODE FOR INTERNATIONAL RELEASE =====
import logging
import os
import asyncio
from datetime import datetime, timedelta
from typing import Optional

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.constants import ChatType
from telegram.ext import ContextTypes

from models import Session, User

from core.keyboards import main_menu_keyboard
from config import (
    BASIC_GENERATIONS, BASIC_IMAGES,
    STANDARD_GENERATIONS, STANDARD_IMAGES,
    PREMIUM_GENERATIONS, PREMIUM_IMAGES
)
from utils.subscription_utils import check_subscription_expiry

logger = logging.getLogger(__name__)


TARIFF_CONFIGS = {
    "basic": {
        "name": "Basic Plan (Demo)",
        "price": 0,
        "description": "Demo access: 8 text generations + 4 images per day",
        "generations": 8,
        "images": 4,
    },
    "standard": {
        "name": "Standard Plan (Demo)",
        "price": 0,
        "description": "Demo access: 16 text generations + 8 images per day",
        "generations": 16,
        "images": 8,
    },
    "premium": {
        "name": "Premium Plan (Demo)",
        "price": 0,
        "description": "Demo access: 25 text generations + 15 images per day",
        "generations": 25,
        "images": 15,
    }
}


async def buy_access_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return
    query = update.callback_query
    await query.answer()

    keyboard = [
        [InlineKeyboardButton('💎 Basic plan — demo', callback_data='demo_activate_basic')],
        [InlineKeyboardButton('⭐ Standard plan — demo', callback_data='demo_activate_standard')],
        [InlineKeyboardButton('🔥 Premium plan — demo', callback_data='demo_activate_premium')]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)

    tariff_description = (
        "Choose a demo plan:\n\n"
        "💎 Basic plan — demo\n"
        "- 8 text generations per day\n"
        "- 4 images per day\n\n"
        "⭐ Standard plan — demo\n"
        "- 16 text generations per day\n"
        "- 8 images per day\n\n"
        "🔥 Premium plan — demo\n"
        "- 25 text generations per day\n"
        "- 15 images per day\n\n"
        "No payment required. Select a plan to activate:"
    )

    await query.edit_message_text(
        tariff_description,
        reply_markup=reply_markup
    )


async def demo_activate_tariff(update: Update, context: ContextTypes.DEFAULT_TYPE):
    '''
    Activates subscription in demo mode without payment.
    Russian payment systems removed - direct activation for demo.
    '''
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return
    query = update.callback_query
    await query.answer()

    # Extract tariff from callback data (demo_activate_basic -> basic)
    tariff = query.data.replace('demo_activate_', '')
    user_id = query.from_user.id

    logger.info(f'Demo mode: Activating tariff for user {user_id}: {tariff}')

    session = Session()
    try:
        user = session.query(User).filter(User.telegram_id == user_id).first()
        if not user:
            await query.edit_message_text('User not found. Please start the bot first.')
            return

        # Check if there's already an active subscription
        if user.tariff and user.payment_status in ['paid', 'demo'] and check_subscription_expiry(user):
            current_tariff = user.tariff.lower()
            requested_tariff = tariff.lower()
            
            # Define tariff order for comparison
            tariff_order = {'basic': 1, 'standard': 2, 'premium': 3}
            current_level = tariff_order.get(current_tariff, 0)
            requested_level = tariff_order.get(requested_tariff, 0)
            
            if requested_level <= current_level:
                keyboard = [
                    [InlineKeyboardButton('My Subscription', callback_data='my_subscription')],
                    [InlineKeyboardButton('Main Menu', callback_data='main_menu')]
                ]
                
                if requested_level == current_level:
                    message = f'You already have an active plan: {user.tariff.title()}\n\nYou can continue using the bot with your current plan.'
                else:
                    message = f'You have a higher plan: {user.tariff.title()}\n\nTo try {tariff.title()} plan, please cancel your current plan first.'
                
                await query.edit_message_text(
                    message,
                    reply_markup=InlineKeyboardMarkup(keyboard)
                )
                return

        # Activate demo subscription
        user.tariff = tariff
        user.payment_status = 'demo'
        user.subscription_type = 'demo'
        user.subscription_start = datetime.utcnow()
        user.subscription_expires_at = datetime.utcnow() + timedelta(days=365 * 10)
        
        session.commit()
        
        tariff_config = TARIFF_CONFIGS.get(tariff, {})
        tariff_name = tariff_config.get('name', tariff.title())
        
        keyboard = [
            [InlineKeyboardButton('Main Menu', callback_data='main_menu')]
        ]
        
        await query.edit_message_text(
            f'Demo access activated!\n\n'
            f'Plan: {tariff_name}\n'
            f'All bot features are now available.',
            reply_markup=InlineKeyboardMarkup(keyboard)
        )
        
        logger.info(f'Demo subscription activated: user {user_id}, tariff {tariff}')

    except Exception as e:
        logger.error(f'Error activating demo tariff: {e}', exc_info=True)
        await query.edit_message_text(
            'An error occurred. Please try again.'
        )
    finally:
        session.close()


# Legacy callbacks for backward compatibility - redirect to demo mode
# Russian payment system handlers removed, all redirect to demo activation

async def buy_tariff_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    '''Redirects to demo activation (legacy callback)'''
    await demo_activate_tariff(update, context)


async def pay_once_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    '''Redirects to demo activation (legacy callback)'''
    await demo_activate_tariff(update, context)


async def pay_recurring_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    '''Redirects to demo activation (legacy callback)'''
    await demo_activate_tariff(update, context)


async def payment_unavailable_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    '''Handler for unavailable payment - not used in demo mode'''
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return
    query = update.callback_query
    await query.answer()

    keyboard = [
        [InlineKeyboardButton('Back to Plans', callback_data='buy_access')],
        [InlineKeyboardButton('Main Menu', callback_data='main_menu')]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)

    message_text = (
        'Payment Not Required\n\n'
        'This is a demo version - no payment processing needed.\n\n'
        'Please select a plan to activate your subscription.'
    )

    await query.edit_message_text(
        message_text,
        reply_markup=reply_markup
    )


async def check_payment_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    '''Checks demo subscription status'''
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return
    query = update.callback_query
    await query.answer()

    user_id = query.from_user.id

    session = Session()
    try:
        user = session.query(User).filter(User.telegram_id == user_id).first()
        if not user:
            await query.edit_message_text('User not found. Please start the bot first.')
            return

        if user.tariff and user.payment_status in ['paid', 'demo'] and check_subscription_expiry(user):
            tariff_config = TARIFF_CONFIGS.get(user.tariff.lower(), {})
            tariff_name = tariff_config.get('name', user.tariff.title())
            
            await query.edit_message_text(
                f'Demo access is active!\n\n'
                f'Plan: {tariff_name}\n'
                f'All bot features are now available.',
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton('Main Menu', callback_data='main_menu')]])
            )
        else:
            keyboard = [
                [InlineKeyboardButton('Choose a demo plan', callback_data='buy_access')],
                [InlineKeyboardButton('Main Menu', callback_data='main_menu')]
            ]
            reply_markup = InlineKeyboardMarkup(keyboard)
            await query.edit_message_text(
                'Demo access is not active.\n\n'
                'Choose a plan to activate demo access.',
                reply_markup=reply_markup
            )

    except Exception as e:
        logger.error(f'Error checking subscription status: {e}')
        await query.edit_message_text(
            'An error occurred. Please try again.',
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton('Main Menu', callback_data='main_menu')]])
        )
    finally:
        session.close()
