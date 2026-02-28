import logging
import sys
import os
from telegram.ext import (
    ApplicationBuilder, CommandHandler, CallbackQueryHandler, 
    MessageHandler, filters, ConversationHandler
)

# Setup system path to ensure absolute imports work
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from config.settings import BT
from core.commands import start, help_command, privacy_command, terms_command, image_guide_command, gmenu_command, global_cancel
from handlers.utility import button_callback, text_input_handler, exercise_quantity_input, game_duration_input
from core.complex_handlers import (
    generate_image,
    # Generation flow states
    LANGUAGE, AGE, STUDENT_LEVEL, TOPIC, GRAMMAR, VOCABULARY, PREVIOUS_LESSON,
    INDIVIDUAL_GROUP, ONLINE_OFFLINE, EXERCISE_TYPE, EXERCISE_DIFFICULTY,
    EXERCISE_QUANTITY, EXERCISE_FOCUS, GAME_TYPE, GAME_DURATION,
    GAME_FOCUS, LESSON_FOCUS, IMAGE_GENERATION
)
from handlers.admin_access import activate_access_input_handler
from handlers.admin_management import edit_message_callback, save_edited_message
from handlers import (
    admin_prodamus_management_callback,
    admin_find_subscription_callback,
    admin_deactivate_subscription_callback,
    admin_activate_subscription_callback,
    admin_subscription_stats_callback,
    admin_search_by_username_callback,
    admin_search_by_id_callback,
    admin_active_gifts_callback,
    admin_payments_stats_callback,
    admin_search_payment_callback,
    admin_problem_payments_callback,
    admin_test_payment_callback,
    admin_prodamus_stats_callback,
)
from handlers.admin_extras import (
    admin_menu,
    admin_security_stats_callback,
    admin_recent_events_callback,
    admin_unblock_user_callback,
    admin_blocked_users_callback,
    admin_model_stats_callback,
    admin_check_api_keys_callback,
    admin_show_key_status_callback,
    admin_validate_all_keys_callback,
    admin_broadcast_prompt,
    prev_month_selected,
    next_month_selected,
    broadcast_date_selected,
    broadcast_time_selected,
    unblock_user_command,
    give_trial_generations_command,
)
from handlers.payments_and_refunds import (
    admin_refund_management_callback,
    admin_search_for_refund_callback,
    handle_refund_search_input,
    admin_confirm_refund_callback,
    admin_execute_refund_callback,
    admin_refund_stats_callback,
    admin_refund_stats_period_callback,
    admin_refund_history_callback,
)

logger = logging.getLogger(__name__)

# Initialize application
application = ApplicationBuilder().token(BT).build()

