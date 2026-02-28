import functools
from collections import defaultdict
import asyncio
import inspect
import time
import logging
from functools import wraps

from utils.error_handler import ErrorCategory, ErrorSeverity, ErrorContext
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes
from config.settings import CHANNEL_ID, CHANNEL_ID_2, ADMIN_IDS, ENABLE_CHANNEL_SUBSCRIPTION_CHECK
from utils.helpers import is_fully_subscribed, check_both_subscriptions

logger = logging.getLogger(__name__)


def error_handler_decorator(
    category: ErrorCategory = None,
    severity: ErrorSeverity = None,
    retry_attempts: int = 0,
    retry_delay: float = 1.0,
    suppress_errors: bool = False,
    log_args: bool = False
):
    """
    Decorator for automatic error handling in functions

    Args:
        category: Error category (auto-detection if None)
        severity: Error severity (auto-detection if None)
        retry_attempts: Number of retry attempts
        retry_delay: Delay between attempts
        suppress_errors: Whether to suppress errors (return None instead of raising exception)
        log_args: Whether to log function arguments
    """
    def decorator(func):
        @functools.wraps(func)
        async def async_wrapper(*args, **kwargs):
            function_name = func.__name__
            attempts = 0
            max_attempts = retry_attempts + 1

            while attempts < max_attempts:
                try:
                    return await func(*args, **kwargs)

                except Exception as e:
                    attempts += 1

                    # Prepare additional data
                    additional_data = {
                        'attempt': attempts,
                        'max_attempts': max_attempts,
                        'retry_delay': retry_delay
                    }

                    if log_args:
                        # Safe logging of arguments (without passwords and tokens)
                        safe_args = []
                        for arg in args:
                            if hasattr(arg, '__dict__'):
                                safe_args.append(f"<{type(arg).__name__} object>")
                            else:
                                arg_str = str(arg)
                                if len(arg_str) > 100:
                                    arg_str = arg_str[:100] + "..."
                                safe_args.append(arg_str)

                        safe_kwargs = {}
                        for key, value in kwargs.items():
                            if any(sensitive in key.lower() for sensitive in ['password', 'token', 'key', 'secret']):
                                safe_kwargs[key] = "</b>*HIDDEN***"
                            else:
                                value_str = str(value)
                                if len(value_str) > 100:
                                    value_str = value_str[:100] + "..."
                                safe_kwargs[key] = value_str

                        additional_data['args'] = safe_args
                        additional_data['kwargs'] = safe_kwargs

                    # Extract update and context if present
                    update = None
                    context = None
                    for arg in args:
                        if hasattr(arg, 'effective_user'):
                            update = arg
                        elif hasattr(arg, 'bot'):
                            context = arg

                    # Handle error
                    handled = await advanced_error_handler.handle_error(
                        error=e,
                        update=update,
                        context=context,
                        function_name=function_name,
                        additional_data=additional_data
                    )

                    # If this is the last attempt
                    if attempts >= max_attempts:
                        if suppress_errors:
                            logger.warning(f"Suppressed error in {function_name}: {e}")
                            return None
                        else:
                            raise

                    # If not the last attempt and there are retries
                    if attempts < max_attempts and retry_attempts > 0:
                        logger.info(f"Retry {attempts}/{max_attempts} for {function_name} in {retry_delay}s")
                        await asyncio.sleep(retry_delay)
                        continue

                    # If error was handled, don't re-raise
                    if handled and suppress_errors:
                        return None

                    raise

            return None  # Should not be reached

        @functools.wraps(func)
        def sync_wrapper(*args, **kwargs):
            function_name = func.__name__
            attempts = 0
            max_attempts = retry_attempts + 1

            while attempts < max_attempts:
                try:
                    return func(*args, **kwargs)

                except Exception as e:
                    attempts += 1

                    # Prepare additional data
                    additional_data = {
                        'attempt': attempts,
                        'max_attempts': max_attempts,
                        'retry_delay': retry_delay,
                        'sync_function': True
                    }

                    if log_args:
                        # Safe logging of arguments
                        safe_args = [str(arg)[:100] + "..." if len(str(arg)) > 100 else str(arg) for arg in args]
                        safe_kwargs = {
                            k: "</b>*HIDDEN***" if any(s in k.lower() for s in ['password', 'token', 'key', 'secret'])
                            else (str(v)[:100] + "..." if len(str(v)) > 100 else str(v))
                            for k, v in kwargs.items()
                        }
                        additional_data['args'] = safe_args
                        additional_data['kwargs'] = safe_kwargs

                    # Log error synchronously
                    error_context = ErrorContext(
                        error=e,
                        function_name=function_name,
                        additional_data=additional_data
                    )

                    # Log to centralized system
                    centralized_security_logger.log_security_event(
                        f"SYNC_ERROR_{error_context.category.value}",
                        None,
                        error_context.to_dict(),
                        error_context.severity.value
                    )

                    # If this is the last attempt
                    if attempts >= max_attempts:
                        if suppress_errors:
                            logger.warning(f"Suppressed error in {function_name}: {e}")
                            return None
                        else:
                            raise

                    # If not the last attempt and there are retries
                    if attempts < max_attempts and retry_attempts > 0:
                        logger.info(f"Retry {attempts}/{max_attempts} for {function_name} in {retry_delay}s")
                        time.sleep(retry_delay)
                        continue

                    raise

            return None  # Should not be reached

        # Return appropriate wrapper based on function type
        if inspect.iscoroutinefunction(func):
            return async_wrapper
        else:
            return sync_wrapper

    return decorator


