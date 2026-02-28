"""
Модуль для валидации и санитизации входных данных
"""

import re
import html
import hashlib
from typing import Any, Optional, List, Dict, Union
from urllib.parse import urlparse
import logging

logger = logging.getLogger(__name__)

class SecurityValidator:
    """Класс для валидации и санитизации входных данных"""
    
    # Паттерны для различных типов данных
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
    
    # Опасные символы и паттерны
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
    
    # SQL инъекции паттерны
    SQL_INJECTION_PATTERNS = [
        re.compile(r'\b(union|select|insert|update|delete|drop|create|alter|exec|execute)\b', re.IGNORECASE),
        re.compile(r'[\'";]', re.IGNORECASE),
        re.compile(r'--', re.IGNORECASE),
        re.compile(r'/\*.*?\*/', re.IGNORECASE | re.DOTALL)
    ]
    
    @staticmethod
    def validate_telegram_id(telegram_id: Union[str, int]) -> bool:
        """Валидация Telegram ID"""
        try:
            telegram_id_str = str(telegram_id)
            return SecurityValidator.PATTERNS['telegram_id'].match(telegram_id_str) is not None
        except:
            return False
    
    @staticmethod
    def validate_username(username: Optional[str]) -> bool:
        """Валидация username"""
        if not username:
            return True  # username может быть None
        return SecurityValidator.PATTERNS['username'].match(username) is not None
    
    @staticmethod
    def validate_callback_data(callback_data: str) -> bool:
        """Валидация callback_data"""
        if not callback_data:
            return False
        
        # Проверяем базовый паттерн
        if not SecurityValidator.PATTERNS['callback_data'].match(callback_data):
            return False
        
        # Дополнительные проверки для специальных форматов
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
            re.compile(r'^activate_tariff_(basic|standard|premium)$'),
            # Паттерны для возвратов с динамическими ID
            re.compile(r'^admin_confirm_refund_\d+$'),
            re.compile(r'^admin_execute_refund_\d+$')
        ]
        
        # Список разрешенных простых callback_data
        allowed_simple = {
            'english', 'french', 'german', 'spanish', 'italian', 'chinese', 'russian', 'arabic', 'japanese', 'korean', 'portuguese', 'turkish',
            'lesson_plan', 'exercises', 'games', 'generate_image', 'image_guide', 'preschool', 'teens', 'adults',
            'individual', 'group', 'online', 'offline', 'grammar', 'vocabulary', 'reading', 'listening',
            'writing', 'speaking', 'easy', 'medium', 'hard', 'role_play', 'quiz', 'board_game', 'language_game',
            'serious', 'humorous', 'neutral',
            'skip', 'check_subscription', 'admin_stats', 'admin_model_stats', 'admin_broadcast', 'admin_report',
            'generation_menu', 'check_invites', 'get_invite_code', 'enter_invite_code', 'main_menu', 'ignore',
            'admin_menu', 'admin_update_members', 'admin_edit_messages', 'admin_instant_broadcast', 'buy_access',
            'admin_check_api_keys', 'admin_show_key_status', 'admin_validate_all_keys',
            'check_limits', 'buy_tariff_basic', 'buy_tariff_standard', 'buy_tariff_premium', 'ielts', 'toefl',
            'fce', 'cae', 'cpe', 'oge', 'ege', 'vpr', 'olympiads', 'trki', 'hsk7_9', 'yct', 'bcpt', 'hskk',
            'sat', 'no_exam', 'other_exam', 'formal', 'informal', 'fill_in_blanks', 'multiple_choice',
            'true_false', 'open_ended', 'match', 'complete_sentence', 'other_type', '5_min', '10_min',
            '15_min', '20_min', '30_min', 'other_duration', 'exam_focus', 'skill_focus', 'lesson_focus',
            # Уровни языка CEFR
            'a1', 'a2', 'b1', 'b2', 'c1', 'c2',
            # Уровни китайского языка HSK
            'hsk1', 'hsk2', 'hsk3', 'hsk4', 'hsk5', 'hsk6',
            # Уровни японского языка JLPT
            'jlpt_n5', 'jlpt_n4', 'jlpt_n3', 'jlpt_n2', 'jlpt_n1',
            # Уровни корейского языка TOPIK
            'topik1', 'topik2', 'topik3', 'topik4', 'topik5', 'topik6',
            # Дополнительные callback_data для системы подписок
            'my_subscription', 'upgrade_tariff', 'cancel_subscription_confirm', 'cancel_subscription_execute',
            'admin_subscription_management', 'admin_search_user', 'admin_subscription_stats',
            'admin_search_by_id', 'admin_search_by_username', 'admin_sync_prodamus',
            'admin_problem_subscriptions', 'admin_active_gifts', 'admin_prodamus_management',
            'admin_prodamus_stats', 'admin_sync_all_prodamus', 'admin_find_subscription',
            'admin_deactivate_subscription', 'admin_activate_subscription',
            'find_subscription_by_username', 'find_subscription_by_telegram_id',
            'deactivate_subscription_by_username', 'deactivate_subscription_by_telegram_id',
            'activate_subscription_by_username', 'activate_subscription_by_telegram_id',
            'test_subscription_system',
            'gift_by_username', 'gift_by_telegram_id',
            'test_prodamus_subscription', 'test_gift_subscription', 'test_referral_bonuses',
            'test_sync_subscriptions', 'test_limits_system', 'admin_payment_stats',
            'admin_security_stats', 'admin_activate_access', 'admin_hourly_report',
            'admin_daily_report', 'admin_error_stats', 'admin_error_details', 'admin_clear_errors',
            'admin_test_error_handling', 'admin_unblock_user', 'admin_unblock_ip', 'admin_recent_events',
            'admin_blocked_users',
            # Система возвратов
            'admin_refund_management', 'admin_refund_stats', 'admin_search_for_refund',
            'admin_confirm_refund', 'admin_execute_refund', 'refund_history_view',
            'refund_search_by_username', 'refund_search_by_id',
            'refund_stats_7', 'refund_stats_30', 'refund_stats_90', 'refund_stats_365'
        }
        
        if callback_data in allowed_simple:
            return True
        
        # Проверяем специальные паттерны
        return any(pattern.match(callback_data) for pattern in special_patterns)
    
    @staticmethod
    def sanitize_text(text: str, max_length: int = 1000) -> str:
        """Санитизация текста"""
        if not text:
            return ""
        
        # Ограничиваем длину
        text = text[:max_length]
        
        # Экранируем HTML
        text = html.escape(text)
        
        # Удаляем опасные паттерны
        for pattern in SecurityValidator.DANGEROUS_PATTERNS:
            text = pattern.sub('', text)
        
        # Удаляем управляющие символы кроме переносов строк и табуляции
        text = re.sub(r'[\x00-\x08\x0B\x0C\x0E-\x1F\x7F]', '', text)
        
        return text.strip()
    
    @staticmethod
    def check_sql_injection(text: str) -> bool:
        """Проверка на SQL инъекции"""
        if not text:
            return False
        
        text_lower = text.lower()
        return any(pattern.search(text_lower) for pattern in SecurityValidator.SQL_INJECTION_PATTERNS)
    
    @staticmethod
    def validate_url(url: str) -> bool:
        """Валидация URL"""
        try:
            result = urlparse(url)
            return all([result.scheme, result.netloc]) and result.scheme in ['http', 'https']
        except:
            return False
    
    @staticmethod
    def validate_tariff(tariff: str) -> bool:
        """Валидация тарифа"""
        return SecurityValidator.PATTERNS['tariff'].match(tariff) is not None
    
    @staticmethod
    def validate_phone(phone: Optional[str]) -> bool:
        """Валидация номера телефона"""
        if not phone:
            return True  # телефон может быть None
        return SecurityValidator.PATTERNS['phone'].match(phone) is not None
    
    @staticmethod
    def validate_email(email: Optional[str]) -> bool:
        """Валидация email"""
        if not email:
            return True  # email может быть None
        return SecurityValidator.PATTERNS['email'].match(email) is not None
    
    @staticmethod
    def create_content_hash(content: str) -> str:
        """Создание хеша контента для логирования"""
        return hashlib.sha256(content.encode('utf-8')).hexdigest()[:16]
    
    @staticmethod
    def validate_json_data(data: Dict[str, Any], required_fields: List[str] = None) -> bool:
        """Валидация JSON данных"""
        if not isinstance(data, dict):
            return False
        
        if required_fields:
            for field in required_fields:
                if field not in data:
                    return False
        
        # Проверяем, что значения не содержат опасных данных
        for key, value in data.items():
            if isinstance(value, str):
                if SecurityValidator.check_sql_injection(value):
                    return False
                if any(pattern.search(value) for pattern in SecurityValidator.DANGEROUS_PATTERNS):
                    return False
        
        return True
    
    @staticmethod
    def sanitize_user_data(user_data: Dict[str, Any]) -> Dict[str, Any]:
        """Санитизация пользовательских данных"""
        sanitized = {}
        
        for key, value in user_data.items():
            if isinstance(value, str):
                sanitized[key] = SecurityValidator.sanitize_text(value)
            elif isinstance(value, (int, float, bool)):
                sanitized[key] = value
            elif value is None:
                sanitized[key] = None
            else:
                # Для других типов данных конвертируем в строку и санитизируем
                sanitized[key] = SecurityValidator.sanitize_text(str(value))
        
        return sanitized

# Глобальный экземпляр валидатора
validator = SecurityValidator()
