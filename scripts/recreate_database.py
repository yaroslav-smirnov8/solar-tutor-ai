"""
Скрипт для пересоздания базы данных с новыми полями Prodamus
ВНИМАНИЕ: Этот скрипт удалит ВСЕ данные в базе!
"""

import os
import logging
from sqlalchemy import create_engine, text
from dotenv import load_dotenv

# Загружаем переменные окружения
load_dotenv()

# Настройка логирования
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Получаем URL базы данных
DB_URL = os.getenv('DB_URL')

def recreate_database():
    """Пересоздает базу данных"""
    
    if not DB_URL:
        logger.error("DB_URL не найден в переменных окружения")
        return False
    
    # Подтверждение от пользователя
    print("⚠️  ВНИМАНИЕ! ⚠️")
    print("Этот скрипт УДАЛИТ ВСЕ данные в базе данных!")
    print("Все пользователи, сообщения, статистика будут потеряны!")
    print()
    
    confirm = input("Вы уверены, что хотите продолжить? Введите 'YES' для подтверждения: ")
    
    if confirm != 'YES':
        logger.info("❌ Операция отменена пользователем")
        return False
    
    print()
    logger.info("🚀 Начинаем пересоздание базы данных...")
    
    engine = create_engine(DB_URL)
    
    try:
        with engine.connect() as connection:
            # Получаем список всех таблиц
            logger.info("1️⃣ Получаем список таблиц...")
            
            tables_query = """
            SELECT TABLE_NAME 
            FROM INFORMATION_SCHEMA.TABLES 
            WHERE TABLE_SCHEMA = DATABASE()
            """
            
            result = connection.execute(text(tables_query))
            tables = [row[0] for row in result]
            
            logger.info(f"Найдено таблиц: {len(tables)}")
            for table in tables:
                logger.info(f"  - {table}")
            
            # Отключаем проверку внешних ключей
            logger.info("2️⃣ Отключаем проверку внешних ключей...")
            connection.execute(text("SET FOREIGN_KEY_CHECKS = 0"))
            
            # Удаляем все таблицы
            logger.info("3️⃣ Удаляем все таблицы...")
            for table in tables:
                logger.info(f"Удаляем таблицу: {table}")
                connection.execute(text(f"DROP TABLE IF EXISTS `{table}`"))
            
            # Включаем обратно проверку внешних ключей
            logger.info("4️⃣ Включаем проверку внешних ключей...")
            connection.execute(text("SET FOREIGN_KEY_CHECKS = 1"))
            
            # Подтверждаем изменения
            connection.commit()
            
            logger.info("✅ База данных успешно очищена!")
            
    except Exception as e:
        logger.error(f"❌ Ошибка при очистке базы данных: {e}")
        return False
    
    # Теперь создаем новые таблицы с помощью SQLAlchemy
    logger.info("5️⃣ Создаем новые таблицы...")
    
    try:
        # Импортируем модели из основного файла
        import sys
        sys.path.append('.')
        
        # Импортируем Base и модели
        from sqlalchemy.ext.declarative import declarative_base
        from sqlalchemy import Column, Integer, String, Boolean, BigInteger, DateTime, ForeignKey, Text
        from sqlalchemy.orm import relationship
        from datetime import datetime
        
        # Создаем новый Base
        Base = declarative_base()
        
        # Определяем модели заново
        class User(Base):
            __tablename__ = 'users'
            
            id = Column(Integer, primary_key=True)
            telegram_id = Column(BigInteger, unique=True)
            username = Column(String(255), nullable=True)
            first_name = Column(String(255), nullable=True)
            last_name = Column(String(255), nullable=True)
            invite_code = Column(String(36), unique=True)
            invites_count = Column(Integer, default=0)
            has_access = Column(Boolean, default=False)
            unsubscribed_at = Column(DateTime, nullable=True)
            first_join = Column(DateTime, default=datetime.utcnow)
            invite_code_generated_at = Column(DateTime, nullable=True)
            tariff = Column(String(20))
            tariff_purchased_at = Column(DateTime)
            
            # Поля для интеграции с Prodamus
            prodamus_subscription_id = Column(String(100), nullable=True)
            prodamus_order_id = Column(String(100), nullable=True)
            payment_status = Column(String(20), nullable=True)
            last_payment_date = Column(DateTime, nullable=True)
            subscription_expires_at = Column(DateTime, nullable=True)
        
        class Invite(Base):
            __tablename__ = 'invites'
            
            id = Column(Integer, primary_key=True)
            inviter_id = Column(Integer, ForeignKey('users.id'))
            invited_user_id = Column(Integer, ForeignKey('users.id'))
            invite_code = Column(String(36))
            status = Column(String(20), default="pending")
            created_at = Column(DateTime, default=datetime.utcnow)
            updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
        
        class ChannelMember(Base):
            __tablename__ = 'channel_members'
            
            id = Column(Integer, primary_key=True)
            channel_id = Column(String(255), nullable=False)
            user_id = Column(BigInteger, unique=True)
            username = Column(String(255), nullable=True)
            first_name = Column(String(255), nullable=True)
            last_name = Column(String(255), nullable=True)
            status = Column(String(50))
            joined_date = Column(DateTime)
            last_status_change = Column(DateTime)
        
        class ScheduledMessage(Base):
            __tablename__ = 'scheduled_messages'
            
            id = Column(Integer, primary_key=True)
            message_text = Column(Text)
            message_photo_path = Column(String(255))
            message_photo_caption = Column(Text)
            scheduled_at = Column(DateTime)
            is_sent = Column(Boolean, default=False)
        
        class Generation(Base):
            __tablename__ = 'generations'
            
            id = Column(Integer, primary_key=True)
            user_id = Column(Integer, ForeignKey('users.id'))
            created_at = Column(DateTime, default=datetime.utcnow)
        
        class Image(Base):
            __tablename__ = 'images'
            
            id = Column(Integer, primary_key=True)
            user_id = Column(Integer, ForeignKey('users.id'))
            created_at = Column(DateTime, default=datetime.utcnow)
        
        class ReferralBonus(Base):
            __tablename__ = 'referral_bonuses'
            
            id = Column(Integer, primary_key=True)
            user_id = Column(Integer, ForeignKey('users.id'))
            bonus_type = Column(String(20))
            amount = Column(Integer)
            reason = Column(String(50))
            referral_user_id = Column(Integer, ForeignKey('users.id'))
            created_at = Column(DateTime, default=datetime.utcnow)
            expires_at = Column(DateTime)
            used_count = Column(Integer, default=0)
        
        # Создаем все таблицы
        Base.metadata.create_all(engine)
        
        logger.info("✅ Новые таблицы успешно созданы!")
        
        # Проверяем, что все создалось
        with engine.connect() as connection:
            tables_query = """
            SELECT TABLE_NAME 
            FROM INFORMATION_SCHEMA.TABLES 
            WHERE TABLE_SCHEMA = DATABASE()
            """
            
            result = connection.execute(text(tables_query))
            new_tables = [row[0] for row in result]
            
            logger.info(f"6️⃣ Проверка: создано таблиц: {len(new_tables)}")
            for table in new_tables:
                logger.info(f"  ✅ {table}")
        
        logger.info("🎉 База данных успешно пересоздана с поддержкой Prodamus!")
        return True
        
    except Exception as e:
        logger.error(f"❌ Ошибка при создании новых таблиц: {e}")
        return False

def main():
    """Основная функция"""
    success = recreate_database()
    
    if success:
        print()
        print("🎉 Готово! Теперь можно запускать бота:")
        print("python 0896.py")
    else:
        print()
        print("❌ Произошла ошибка. Проверьте логи выше.")

if __name__ == "__main__":
    main()
