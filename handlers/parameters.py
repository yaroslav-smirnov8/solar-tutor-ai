# ===== HANDLERS/PARAMETERS.PY =====
# Parameter selection handlers for lesson/exercise/game generation
# Source: 0898.py lines 6212-6600
# Status: EXTRACTED - 100% logic and naming preservation

import logging
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.constants import ChatType
from telegram.ext import ContextTypes, ConversationHandler

from core.keyboards import (
    style_keyboard, 
    exercise_difficulty_keyboard,
    game_type_keyboard,
    exercise_type_keyboard,
    get_skip_keyboard
)
from utils.decorators import rate_limit, debounce
from utils.helpers import safe_edit_message_text

# Import conversation states
from config.constants import (
    LESSON_SKILL, LESSON_STYLE, LESSON_EXAM, LESSON_TOPIC,
    EXERCISE_TYPE, EXERCISE_SKILL, EXERCISE_STYLE, EXERCISE_DIFFICULTY, EXERCISE_EXAM,
    GAME_SKILL, GAME_STYLE, GAME_TYPE, GAME_DURATION, GAME_EXAM,
    TOPIC, PREVIOUS_LESSON
)

logger = logging.getLogger(__name__)


def skill_keyboard():
    keyboard = [
        [InlineKeyboardButton("🗣️ Speaking", callback_data='speaking')],
        [InlineKeyboardButton("✍️ Writing", callback_data='writing')],
        [InlineKeyboardButton("📖 Reading", callback_data='reading')],
        [InlineKeyboardButton("🎧 Listening", callback_data='listening')]
    ]
    return InlineKeyboardMarkup(keyboard)


@rate_limit(max_calls=15, time_frame=60)
async def skill_callback(update: Update, context):
    query = update.callback_query
    context.user_data['user_id'] = query.from_user.id
    await query.answer()

    current_state = context.user_data.get('conversation_state')
    action = context.user_data.get('action')

    # Check state validity depending on generation type
    valid_states = []
    if action == 'lesson_plan':
        valid_states = [LESSON_SKILL]
    elif action == 'exercises':
        valid_states = [EXERCISE_SKILL, EXERCISE_TYPE]
    elif action == 'games':
        valid_states = [GAME_SKILL, GAME_TYPE]

    if current_state not in valid_states:
        logger.warning(f"Unexpected state in skill_callback: {current_state}, action: {action}")
        await safe_edit_message_text(query, "Something went wrong. Try pressing /start to return to the main menu.")
        return ConversationHandler.END

    context.user_data['skill'] = query.data

    if current_state == EXERCISE_TYPE:
        await safe_edit_message_text(query, "Select exercise difficulty level:",
                                     reply_markup=exercise_difficulty_keyboard())
        context.user_data['conversation_state'] = EXERCISE_DIFFICULTY
        print(f"State updated to: {EXERCISE_DIFFICULTY}")
        return EXERCISE_DIFFICULTY
    elif current_state == GAME_SKILL and action == 'games':
        # For games, after selecting skill, go to style selection
        await safe_edit_message_text(query, "Select game style:", reply_markup=style_keyboard())
        context.user_data['conversation_state'] = GAME_STYLE
        print(f"State updated to: {GAME_STYLE}")
        return GAME_STYLE
    elif current_state == LESSON_SKILL and action == 'lesson_plan':
        # For lesson plans, after selecting skill, go to style selection
        await safe_edit_message_text(query, "Select lesson style:", reply_markup=style_keyboard())
        context.user_data['conversation_state'] = LESSON_STYLE
        print(f"State updated to: {LESSON_STYLE}")
        return LESSON_STYLE
    elif current_state == EXERCISE_SKILL and action == 'exercises':
        # For exercises, after selecting skill, go to difficulty selection (type already selected in focus)
        await safe_edit_message_text(query, "Select exercise difficulty level:", reply_markup=exercise_difficulty_keyboard())
        context.user_data['conversation_state'] = EXERCISE_DIFFICULTY
        print(f"State updated to: {EXERCISE_DIFFICULTY}")
        return EXERCISE_DIFFICULTY
    else:
        await safe_edit_message_text(query, "Enter game duration in minutes (from 5 to 30):")
        context.user_data['conversation_state'] = GAME_DURATION
        print(f"State updated to: {GAME_DURATION}")
        return GAME_DURATION


