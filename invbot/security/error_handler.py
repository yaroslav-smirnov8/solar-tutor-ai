import traceback
import sys
from enum import Enum
from typing import Type, Callable, Any, Union
import inspect
from datetime import datetime, timezone
import asyncio
import threading
from collections import defaultdict, deque
from telegram import Update
from telegram.ext import ContextTypes
import logging

logger = logging.getLogger(__name__)


class ErrorSeverity(Enum):
    """Error severity levels"""
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


class ErrorCategory(Enum):
    """Error categories"""
    TELEGRAM_API = "TELEGRAM_API"
    DATABASE = "DATABASE"
    EXTERNAL_API = "EXTERNAL_API"
    VALIDATION = "VALIDATION"
    AUTHENTICATION = "AUTHENTICATION"
    RATE_LIMIT = "RATE_LIMIT"
    NETWORK = "NETWORK"
    SYSTEM = "SYSTEM"
    USER_INPUT = "USER_INPUT"
    UNKNOWN = "UNKNOWN"


class ErrorContext:
    """Error context for detailed analysis"""

    def __init__(self, error: Exception, user_id: int = None,
                 function_name: str = None, additional_data: dict = None):
        self.error = error
        self.error_type = type(error).__name__
        self.error_message = str(error)
        self.user_id = user_id
        self.function_name = function_name
        self.additional_data = additional_data or {}
        self.timestamp = datetime.now(timezone.utc)
        self.traceback = traceback.format_exc()

        # Automatic determination of category and severity
        self.category = self._categorize_error()
        self.severity = self._determine_severity()

    def _categorize_error(self) -> ErrorCategory:
        """Automatic error category determination"""
        error_name = self.error_type.lower()
        error_msg = self.error_message.lower()

        # Telegram API errors
        if any(keyword in error_name for keyword in ['badrequest', 'forbidden', 'unauthorized', 'telegram']):
            return ErrorCategory.TELEGRAM_API

        # Database
        if any(keyword in error_name for keyword in ['sql', 'database', 'connection', 'integrity', 'operational']):
            return ErrorCategory.DATABASE

        # External APIs
        if any(keyword in error_name for keyword in ['timeout', 'http', 'api', 'request', 'response']):
            return ErrorCategory.EXTERNAL_API

        # Network
        if any(keyword in error_name for keyword in ['network', 'socket', 'dns', 'ssl']):
            return ErrorCategory.NETWORK

        # Validation
        if any(keyword in error_name for keyword in ['validation', 'value', 'type', 'attribute']):
            return ErrorCategory.VALIDATION

        # Authentication
        if any(keyword in error_msg for keyword in ['access', 'permission', 'auth', 'token']):
            return ErrorCategory.AUTHENTICATION

        # Rate limiting
        if any(keyword in error_msg for keyword in ['rate', 'limit', 'quota', 'throttle']):
            return ErrorCategory.RATE_LIMIT

        # User input
        if any(keyword in error_name for keyword in ['index', 'key', 'unicode', 'decode']):
            return ErrorCategory.USER_INPUT

        return ErrorCategory.UNKNOWN

    def _determine_severity(self) -> ErrorSeverity:
        """Automatic error severity determination"""
        error_name = self.error_type.lower()
        error_msg = self.error_message.lower()

        # Critical errors
        critical_keywords = ['critical', 'fatal', 'system', 'memory', 'disk', 'security']
        if any(keyword in error_msg for keyword in critical_keywords):
            return ErrorSeverity.CRITICAL

        # High severity
        high_keywords = ['database', 'connection', 'timeout', 'api', 'authentication']
        if any(keyword in error_name for keyword in high_keywords):
            return ErrorSeverity.HIGH

        # Medium severity
        medium_keywords = ['validation', 'badrequest', 'forbidden']
        if any(keyword in error_name for keyword in medium_keywords):
            return ErrorSeverity.MEDIUM

        # Low severity (default)
        return ErrorSeverity.LOW

    def to_dict(self) -> dict:
        """Conversion to dictionary for logging"""
        return {
            'error_type': self.error_type,
            'error_message': self.error_message,
            'user_id': self.user_id,
            'function_name': self.function_name,
            'category': self.category.value,
            'severity': self.severity.value,
            'timestamp': self.timestamp.isoformat(),
            'additional_data': self.additional_data,
            'traceback': self.traceback
        }


