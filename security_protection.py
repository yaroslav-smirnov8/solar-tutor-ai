"""
Модуль для защиты от различных типов атак
"""

import time
import hashlib
import secrets
from collections import defaultdict, deque
from typing import Dict, Set, Optional, Tuple
from datetime import datetime, timedelta
import threading
from functools import wraps
import logging
import os

logger = logging.getLogger(__name__)

# Определяем ADMIN_IDS из переменных окружения
ADMIN_IDS = [int(os.getenv('ADMIN_ID', 952210109)), int(os.getenv('MOD_ID', 1068750649))]

class SecurityProtection:
    """Класс для защиты от различных типов атак"""
    
    def __init__(self):
        self.rate_limits = defaultdict(lambda: deque())
        self.blocked_users = set()
        self.suspicious_users = defaultdict(int)
        self.csrf_tokens = {}
        self.failed_attempts = defaultdict(int)
        self.lock = threading.Lock()
        
        # Настройки защиты (дополнительно смягчены для лучшего UX)
        self.MAX_REQUESTS_PER_MINUTE = 120  # Увеличено до 120 (2 запроса в секунду)
        self.MAX_REQUESTS_PER_HOUR = 1000   # Увеличено до 1000
        self.MAX_FAILED_ATTEMPTS = 20       # Увеличено до 20
        self.BLOCK_DURATION = 300           # 5 минут (было 10 минут)
        self.WARNING_THRESHOLD = 15         # Предупреждение после 15 попыток
        self.CSRF_TOKEN_LIFETIME = 1800    # 30 минут
        
        # Запуск фонового процесса очистки
        self._start_cleanup_thread()
    
    def _start_cleanup_thread(self):
        """Запуск фонового потока для очистки старых данных"""
        def cleanup():
            while True:
                try:
                    self._cleanup_old_data()
                    time.sleep(300)  # Очистка каждые 5 минут
                except Exception as e:
                    logger.error(f"Ошибка в cleanup thread: {e}")
        
        cleanup_thread = threading.Thread(target=cleanup, daemon=True)
        cleanup_thread.start()
    
    def _cleanup_old_data(self):
        """Очистка старых данных"""
        current_time = time.time()
        
        with self.lock:
            # Очистка rate limits
            for user_id in list(self.rate_limits.keys()):
                # Удаляем запросы старше часа
                while (self.rate_limits[user_id] and 
                       current_time - self.rate_limits[user_id][0] > 3600):
                    self.rate_limits[user_id].popleft()
                
                # Удаляем пустые записи
                if not self.rate_limits[user_id]:
                    del self.rate_limits[user_id]
            
            # Очистка CSRF токенов
            expired_tokens = []
            for token, (user_id, timestamp) in self.csrf_tokens.items():
                if current_time - timestamp > self.CSRF_TOKEN_LIFETIME:
                    expired_tokens.append(token)
            
            for token in expired_tokens:
                del self.csrf_tokens[token]
            
            # Сброс счетчиков неудачных попыток (каждый час)
            if hasattr(self, '_last_reset') and current_time - self._last_reset > 3600:
                self.failed_attempts.clear()
                self._last_reset = current_time
            elif not hasattr(self, '_last_reset'):
                self._last_reset = current_time
    
    def check_rate_limit(self, user_id: int, action: str = "general") -> Tuple[bool, Optional[str]]:
        """
        Проверка лимитов запросов с предупреждениями

        Returns:
            Tuple[bool, Optional[str]]: (разрешен ли запрос, сообщение об ошибке)
        """
        # Полное исключение для админов
        try:
            if user_id in ADMIN_IDS:
                return True, None
        except ImportError:
            pass  # Если config недоступен, продолжаем обычную проверку

        current_time = time.time()

        with self.lock:
            # Проверяем, заблокирован ли пользователь
            if user_id in self.blocked_users:
                # Вычисляем время до разблокировки
                block_time = getattr(self, f'_block_time_{user_id}', current_time)
                remaining_time = max(0, int((block_time + self.BLOCK_DURATION) - current_time))
                if remaining_time > 0:
                    minutes = remaining_time // 60
                    seconds = remaining_time % 60
                    if minutes > 0:
                        time_str = f"{minutes} мин. {seconds} сек."
                    else:
                        time_str = f"{seconds} сек."
                    return False, f"⏳ Доступ временно ограничен. Попробуйте через {time_str}"
                else:
                    # Время блокировки истекло, разблокируем
                    self.blocked_users.discard(user_id)
                    if hasattr(self, f'_block_time_{user_id}'):
                        delattr(self, f'_block_time_{user_id}')

            # Добавляем текущий запрос
            self.rate_limits[user_id].append(current_time)

            # Подсчитываем запросы за последнюю минуту
            minute_ago = current_time - 60
            requests_per_minute = sum(1 for req_time in self.rate_limits[user_id]
                                    if req_time > minute_ago)

            # Подсчитываем запросы за последний час
            hour_ago = current_time - 3600
            requests_per_hour = sum(1 for req_time in self.rate_limits[user_id]
                                  if req_time > hour_ago)

            # Проверяем предупреждения (близко к лимиту)
            if requests_per_minute > self.WARNING_THRESHOLD and requests_per_minute <= self.MAX_REQUESTS_PER_MINUTE:
                remaining = self.MAX_REQUESTS_PER_MINUTE - requests_per_minute
                return True, f"⚠️ Осталось {remaining} запросов в минуту. Пожалуйста, снизьте активность."

            # Проверяем лимиты
            if requests_per_minute > self.MAX_REQUESTS_PER_MINUTE:
                self._mark_suspicious_activity(user_id, "rate_limit_minute")
                return False, "🚫 Слишком много запросов. Подождите минуту и попробуйте снова."

            if requests_per_hour > self.MAX_REQUESTS_PER_HOUR:
                self._mark_suspicious_activity(user_id, "rate_limit_hour")
                return False, "🚫 Превышен часовой лимит запросов. Попробуйте через час."

            return True, None
    
    def _mark_suspicious_activity(self, user_id: int, activity_type: str):
        """Отметка подозрительной активности"""
        self.suspicious_users[user_id] += 1

        # Если слишком много подозрительной активности, блокируем пользователя
        if self.suspicious_users[user_id] >= 5:  # Увеличено с 3 до 5
            self.blocked_users.add(user_id)
            # Сохраняем время блокировки для расчета времени разблокировки
            setattr(self, f'_block_time_{user_id}', time.time())
            logger.warning(f"Пользователь {user_id} заблокирован на {self.BLOCK_DURATION//60} минут за подозрительную активность: {activity_type}")
    
    def record_failed_attempt(self, user_id: int, attempt_type: str = "general"):
        """Запись неудачной попытки"""
        with self.lock:
            self.failed_attempts[user_id] += 1

            # Предупреждение при приближении к лимиту
            if self.failed_attempts[user_id] == self.WARNING_THRESHOLD:
                remaining = self.MAX_FAILED_ATTEMPTS - self.failed_attempts[user_id]
                logger.info(f"Пользователь {user_id} получил предупреждение: осталось {remaining} попыток")

            if self.failed_attempts[user_id] >= self.MAX_FAILED_ATTEMPTS:
                self.blocked_users.add(user_id)
                # Сохраняем время блокировки
                setattr(self, f'_block_time_{user_id}', time.time())
                logger.warning(f"Пользователь {user_id} заблокирован на {self.BLOCK_DURATION//60} минут за {self.MAX_FAILED_ATTEMPTS} неудачных попыток: {attempt_type}")
    
    def generate_csrf_token(self, user_id: int) -> str:
        """Генерация CSRF токена"""
        token = secrets.token_urlsafe(32)
        
        with self.lock:
            self.csrf_tokens[token] = (user_id, time.time())
        
        return token
    
    def validate_csrf_token(self, token: str, user_id: int) -> bool:
        """Валидация CSRF токена"""
        with self.lock:
            if token not in self.csrf_tokens:
                return False
            
            stored_user_id, timestamp = self.csrf_tokens[token]
            
            # Проверяем пользователя и время жизни токена
            if (stored_user_id != user_id or 
                time.time() - timestamp > self.CSRF_TOKEN_LIFETIME):
                del self.csrf_tokens[token]
                return False
            
            # Удаляем использованный токен
            del self.csrf_tokens[token]
            return True
    
    def is_user_blocked(self, user_id: int) -> bool:
        """Проверка, заблокирован ли пользователь"""
        return user_id in self.blocked_users
    
    def unblock_user(self, user_id: int):
        """Разблокировка пользователя"""
        with self.lock:
            self.blocked_users.discard(user_id)
            self.suspicious_users.pop(user_id, None)
            self.failed_attempts.pop(user_id, None)
            
            # Очищаем историю запросов
            if user_id in self.rate_limits:
                del self.rate_limits[user_id]
        
        logger.info(f"Пользователь {user_id} разблокирован")
    
    def get_user_stats(self, user_id: int) -> Dict:
        """Получение статистики пользователя"""
        current_time = time.time()
        
        with self.lock:
            # Подсчитываем запросы за последний час
            hour_ago = current_time - 3600
            requests_per_hour = sum(1 for req_time in self.rate_limits[user_id] 
                                  if req_time > hour_ago) if user_id in self.rate_limits else 0
            
            return {
                "is_blocked": user_id in self.blocked_users,
                "suspicious_activity_count": self.suspicious_users.get(user_id, 0),
                "failed_attempts": self.failed_attempts.get(user_id, 0),
                "requests_per_hour": requests_per_hour,
                "active_csrf_tokens": sum(1 for (uid, _) in self.csrf_tokens.values() if uid == user_id)
            }
    
    def get_security_stats(self) -> Dict:
        """Получение общей статистики безопасности"""
        with self.lock:
            return {
                "blocked_users_count": len(self.blocked_users),
                "users_with_suspicious_activity": len(self.suspicious_users),
                "users_with_failed_attempts": len(self.failed_attempts),
                "active_csrf_tokens": len(self.csrf_tokens),
                "total_rate_limited_users": len(self.rate_limits)
            }

# Глобальный экземпляр защиты
security_protection = SecurityProtection()

def rate_limit_decorator(max_calls: int = 30, time_frame: int = 60):
    """Декоратор для ограничения частоты вызовов"""
    def decorator(func):
        @wraps(func)
        async def wrapper(update, context, *args, **kwargs):
            user_id = update.effective_user.id

            # Полное исключение для админов
            if user_id in ADMIN_IDS:
                return await func(update, context, *args, **kwargs)

            # Проверяем rate limit
            allowed, error_message = security_protection.check_rate_limit(user_id)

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
    """Декоратор для проверки блокировки пользователя"""
    @wraps(func)
    async def wrapper(update, context, *args, **kwargs):
        user_id = update.effective_user.id

        # Полное исключение для админов
        if user_id in ADMIN_IDS:
            return await func(update, context, *args, **kwargs)

        if security_protection.is_user_blocked(user_id):
            message = "Ваш аккаунт временно заблокирован за подозрительную активность. Обратитесь в поддержку."

            if update.callback_query:
                await update.callback_query.answer(message)
            elif update.message:
                await update.message.reply_text(message)
            return

        return await func(update, context, *args, **kwargs)

    return wrapper
