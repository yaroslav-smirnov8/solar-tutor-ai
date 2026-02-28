-- SQL скрипт для добавления новых полей в таблицу users
-- Выполните этот скрипт в вашей MySQL базе данных

USE your_database_name; -- Замените на имя вашей базы данных

-- Добавляем поля для автоподписок (если их нет)
ALTER TABLE users ADD COLUMN IF NOT EXISTS subscription_active_manager BOOLEAN DEFAULT TRUE;
ALTER TABLE users ADD COLUMN IF NOT EXISTS subscription_active_user BOOLEAN DEFAULT TRUE;
ALTER TABLE users ADD COLUMN IF NOT EXISTS next_billing_date DATETIME NULL;
ALTER TABLE users ADD COLUMN IF NOT EXISTS subscription_created_at DATETIME NULL;
ALTER TABLE users ADD COLUMN IF NOT EXISTS auto_renewal BOOLEAN DEFAULT TRUE;
ALTER TABLE users ADD COLUMN IF NOT EXISTS billing_attempts INT DEFAULT 0;
ALTER TABLE users ADD COLUMN IF NOT EXISTS last_billing_attempt DATETIME NULL;

-- Добавляем новые поля для цельной системы подписок
ALTER TABLE users ADD COLUMN IF NOT EXISTS subscription_type VARCHAR(20) DEFAULT 'free';
ALTER TABLE users ADD COLUMN IF NOT EXISTS prodamus_subscription_status VARCHAR(20) NULL;
ALTER TABLE users ADD COLUMN IF NOT EXISTS admin_gift_expires_at DATETIME NULL;
ALTER TABLE users ADD COLUMN IF NOT EXISTS admin_gift_granted_by BIGINT NULL;
ALTER TABLE users ADD COLUMN IF NOT EXISTS admin_gift_reason VARCHAR(255) NULL;
ALTER TABLE users ADD COLUMN IF NOT EXISTS admin_gift_granted_at DATETIME NULL;
ALTER TABLE users ADD COLUMN IF NOT EXISTS subscription_priority INT DEFAULT 0;
ALTER TABLE users ADD COLUMN IF NOT EXISTS subscription_cancelled_at DATETIME NULL;
ALTER TABLE users ADD COLUMN IF NOT EXISTS subscription_cancelled_reason VARCHAR(255) NULL;
ALTER TABLE users ADD COLUMN IF NOT EXISTS last_subscription_sync DATETIME NULL;

-- Обновляем существующих пользователей
UPDATE users SET subscription_type = 'prodamus' WHERE tariff IS NOT NULL AND payment_status = 'paid';
UPDATE users SET subscription_type = 'free' WHERE subscription_type IS NULL;
UPDATE users SET subscription_priority = 100 WHERE subscription_type = 'prodamus';
UPDATE users SET subscription_priority = 0 WHERE subscription_type = 'free';

-- Создаем индексы для оптимизации
CREATE INDEX IF NOT EXISTS idx_subscription_type ON users(subscription_type);
CREATE INDEX IF NOT EXISTS idx_subscription_priority ON users(subscription_priority);
CREATE INDEX IF NOT EXISTS idx_admin_gift_expires ON users(admin_gift_expires_at);
CREATE INDEX IF NOT EXISTS idx_subscription_expires ON users(subscription_expires_at);

SELECT 'База данных успешно обновлена!' as result;
