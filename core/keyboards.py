"""
CORE Module - Phase 1: Keyboard Generators
All menu keyboard generator functions for inline buttons
"""
from telegram import InlineKeyboardButton, InlineKeyboardMarkup
import calendar


# ===== MAIN MENU KEYBOARDS =====

def main_menu_keyboard():
    keyboard = [
        [InlineKeyboardButton("📝 Lesson Plan", callback_data='lesson_plan')],
        [InlineKeyboardButton("✏️ Create Exercises", callback_data='exercises')],
        [InlineKeyboardButton("🎮 Create Games", callback_data='games')],
        [InlineKeyboardButton("🖼️ Generate Image", callback_data='generate_image')],
        [InlineKeyboardButton("🤔 How else to use AI in lessons", callback_data='use_cases')]
    ]
    return InlineKeyboardMarkup(keyboard)


def get_skip_keyboard():
    keyboard = [[InlineKeyboardButton("⏭️ Skip", callback_data='skip')]]
    return InlineKeyboardMarkup(keyboard)


# ===== LANGUAGE AND LEVEL KEYBOARDS =====

def language_keyboard():
    keyboard = [
        [InlineKeyboardButton("🇬🇧 English", callback_data='english')],
        [InlineKeyboardButton("🇫🇷 French", callback_data='french')],
        [InlineKeyboardButton("🇩🇪 German", callback_data='german')],
        [InlineKeyboardButton("🇪🇸 Spanish", callback_data='spanish')],
        [InlineKeyboardButton("🇮🇹 Italian", callback_data='italian')],
        [InlineKeyboardButton("🇵🇹 Portuguese", callback_data='portuguese')],
        [InlineKeyboardButton("🇹🇷 Turkish", callback_data='turkish')],
        [InlineKeyboardButton("🇨🇳 Chinese", callback_data='chinese')],
        [InlineKeyboardButton("🇯🇵 Japanese", callback_data='japanese')],
        [InlineKeyboardButton("🇰🇷 Korean", callback_data='korean')],
        [InlineKeyboardButton("🇷🇺 Russian", callback_data='russian')],
        [InlineKeyboardButton("🇸🇦 Arabic", callback_data='arabic')]
    ]
    return InlineKeyboardMarkup(keyboard)


def student_level_keyboard(language):
    """
    Returns:
        InlineKeyboardMarkup: Keyboard with corresponding levels
    """
    if language == 'chinese':
        # HSK levels for Chinese language
        keyboard = [
            [InlineKeyboardButton("HSK 1 (Beginner)", callback_data='hsk1')],
            [InlineKeyboardButton("HSK 2 (Elementary)", callback_data='hsk2')],
            [InlineKeyboardButton("HSK 3 (Intermediate)", callback_data='hsk3')],
            [InlineKeyboardButton("HSK 4 (Upper-Intermediate)", callback_data='hsk4')],
            [InlineKeyboardButton("HSK 5 (Advanced)", callback_data='hsk5')],
            [InlineKeyboardButton("HSK 6 (Proficiency)", callback_data='hsk6')],
            [InlineKeyboardButton("⏭️ Skip", callback_data='skip')]
        ]
    elif language == 'japanese':
        # JLPT levels for Japanese language (from simple to complex)
        keyboard = [
            [InlineKeyboardButton("JLPT N5 (Beginner)", callback_data='jlpt_n5')],
            [InlineKeyboardButton("JLPT N4 (Elementary)", callback_data='jlpt_n4')],
            [InlineKeyboardButton("JLPT N3 (Intermediate)", callback_data='jlpt_n3')],
            [InlineKeyboardButton("JLPT N2 (Upper-Intermediate)", callback_data='jlpt_n2')],
            [InlineKeyboardButton("JLPT N1 (Advanced)", callback_data='jlpt_n1')],
            [InlineKeyboardButton("⏭️ Skip", callback_data='skip')]
        ]
    elif language == 'korean':
        # TOPIK levels for Korean language
        keyboard = [
            [InlineKeyboardButton("TOPIK Level 1 (Beginner)", callback_data='topik1')],
            [InlineKeyboardButton("TOPIK Level 2 (Elementary)", callback_data='topik2')],
            [InlineKeyboardButton("TOPIK Level 3 (Intermediate)", callback_data='topik3')],
            [InlineKeyboardButton("TOPIK Level 4 (Upper-Intermediate)", callback_data='topik4')],
            [InlineKeyboardButton("TOPIK Level 5 (Advanced)", callback_data='topik5')],
            [InlineKeyboardButton("TOPIK Level 6 (Proficiency)", callback_data='topik6')],
            [InlineKeyboardButton("⏭️ Skip", callback_data='skip')]
        ]
    else:
        # CEFR levels for European languages (English, French, German, Spanish, Italian, Portuguese, Turkish, Russian, Arabic)
        keyboard = [
            [InlineKeyboardButton("A1 (Beginner)", callback_data='a1')],
            [InlineKeyboardButton("A2 (Elementary)", callback_data='a2')],
            [InlineKeyboardButton("B1 (Intermediate)", callback_data='b1')],
            [InlineKeyboardButton("B2 (Upper-Intermediate)", callback_data='b2')],
            [InlineKeyboardButton("C1 (Advanced)", callback_data='c1')],
            [InlineKeyboardButton("C2 (Proficiency)", callback_data='c2')],
            [InlineKeyboardButton("⏭️ Skip", callback_data='skip')]
        ]

    return InlineKeyboardMarkup(keyboard)