def safe_telegram_operation(retry_attempts: int = 2, suppress_forbidden: bool = True):
    """
    Specialized decorator for Telegram API operations

    Args:
        retry_attempts: Number of retry attempts
        suppress_forbidden: Whether to suppress Forbidden errors (user blocked the bot)
    """
    return error_handler_decorator(
        category=ErrorCategory.TELEGRAM_API,
        retry_attempts=retry_attempts,
        retry_delay=0.5,
        suppress_errors=suppress_forbidden,
        log_args=False
    )

def admin_only(func):
    """Decorator that restricts access to admin users only"""
    @wraps(func)
    async def wrapped(update: Update, context: ContextTypes.DEFAULT_TYPE, *args, **kwargs):
        user_id = update.effective_user.id
        if user_id not in ADMIN_IDS:
            await update.message.reply_text("You don't have access to this command.")
            return
        return await func(update, context, *args, **kwargs)

    return wrapped


def check_subscription_decorator(func):
    @wraps(func)
    async def wrapped(update: Update, context: ContextTypes.DEFAULT_TYPE, *args, **kwargs):
        if not ENABLE_CHANNEL_SUBSCRIPTION_CHECK:
            return await func(update, context, *args, **kwargs)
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


def rate_limit(max_calls, time_frame):
    calls = defaultdict(list)

    def decorator(func):
        @wraps(func)
        async def wrapped(update: Update, context: ContextTypes.DEFAULT_TYPE, *args, **kwargs):
            user_id = update.effective_user.id

            # Full exception for admins
            if user_id in ADMIN_IDS:
                return await func(update, context, *args, **kwargs)
            
            current_time = time.time()

            # Remove old calls
            calls[user_id] = [call_time for call_time in calls[user_id] if current_time - call_time <= time_frame]

            if len(calls[user_id]) >= max_calls:
                if update.callback_query:
                    await update.callback_query.answer("Too many requests. Please wait.")
                elif update.message:
                    await update.message.reply_text("Too many requests. Please wait.")
                return

            calls[user_id].append(current_time)
            return await func(update, context, *args, **kwargs)

        return wrapped

    return decorator


def debounce(wait):
    def decorator(fn):
        last_called = [0]

        @wraps(fn)
        async def debounced(*args, **kwargs):
            now = time.time()
            if now - last_called[0] >= wait:
                last_called[0] = now
                return await fn(*args, **kwargs)

        return debounced

    return decorator





def safe_database_operation(retry_attempts: int = 3, retry_delay: float = 1.0):
    """
    Specialized decorator for database operations
    """
    return error_handler_decorator(
        category=ErrorCategory.DATABASE,
        severity=ErrorSeverity.HIGH,
        retry_attempts=retry_attempts,
        retry_delay=retry_delay,
        suppress_errors=False,
        log_args=True
    )


def safe_external_api_call(retry_attempts: int = 2, timeout_retry: bool = True):
    """
    Specialized decorator for external API calls
    """
    return error_handler_decorator(
        category=ErrorCategory.EXTERNAL_API,
        severity=ErrorSeverity.MEDIUM,
        retry_attempts=retry_attempts,
        retry_delay=2.0,
        suppress_errors=timeout_retry,
        log_args=True
    )


def critical_operation(log_everything: bool = True):
    """
    Decorator for critical operations (no retry, full logging)
    """
    return error_handler_decorator(
        category=ErrorCategory.SYSTEM,
        severity=ErrorSeverity.CRITICAL,
        retry_attempts=0,
        suppress_errors=False,
        log_args=log_everything
    )
