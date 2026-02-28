-- SQL скрипт для полного пересоздания таблицы users
-- ВНИМАНИЕ: Это удалит ВСЕ данные пользователей!

-- Удаляем существующую таблицу
DROP TABLE IF EXISTS users;

-- Создаем таблицу заново со всеми полями
CREATE TABLE users (
    id INT AUTO_INCREMENT PRIMARY KEY,
    telegram_id BIGINT UNIQUE,
    username VARCHAR(255) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NULL,
    first_name VARCHAR(255) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NULL,
    last_name VARCHAR(255) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NULL,
    invite_code VARCHAR(36) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci UNIQUE,
    invites_count INT DEFAULT 0,
    has_access BOOLEAN DEFAULT FALSE,
    unsubscribed_at DATETIME NULL,
    first_join DATETIME DEFAULT CURRENT_TIMESTAMP,
    invite_code_generated_at DATETIME NULL,
    tariff VARCHAR(20) NULL,
    tariff_purchased_at DATETIME NULL,
    
    -- Поля для интеграции с Prodamus
    prodamus_subscription_id VARCHAR(100) NULL,
    prodamus_order_id VARCHAR(100) NULL,
    payment_status VARCHAR(20) NULL,
    last_payment_date DATETIME NULL,
    subscription_expires_at DATETIME NULL,
    
    -- Поля для автоподписок
    subscription_active_manager BOOLEAN DEFAULT TRUE,
    subscription_active_user BOOLEAN DEFAULT TRUE,
    next_billing_date DATETIME NULL,
    subscription_created_at DATETIME NULL,
    auto_renewal BOOLEAN DEFAULT TRUE,
    billing_attempts INT DEFAULT 0,
    last_billing_attempt DATETIME NULL,
    
    -- Новые поля для цельной системы подписок
    subscription_type VARCHAR(20) DEFAULT 'free',
    prodamus_subscription_status VARCHAR(20) NULL,
    admin_gift_expires_at DATETIME NULL,
    admin_gift_granted_by BIGINT NULL,
    admin_gift_reason VARCHAR(255) NULL,
    admin_gift_granted_at DATETIME NULL,
    subscription_priority INT DEFAULT 0,
    subscription_cancelled_at DATETIME NULL,
    subscription_cancelled_reason VARCHAR(255) NULL,
    last_subscription_sync DATETIME NULL
);

-- Создаем индексы
CREATE INDEX idx_telegram_id ON users(telegram_id);
CREATE INDEX idx_subscription_type ON users(subscription_type);
CREATE INDEX idx_subscription_priority ON users(subscription_priority);
CREATE INDEX idx_admin_gift_expires ON users(admin_gift_expires_at);
CREATE INDEX idx_subscription_expires ON users(subscription_expires_at);
CREATE INDEX idx_payment_status ON users(payment_status);
CREATE INDEX idx_tariff ON users(tariff);

SELECT 'Таблица users успешно пересоздана!' as result;