def topic_keyboard():
    keyboard = [
        [InlineKeyboardButton("🌍 Travel", callback_data='travel')],
        [InlineKeyboardButton("🛍️ Shopping", callback_data='shopping')],
        [InlineKeyboardButton("🍔 Food", callback_data='food')],
        [InlineKeyboardButton("💼 Work", callback_data='work')],
        [InlineKeyboardButton("📚 Study", callback_data='study')],
        [InlineKeyboardButton("🌈 Other", callback_data='other')]
    ]
    return InlineKeyboardMarkup(keyboard)


@rate_limit(max_calls=15, time_frame=60)
async def topic_callback(update: Update, context):
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return
    query = update.callback_query
    context.user_data['user_id'] = query.from_user.id
    await query.answer()

    current_state = context.user_data.get('conversation_state')
    if current_state != TOPIC:
        logger.warning(f"Unexpected state in topic_callback: {current_state}")
        await safe_edit_message_text(query, "Something went wrong. Try pressing /start to return to the main menu.")
        return ConversationHandler.END

    if query.data == 'other':
        await safe_edit_message_text(query, "✏️ Enter your topic:\n\n💡 *Write a topic that is not in the list*")
        return TOPIC
    else:
        context.user_data['topic'] = query.data
        text = "📚 PREVIOUS LESSON\nEnter the vocabulary and grammar you covered in the previous lesson:\n\n💡 <b>What to write:</b>\n• Simple topics: <i>Past Simple, food vocabulary</i>\n• DO NOT write long descriptions\n• You can skip if this is the first lesson\n\n✅ <b>Example:</b> \"Studied Past Simple tenses\"\n\n💡 <b>Why this is needed:</b> Will help create a logical transition from past to new material"
        reply_markup = get_skip_keyboard()
        await safe_edit_message_text(query, text, reply_markup=reply_markup)
        context.user_data['conversation_state'] = PREVIOUS_LESSON
        return PREVIOUS_LESSON


def exam_keyboard():
    keyboard = [
        [InlineKeyboardButton("🌎 IELTS", callback_data='ielts')],
        [InlineKeyboardButton("🗽 TOEFL", callback_data='toefl')],
        [InlineKeyboardButton("🎓 Cambridge FCE", callback_data='fce')],
        [InlineKeyboardButton("🎓 Cambridge CAE", callback_data='cae')],
        [InlineKeyboardButton("🎓 Cambridge CPE", callback_data='cpe')],
        [InlineKeyboardButton("🇨🇳 HSK 7-9", callback_data='hsk7_9')],
        [InlineKeyboardButton("🇨🇳 YCT", callback_data='yct')],
        [InlineKeyboardButton("🇨🇳 BCT", callback_data='bcpt')],
        [InlineKeyboardButton("🇨🇳 HSKK", callback_data='hskk')],
        [InlineKeyboardButton("🇷🇺 OGE", callback_data='oge')],
        [InlineKeyboardButton("🇷🇺 EGE", callback_data='ege')],
        [InlineKeyboardButton("🇷🇺 VPR", callback_data='vpr')],
        [InlineKeyboardButton("🇷🇺 Olympiads", callback_data='olympiads')],
        [InlineKeyboardButton("🇷🇺 TRKI", callback_data='trki')],
        [InlineKeyboardButton("🌟 Other", callback_data='other_exam')]
    ]
    return InlineKeyboardMarkup(keyboard)


