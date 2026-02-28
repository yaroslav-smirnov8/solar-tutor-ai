import pytest
from datetime import datetime
from unittest.mock import Mock, AsyncMock
from telegram import Update, User as TelegramUser, Message, CallbackQuery
from telegram.ext import ContextTypes


@pytest.fixture
def mock_update():
    """Create a mock update object"""
    update = Mock(spec=Update)
    update.effective_user = Mock(spec=TelegramUser)
    update.effective_user.id = 123456
    update.effective_user.username = 'test_user'
    update.effective_user.first_name = 'Test'
    update.effective_user.last_name = 'User'
    update.message = Mock(spec=Message)
    update.message.reply_text = AsyncMock()
    return update


@pytest.fixture
def mock_context():
    """Create a mock context object"""
    context = Mock(spec=ContextTypes.DEFAULT_TYPE)
    context.bot = Mock()
    context.bot.username = 'test_bot'
    context.args = []
    context.user_data = {}
    return context


@pytest.fixture
def mock_callback_update():
    """Create a mock update object with callback query"""
    update = Mock(spec=Update)
    update.effective_user = Mock(spec=TelegramUser)
    update.effective_user.id = 123456
    update.effective_user.username = 'test_user'
    update.effective_user.first_name = 'Test'
    update.effective_user.last_name = 'User'
    update.callback_query = Mock(spec=CallbackQuery)
    update.callback_query.answer = AsyncMock()
    update.callback_query.edit_message_text = AsyncMock()
    update.callback_query.data = 'test_callback'
    return update