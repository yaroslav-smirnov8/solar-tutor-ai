import functools
import time
from datetime import datetime
import asyncio
import inspect
from enum import Enum
from typing import Type, Callable, Any, Union
import logging
from telegram import Update
from telegram.ext import ContextTypes

from .error_handler import advanced_error_handler, ErrorCategory, ErrorSeverity
from .security_logger import centralized_security_logger
from ..utils.database import db_operation
from ..models.user import User
from ..models.enums import ErrorCategory as ModelErrorCategory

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
                                safe_kwargs[key] = "***HIDDEN***"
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
                            k: "***HIDDEN***" if any(s in k.lower() for s in ['password', 'token', 'key', 'secret'])
                            else (str(v)[:100] + "..." if len(str(v)) > 100 else str(v))
                            for k, v in kwargs.items()
                        }
                        additional_data['args'] = safe_args
                        additional_data['kwargs'] = safe_kwargs

                    # Log error synchronously
                    from .error_handler import ErrorContext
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

    Args:
        max_burst: Maximum requests in burst window
        burst_window: Burst window size in seconds
        max_sustained: Maximum requests in sustained window
        sustained_window: Sustained window size in seconds
        check_patterns: Whether to check for suspicious patterns
        log_requests: Whether to log requests
    """
    def decorator(func):
        @functools.wraps(func)
        async def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE, *args, **kwargs):
            from .ddos_protection import ddos_protection
            
            user = update.effective_user
            if not user:
                centralized_security_logger.log_suspicious_activity(
                    None, "NO_USER_DATA", {"function": func.__name__}
                )
                return

            user_id = user.id
            user_ip = getattr(update, 'user_ip', None)  # IP may be added by middleware

            # Full exclusion for admins
            from config.settings import ADMIN_IDS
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
                import hashlib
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

    Args:
        max_calls: Maximum calls in time window
        time_frame: Time window size in seconds
        strict_mode: Strict mode (block on exceeding)
        log_violations: Whether to log violations
    """
    def decorator(func):
        @functools.wraps(func)
        async def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE, *args, **kwargs):
            user = update.effective_user
            if not user:
                return

            user_id = user.id

            # Full exclusion for admins
            from config.settings import ADMIN_IDS
            if user_id in ADMIN_IDS:
                return await func(update, context, *args, **kwargs)

            # Check through existing security system
            from .security_logger import security_protection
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
                    from .ddos_protection import ddos_protection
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

    Args:
        event_type: Event type for logging
        include_content: Whether to include message content in log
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