class AdvancedErrorHandler:
    """Advanced error handling system"""

    def __init__(self):
        self.error_stats = defaultdict(int)
        self.error_history = deque(maxlen=1000)
        self.recovery_strategies = {}
        self.notification_thresholds = {
            ErrorSeverity.CRITICAL: 1,
            ErrorSeverity.HIGH: 3,
            ErrorSeverity.MEDIUM: 10,
            ErrorSeverity.LOW: 50
        }
        self.lock = threading.RLock()

        # Register standard recovery strategies
        self._register_default_recovery_strategies()

    def _register_default_recovery_strategies(self):
        """Registration of standard recovery strategies"""

        async def telegram_api_recovery(error_context: ErrorContext, update, context):
            """Recovery after Telegram API errors"""
            if "message is not modified" in error_context.error_message.lower():
                return True  # Ignore this error

            if "forbidden" in error_context.error_message.lower():
                # User blocked the bot
                if error_context.user_id:
                    from .security_logger import centralized_security_logger
                    centralized_security_logger.log_security_event(
                        "USER_BLOCKED_BOT",
                        error_context.user_id,
                        {"error": error_context.error_message},
                        "INFO"
                    )
                return True

            return False

        async def database_recovery(error_context: ErrorContext, update, context):
            """Recovery after database errors"""
            if "connection" in error_context.error_message.lower():
                # Attempt to reconnect through db_manager
                try:
                    await asyncio.sleep(1)  # Small delay
                    return True  # Allow retry
                except Exception:
                    return False
            return False

        async def rate_limit_recovery(error_context: ErrorContext, update, context):
            """Recovery after rate limit"""
            if error_context.user_id:
                from .security_logger import centralized_security_logger
                centralized_security_logger.log_security_event(
                    "RATE_LIMIT_HIT",
                    error_context.user_id,
                    {"function": error_context.function_name},
                    "WARNING"
                )
            return True  # Just log

        self.recovery_strategies[ErrorCategory.TELEGRAM_API] = telegram_api_recovery
        self.recovery_strategies[ErrorCategory.DATABASE] = database_recovery
        self.recovery_strategies[ErrorCategory.RATE_LIMIT] = rate_limit_recovery

    async def handle_error(self, error: Exception, update=None, context=None,
                          function_name: str = None, additional_data: dict = None) -> bool:
        """
        Main error handling function

        Returns:
            bool: True if error was successfully handled, False if needs to be re-raised
        """
        try:
            # Extract user_id if possible
            user_id = None
            if update and hasattr(update, 'effective_user') and update.effective_user:
                user_id = update.effective_user.id
            elif context and hasattr(context, 'user_data') and 'user_id' in context.user_data:
                user_id = context.user_data['user_id']

            # Create error context
            error_context = ErrorContext(
                error=error,
                user_id=user_id,
                function_name=function_name,
                additional_data=additional_data
            )

            # Update statistics
            with self.lock:
                self.error_stats[error_context.category] += 1
                self.error_history.append(error_context)

            # Log error
            await self._log_error(error_context)

            # Try to recover
            recovered = await self._attempt_recovery(error_context, update, context)

            # Send notifications if needed
            await self._send_notifications(error_context)

            # Send response to user
            await self._send_user_response(error_context, update, context)

            return recovered

        except Exception as handler_error:
            # Error in the error handler itself - log and don't re-raise
            logger.error(f"Error in error handler: {handler_error}")
            return False

    async def _log_error(self, error_context: ErrorContext):
        """Error logging"""
        from .security_logger import centralized_security_logger
        
        # Log to centralized security system
        centralized_security_logger.log_security_event(
            f"ERROR_{error_context.category.value}",
            error_context.user_id,
            error_context.to_dict(),
            error_context.severity.value
        )

        # Log to main logger
        log_message = (
            f"[{error_context.category.value}] {error_context.error_type}: {error_context.error_message} "
            f"| User: {error_context.user_id} | Function: {error_context.function_name}"
        )

        if error_context.severity == ErrorSeverity.CRITICAL:
            logger.critical(log_message)
        elif error_context.severity == ErrorSeverity.HIGH:
            logger.error(log_message)
        elif error_context.severity == ErrorSeverity.MEDIUM:
            logger.warning(log_message)
        else:
            logger.info(log_message)

    async def _attempt_recovery(self, error_context: ErrorContext, update, context) -> bool:
        """Attempt to recover from error"""
        recovery_strategy = self.recovery_strategies.get(error_context.category)

        if recovery_strategy:
            try:
                return await recovery_strategy(error_context, update, context)
            except Exception as recovery_error:
                logger.error(f"Error in recovery strategy: {recovery_error}")

        return False

    async def _send_notifications(self, error_context: ErrorContext):
        """Sending notifications to administrators"""
        threshold = self.notification_thresholds.get(error_context.severity, 999)
        current_count = self.error_stats[error_context.category]

        if current_count >= threshold:
            # Form message for administrators
            alert_message = (
                f"🚨 <b>ERROR ALERT</b>\n\n"
                f"<b>Category:</b> {error_context.category.value}\n"
                f"<b>Severity:</b> {error_context.severity.value}\n"
                f"<b>Type:</b> {error_context.error_type}\n"
                f"<b>Message:</b> {error_context.error_message[:200]}...\n"
                f"<b>User:</b> {error_context.user_id}\n"
                f"<b>Function:</b> {error_context.function_name}\n"
                f"<b>Count:</b> {current_count}\n"
                f"<b>Time:</b> {error_context.timestamp.strftime('%H:%M:%S')}"
            )

            # Add to alert queue
            from .security_logger import centralized_security_logger
            if not hasattr(centralized_security_logger, 'pending_alerts'):
                centralized_security_logger.pending_alerts = []

            centralized_security_logger.pending_alerts.append({
                'message': alert_message,
                'timestamp': error_context.timestamp.isoformat(),
                'severity': error_context.severity.value
            })

    async def _send_user_response(self, error_context: ErrorContext, update, context):
        """Sending response to user"""
        if not update:
            return

        # Determine message based on error category
        user_messages = {
            ErrorCategory.TELEGRAM_API: "⚠️ Temporary Telegram issue. Please try again later.",
            ErrorCategory.DATABASE: "⚠️ Temporary database issue. Please try again later.",
            ErrorCategory.EXTERNAL_API: "⚠️ External service issue. Please try again later.",
            ErrorCategory.NETWORK: "⚠️ Network issue. Please check your connection.",
            ErrorCategory.VALIDATION: "⚠️ Invalid data. Please check your input.",
            ErrorCategory.AUTHENTICATION: "⚠️ Access issue. Please contact administrator.",
            ErrorCategory.RATE_LIMIT: "⚠️ Too many requests. Please wait a moment.",
            ErrorCategory.USER_INPUT: "⚠️ Data error. Please try again.",
        }

        message = user_messages.get(
            error_context.category,
            "⚠️ An error occurred. Please try again later."
        )

        try:
            if update.callback_query:
                await update.callback_query.answer(message)
            elif update.effective_message:
                await update.effective_message.reply_text(message)
        except Exception as response_error:
            logger.error(f"Failed to send response to user: {response_error}")

    def get_error_stats(self) -> dict:
        """Getting error statistics"""
        with self.lock:
            recent_errors = [
                error for error in self.error_history
                if (datetime.now(timezone.utc) - error.timestamp).total_seconds() < 3600
            ]

            return {
                'total_errors': len(self.error_history),
                'recent_errors_1h': len(recent_errors),
                'error_by_category': dict(self.error_stats),
                'recent_by_severity': {
                    severity.value: len([e for e in recent_errors if e.severity == severity])
                    for severity in ErrorSeverity
                }
            }

    def register_recovery_strategy(self, category: ErrorCategory, strategy: Callable):
        """Registration of custom recovery strategy"""
        self.recovery_strategies[category] = strategy


# Create global error handler instance
advanced_error_handler = AdvancedErrorHandler()