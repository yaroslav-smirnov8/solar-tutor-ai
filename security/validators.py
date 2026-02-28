"""
Input data validation and sanitization module
Source: 0898.py and security_validators.py
"""

import re
import html
import hashlib
from typing import Any, Optional, List, Dict, Union
from urllib.parse import urlparse
import logging
from functools import wraps
from telegram import Update
from telegram.ext import ContextTypes

logger = logging.getLogger(__name__)

class SecurityValidator:
    """Class for input data validation and sanitization"""
    
    # Patterns for various data types
    PATTERNS = {
        'telegram_id': re.compile(r'^\d{1,15}$'),
        'username': re.compile(r'^[a-zA-Z0-9_]{1,32}$'),
        'callback_data': re.compile(r'^[a-zA-Z0-9_\-]{1,64}$'),
        'language_code': re.compile(r'^[a-z]{2}$'),
        'tariff': re.compile(r'^(basic|standard|premium)$'),
        'uuid': re.compile(r'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'),
        'order_id': re.compile(r'^[a-zA-Z0-9_\-]{1,100}$'),
        'phone': re.compile(r'^\+?[1-9]\d{1,14}$'),
        'email': re.compile(r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$')
    }
    
    # Dangerous characters and patterns
    DANGEROUS_PATTERNS = [
        re.compile(r'<script[^>]*>.*?</script>', re.IGNORECASE | re.DOTALL),
        re.compile(r'javascript:', re.IGNORECASE),
        re.compile(r'on\w+\s*=', re.IGNORECASE),
        re.compile(r'<iframe[^>]*>.*?</iframe>', re.IGNORECASE | re.DOTALL),
        re.compile(r'<object[^>]*>.*?</object>', re.IGNORECASE | re.DOTALL),
        re.compile(r'<embed[^>]*>', re.IGNORECASE),
        re.compile(r'data:text/html', re.IGNORECASE),
        re.compile(r'vbscript:', re.IGNORECASE)
    ]
    
    # SQL injection patterns
    SQL_INJECTION_PATTERNS = [
        re.compile(r'\b(union|select|insert|update|delete|drop|create|alter|exec|execute)\b', re.IGNORECASE),
        re.compile(r'[\'";]', re.IGNORECASE),
        re.compile(r'--', re.IGNORECASE),
        re.compile(r'/\*.*?\*/', re.IGNORECASE | re.DOTALL)
    ]
    
    @staticmethod
    def validate_telegram_id(telegram_id: Union[str, int]) -> bool:
        """Validates Telegram ID"""
        try:
            telegram_id_str = str(telegram_id)
            return SecurityValidator.PATTERNS['telegram_id'].match(telegram_id_str) is not None
        except:
            return False
    
    @staticmethod
    def validate_username(username: Optional[str]) -> bool:
        """Validates username"""
        if not username:
            return True
        return SecurityValidator.PATTERNS['username'].match(username) is not None
    
    @staticmethod
    def validate_callback_data(callback_data: str) -> bool:
        """Validates callback_data"""
        if not callback_data:
            return False
        
        if not SecurityValidator.PATTERNS['callback_data'].match(callback_data):
            return False
        
        # Additional checks for special formats
        special_patterns = [
            re.compile(r'^date_\d{4}-\d{2}-\d{2}$'),
            re.compile(r'^prev_month_\d{4}-\d{2}$'),
            re.compile(r'^next_month_\d{4}-\d{2}$'),
            re.compile(r'^time_\d+$'),
            re.compile(r'^edit_message_\d+$'),
            re.compile(r'^delete_message_\d+$'),
            re.compile(r'^confirm_delete_\d+$'),
            re.compile(r'^check_payment_[a-z]+$'),
            re.compile(r'^test_activate_[a-z]+$'),
            re.compile(r'^admin_gift_(basic|standard|premium)$'),
            re.compile(r'^gift_duration_[123]$'),
            re.compile(r'^activate_tariff_(basic|standard|premium)$')
        ]
        
        # Allowed simple callback data
        allowed_simple = {
            'english', 'french', 'german', 'spanish', 'italian', 'chinese', 'russian', 'arabic', 'japanese', 'korean', 'portuguese', 'turkish',
            'lesson_plan', 'exercises', 'games', 'generate_image', 'image_guide', 'preschool', 'teens', 'adults',
            'individual', 'group', 'online', 'offline', 'grammar', 'vocabulary', 'reading', 'listening',
            'writing', 'speaking', 'easy', 'medium', 'hard', 'role_play', 'quiz', 'board_game', 'language_game',
            # Lesson focus options
            'grammar_focus', 'vocabulary_focus', 'reading_focus', 'listening_focus', 'speaking_focus', 'writing_focus',
            'serious', 'humorous', 'neutral',
            'skip', 'check_subscription', 'admin_stats', 'admin_model_stats', 'admin_broadcast', 'admin_report',
            'generation_menu', 'check_invites', 'get_invite_code', 'enter_invite_code', 'main_menu', 'ignore',
            'admin_menu', 'admin_update_members', 'admin_edit_messages', 'admin_instant_broadcast', 'buy_access',
            'admin_check_api_keys', 'admin_show_key_status', 'admin_validate_all_keys',
            'check_limits', 'buy_tariff_basic', 'buy_tariff_standard', 'buy_tariff_premium', 'upgrade_tariff',
            # Prodamus subscription management
            'admin_prodamus_management', 'admin_prodamus_stats', 'admin_sync_prodamus', 'admin_sync_all_prodamus',
            'ielts', 'toefl', 'sat', 'no_exam', 'other_exam', 'formal', 'informal', 'fill_in_blanks', 'multiple_choice',
            'true_false', 'open_ended', 'match', 'complete_sentence', 'other_type', '5_min', '10_min',
            '15_min', '20_min', '30_min', 'other_duration', 'exam_focus', 'skill_focus', 'lesson_focus',
            'a1', 'a2', 'b1', 'b2', 'c1', 'c2', 'hsk1', 'hsk2', 'hsk3', 'hsk4', 'hsk5', 'hsk6',
            'jlpt_n5', 'jlpt_n4', 'jlpt_n3', 'jlpt_n2', 'jlpt_n1', 'topik1', 'topik2', 'topik3', 'topik4', 'topik5', 'topik6',
            # English exam types
            'fce', 'cae', 'cpe', 'oge', 'ege', 'vpr', 'olympiads',
            # Chinese exam types
            'trki', 'hsk7_9', 'yct', 'bcpt', 'hskk',
            'my_subscription', 'cancel_subscription_confirm', 'cancel_subscription_execute',
            'admin_subscription_management', 'admin_search_user', 'admin_subscription_stats',
            'admin_search_by_id', 'admin_search_by_username', 'admin_sync_prodamus',
            'admin_telegram_payments', 'admin_search_payment', 'admin_problem_payments', 'admin_test_payment',
            'admin_problem_subscriptions', 'admin_active_gifts', 'test_subscription_system',
            'gift_by_username', 'gift_by_telegram_id', 'admin_payment_stats',
            'admin_security_stats', 'admin_activate_access', 'admin_hourly_report',
            'admin_daily_report', 'admin_error_stats', 'admin_error_details', 'admin_clear_errors',
            'admin_test_error_handling', 'admin_unblock_user', 'admin_unblock_ip', 'admin_recent_events',
            'admin_blocked_users',
            # Prodamus subscription management
            'admin_prodamus_management', 'admin_prodamus_stats', 'admin_sync_prodamus',
            'admin_find_subscription', 'admin_deactivate_subscription', 'admin_activate_subscription',
            'find_subscription_by_username', 'find_subscription_by_telegram_id',
            'deactivate_subscription_by_username', 'deactivate_subscription_by_telegram_id',
            'activate_subscription_by_username', 'activate_subscription_by_telegram_id',
            # Test functions
            'test_prodamus_subscription', 'test_gift_subscription', 'test_referral_bonuses',
            'test_sync_subscriptions', 'test_limits_system',
            # YooKassa refund management
            'admin_refund_management', 'admin_refund_stats', 'admin_search_for_refund',
            'admin_confirm_refund', 'admin_execute_refund', 'refund_history_view',
            'refund_search_by_username', 'refund_search_by_id',
            'refund_stats_7', 'refund_stats_30', 'refund_stats_90', 'refund_stats_365'
        }
        
        if callback_data in allowed_simple:
            return True
        
        return any(pattern.match(callback_data) for pattern in special_patterns)
    
    @staticmethod
    def sanitize_text(text: str, max_length: int = 1000) -> str:
        """Sanitizes text"""
        if not text:
            return ""
        text = text[:max_length]
        text = html.escape(text)
        for pattern in SecurityValidator.DANGEROUS_PATTERNS:
            text = pattern.sub('', text)
        text = re.sub(r'[\x00-\x08\x0B\x0C\x0E-\x1F\x7F]', '', text)
        return text.strip()
    
    @staticmethod
    def check_sql_injection(text: str) -> bool:
        """Checks for SQL injections"""
        if not text:
            return False
        text_lower = text.lower()
        return any(pattern.search(text_lower) for pattern in SecurityValidator.SQL_INJECTION_PATTERNS)
    
    @staticmethod
    def create_content_hash(content: str) -> str:
        """Creates content hash for logging"""
        return hashlib.sha256(content.encode('utf-8')).hexdigest()[:16]

validator = SecurityValidator()


# ===== RATE LIMIT AND BLOCK CHECK DECORATORS =====
# These decorators were migrated from security_protection.py

def rate_limit_decorator(max_calls: int = 30, time_frame: int = 60):
    """
    Decorator for rate limiting function calls
    
    Args:
        max_calls: Maximum number of allowed calls
        time_frame: Time frame in seconds
    """
    def decorator(func):
        @wraps(func)
        async def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE, *args, **kwargs):
            user_id = update.effective_user.id

            # Full exclusion for admins - import ADMIN_IDS from config
            from config.settings import ADMIN_IDS
            if user_id in ADMIN_IDS:
                return await func(update, context, *args, **kwargs)

            # Check rate limit - use ddos_protection from security.ddos_protection
            from security.ddos_protection import ddos_protection
            allowed, error_message = ddos_protection.check_rate_limit(user_id)

            if not allowed:
                if update.callback_query:
                    await update.callback_query.answer(error_message)
                elif update.message:
                    await update.message.reply_text(error_message)
                return

            return await func(update, context, *args, **kwargs)

        return wrapper
    return decorator


def block_check_decorator(func):
    """
    Decorator for checking if user is blocked
    
    Args:
        func: Function to decorate
    """
    @wraps(func)
    async def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE, *args, **kwargs):
        user_id = update.effective_user.id

        # Full exclusion for admins
        from config.settings import ADMIN_IDS
        if user_id in ADMIN_IDS:
            return await func(update, context, *args, **kwargs)

        # Check if user is blocked
        from security.ddos_protection import ddos_protection
        if ddos_protection.is_user_blocked(user_id):
            message = "Your account has been temporarily blocked for suspicious activity. Please contact support."

            if update.callback_query:
                await update.callback_query.answer(message)
            elif update.message:
                await update.message.reply_text(message)
            return

        return await func(update, context, *args, **kwargs)

    return wrapper
