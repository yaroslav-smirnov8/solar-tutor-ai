# NOTE: Functions copied 1:1 from legacy 0898_1.py without modifications.
# Only imports were added to satisfy references. Do not edit function bodies.

import functools
import hashlib
import time
from functools import wraps
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes, ConversationHandler
from telegram.constants import ChatType
from config.settings import ADMIN_IDS, CHANNEL_ID, CHANNEL_ID_2

# --- Helper functions for check_subscription_decorator ---
from utils.helpers import is_fully_subscribed, check_both_subscriptions

# --- Security modules ---
from security.ddos_protection import ddos_protection
from security.security_logger import centralized_security_logger
from security_protection import security_protection

# --- Copied functions start (do not modify bodies) ---

def check_subscription_decorator(func):
    @wraps(func)
    async def wrapped(update: Update, context: ContextTypes.DEFAULT_TYPE, *args, **kwargs):
        user_id = update.effective_user.id
        is_fully_subscribed_user = await is_fully_subscribed(user_id, context.bot)
        if not is_fully_subscribed_user:
            sub1, sub2 = await check_both_subscriptions(user_id, context.bot)

            missing_channels = []
            if not sub1:
                missing_channels.append(CHANNEL_ID)
            if not sub2:
                missing_channels.append(CHANNEL_ID_2)

            channels_text = " and ".join(missing_channels)
            keyboard = []

            if not sub1:
                keyboard.append([InlineKeyboardButton("Subscribe to first channel", url=f"https://t.me/{CHANNEL_ID[1:]}")])
            if not sub2:
                keyboard.append([InlineKeyboardButton("Subscribe to second channel", url=f"https://t.me/{CHANNEL_ID_2[1:]}")])

            keyboard.append([InlineKeyboardButton("Check subscription", callback_data='check_subscription')])
            reply_markup = InlineKeyboardMarkup(keyboard)

            await update.message.reply_text(
                f"Please subscribe to our channels {channels_text} to use the bot.",
                reply_markup=reply_markup
            )
            return
        return await func(update, context, *args, **kwargs)

    return wrapped

# Copied from security/decorators.py

# Copied from security/decorators.py
def advanced_security_check(
    max_burst: int = 10,
    burst_window: int = 5,
    max_sustained: int = 50,
    sustained_window: int = 3600,
    check_patterns: bool = True,
    log_requests: bool = True
):
    """
    Extended security decorator with DDoS protection and centralized logging
    """
    def decorator(func):
        @functools.wraps(func)
        async def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE, *args, **kwargs):
            user = update.effective_user
            if not user:
                centralized_security_logger.log_suspicious_activity(
                    None, "NO_USER_DATA", {"function": func.__name__}
                )
                return
            
            user_id = user.id
            user_ip = getattr(update, 'user_ip', None)  # IP may be added by middleware
            
            # Full exclusion for admins
            if user_id in ADMIN_IDS:
                return await func(update, context, *args, **kwargs)
            
            # Prepare request data for pattern analysis
            request_data = {
                "function": func.__name__,
                "chat_type": update.effective_chat.type if update.effective_chat else "unknown",
                "has_callback": bool(update.callback_query),
                "has_message": bool(update.message)
            }
            
            # Add callback_query data if present
            if update.callback_query and update.callback_query.data:
                request_data["callback_data_hash"] = hashlib.md5(
                    update.callback_query.data.encode()
                ).hexdigest()[:16]
            
            # Check DDoS protection
            allowed, reason = ddos_protection.check_request_allowed(
                user_id=user_id,
                user_ip=user_ip,
                request_type=func.__name__,
                request_data=request_data if check_patterns else None
            )
            
            if not allowed:
                # Log blocking
                centralized_security_logger.log_ddos_attack(
                    user_id, "REQUEST_BLOCKED", {
                        "function": func.__name__,
                        "reason": reason,
                        "user_ip": user_ip
                    }
                )
                
                # Send message to user
                if update.callback_query:
                    await update.callback_query.answer(f"⚠️ {reason}")
                elif update.message:
                    await update.message.reply_text(f"⚠️ {reason}")
                
                return
            
            # Log successful request if enabled
            if log_requests:
                centralized_security_logger.log_security_event(
                    "REQUEST_ALLOWED",
                    user_id,
                    {
                        "function": func.__name__,
                        "user_ip": user_ip,
                        "request_data": request_data
                    },
                    "INFO"
                )
            
            # Execute original function
            try:
                return await func(update, context, *args, **kwargs)
            except Exception as e:
                # Log execution error
                centralized_security_logger.log_security_event(
                    "FUNCTION_ERROR",
                    user_id,
                    {
                        "function": func.__name__,
                        "error": str(e),
                        "error_type": type(e).__name__
                    },
                    "ERROR"
                )
                raise
        return wrapper
    return decorator

