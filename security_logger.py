"""
Модуль для безопасного логирования событий безопасности
"""

import logging
import json
import hashlib
import re
from datetime import datetime
from typing import Dict, Any, Optional, List
from collections import defaultdict
import threading
import time

class SecurityLogger:
    """Класс для централизованного логирования событий безопасности"""
    
    def __init__(self, log_file: str = "security.log"):
        self.log_file = log_file
        self.suspicious_activity = defaultdict(list)
        self.blocked_users = set()
        self.rate_limit_violations = defaultdict(int)
        self.lock = threading.Lock()
        
        # Настройка логгера безопасности
        self.logger = logging.getLogger('security')
        self.logger.setLevel(logging.INFO)
        
        # Создаем обработчик файла если его еще нет
        if not self.logger.handlers:
            handler = logging.FileHandler(log_file, encoding='utf-8')
            formatter = logging.Formatter(
                '%(asctime)s - SECURITY - %(levelname)s - %(message)s'
            )
            handler.setFormatter(formatter)
            self.logger.addHandler(handler)
    
    def _sanitize_data(self, data: Any) -> str:
        """Безопасная очистка данных для логирования"""
        if isinstance(data, str):
            # Удаляем потенциально чувствительные данные
            sanitized = re.sub(r'(api[_-]?key|token|password|secret)["\s]*[:=]["\s]*[^"\s,}]+', 
                             r'\1: [REDACTED]', data, flags=re.IGNORECASE)
            # Ограничиваем длину
            return sanitized[:500] + "..." if len(sanitized) > 500 else sanitized
        elif isinstance(data, dict):
            sanitized = {}
            for key, value in data.items():
                if any(sensitive in key.lower() for sensitive in ['key', 'token', 'password', 'secret']):
                    sanitized[key] = '[REDACTED]'
                else:
                    sanitized[key] = str(value)[:100] if isinstance(value, str) else value
            return json.dumps(sanitized, ensure_ascii=False)
        else:
            return str(data)[:200]
    
    def log_security_event(self, event_type: str, user_id: Optional[int] = None, 
                          details: Optional[Dict[str, Any]] = None, severity: str = "INFO"):
        """Логирование события безопасности"""
        with self.lock:
            event_data = {
                'timestamp': datetime.utcnow().isoformat(),
                'event_type': event_type,
                'user_id': user_id,
                'severity': severity,
                'details': self._sanitize_data(details) if details else None
            }
            
            log_message = f"[{event_type}] User: {user_id} | {self._sanitize_data(details)}"
            
            if severity == "CRITICAL":
                self.logger.critical(log_message)
            elif severity == "WARNING":
                self.logger.warning(log_message)
            elif severity == "ERROR":
                self.logger.error(log_message)
            else:
                self.logger.info(log_message)
    
    def log_authentication_attempt(self, user_id: int, success: bool, details: Optional[Dict] = None):
        """Логирование попыток аутентификации"""
        event_type = "AUTH_SUCCESS" if success else "AUTH_FAILURE"
        severity = "INFO" if success else "WARNING"
        self.log_security_event(event_type, user_id, details, severity)
    
    def log_authorization_failure(self, user_id: int, attempted_action: str, details: Optional[Dict] = None):
        """Логирование неудачных попыток авторизации"""
        event_details = {"attempted_action": attempted_action}
        if details:
            event_details.update(details)
        self.log_security_event("AUTHORIZATION_FAILURE", user_id, event_details, "WARNING")
    
    def log_rate_limit_violation(self, user_id: int, action: str, limit: int):
        """Логирование превышения лимитов"""
        with self.lock:
            self.rate_limit_violations[user_id] += 1
            
        details = {
            "action": action,
            "limit": limit,
            "total_violations": self.rate_limit_violations[user_id]
        }
        
        severity = "CRITICAL" if self.rate_limit_violations[user_id] > 10 else "WARNING"
        self.log_security_event("RATE_LIMIT_VIOLATION", user_id, details, severity)
    
    def log_suspicious_activity(self, user_id: int, activity_type: str, details: Optional[Dict] = None):
        """Логирование подозрительной активности"""
        with self.lock:
            self.suspicious_activity[user_id].append({
                'timestamp': datetime.utcnow(),
                'activity_type': activity_type,
                'details': details
            })
            
            # Если слишком много подозрительной активности, блокируем пользователя
            if len(self.suspicious_activity[user_id]) > 5:
                self.blocked_users.add(user_id)
                severity = "CRITICAL"
            else:
                severity = "WARNING"
        
        self.log_security_event("SUSPICIOUS_ACTIVITY", user_id, details, severity)
    
    def log_moderation_result(self, user_id: int, content_hash: str, is_safe: bool, 
                            category: str, confidence: float):
        """Логирование результатов модерации"""
        details = {
            "content_hash": content_hash,
            "is_safe": is_safe,
            "category": category,
            "confidence": confidence
        }
        
        event_type = "MODERATION_SAFE" if is_safe else "MODERATION_UNSAFE"
        severity = "INFO" if is_safe else "WARNING"
        self.log_security_event(event_type, user_id, details, severity)
    
    def log_payment_event(self, user_id: int, event_type: str, amount: Optional[float] = None, 
                         order_id: Optional[str] = None):
        """Логирование платежных событий"""
        details = {
            "amount": amount,
            "order_id": order_id
        }
        self.log_security_event(f"PAYMENT_{event_type}", user_id, details, "INFO")
    
    def log_error_with_context(self, error: Exception, user_id: Optional[int] = None, 
                              context: Optional[Dict] = None):
        """Безопасное логирование ошибок без утечки чувствительных данных"""
        error_details = {
            "error_type": type(error).__name__,
            "error_message": str(error)[:200],  # Ограничиваем длину сообщения
            "context": self._sanitize_data(context) if context else None
        }
        
        self.log_security_event("ERROR", user_id, error_details, "ERROR")
    
    def is_user_blocked(self, user_id: int) -> bool:
        """Проверка, заблокирован ли пользователь"""
        return user_id in self.blocked_users
    
    def unblock_user(self, user_id: int):
        """Разблокировка пользователя"""
        with self.lock:
            self.blocked_users.discard(user_id)
            if user_id in self.suspicious_activity:
                del self.suspicious_activity[user_id]
            if user_id in self.rate_limit_violations:
                del self.rate_limit_violations[user_id]
        
        self.log_security_event("USER_UNBLOCKED", user_id, None, "INFO")
    
    def get_security_stats(self) -> Dict[str, Any]:
        """Получение статистики безопасности"""
        with self.lock:
            return {
                "blocked_users_count": len(self.blocked_users),
                "users_with_violations": len(self.rate_limit_violations),
                "users_with_suspicious_activity": len(self.suspicious_activity),
                "total_rate_limit_violations": sum(self.rate_limit_violations.values())
            }

# Глобальный экземпляр логгера безопасности
security_logger = SecurityLogger()