# ===== LESSON PLAN KEYBOARDS =====

def time_keyboard():
    keyboard = []
    # Add time buttons from 10:00 to 19:00 with 1-hour intervals
    for hour in range(10, 20):
        keyboard.append([InlineKeyboardButton(f"{hour}:00", callback_data=f"time_{hour}")])
    return InlineKeyboardMarkup(keyboard)


def skill_keyboard():
    """Language skill selection keyboard"""
    keyboard = [
        [InlineKeyboardButton("🗣️ Speaking", callback_data='speaking')],
        [InlineKeyboardButton("✍️ Writing", callback_data='writing')],
        [InlineKeyboardButton("📖 Reading", callback_data='reading')],
        [InlineKeyboardButton("🎧 Listening", callback_data='listening')]
    ]
    return InlineKeyboardMarkup(keyboard)


def topic_keyboard():
    """Lesson topic selection keyboard"""
    keyboard = [
        [InlineKeyboardButton("🌍 Travel", callback_data='travel')],
        [InlineKeyboardButton("🛍️ Shopping", callback_data='shopping')],
        [InlineKeyboardButton("🍔 Food", callback_data='food')],
        [InlineKeyboardButton("💼 Work", callback_data='work')],
        [InlineKeyboardButton("📚 Study", callback_data='study')],
        [InlineKeyboardButton("🌈 Other", callback_data='other')]
    ]
    return InlineKeyboardMarkup(keyboard)


def exam_keyboard():
    """Exam selection keyboard"""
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


def style_keyboard():
    """Lesson style selection keyboard"""
    keyboard = [
        [InlineKeyboardButton("😐 Serious", callback_data='serious')],
        [InlineKeyboardButton("😄 Humorous", callback_data='humorous')],
        [InlineKeyboardButton("😊 Neutral", callback_data='neutral')]
    ]
    return InlineKeyboardMarkup(keyboard)


# ===== AGE AND FORMAT KEYBOARDS =====

def age_keyboard():
    keyboard = [
        [InlineKeyboardButton("👶 Preschoolers", callback_data='preschool')],
        [InlineKeyboardButton("🧑‍🎓 Teenagers", callback_data='teens')],
        [InlineKeyboardButton("👨‍💼 Adults", callback_data='adults')]
    ]
    return InlineKeyboardMarkup(keyboard)


def individual_group_keyboard():
    keyboard = [
        [InlineKeyboardButton("👤 Individual", callback_data='individual')],
        [InlineKeyboardButton("👥 Group", callback_data='group')]
    ]
    return InlineKeyboardMarkup(keyboard)


def online_offline_keyboard():
    keyboard = [
        [InlineKeyboardButton("🌐 Online", callback_data='online')],
        [InlineKeyboardButton("🏫 Offline", callback_data='offline')]
    ]
    return InlineKeyboardMarkup(keyboard)



# ===== EXERCISE KEYBOARDS =====

def exercise_type_keyboard():
    keyboard = [
        [InlineKeyboardButton("📗 Grammar", callback_data='grammar')],
        [InlineKeyboardButton("📙 Vocabulary", callback_data='vocabulary')],
        [InlineKeyboardButton("📘 Reading", callback_data='reading')],
        [InlineKeyboardButton("🎧 Listening", callback_data='listening')]
    ]
    return InlineKeyboardMarkup(keyboard)


