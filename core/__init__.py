"""
CORE Module - User-facing command handlers and callbacks
Phase 1: Keyboard Generators
Phase 2: Command Handlers
Phase 3: Navigation Callbacks
"""

# Phase 1: Keyboard Generators
from .keyboards import (
    # Main menu
    main_menu_keyboard,
    get_skip_keyboard,
    
    # Language and level selection
    language_keyboard,
    student_level_keyboard,
    
    # Lesson plan keyboards
    time_keyboard,
    skill_keyboard,
    topic_keyboard,
    exam_keyboard,
    style_keyboard,
    
    # Age and format keyboards
    age_keyboard,
    individual_group_keyboard,
    online_offline_keyboard,
    
    # Exercise keyboards
    exercise_type_keyboard,
    exercise_difficulty_keyboard,
    
    # Game keyboards
    game_type_keyboard,
    
    # Focus keyboards
    lesson_focus_keyboard,
    exercise_focus_keyboard,
    game_focus_keyboard,
)

# Phase 2: Command Handlers
from .commands import (
    start,
    help_command,
    privacy_command,
    terms_command,
    image_guide_command,
    gmenu_command,
    global_cancel,
    start_game_generation,
)

# Phase 3: Navigation Callbacks
from .callbacks import (
    main_menu_callback,
    check_invites_callback,
    get_invite_code_callback,
    enter_invite_code_callback,
    process_referral_code,
    buy_access_callback,
    use_cases_callback,
)

# Phase 4: Complex Generation Handlers
from .complex_handlers import (
    # button_callback,  # TODO: Not yet copied - too complex with missing dependencies
    my_subscription_callback,
    check_limits_callback,
    generate_image,
    buy_tariff_callback,
    upgrade_tariff_callback,
)

__all__ = [
    # Phase 1: Keyboards
    'main_menu_keyboard',
    'get_skip_keyboard',
    'language_keyboard',
    'student_level_keyboard',
    'time_keyboard',
    'skill_keyboard',
    'topic_keyboard',
    'exam_keyboard',
    'style_keyboard',
    'age_keyboard',
    'individual_group_keyboard',
    'online_offline_keyboard',
    'exercise_type_keyboard',
    'exercise_difficulty_keyboard',
    'game_type_keyboard',
    'lesson_focus_keyboard',
    'exercise_focus_keyboard',
    'game_focus_keyboard',
    
    # Phase 2: Commands
    'start',
    'help_command',
    'privacy_command',
    'terms_command',
    'image_guide_command',
    'gmenu_command',
    'global_cancel',
    'start_game_generation',
    
    # Phase 3: Navigation Callbacks
    'main_menu_callback',
    'check_invites_callback',
    'get_invite_code_callback',
    'enter_invite_code_callback',
    'process_referral_code',
    'buy_access_callback',
    'use_cases_callback',
    
    # Phase 4: Complex Generation Handlers
    # 'button_callback',  # TODO: Not yet copied - too complex with missing dependencies
    'my_subscription_callback',
    'check_limits_callback',
    'generate_image',
    'buy_tariff_callback',
    'upgrade_tariff_callback',
]