@rate_limit(max_calls=15, time_frame=60)
@debounce(wait=1)
async def exam_callback(update: Update, context):
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return
    query = update.callback_query
    context.user_data['user_id'] = query.from_user.id
    await query.answer()

    current_state = context.user_data.get('conversation_state')
    action = context.user_data.get('action')

    # Check state validity depending on generation type
    valid_states = []
    if action == 'lesson_plan':
        valid_states = [LESSON_EXAM]
    elif action == 'exercises':
        valid_states = [EXERCISE_EXAM, EXERCISE_TYPE]
    elif action == 'games':
        valid_states = [GAME_EXAM, GAME_TYPE]

    if current_state not in valid_states:
        logger.warning(f"Unexpected state in exam_callback: {current_state}, action: {action}")
        await safe_edit_message_text(query, "Something went wrong. Try pressing /start to return to the main menu.")
        return ConversationHandler.END

    context.user_data['exam'] = query.data

    if action == 'lesson_plan':
        await safe_edit_message_text(query, "Select lesson style:", reply_markup=style_keyboard())
        context.user_data['conversation_state'] = LESSON_STYLE
        print(f"State updated to: {LESSON_STYLE}")
        return LESSON_STYLE
    elif action == 'exercises':
        await safe_edit_message_text(query, "Select exercise type:", reply_markup=exercise_type_keyboard())
        context.user_data['conversation_state'] = EXERCISE_TYPE
        print(f"State updated to: {EXERCISE_TYPE}")
        return EXERCISE_TYPE
    elif action == 'games':
        # For games, after selecting exam, go to style selection
        await safe_edit_message_text(query, "Select game style:", reply_markup=style_keyboard())
        context.user_data['conversation_state'] = GAME_STYLE
        print(f"State updated to: {GAME_STYLE}")
        return GAME_STYLE
    else:
        logger.error(f"Unexpected action in exam_callback: {action}")
        await safe_edit_message_text(query, "Something went wrong. Try pressing /start to return to the main menu.")
        return ConversationHandler.END


def style_keyboard():
    keyboard = [
        [InlineKeyboardButton("😐 Serious", callback_data='serious')],
        [InlineKeyboardButton("😄 Humorous", callback_data='humorous')],
        [InlineKeyboardButton("😊 Neutral", callback_data='neutral')]
    ]
    return InlineKeyboardMarkup(keyboard)


@rate_limit(max_calls=15, time_frame=60)
async def style_callback(update: Update, context):
    query = update.callback_query
    context.user_data['user_id'] = query.from_user.id
    await query.answer()

    current_state = context.user_data.get('conversation_state')
    action = context.user_data.get('action')

    # Check state validity depending on generation type
    valid_states = []
    if action == 'lesson_plan':
        valid_states = [LESSON_STYLE]
    elif action == 'exercises':
        valid_states = [EXERCISE_STYLE, EXERCISE_TYPE]
    elif action == 'games':
        valid_states = [GAME_STYLE, GAME_TYPE]

    if current_state not in valid_states:
        logger.warning(f"Unexpected state in style_callback: {current_state}, action: {action}")
        await safe_edit_message_text(query, "Something went wrong. Try pressing /start to return to the main menu.")
        return ConversationHandler.END

    context.user_data['style'] = query.data

    if current_state == EXERCISE_TYPE:
        await safe_edit_message_text(query, "Select exercise difficulty level:",
                                     reply_markup=exercise_difficulty_keyboard())
        context.user_data['conversation_state'] = EXERCISE_DIFFICULTY
        print(f"State updated to: {EXERCISE_DIFFICULTY}")
        return EXERCISE_DIFFICULTY
    elif current_state == GAME_STYLE and action == 'games':
        # For games, after selecting style, go to game type selection
        await safe_edit_message_text(query, "Select game type:", reply_markup=game_type_keyboard())
        context.user_data['conversation_state'] = GAME_TYPE
        print(f"State updated to: {GAME_TYPE}")
        return GAME_TYPE
    elif current_state == LESSON_STYLE and action == 'lesson_plan':
        # For lesson plans, after selecting style, go to topic input
        await safe_edit_message_text(query, "📚 Enter the lesson topic:\n\n💡 <b>What to write:</b>\n• One specific topic\n• DO NOT write long descriptions\n• DO NOT list multiple topics\n\n✅ <b>Good examples:</b> \"Sport\", \"food\", \"Travel\"\n❌ <b>Bad examples:</b> \"Sport, Food\", \"tell about sports\"")
        context.user_data['conversation_state'] = TOPIC
        print(f"State updated to: {TOPIC}")
        return TOPIC
    else:
        await safe_edit_message_text(query, "Enter game duration:")
        context.user_data['conversation_state'] = GAME_DURATION
        print(f"State updated to: {GAME_DURATION}")
        return GAME_DURATION
