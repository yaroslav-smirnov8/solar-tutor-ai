-- Обновление структуры таблиц возвратов для поддержки больших Telegram ID
-- Выполните этот скрипт в MySQL для исправления ошибки "Out of range value for column 'user_id'"

-- Обновляем таблицу refunds_history
ALTER TABLE refunds_history 
MODIFY COLUMN user_id BIGINT NOT NULL COMMENT 'Telegram ID пользователя',
MODIFY COLUMN admin_id BIGINT NOT NULL COMMENT 'Telegram ID администратора';

-- Обновляем таблицу refund_admin_logs
ALTER TABLE refund_admin_logs 
MODIFY COLUMN admin_id BIGINT NOT NULL COMMENT 'Telegram ID администратора',
MODIFY COLUMN target_user_id BIGINT NULL COMMENT 'ID пользователя (цель действия)';

-- Удаляем ненужные поля для Telegram бота (IP адрес и User Agent не нужны)
ALTER TABLE refund_admin_logs 
DROP COLUMN IF EXISTS ip_address,
DROP COLUMN IF EXISTS user_agent;

-- Проверяем результат
DESCRIBE refunds_history;
DESCRIBE refund_admin_logs;