def enhanced_rate_limit(max_calls: int = 30, time_frame: int = 60,
                       strict_mode: bool = False, log_violations: bool = True):
    """
    Enhanced rate limiting with centralized logging
    """
    def decorator(func):
        @functools.wraps(func)
        async def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE, *args, **kwargs):
            user = update.effective_user
            if not user:
                return
            
            user_id = user.id
            
            # Full exclusion for admins
            if user_id in ADMIN_IDS:
                return await func(update, context, *args, **kwargs)
            
            # Check through existing security system
            allowed, error_message = security_protection.check_rate_limit(user_id, func.__name__)
            
            if not allowed:
                if log_violations:
                    centralized_security_logger.log_security_event(
                        "RATE_LIMIT_VIOLATION",
                        user_id,
                        {
                            "function": func.__name__,
                            "max_calls": max_calls,
                            "time_frame": time_frame,
                            "strict_mode": strict_mode
                        },
                        "WARNING"
                    )
                
                if strict_mode:
                    # In strict mode, block user
                    ddos_protection._block_user(user_id, "RATE_LIMIT_STRICT", {
                        "function": func.__name__,
                        "violation_count": security_protection.suspicious_users[user_id]
                    })
                
                # Send message to user
                if update.callback_query:
                    await update.callback_query.answer(error_message)
                elif update.message:
                    await update.message.reply_text(error_message)
                
                return
            
            return await func(update, context, *args, **kwargs)
        return wrapper
    return decorator

def security_audit_log(event_type: str = None, include_content: bool = False):
    """
    Decorator for security audit of functions
    """
    def decorator(func):
        @functools.wraps(func)
        async def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE, *args, **kwargs):
            user = update.effective_user
            if not user:
                return
            
            user_id = user.id
            audit_event_type = event_type or f"FUNCTION_{func.__name__.upper()}"
            
            # Collect data for audit
            audit_data = {
                "function": func.__name__,
                "user_id": user_id,
                "username": user.username,
                "chat_id": update.effective_chat.id if update.effective_chat else None,
                "chat_type": update.effective_chat.type if update.effective_chat else None
            }
            
            # Add content if allowed
            if include_content:
                if update.message and update.message.text:
                    audit_data["message_text"] = update.message.text[:200]  # Limit length
                if update.callback_query and update.callback_query.data:
                    audit_data["callback_data"] = update.callback_query.data
            
            # Log start of execution
            centralized_security_logger.log_security_event(
                audit_event_type,
                user_id,
                audit_data,
                "INFO"
            )
            
            # Execute function
            start_time = time.time()
            try:
                result = await func(update, context, *args, **kwargs)
                
                # Log successful completion
                execution_time = time.time() - start_time
                centralized_security_logger.log_security_event(
                    f"{audit_event_type}_SUCCESS",
                    user_id,
                    {
                        "function": func.__name__,
                        "execution_time": round(execution_time, 3)
                    },
                    "INFO"
                )
                
                return result
            except Exception as e:
                # Log error
                execution_time = time.time() - start_time
                centralized_security_logger.log_security_event(
                    f"{audit_event_type}_ERROR",
                    user_id,
                    {
                        "function": func.__name__,
                        "execution_time": round(execution_time, 3),
                        "error": str(e),
                        "error_type": type(e).__name__
                    },
                    "ERROR"
                )
                raise
        return wrapper
    return decorator

def limit_message_length(max_length=1000):
    def decorator(func):
        @wraps(func)
        async def wrapped(update: Update, context: ContextTypes.DEFAULT_TYPE, *args, **kwargs):
            if update.message and update.message.text:
                if len(update.message.text) > max_length:
                    await update.message.reply_text(
                        f"Your message is too long. Please limit it to {max_length} characters.")
                    return
            return await func(update, context, *args, **kwargs)

        return wrapped

    return decorator