def register_handlers(app):
    """Registers all modular handlers with proper ConversationHandlers"""
    
    # --- Generation Flow Conversation ---
    generation_handler = ConversationHandler(
        entry_points=[
            CallbackQueryHandler(button_callback, pattern='^(lesson_plan|exercises|games|generate_image)$')
        ],
        states={
            LANGUAGE: [CallbackQueryHandler(button_callback)],
            AGE: [CallbackQueryHandler(button_callback)],
            STUDENT_LEVEL: [CallbackQueryHandler(button_callback)],
            TOPIC: [MessageHandler(filters.TEXT & ~filters.COMMAND, text_input_handler)],
            PREVIOUS_LESSON: [MessageHandler(filters.TEXT & ~filters.COMMAND, text_input_handler), CallbackQueryHandler(button_callback, pattern='^skip$')],
            GRAMMAR: [MessageHandler(filters.TEXT & ~filters.COMMAND, text_input_handler), CallbackQueryHandler(button_callback, pattern='^skip$')],
            VOCABULARY: [MessageHandler(filters.TEXT & ~filters.COMMAND, text_input_handler), CallbackQueryHandler(button_callback, pattern='^skip$')],
            INDIVIDUAL_GROUP: [CallbackQueryHandler(button_callback)],
            ONLINE_OFFLINE: [CallbackQueryHandler(button_callback)],
            EXERCISE_TYPE: [CallbackQueryHandler(button_callback)],
            EXERCISE_DIFFICULTY: [CallbackQueryHandler(button_callback)],
            EXERCISE_QUANTITY: [MessageHandler(filters.TEXT & ~filters.COMMAND, exercise_quantity_input)],
            EXERCISE_FOCUS: [CallbackQueryHandler(button_callback)],
            GAME_TYPE: [CallbackQueryHandler(button_callback)],
            GAME_DURATION: [MessageHandler(filters.TEXT & ~filters.COMMAND, game_duration_input)],
            GAME_FOCUS: [CallbackQueryHandler(button_callback)],
            LESSON_FOCUS: [CallbackQueryHandler(button_callback)],
            IMAGE_GENERATION: [MessageHandler(filters.TEXT & ~filters.COMMAND, generate_image)],
        },
        fallbacks=[
            CommandHandler('cancel', global_cancel),
            CommandHandler('start', start),
            CallbackQueryHandler(button_callback, pattern='^main_menu$')
        ],
        allow_reentry=True,
        name="generation_flow",
        persistent=False
    )
    
    # --- Admin Edit Message Conversation ---
    edit_message_conv = ConversationHandler(
        entry_points=[CallbackQueryHandler(edit_message_callback, pattern='^edit_message_')],
        states={
            'WAITING_EDITED_MESSAGE': [MessageHandler(filters.TEXT & ~filters.COMMAND, save_edited_message)]
        },
        fallbacks=[CallbackQueryHandler(button_callback, pattern='^admin_edit_messages$')],
        name="admin_edit_flow"
    )

    # Command handlers
    app.add_handler(CommandHandler('start', start))
    app.add_handler(CommandHandler('help', help_command))
    app.add_handler(CommandHandler('privacy', privacy_command))
    app.add_handler(CommandHandler('terms', terms_command))
    app.add_handler(CommandHandler('image_guide', image_guide_command))
    app.add_handler(CommandHandler('gmenu', gmenu_command))
    app.add_handler(CommandHandler('cancel', global_cancel))
    
    # Add Conversations
    app.add_handler(generation_handler)
    app.add_handler(edit_message_conv)

    # Admin Prodamus and payments related handlers (callbacks)
    app.add_handler(CallbackQueryHandler(admin_prodamus_management_callback, pattern='^admin_telegram_payments$'))
    app.add_handler(CallbackQueryHandler(admin_find_subscription_callback, pattern='^admin_find_subscription$'))
    app.add_handler(CallbackQueryHandler(admin_deactivate_subscription_callback, pattern='^admin_deactivate_subscription$'))
    app.add_handler(CallbackQueryHandler(admin_activate_subscription_callback, pattern='^admin_activate_subscription$'))
    app.add_handler(CallbackQueryHandler(admin_subscription_stats_callback, pattern='^admin_subscription_stats$'))
    app.add_handler(CallbackQueryHandler(admin_search_by_username_callback, pattern='^admin_search_by_username$'))
    app.add_handler(CallbackQueryHandler(admin_search_by_id_callback, pattern='^admin_search_by_id$'))
    app.add_handler(CallbackQueryHandler(admin_active_gifts_callback, pattern='^admin_active_gifts$'))
    app.add_handler(CallbackQueryHandler(admin_payments_stats_callback, pattern='^admin_payments_stats$'))
    app.add_handler(CallbackQueryHandler(admin_search_payment_callback, pattern='^admin_search_payment$'))
    app.add_handler(CallbackQueryHandler(admin_problem_payments_callback, pattern='^admin_problem_payments$'))
    app.add_handler(CallbackQueryHandler(admin_test_payment_callback, pattern='^admin_test_payment$'))
    app.add_handler(CallbackQueryHandler(admin_prodamus_stats_callback, pattern='^admin_prodamus_stats$'))

    # Newly wired Admin extra handlers
    app.add_handler(CallbackQueryHandler(admin_menu, pattern='^admin_menu$'))
    app.add_handler(CallbackQueryHandler(admin_security_stats_callback, pattern='^admin_security_stats$'))
    app.add_handler(CallbackQueryHandler(admin_recent_events_callback, pattern='^admin_recent_events$'))
    app.add_handler(CallbackQueryHandler(admin_unblock_user_callback, pattern='^admin_unblock_user$'))
    app.add_handler(CallbackQueryHandler(admin_blocked_users_callback, pattern='^admin_blocked_users$'))
    app.add_handler(CallbackQueryHandler(admin_model_stats_callback, pattern='^admin_model_stats$'))
    app.add_handler(CallbackQueryHandler(admin_check_api_keys_callback, pattern='^admin_check_api_keys$'))
    app.add_handler(CallbackQueryHandler(admin_show_key_status_callback, pattern='^admin_show_key_status$'))
    app.add_handler(CallbackQueryHandler(admin_validate_all_keys_callback, pattern='^admin_validate_all_keys$'))
    app.add_handler(CallbackQueryHandler(admin_broadcast_prompt, pattern='^admin_broadcast$'))
    app.add_handler(CallbackQueryHandler(prev_month_selected, pattern='^prev_month_'))
    app.add_handler(CallbackQueryHandler(next_month_selected, pattern='^next_month_'))
    app.add_handler(CallbackQueryHandler(broadcast_date_selected, pattern='^date_\\d{4}-\\d{2}-\\d{2}$'))
    app.add_handler(CallbackQueryHandler(broadcast_time_selected, pattern='^time_\\d+$'))

    # Refund management handlers
    app.add_handler(CallbackQueryHandler(admin_refund_management_callback, pattern='^admin_refund_management$'))
    app.add_handler(CallbackQueryHandler(admin_search_for_refund_callback, pattern='^admin_search_for_refund$'))
    app.add_handler(CallbackQueryHandler(admin_confirm_refund_callback, pattern='^admin_confirm_refund$'))
    app.add_handler(CallbackQueryHandler(admin_execute_refund_callback, pattern='^admin_execute_refund$'))
    app.add_handler(CallbackQueryHandler(admin_refund_stats_callback, pattern='^admin_refund_stats$'))
    app.add_handler(CallbackQueryHandler(admin_refund_stats_period_callback, pattern='^admin_refund_stats_period$'))
    app.add_handler(CallbackQueryHandler(admin_refund_history_callback, pattern='^admin_refund_history$'))

    # General Callback handler for non-conversation buttons
    app.add_handler(CallbackQueryHandler(button_callback))

    # Message handlers for admin inputs outside conversations
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, activate_access_input_handler))

    # Admin commands
    app.add_handler(CommandHandler('unblock_user', unblock_user_command))
    app.add_handler(CommandHandler('give_trial_generations', give_trial_generations_command))

    logger.info("Modular handlers registered successfully with ConversationHandlers")

# Register handlers immediately
register_handlers(application)

logger.info("Bot application initialized in MODULAR mode")