def exercise_difficulty_keyboard():
    keyboard = [
        [InlineKeyboardButton("🟢 Easy", callback_data='easy')],
        [InlineKeyboardButton("🟡 Medium", callback_data='medium')],
        [InlineKeyboardButton("🔴 Hard", callback_data='hard')]
    ]
    return InlineKeyboardMarkup(keyboard)


# ===== GAME KEYBOARDS =====

def game_type_keyboard():
    keyboard = [
        [InlineKeyboardButton("🎭 Role Play", callback_data='role_play')],
        [InlineKeyboardButton("❓ Quiz", callback_data='quiz')],
        [InlineKeyboardButton("🎲 Board Game", callback_data='board_game')],
        [InlineKeyboardButton("🗣️ Language Game", callback_data='language_game')]
    ]
    return InlineKeyboardMarkup(keyboard)


# ===== FOCUS KEYBOARDS =====

def lesson_focus_keyboard():
    keyboard = [
        [InlineKeyboardButton("📚 Grammar", callback_data='grammar_focus')],
        [InlineKeyboardButton("📖 Vocabulary", callback_data='vocabulary_focus')],
        [InlineKeyboardButton("📃 Reading", callback_data='reading_focus')],
        [InlineKeyboardButton("🎧 Listening", callback_data='listening_focus')],
        [InlineKeyboardButton("🗣️ Speaking", callback_data='speaking_focus')],
        [InlineKeyboardButton("✍️ Writing", callback_data='writing_focus')],
        [InlineKeyboardButton("🎓 Exam Preparation", callback_data='exam_focus')],
        [InlineKeyboardButton("🎯 Skill Development", callback_data='skill_focus')]
    ]
    return InlineKeyboardMarkup(keyboard)


def exercise_focus_keyboard():
    keyboard = [
        [InlineKeyboardButton("📚 Grammar Exercises", callback_data='grammar_focus')],
        [InlineKeyboardButton("📖 Vocabulary Exercises", callback_data='vocabulary_focus')],
        [InlineKeyboardButton("📃 Reading Exercises", callback_data='reading_focus')],
        [InlineKeyboardButton("🎧 Listening Exercises", callback_data='listening_focus')],
        [InlineKeyboardButton("🎓 Exam Preparation", callback_data='exam_focus')],
        [InlineKeyboardButton("🎯 Skill Development", callback_data='skill_focus')]
    ]
    return InlineKeyboardMarkup(keyboard)


def game_focus_keyboard():
    keyboard = [
        [InlineKeyboardButton("📚 Grammar Games", callback_data='grammar_focus')],
        [InlineKeyboardButton("📖 Vocabulary Games", callback_data='vocabulary_focus')],
        [InlineKeyboardButton("📃 Reading Games", callback_data='reading_focus')],
        [InlineKeyboardButton("🎧 Listening Games", callback_data='listening_focus')],
        [InlineKeyboardButton("🎓 Exam Preparation", callback_data='exam_focus')],
        [InlineKeyboardButton("🎯 Skill Development", callback_data='skill_focus')]
    ]
    return InlineKeyboardMarkup(keyboard)


def calendar_keyboard(year, month):
    keyboard = []
    # Add buttons with dates for the selected month
    calendar_data = calendar.monthcalendar(year, month)
    for week in calendar_data:
        row = []
        for day in week:
            if day == 0:
                row.append(InlineKeyboardButton(" ", callback_data="ignore"))
            else:
                row.append(InlineKeyboardButton(str(day), callback_data=f"date_{year}-{month:02d}-{day:02d}"))
        keyboard.append(row)

    # Add buttons for switching months
    prev_month = month - 1 if month > 1 else 12
    prev_year = year if month > 1 else year - 1
    next_month = month + 1 if month < 12 else 1
    next_year = year if month < 12 else year + 1
    keyboard.append([
        InlineKeyboardButton("<", callback_data=f"prev_month_{prev_year}-{prev_month:02d}"),
        InlineKeyboardButton(f"{calendar.month_name[month]} {year}", callback_data="ignore"),
        InlineKeyboardButton(">", callback_data=f"next_month_{next_year}-{next_month:02d}")
    ])

    return InlineKeyboardMarkup(keyboard)
