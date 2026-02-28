# ===== UTILITY & ROUTER HANDLERS MODULE =====

def set_state(context, new_state, origin="unknown"):
    old_state = context.user_data.get('conversation_state')
    try:
        context.user_data['conversation_state'] = new_state
        import logging
        logger = logging.getLogger(__name__)
        logger.info(f"[STATE_TRACE] {origin}: {old_state} -> {new_state} | keys={list(context.user_data.keys())}")
    except Exception:
        context.user_data['conversation_state'] = new_state
    return new_state
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.constants import ChatType
from telegram.ext import ContextTypes, ConversationHandler
from utils.decorators import admin_only, debounce
from utils.decorators_extra import (
    advanced_security_check,
    enhanced_rate_limit,
    security_audit_log,
    limit_message_length
)
from utils.helpers import (
    validate_callback_data,
    safe_edit_message_text,
    get_remaining_limits,
    get_or_create_user,
    is_fully_subscribed,
    check_both_subscriptions,
    send_message_safe,
)
from core.commands import start
from core.keyboards import (
    language_keyboard, age_keyboard, student_level_keyboard,
    individual_group_keyboard, online_offline_keyboard,
    exercise_difficulty_keyboard, exercise_focus_keyboard, game_focus_keyboard,
    lesson_focus_keyboard, game_type_keyboard, exam_keyboard, skill_keyboard
)
from core.complex_handlers import student_level_callback
# Import conversation state constants
from core.complex_handlers import (
    AGE, LANGUAGE, STUDENT_LEVEL, INDIVIDUAL_GROUP, ONLINE_OFFLINE,
    TOPIC, PREVIOUS_LESSON, GRAMMAR, VOCABULARY, LESSON_FOCUS, EXERCISE_FOCUS,
    EXERCISE_DIFFICULTY, EXERCISE_QUANTITY, GAME_DURATION, GAME_FOCUS,
    IMAGE_GENERATION, EXERCISE_TYPE, GAME_TYPE, EXAM, SKILL
)
# Import keyboard functions
from core.keyboards import main_menu_keyboard, get_skip_keyboard
from utils.helpers import admin_menu_keyboard
# Import additional handlers
from handlers.join_and_invites import send_protected_images
from config.settings import REQUIRED_INVITES, CHANNEL_ID, CHANNEL_ID_2
# Import admin callback handlers
from handlers.admin_stats import (
    admin_stats_callback,
    admin_hourly_report_callback,
    admin_payment_stats_callback,
    admin_daily_report_callback
)
from handlers.admin_management import (
    admin_subscription_management_callback,
    admin_edit_messages_callback,
    admin_menu_callback,
    admin_telegram_payments_callback,
    delete_message_callback,
    confirm_delete_message_callback,
    edit_message_callback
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
    broadcast_time_selected
)
from handlers.payments_and_refunds import (
    admin_refund_management_callback,
    admin_search_for_refund_callback,
    admin_confirm_refund_callback,
    admin_execute_refund_callback,
    admin_refund_stats_callback,
    admin_refund_stats_period_callback,
    admin_refund_history_callback
)
from handlers.admin_search import (
    admin_search_by_username_callback,
    admin_search_by_id_callback,
    admin_active_gifts_callback,
    admin_search_payment_callback,
    admin_problem_payments_callback,
    admin_test_payment_callback
)
from handlers.join_and_invites import (
    enter_invite_code
)
from models import Session, User, Invite, ReferralBonus
from datetime import datetime, timedelta, timezone
from utils import rate_limit
import logging

logger = logging.getLogger(__name__)

# Main router callback - handles all button/callback queries
# This function routes different callback_data to appropriate handlers
@advanced_security_check(max_burst=5, max_sustained=30, check_patterns=True)
@enhanced_rate_limit(max_calls=5, time_frame=60, strict_mode=False)
@security_audit_log("BUTTON_CALLBACK", include_content=True)
@debounce(wait=1)
async def button_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    # Only handle callback queries, not text messages
    if not update.callback_query:
        return
    query = update.callback_query
    if query.message.chat.type != ChatType.PRIVATE:
        return
    
    context.user_data['user_id'] = query.from_user.id
    
    try:
        await query.answer()
    except Exception as e:
        logger.debug(f"Failed to answer callback query: {e}")

    if not validate_callback_data(query.data, query.from_user.id):
        logger.warning(f"Received invalid callback data: {query.data}")
        await safe_edit_message_text(query, "Invalid action.")
        return ConversationHandler.END

    try:
        print(f"Callback data received: {query.data}")

        # Check callback relevance for current state
        current_state = context.user_data.get('conversation_state')

        # Ignore outdated callbacks for age selection
        if query.data in ['preschool', 'teens', 'adults'] and current_state != AGE:
            await query.answer("This choice is no longer relevant. Continue with the current stage.")
            print(f"Ignored outdated age callback: {query.data} (current state: {current_state})")
            return current_state

        # Ignore outdated callbacks for level selection
        if query.data in ['a1', 'a2', 'b1', 'b2', 'c1', 'c2', 'hsk1', 'hsk2', 'hsk3', 'hsk4', 'hsk5', 'hsk6',
                          'jlpt_n5', 'jlpt_n4', 'jlpt_n3', 'jlpt_n2', 'jlpt_n1',
                          'topik1', 'topik2', 'topik3', 'topik4', 'topik5', 'topik6'] and current_state != STUDENT_LEVEL:
            await query.answer("This choice is no longer relevant. Continue with the current stage.")
            print(f"Ignored outdated level callback: {query.data} (current state: {current_state})")
            return current_state

        # Ignore outdated callbacks for format selection
        if query.data in ['individual', 'group'] and current_state != INDIVIDUAL_GROUP:
            await query.answer("This choice is no longer relevant. Continue with the current stage.")
            print(f"Ignored outdated format callback: {query.data} (current state: {current_state})")
            return current_state

        # Ignore outdated callbacks for online/offline selection
        if query.data in ['online', 'offline'] and current_state != ONLINE_OFFLINE:
            await query.answer("This choice is no longer relevant. Continue with the current stage.")
            print(f"Ignored outdated online/offline callback: {query.data} (current state: {current_state})")
            return current_state
        
        # Ignore outdated callbacks for exercise focus selection
        if query.data in ['grammar_focus', 'vocabulary_focus', 'reading_focus', 'listening_focus', 'exam_focus', 'skill_focus'] and current_state not in [LESSON_FOCUS, EXERCISE_FOCUS, GAME_FOCUS]:
            await query.answer("This choice is no longer relevant. Continue with the current stage.")
            print(f"Ignored outdated focus callback: {query.data} (current state: {current_state})")
            return current_state
        
        # Ignore outdated callbacks for exercise difficulty selection
        if query.data in ['easy', 'medium', 'hard'] and current_state != EXERCISE_DIFFICULTY:
            await query.answer("This choice is no longer relevant. Continue with the current stage.")
            print(f"Ignored outdated difficulty callback: {query.data} (current state: {current_state})")
            return current_state
        
        # Ignore outdated callbacks for game type selection
        if query.data in ['role_play', 'quiz', 'board_game', 'language_game'] and current_state != GAME_TYPE:
            await query.answer("This choice is no longer relevant. Continue with the current stage.")
            print(f"Ignored outdated game type callback: {query.data} (current state: {current_state})")
            return current_state

        if query.data == 'generate_image':
            message = (
                "🎨 <b>AI Image Generation</b>\n\n"
                "📝 <b>How to write a good prompt:</b>\n"
                "• Describe the <b>object</b>: what should be in the image\n"
                "• Specify the <b>style</b>: realistic, art, cartoon, watercolor\n"
                "• Add <b>details</b>: lighting, colors, mood\n"
                "• Specify the <b>composition</b>: close-up, wide shot\n\n"
                "💡 <b>Good prompt examples:</b>\n"
                "• <i>Cat in a spacesuit helmet, realistic style, bright colors</i>\n"
                "• <i>Ancient castle at sunset, watercolor painting</i>\n"
                "• <i>Futuristic city, neon lights, cyberpunk style</i>\n\n"
                "✍️ <b>Enter your image description:</b>"
            )
            
            # Add button with generation guide
            keyboard = [
                [InlineKeyboardButton("📚 Detailed Generation Guide", callback_data='image_guide')],
                [InlineKeyboardButton("🏠 Main Menu", callback_data='main_menu')]
            ]
            reply_markup = InlineKeyboardMarkup(keyboard)
            
            await safe_edit_message_text(query, message, parse_mode='HTML', reply_markup=reply_markup)
            context.user_data['conversation_state'] = IMAGE_GENERATION
            print(f"State updated to: {IMAGE_GENERATION}")
            return IMAGE_GENERATION
        elif query.data in ['lesson_plan', 'exercises', 'games']:
            context.user_data['action'] = query.data
            message = await safe_edit_message_text(query, "Select language:", reply_markup=language_keyboard())
            if message:
                context.user_data['last_bot_message_id'] = message.message_id
            context.user_data['conversation_state'] = LANGUAGE
            print(f"State updated to: {LANGUAGE}")
            return LANGUAGE
        elif query.data in ['english', 'french', 'german', 'spanish', 'italian', 'portuguese', 'turkish', 'chinese', 'japanese', 'korean', 'russian', 'arabic']:
            context.user_data['language'] = query.data

            # Check action type to determine next step
            action = context.user_data.get('action')
            if action in ['lesson_plan', 'exercises', 'games']:
                # For all generation types, proceed to age selection
                message = await safe_edit_message_text(query, "Select student age:", reply_markup=age_keyboard())
                if message:
                    context.user_data['last_bot_message_id'] = message.message_id
                return set_state(context, AGE, origin="button:skip_VOCABULARY->AGE")
            else:
                # Fallback for compatibility
                await safe_edit_message_text(query, "📚 Enter topic:\n\n💡 <b>What to write:</b>\n• One specific topic\n• DO NOT write long descriptions\n• DO NOT list multiple topics\n\n✅ <b>Good examples:</b> \"Sport\", \"Food\", \"Travel\"\n❌ <b>Bad examples:</b> \"Sport, Food\", \"tell about sport\"")
                return set_state(context, TOPIC, origin="button:online_offline(first)->TOPIC")
        elif query.data in ['preschool', 'teens', 'adults']:
            context.user_data['age'] = query.data
            # Proceed to student level selection for all generation types
            language = context.user_data.get('language', 'english')
            message = await safe_edit_message_text(query, "Select student level:", reply_markup=student_level_keyboard(language))
            if message:
                context.user_data['last_bot_message_id'] = message.message_id
            context.user_data['conversation_state'] = STUDENT_LEVEL
            print(f"State updated to: {STUDENT_LEVEL}")
            return STUDENT_LEVEL
        # Handle lesson focus selections for LESSON_FOCUS state only
        elif current_state == LESSON_FOCUS and query.data in ['grammar_focus', 'vocabulary_focus', 'reading_focus', 'listening_focus', 'speaking_focus',
                            'writing_focus']:
            context.user_data['lesson_focus'] = query.data
            await safe_edit_message_text(query, "Select lesson format:", reply_markup=individual_group_keyboard())
            return set_state(context, INDIVIDUAL_GROUP, origin="button:lesson_focus->INDIVIDUAL_GROUP")
        elif current_state == LESSON_FOCUS and query.data == 'exam_focus':
            await safe_edit_message_text(query, "🎓 Select exam:", reply_markup=exam_keyboard())
            context.user_data['conversation_state'] = EXAM
            print(f"State updated to: {EXAM}")
            return EXAM
        elif current_state == LESSON_FOCUS and query.data == 'skill_focus':
            await safe_edit_message_text(query, "🎯 Select skill:", reply_markup=skill_keyboard())
            context.user_data['conversation_state'] = SKILL
            print(f"State updated to: {SKILL}")
            return SKILL
        elif query.data in ['individual', 'group']:
            context.user_data['individual_group'] = query.data
            action = context.user_data.get('action')
            if action == 'games':
                message = await safe_edit_message_text(query, "Select game format:", reply_markup=online_offline_keyboard())
            else:
                message = await safe_edit_message_text(query, "Select lesson format:", reply_markup=online_offline_keyboard())
            if message:
                context.user_data['last_bot_message_id'] = message.message_id
            return set_state(context, ONLINE_OFFLINE, origin="button:individual_group->ONLINE_OFFLINE")
        elif query.data in ['online', 'offline']:
            context.user_data['online_offline'] = query.data
            action = context.user_data.get('action')
            if action == 'lesson_plan':
                # If topic is not collected yet, this is the first pass – ask for topic
                if 'topic' not in context.user_data:
                    message = await safe_edit_message_text(
                        query,
                        "📚 Enter lesson topic:\n\n💡 <b>What to write:</b>\n• One specific topic\n• DO NOT write long descriptions\n• DO NOT list multiple topics\n\n✅ <b>Good examples:</b> \"Sport\", \"Food\", \"Travel\"\n❌ <b>Bad examples:</b> \"Sport, Food\", \"tell about sport\""
                    )
                    if message:
                        context.user_data['last_bot_message_id'] = message.message_id
                    return set_state(context, TOPIC, origin="online_offline:first_lesson_plan")
                else:
                    # All details are collected, start generation like in 0898.py
                    try:
                        required_fields = ['language', 'age', 'student_level', 'topic', 'previous_lesson', 'grammar', 'vocabulary', 'individual_group', 'online_offline']
                        missing = [f for f in required_fields if not context.user_data.get(f)]
                        logger.info(f"[ONLINE_OFFLINE_DIAG] Second online/offline | missing={missing}")
                        if missing:
                            # Route user to the first missing state to avoid loop
                            next_map = {
                                'topic': TOPIC,
                                'previous_lesson': PREVIOUS_LESSON,
                                'grammar': GRAMMAR,
                                'vocabulary': VOCABULARY,
                                'individual_group': INDIVIDUAL_GROUP,
                            }
                            first_missing = missing[0]
                            target_state = next_map.get(first_missing, TOPIC)
                            await safe_edit_message_text(query, f"Please provide: {first_missing.replace('_',' ')}")
                            return set_state(context, target_state, origin="online_offline:missing_redirect")
                        # Show status and start generation
                        logger.info(f"[GEN_START] Editing msg {query.message.message_id} to status")
                        await safe_edit_message_text(query, "✨ Crafting wonderful lesson plan...")
                        logger.info(f"[GEN_START] Calling generation with status_msg={query.message.message_id}")
                        from utils.helpers import generate_lesson_plan_with_timeout_handling
                        await generate_lesson_plan_with_timeout_handling(context.user_data, context.bot, update.effective_chat.id, query, query.message)
                        context.user_data.clear()
                        return ConversationHandler.END
                    except Exception as e:
                        logger.error(f"[ONLINE_OFFLINE_DIAG] Error starting lesson plan generation: {e}")
                        await query.message.reply_text("An error occurred while generating the lesson plan. Please try again.")
                        return ConversationHandler.END
            elif action == 'games':
                # For games, proceed to game type selection (like in 0898.py)
                try:
                    message = await safe_edit_message_text(query, "Select game type:", reply_markup=game_type_keyboard())
                    if message:
                        context.user_data['last_bot_message_id'] = message.message_id
                    return set_state(context, GAME_TYPE, origin="online_offline->GAME_TYPE")
                except Exception as e:
                    logger.error(f"Error transitioning to game type selection: {e}")
                    await query.message.reply_text("❌ Something went wrong\n\n🔄 Try:\n• Press /start to return to menu\n• Check internet connection\n• Try again in a minute")
                    return ConversationHandler.END
        # Handle exercise type selection (EXERCISE_FOCUS state)
        elif current_state == EXERCISE_FOCUS and query.data in ['grammar', 'vocabulary', 'reading', 'listening']:
            context.user_data['exercise_type'] = query.data
            await safe_edit_message_text(query, "Select exercise difficulty level:",
                                         reply_markup=exercise_difficulty_keyboard())
            return set_state(context, EXERCISE_DIFFICULTY, origin="button:exercise_type->EXERCISE_DIFFICULTY")
        # Handle exercise focus selection (EXERCISE_FOCUS state) - from exercise_focus_keyboard()
        elif current_state == EXERCISE_FOCUS and query.data in ['grammar_focus', 'vocabulary_focus', 'reading_focus', 'listening_focus']:
            context.user_data['exercise_type'] = query.data.replace('_focus', '')
            await safe_edit_message_text(query, "Select exercise difficulty level:",
                                         reply_markup=exercise_difficulty_keyboard())
            return set_state(context, EXERCISE_DIFFICULTY, origin="button:exercise_focus->EXERCISE_DIFFICULTY")
        # Handle exam focus for exercises (EXERCISE_FOCUS state)
        elif current_state == EXERCISE_FOCUS and query.data == 'exam_focus':
            await safe_edit_message_text(query, "Select exam:", reply_markup=exam_keyboard())
            return set_state(context, EXAM, origin="button:exercise_exam_focus->EXAM")
        # Handle skill focus for exercises (EXERCISE_FOCUS state)
        elif current_state == EXERCISE_FOCUS and query.data == 'skill_focus':
            await safe_edit_message_text(query, "Select skill:", reply_markup=skill_keyboard())
            return set_state(context, SKILL, origin="button:exercise_skill_focus->SKILL")
        elif query.data in ['easy', 'medium', 'hard'] and current_state == EXERCISE_DIFFICULTY:
            context.user_data['exercise_difficulty'] = query.data
            message = await safe_edit_message_text(query, "Enter number of exercises (1 to 5):")
            if message:
                context.user_data['last_bot_message_id'] = message.message_id
            else:
                # Fallback: send new message if editing failed
                await query.message.reply_text("Enter number of exercises (1 to 5):")
            return set_state(context, EXERCISE_QUANTITY, origin="button:difficulty->EXERCISE_QUANTITY")
        # Handle game focus selections (GAME_FOCUS state) - from game_focus_keyboard()
        elif current_state == GAME_FOCUS and query.data in ['grammar_focus', 'vocabulary_focus', 'reading_focus', 'listening_focus']:
            # Map game focus to game type (from 0898.py)
            focus_to_type_mapping = {
                'grammar_focus': 'role_play',  # Grammar games -> role-playing games
                'vocabulary_focus': 'language_game',  # Lexical games -> language games
                'reading_focus': 'quiz',  # Reading games -> quizzes
                'listening_focus': 'board_game'  # Listening games -> board games
            }
            context.user_data['game_type'] = focus_to_type_mapping.get(query.data)
            await safe_edit_message_text(query, "Enter game duration in minutes (from 5 to 30):")
            return set_state(context, GAME_DURATION, origin="button:game_focus->GAME_DURATION")
        # Handle exam focus for games (GAME_FOCUS state)
        elif current_state == GAME_FOCUS and query.data == 'exam_focus':
            await safe_edit_message_text(query, "Select exam:", reply_markup=exam_keyboard())
            return set_state(context, EXAM, origin="button:game_exam_focus->EXAM")
        # Handle skill focus for games (GAME_FOCUS state)
        elif current_state == GAME_FOCUS and query.data == 'skill_focus':
            await safe_edit_message_text(query, "Select skill:", reply_markup=skill_keyboard())
            return set_state(context, SKILL, origin="button:game_skill_focus->SKILL")
        # Handle game type selection (GAME_TYPE state) - from game_type_keyboard()
        elif current_state == GAME_TYPE and query.data in ['role_play', 'quiz', 'board_game', 'language_game']:
            context.user_data['game_type'] = query.data
            await safe_edit_message_text(query, "Enter game duration in minutes (from 5 to 30):")
            return set_state(context, GAME_DURATION, origin="button:game_type->GAME_DURATION")
        elif query.data in ['a1', 'a2', 'b1', 'b2', 'c1', 'c2', 'hsk1', 'hsk2', 'hsk3', 'hsk4', 'hsk5', 'hsk6',
                            'jlpt_n5', 'jlpt_n4', 'jlpt_n3', 'jlpt_n2', 'jlpt_n1',
                            'topik1', 'topik2', 'topik3', 'topik4', 'topik5', 'topik6']:
            # Process student level selection
            await student_level_callback(update, context)
            return context.user_data.get('conversation_state', ConversationHandler.END)
        elif query.data == 'image_guide':
            # Show detailed image generation guide
            guide_text = """🎨 **DETAILED IMAGE GENERATION GUIDE**

🎯 **HOW TO WRITE PROMPTS:**

**✅ GOOD PROMPTS:**
• `a beautiful cat with green eyes sitting on a windowsill`
• `watercolor painting of mountains at sunset`
• `portrait of a smiling teacher in a classroom`
• `colorful illustration of children playing in a park`
• `modern office with computers and plants`

**❌ AVOID:**
• Too complex descriptions (more than 100 words)
• Multiple characters in one scene
• Very specific brands or logos
• Abstract concepts without visual description

🎨 **STYLES AND TECHNIQUES:**
• `watercolor style` - watercolor style
• `digital art` - digital art  
• `cartoon style` - cartoon style
• `realistic photo` - realistic photo
• `sketch drawing` - sketch drawing
• `vintage poster` - vintage poster

🌈 **COLORS AND LIGHTING:**
• `bright colors` - bright colors
• `soft pastel colors` - soft pastel colors
• `golden hour lighting` - golden hour lighting
• `dramatic shadows` - dramatic shadows
• `natural daylight` - natural daylight

📚 **FOR EDUCATIONAL MATERIALS:**
• `educational diagram of...` - educational diagram
• `simple illustration for kids` - simple illustration for kids
• `textbook style drawing` - textbook style drawing
• `infographic about...` - infographic about...
• `classroom poster design` - classroom poster design

🎭 **COMPOSITION:**
• `close-up` - close-up
• `wide shot` - wide shot
• `bird's eye view` - bird's eye view
• `side view` - side view
• `centered composition` - centered composition

💡 **TIPS:**
1. **Be specific** - instead of "beautiful" use "elegant", "graceful"
2. **Describe details** - textures, materials, emotions
3. **Specify style** - this greatly affects the result
4. **Use commas** to separate elements
5. **Start with the main object**, then add details

⚡ **QUICK FORMULAS:**
• `[object] + [style] + [lighting] + [colors]`
• `[action] + [place] + [mood] + [technique]`

🔥 **EXAMPLES FOR LESSONS:**
• `friendly robot teacher explaining math, cartoon style`
• `ancient Egyptian pyramid with hieroglyphs, educational illustration`
• `DNA double helix structure, scientific diagram style`
• `solar system with planets, colorful space art`
• `world map with country flags, textbook illustration`

❗ **REMEMBER:**
• Every word matters - they affect the result
• Experiment with different styles
• Simple prompts often work better than complex ones
• Generation takes 10-30 seconds

🎨 Happy image generation!"""

            # Create button to return to generation
            keyboard = [
                [InlineKeyboardButton("🔙 Back to Generation", callback_data='generate_image')],
                [InlineKeyboardButton("🏠 Main Menu", callback_data='main_menu')]
            ]
            reply_markup = InlineKeyboardMarkup(keyboard)
            
            await safe_edit_message_text(query, guide_text, parse_mode='Markdown', reply_markup=reply_markup)
            return context.user_data.get('conversation_state', ConversationHandler.END)
        elif query.data == 'skip':
            current_state = context.user_data.get('conversation_state')
            print(f"Current state: {current_state}")
            if current_state == GRAMMAR:
                context.user_data['grammar'] = "Not specified"
                await safe_edit_message_text(query, "🆕 <b>CURRENT LESSON</b>\nEnter new vocabulary for this lesson:\n\n💡 <b>What to write:</b>\n• Simple topic words: <i>food vocabulary, travel words</i>\n• DO NOT write full sentences\n• DO NOT write translations\n\n✅ <i>Examples: family members, daily routine, shopping</i>", reply_markup=get_skip_keyboard())
                context.user_data['conversation_state'] = VOCABULARY
                print(f"State updated to: {VOCABULARY}")
                return VOCABULARY
            elif current_state == VOCABULARY:
                context.user_data['vocabulary'] = "Not specified"
                action = context.user_data.get('action')
                if action == 'lesson_plan':
                    # Avoid re-asking already provided choices
                    if context.user_data.get('individual_group'):
                        if context.user_data.get('online_offline'):
                            # All set — start generation directly
                            try:
                                from utils.helpers import generate_lesson_plan_with_timeout_handling
                                await generate_lesson_plan_with_timeout_handling(context.user_data, context.bot, query.message.chat.id, query, query.message)
                                context.user_data.clear()
                                return ConversationHandler.END
                            except Exception as e:
                                logger.error(f"[STATE_DIAG] Error starting generation after skip at VOCABULARY: {e}")
                                await safe_edit_message_text(query, "An error occurred while generating the lesson plan. Please try again.")
                                return ConversationHandler.END
                        else:
                            # All set — start generation directly
                            try:
                                from utils.helpers import generate_lesson_plan_with_timeout_handling
                                await generate_lesson_plan_with_timeout_handling(context.user_data, context.bot, query.message.chat.id, query, query.message)
                                context.user_data.clear()
                                return ConversationHandler.END
                            except Exception as e:
                                logger.error(f"[STATE_DIAG] Error starting generation after skip at VOCABULARY: {e}")
                                await safe_edit_message_text(query, "An error occurred while generating the lesson plan. Please try again.")
                                return ConversationHandler.END
                    else:
                        await safe_edit_message_text(query, "Select connection mode:", reply_markup=online_offline_keyboard())
                        context.user_data['conversation_state'] = ONLINE_OFFLINE
                        logger.info("[STATE_DIAG] Skip at VOCABULARY -> ONLINE_OFFLINE (lesson_plan, individual_group already set)")
                        return ONLINE_OFFLINE
                elif action == 'exercises':
                    await safe_edit_message_text(query, "Select exercise focus:", reply_markup=exercise_focus_keyboard())
                    context.user_data['conversation_state'] = EXERCISE_FOCUS
                    logger.info("[STATE_DIAG] Skip at VOCABULARY -> EXERCISE_FOCUS (exercises)")
                    return EXERCISE_FOCUS
                    # Ask individual/group only if missing
                    await safe_edit_message_text(query, "Select lesson format:", reply_markup=individual_group_keyboard())
                    context.user_data['conversation_state'] = INDIVIDUAL_GROUP
                    logger.info("[STATE_DIAG] Skip at VOCABULARY -> INDIVIDUAL_GROUP (lesson_plan)")
                    return INDIVIDUAL_GROUP
            elif current_state == PREVIOUS_LESSON:
                context.user_data['previous_lesson'] = "Not specified"
                await safe_edit_message_text(query, "🆕 CURRENT LESSON\n 📝 Enter grammar:\n\n💡 <b>What to write:</b>\n• One grammar topic: <i>Present Perfect, Past Simple</i>\n• DO NOT write long explanations\n• DO NOT write multiple topics at once\n\n✅ <i>Examples: modal verbs, conditional sentences</i>", reply_markup=get_skip_keyboard())
                context.user_data['conversation_state'] = GRAMMAR
                print(f"State updated to: {GRAMMAR}")
                return GRAMMAR
            elif current_state == STUDENT_LEVEL:
                # Skip student level selection
                context.user_data['student_level'] = "Not specified"
                action = context.user_data.get('action')
                if action == 'lesson_plan':
                    await safe_edit_message_text(query, "Select lesson focus:", reply_markup=lesson_focus_keyboard())
                    context.user_data['conversation_state'] = LESSON_FOCUS
                    print(f"State updated to: {LESSON_FOCUS}")
                    return LESSON_FOCUS
                elif action == 'exercises':
                    await safe_edit_message_text(query, "📝 Enter exercise topic:\n\n💡 <b>What to write:</b>\n• One specific topic\n• DO NOT write long descriptions\n• DO NOT list multiple topics\n\n✅ <b>Good examples:</b> \"Present Simple\", \"Animals\", \"Shopping\"\n❌ <b>Bad examples:</b> \"Animals, Legal contracts\", \"children's toys and taxes\"\n💡 Do not mix different difficulty levels and styles")
                    context.user_data['conversation_state'] = TOPIC
                    print(f"State updated to: {TOPIC}")
                    return TOPIC
                elif action == 'games':
                    await safe_edit_message_text(query, "🎮 Enter game topic:\n\n💡 <b>What to write:</b>\n• One specific topic\n• DO NOT write long descriptions\n• DO NOT list multiple topics\n\n✅ <b>Good examples:</b> \"Animals\", \"Colors\", \"Weather\"\n❌ <b>Bad examples:</b> \"Animals, Colors\", \"studying animals\"")
                    context.user_data['conversation_state'] = TOPIC
                    print(f"State updated to: {TOPIC}")
                    return TOPIC
            else:
                await safe_edit_message_text(query, "Skip is not available at this stage.")
                print("Skip not allowed at this stage.")
                return current_state
        elif query.data == 'exercise_focus':
            await safe_edit_message_text(query, "Select exercise focus:", reply_markup=exercise_focus_keyboard())
            context.user_data['conversation_state'] = EXERCISE_FOCUS
            print(f"State updated to: {EXERCISE_FOCUS}")
            return EXERCISE_FOCUS
        elif query.data == 'game_focus':
            await safe_edit_message_text(query, "Select game focus:", reply_markup=game_focus_keyboard())
            context.user_data['conversation_state'] = GAME_FOCUS
            print(f"State updated to: {GAME_FOCUS}")
            return GAME_FOCUS
        elif query.data == 'check_subscription':
            await check_subscription_callback(update, context)
        elif query.data == "check_invites":
            # Lazy import to avoid circular dependency
            from core.callbacks import check_invites_callback
            await check_invites_callback(update, context)
        elif query.data == "my_subscription":
            from handlers.subscriptions import my_subscription_callback
            await my_subscription_callback(update, context)
        elif query.data == "check_limits":
            await check_limits_callback(update, context)
        elif query.data == "main_menu":
            await start(update, context)

        elif query.data == 'admin_stats':
            await admin_stats_callback(update, context)
        elif query.data == 'admin_hourly_report':
            await admin_hourly_report_callback(update, context)
        elif query.data == 'admin_daily_report':
            await admin_daily_report_callback(update, context)
        elif query.data == 'admin_payment_stats':
            await admin_payment_stats_callback(update, context)
        elif query.data == 'admin_security_stats':
            await admin_security_stats_callback(update, context)
        elif query.data == 'admin_recent_events':
            await admin_recent_events_callback(update, context)
        elif query.data == 'admin_unblock_user':
            await admin_unblock_user_callback(update, context)
        elif query.data == 'admin_blocked_users':
            await admin_blocked_users_callback(update, context)
        elif query.data == 'admin_model_stats':
            await admin_model_stats_callback(update, context)
        elif query.data == 'admin_check_api_keys':
            await admin_check_api_keys_callback(update, context)
        elif query.data == 'admin_show_key_status':
            await admin_show_key_status_callback(update, context)
        elif query.data == 'admin_validate_all_keys':
            await admin_validate_all_keys_callback(update, context)
        elif query.data.startswith('date_'):
            await broadcast_date_selected(update, context)
            return 'WAITING_BROADCAST_TIME'
        elif query.data.startswith('prev_month_'):
            await prev_month_selected(update, context)
            return 'WAITING_BROADCAST_DATE'
        elif query.data.startswith('next_month_'):
            await next_month_selected(update, context)
            return 'WAITING_BROADCAST_DATE'
        elif query.data.startswith('time_'):
            await broadcast_time_selected(update, context)
            return 'WAITING_BROADCAST_MESSAGE'
        elif query.data.startswith('edit_message_'):
            await edit_message_callback(update, context)
        elif query.data.startswith('delete_message_'):
            await delete_message_callback(update, context)
        elif query.data.startswith('confirm_delete_'):
            await confirm_delete_message_callback(update, context)
        elif query.data == 'admin_edit_messages':
            await admin_edit_messages_callback(update, context)
        elif query.data == 'admin_update_members':
            from utils.helpers import admin_menu_keyboard
            await safe_edit_message_text(query, "Channel member update function is temporarily unavailable.", reply_markup=admin_menu_keyboard())
        elif query.data == 'generation_menu':
            await generation_menu_callback(update, context)
        elif query.data == "get_invite_code":
            await generate_invite_code(update, context)
        elif query.data == "enter_invite_code":
            await enter_invite_code(update, context)
        elif query.data == 'gift_by_username':
            from handlers.admin_access import gift_by_username_callback
            await gift_by_username_callback(update, context)
        elif query.data == 'gift_by_telegram_id':
            from handlers.admin_access import gift_by_telegram_id_callback
            await gift_by_telegram_id_callback(update, context)
        elif query.data == 'admin_menu':
            await admin_menu(update, context)
        elif query.data == 'admin_refund_management':
            await admin_refund_management_callback(update, context)
        elif query.data == 'admin_refund_stats':
            await admin_refund_stats_callback(update, context)
        elif query.data == 'admin_search_for_refund':
            await admin_search_for_refund_callback(update, context)
        elif query.data.startswith('admin_confirm_refund_'):
            await admin_confirm_refund_callback(update, context)
        elif query.data.startswith('admin_execute_refund_'):
            await admin_execute_refund_callback(update, context)
        elif query.data == 'refund_search_by_username':
            context.user_data['refund_search_method'] = 'username'
            context.user_data['refund_search_step'] = 'input'
            await query.edit_message_text("👤 Enter username (without @):")
        elif query.data == 'refund_search_by_id':
            context.user_data['refund_search_method'] = 'telegram_id'
            context.user_data['refund_search_step'] = 'input'
            await query.edit_message_text("🆔 Enter Telegram ID:")
        elif query.data == 'admin_subscription_management':
            await admin_subscription_management_callback(update, context)
        elif query.data == 'admin_telegram_payments':
            await admin_telegram_payments_callback(update, context)
        elif query.data == 'admin_payments_stats':
            await admin_payments_stats_callback(update, context)
        elif query.data == 'admin_search_payment':
            await admin_search_payment_callback(update, context)
        elif query.data == 'admin_problem_payments':
            await admin_problem_payments_callback(update, context)
        elif query.data == 'admin_test_payment':
            await admin_test_payment_callback(update, context)
        elif query.data == 'admin_search_by_username':
            await admin_search_by_username_callback(update, context)
        elif query.data == 'admin_search_by_id':
            await admin_search_by_id_callback(update, context)
        elif query.data == 'admin_active_gifts':
            await admin_active_gifts_callback(update, context)
        elif query.data.startswith('admin_refund_stats_'):
            await admin_refund_stats_period_callback(update, context)
        elif query.data == 'admin_refund_history_view':
            await admin_refund_history_callback(update, context)

        # === PRODAMUS HANDLERS (DISABLED) ===
        # Prodamus functions disabled in favor of Telegram Payments

        elif query.data == 'admin_report':
            from handlers.admin_extras import admin_report_callback
            await admin_report_callback(update, context)
        elif query.data == 'admin_activate_access':
            from handlers.admin_access import admin_activate_access_callback
            await admin_activate_access_callback(update, context)
        elif query.data == 'admin_broadcast':
            return await admin_broadcast_prompt(update, context)
        elif query.data == 'admin_instant_broadcast':
            return await admin_instant_broadcast_prompt(update, context)
        # Gift subscription handlers
        elif query.data in ['admin_gift_basic', 'admin_gift_standard', 'admin_gift_premium']:
            from handlers.admin_access import admin_gift_tariff_callback
            await admin_gift_tariff_callback(update, context)
        elif query.data.startswith('gift_duration_'):
            from handlers.admin_access import admin_gift_duration_callback
            await admin_gift_duration_callback(update, context)
        elif query.data == 'gift_by_username':
            from handlers.admin_access import gift_by_username_callback
            await gift_by_username_callback(update, context)
        elif query.data == 'gift_by_telegram_id':
            from handlers.admin_access import gift_by_telegram_id_callback
            await gift_by_telegram_id_callback(update, context)
        # Activate tariff handler
        elif query.data.startswith('activate_tariff_'):
            from handlers.admin_access import activate_tariff_callback
            await activate_tariff_callback(update, context)
        # Activate access method handlers
        elif query.data == 'activate_by_username':
            from handlers.admin_access import activate_by_username_callback
            await activate_by_username_callback(update, context)
        elif query.data == 'activate_by_telegram_id':
            from handlers.admin_access import activate_by_telegram_id_callback
            await activate_by_telegram_id_callback(update, context)
        
        # === PRODAMUS HANDLERS ===
        elif query.data == 'admin_prodamus_management':
            from handlers.admin_prodamus import admin_prodamus_management_callback
            await admin_prodamus_management_callback(update, context)
        elif query.data == 'admin_find_subscription':
            from handlers.admin_prodamus import admin_find_subscription_callback
            await admin_find_subscription_callback(update, context)
        elif query.data == 'admin_deactivate_subscription':
            from handlers.admin_prodamus import admin_deactivate_subscription_callback
            await admin_deactivate_subscription_callback(update, context)
        elif query.data == 'admin_activate_subscription':
            from handlers.admin_prodamus import admin_activate_subscription_callback
            await admin_activate_subscription_callback(update, context)
        elif query.data == 'admin_prodamus_stats':
            from handlers.admin_stats import admin_prodamus_stats_callback
            await admin_prodamus_stats_callback(update, context)
        elif query.data == 'admin_search_user':
            from handlers.admin_prodamus import admin_search_user_callback
            await admin_search_user_callback(update, context)
        elif query.data == 'find_subscription_by_username':
            from handlers.admin_prodamus import find_subscription_by_username_callback
            await find_subscription_by_username_callback(update, context)
        elif query.data == 'find_subscription_by_telegram_id':
            from handlers.admin_prodamus import find_subscription_by_telegram_id_callback
            await find_subscription_by_telegram_id_callback(update, context)
        elif query.data == 'deactivate_subscription_by_username':
            from handlers.admin_prodamus import deactivate_subscription_by_username_callback
            await deactivate_subscription_by_username_callback(update, context)
        elif query.data == 'deactivate_subscription_by_telegram_id':
            from handlers.admin_prodamus import deactivate_subscription_by_telegram_id_callback
            await deactivate_subscription_by_telegram_id_callback(update, context)
        elif query.data == 'activate_subscription_by_username':
            from handlers.admin_prodamus import activate_subscription_by_username_callback
            await activate_subscription_by_username_callback(update, context)
        elif query.data == 'activate_subscription_by_telegram_id':
            from handlers.admin_prodamus import activate_subscription_by_telegram_id_callback
            await activate_subscription_by_telegram_id_callback(update, context)
        elif query.data.startswith('demo_activate_'):
            from handlers.payments import demo_activate_tariff
            await demo_activate_tariff(update, context)
            return ConversationHandler.END
        elif query.data == 'buy_access':
            from handlers.payments import buy_access_callback
            await buy_access_callback(update, context)
            return ConversationHandler.END

        else:
            await safe_edit_message_text(query, "Unknown action. Please start over.")
            print("Unknown action. Restarting.")
            return ConversationHandler.END
    except Exception as e:
        logger.exception(f"An error occurred: {e}")
        await safe_edit_message_text(query, "❌ Something went wrong\n\n🔄 Try:\n• Press /start to return to menu\n• Check internet connection\n• Try again in a minute")
        return ConversationHandler.END

async def check_subscription_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return
    
    query = update.callback_query
    user = query.from_user
    session = Session()

    try:
        db_user = await get_or_create_user(session, user)

        if db_user.unsubscribed_at:
            keyboard = [
                [InlineKeyboardButton("Get Access", callback_data="buy_access")]
            ]
            reply_markup = InlineKeyboardMarkup(keyboard)
            await query.edit_message_text(
                "You have already unsubscribed from the channel before. Now you can only get access to the bot by purchasing it.",
                reply_markup=reply_markup
            )
            return

        is_fully_subscribed_user = await is_fully_subscribed(user.id, context.bot)

        if is_fully_subscribed_user:
            invite = session.query(Invite).filter(
                Invite.invited_user_id == db_user.id,
                Invite.status == "pending"
            ).first()
            
            if invite and not db_user.unsubscribed_at:
                invite.status = "subscribed"
                inviter = invite.inviter
                inviter.invites_count += 1
                session.commit()
                logger.info(
                    f"Changes saved. New invite count for user {inviter.id}: {inviter.invites_count}"
                )

                await send_message_safe(
                    context.bot,
                    inviter.telegram_id,
                    f"User {db_user.username or db_user.first_name} subscribed using your invitation. "
                    f"You now have {inviter.invites_count} invitations."
                )

            if db_user.invites_count >= REQUIRED_INVITES and not db_user.unsubscribed_at:
                db_user.has_access = True
                session.commit()
                keyboard = [
                    [InlineKeyboardButton("My Invites", callback_data="check_invites")],
                    [InlineKeyboardButton("Menu", callback_data="main_menu")]
                ]
                reply_markup = InlineKeyboardMarkup(keyboard)
                await query.edit_message_text(
                    "Congratulations! You have invited enough people and gained access to content generation.",
                    reply_markup=reply_markup
                )
            else:
                await query.edit_message_text(
                    f"👍 Great! You've subscribed to both channels!\n\n"
                    f"🎯 Now you have two options to get access to generations:\n\n"
                    f"🛒 <b>Buy a tariff</b> - permanent access\n"
                    f"🎁 <b>Invite friends</b> - get free generations:\n"
                    f"• For each invited person: 5 text generations + 5 images\n"
                    f"• Your friend will get: 10 text generations + 3 images",
                    parse_mode='HTML'
                )
        else:
            sub1, sub2 = await check_both_subscriptions(user.id, context.bot)

            keyboard = []
            missing_channels = []

            if not sub1:
                keyboard.append([
                    InlineKeyboardButton(
                        "Subscribe to first channel",
                        url=f"https://t.me/{CHANNEL_ID[1:]}"
                    )
                ])
                missing_channels.append(CHANNEL_ID)
            
            if not sub2:
                keyboard.append([
                    InlineKeyboardButton(
                        "Subscribe to second channel",
                        url=f"https://t.me/{CHANNEL_ID_2[1:]}"
                    )
                ])
                missing_channels.append(CHANNEL_ID_2)

            keyboard.extend([
                [InlineKeyboardButton("Check subscription", callback_data="check_subscription")],
                [InlineKeyboardButton("My Invites", callback_data="check_invites")]
            ])
            reply_markup = InlineKeyboardMarkup(keyboard)

            channels_text = " and ".join(missing_channels)
            await query.edit_message_text(
                f"You haven't subscribed to all required channels ({channels_text}). "
                f"Please subscribe and click the button again.",
                reply_markup=reply_markup
            )

    except Exception as e:
        logger.error(f"Error checking user subscription: {e}")
        await query.edit_message_text(
            "An error occurred while checking your subscription. Please try again later."
        )

    finally:
        session.close()

async def check_limits_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Shows the user their current limits and usage"""
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return
    query = update.callback_query
    await query.answer()

    user_id = query.from_user.id
    session = Session()

    try:
        user = session.query(User).filter(User.telegram_id == user_id).first()
        if not user:
            await query.edit_message_text(
                "User not found. Please start with the /start command.",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🏠 Main Menu", callback_data="main_menu")]])
            )
            return

        # Get limit information
        limits = get_remaining_limits(user)
        subscription_info = limits['subscription_info']

        # Form the message
        message = f"📊 <b>Your Limits</b>\n\n"

        # Show subscription status taking into account the new system
        if subscription_info['active']:
            tariff_names = {
                "basic": "💎 Basic",
                "standard": "⭐ Standard",
                "premium": "🔥 Premium"
            }

            if subscription_info['type'] == 'prodamus':
                tariff_name = tariff_names.get(subscription_info['tariff'], subscription_info['tariff'])
                message += f"<b>Subscription:</b> {tariff_name} ✅\n"
                if subscription_info['expires_at']:
                    expires_date = subscription_info['expires_at'].strftime('%d.%m.%Y')
                    message += f"<b>Valid until:</b> {expires_date}\n"
                    if subscription_info['auto_renewal']:
                        message += f"<b>Auto-renewal:</b> Enabled 🔄\n\n"
                    else:
                        message += f"<b>Auto-renewal:</b> Disabled ⏸️\n\n"
                else:
                    message += "\n"

            elif subscription_info['type'] == 'admin_gift':
                tariff_name = tariff_names.get(subscription_info['tariff'], subscription_info['tariff'])
                message += f"<b>Gift:</b> {tariff_name} 🎁\n"
                if subscription_info['expires_at']:
                    expires_date = subscription_info['expires_at'].strftime('%d.%m.%Y')
                    message += f"<b>Valid until:</b> {expires_date}\n\n"
                else:
                    message += "\n"

            elif subscription_info['type'] == 'referral_bonus':
                message += f"<b>Status:</b> 🎁 Referral bonuses\n\n"

        else:
            # Check payment status for inactive subscriptions
            if user.tariff and user.payment_status == 'pending':
                message += f"<b>Status:</b> ⏳ Payment pending\n\n"
            elif user.tariff and user.payment_status == 'failed':
                message += f"<b>Status:</b> ❌ Payment failed\n\n"
            else:
                message += f"<b>Status:</b> No active subscription\n\n"

        message += f"📝 <b>Text Generations:</b>\n"
        message += f"• Remaining: {limits['remaining_generations']}\n"
        message += f"• Used: {limits['used_generations']}\n"
        message += f"• Total per day: {limits['total_generations']}\n"

        # Show breakdown by limit sources
        limit_sources = []
        if limits['free_generations'] > 0:
            limit_sources.append(f"🆓 Free: {limits['free_generations']}")
        if limits['bonus_generation_limit'] > 0:
            limit_sources.append(f"🎁 Bonuses: {limits['bonus_generation_limit']}")
        if limits['base_generation_limit'] > 0:
            limit_sources.append(f"Tariff: {limits['base_generation_limit']}")
        
        if limit_sources:
            for i, source in enumerate(limit_sources):
                if i == len(limit_sources) - 1:
                    message += f"  └ {source}\n"
                else:
                    message += f"  ├ {source}\n"
        message += "\n"

        message += f"🖼️ <b>Image Generations:</b>\n"
        message += f"• Remaining: {limits['remaining_images']}\n"
        message += f"• Used: {limits['used_images']}\n"
        message += f"• Total per day: {limits['total_images']}\n"

        # Show breakdown by limit sources for images
        image_limit_sources = []
        if limits['free_generations'] > 0:
            image_limit_sources.append(f"🆓 Free: {limits['free_generations']}")
        if limits['bonus_image_limit'] > 0:
            image_limit_sources.append(f"🎁 Bonuses: {limits['bonus_image_limit']}")
        if limits['base_image_limit'] > 0:
            image_limit_sources.append(f"Tariff: {limits['base_image_limit']}")
        
        if image_limit_sources:
            for i, source in enumerate(image_limit_sources):
                if i == len(image_limit_sources) - 1:
                    message += f"  └ {source}\n"
                else:
                    message += f"  ├ {source}\n"
        message += "\n"

        # Show usage priority
        if limits['free_generations'] > 0:
            if limits['bonus_generation_limit'] > 0 or limits['bonus_image_limit'] > 0:
                message += f"💡 <b>Usage priority:</b> Free → Bonuses → Tariff\n\n"
            else:
                message += f"💡 Free generations are used first!\n\n"
        elif limits['bonus_generation_limit'] > 0 or limits['bonus_image_limit'] > 0:
            message += f"💡 Bonuses are used first!\n\n"

        message += f"🕐 Limits are updated every day at 00:00"

        # Form the keyboard
        keyboard = []
        if user.tariff:
            # If there is a tariff, show the subscription management button
            keyboard.append([InlineKeyboardButton("💳 My Subscription", callback_data="my_subscription")])
        else:
            # If there is no tariff, show the purchase button
            keyboard.append([InlineKeyboardButton("🛒 Get Access", callback_data="buy_access")])
        keyboard.append([InlineKeyboardButton("🏠 Main Menu", callback_data="main_menu")])
        reply_markup = InlineKeyboardMarkup(keyboard)

        await query.edit_message_text(
            message,
            reply_markup=reply_markup,
            parse_mode='HTML'
        )

    except Exception as e:
        logger.error(f"Error checking limits: {e}")
        await query.edit_message_text("An error occurred while getting limit information.")

    finally:
        session.close()

# ===== Exercise and Game input handlers =====
@limit_message_length(max_length=10)
async def exercise_quantity_input(update: Update, context: ContextTypes.DEFAULT_TYPE):
    from utils.formatters import clean_user_input
    from utils.helpers import send_long_message, generate_exercises_async_with_fallback
    current_state = context.user_data.get('conversation_state')
    if current_state != EXERCISE_QUANTITY:
        logger.warning(f"Unexpected state in exercise_quantity_input: {current_state}")
        if update.message:
            await update.message.reply_text("Something went wrong. Try pressing /start to return to the main menu.")
        return ConversationHandler.END

    quantity = clean_user_input(update.message.text, update.effective_user.id)
    if not quantity.isdigit() or int(quantity) < 1 or int(quantity) > 5:
        await update.message.reply_text("Please enter a number from 1 to 5.")
        return EXERCISE_QUANTITY
    context.user_data['exercise_quantity'] = int(quantity)

    # Apply defaults if missing
    context.user_data.setdefault('topic', 'general topic')
    context.user_data.setdefault('grammar', 'general grammar')
    context.user_data.setdefault('vocabulary', 'general vocabulary')
    context.user_data.setdefault('previous_lesson', 'not specified')
    context.user_data.setdefault('exercise_type', 'not specified')
    context.user_data.setdefault('exercise_difficulty', 'medium')
    context.user_data.setdefault('skill', 'not specified')
    context.user_data.setdefault('exam', 'not specified')
    context.user_data.setdefault('style', 'neutral')

    status_message = await update.message.reply_text("⏳ Generating exercises... Please wait.")
    try:
        exercises = await generate_exercises_async_with_fallback(context.user_data, context.bot, update.effective_chat.id, status_message)
        if exercises:
            try:
                await context.bot.delete_message(chat_id=update.effective_chat.id, message_id=status_message.message_id)
            except Exception:
                pass
            await send_long_message(context.bot, update.effective_chat.id, f"Here are your exercises:\n\n{exercises}")
        else:
            await context.bot.edit_message_text(chat_id=update.effective_chat.id, message_id=status_message.message_id, text="❌ Failed to generate exercises. Please try again.")
    except Exception as e:
        logger.error(f"Error generating exercises: {e}")
        await context.bot.edit_message_text(chat_id=update.effective_chat.id, message_id=status_message.message_id, text="❌ An error occurred while generating exercises. Please try again later.")
    return ConversationHandler.END

@limit_message_length(max_length=50)
async def game_duration_input(update: Update, context: ContextTypes.DEFAULT_TYPE):
    from utils.formatters import clean_user_input
    from utils.helpers import send_long_message, generate_game_async_with_fallback
    if not update.message or not update.message.text:
        await update.message.reply_text("Please enter the game duration.")
        return GAME_DURATION

    current_state = context.user_data.get('conversation_state')
    if current_state != GAME_DURATION:
        await update.message.reply_text("Something went wrong. Try pressing /start to return to the main menu.")
        return ConversationHandler.END

    duration = clean_user_input(update.message.text, update.effective_user.id)
    if not duration.isdigit() or int(duration) < 5 or int(duration) > 30:
        await update.message.reply_text("Please enter a number from 5 to 30.")
        return GAME_DURATION

    context.user_data['game_duration'] = int(duration)

    # Defaults for game generation
    context.user_data.setdefault('topic', 'general topic')
    context.user_data.setdefault('grammar', 'general grammar')
    context.user_data.setdefault('vocabulary', 'general vocabulary')
    context.user_data.setdefault('previous_lesson', 'not specified')
    context.user_data.setdefault('individual_group', 'group')
    context.user_data.setdefault('online_offline', 'online')

    status_message = await update.message.reply_text("⏳ Generating game... Please wait.")
    try:
        game = await generate_game_async_with_fallback(context.user_data, context.bot, update.effective_chat.id, status_message)
        if game:
            try:
                await context.bot.delete_message(chat_id=update.effective_chat.id, message_id=status_message.message_id)
            except Exception:
                pass
            await send_long_message(context.bot, update.effective_chat.id, f"Here is your game:\n\n{game}")
        else:
            await context.bot.edit_message_text(chat_id=update.effective_chat.id, message_id=status_message.message_id, text="❌ Failed to generate game. Please try again.")
    except Exception as e:
        logger.error(f"Error generating game: {e}")
        await context.bot.edit_message_text(chat_id=update.effective_chat.id, message_id=status_message.message_id, text="❌ An error occurred while generating the game. Please try again later.")
    return ConversationHandler.END

# Text input handler for conversation states - handles text input for various conversation stages
@advanced_security_check(max_burst=5, max_sustained=30, check_patterns=True)
@enhanced_rate_limit(max_calls=5, time_frame=60, strict_mode=False)
@security_audit_log("TEXT_INPUT", include_content=True)
@debounce(wait=1)
async def text_input_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Generic text input handler for conversation flow"""
    if not update.message or update.message.chat.type != ChatType.PRIVATE:
        return
    
    current_state = context.user_data.get('conversation_state')
    user_id = update.effective_user.id
    
    # Get the text and clean it
    from utils.formatters import clean_user_input
    original_text = update.message.text
    cleaned_text = clean_user_input(original_text, user_id)

    action = context.user_data.get('action')
    
    # Handle state-specific logic similar to 0898.py
    if current_state == TOPIC:
        context.user_data['topic'] = cleaned_text
        # Next step depends on action
        if action == 'games':
            await update.message.reply_text("👥 Select game format:", reply_markup=individual_group_keyboard())
            context.user_data['conversation_state'] = INDIVIDUAL_GROUP
            logger.info(f"[TEXT_INPUT] Transition: TOPIC -> INDIVIDUAL_GROUP for user {user_id}")
            return INDIVIDUAL_GROUP
        else:
            # Ask for previous lesson (with skip)
            text = (
                "📚 PREVIOUS LESSON\nEnter the vocabulary and grammar you covered in the previous lesson:\n\n"
                "💡 <b>What to write:</b>\n• Simple topics: <i>Past Simple, food vocabulary</i>\n"
                "• DO NOT write long descriptions\n• You can skip if this is the first lesson\n\n"
                "✅ <b>Example:</b> \"Studied Past Simple tenses\"\n\n"
                "💡 <b>Why this is needed:</b> Helps create a logical transition from previous to new material"
            )
            await update.message.reply_text(text, reply_markup=get_skip_keyboard(), parse_mode='HTML')
            return set_state(context, PREVIOUS_LESSON, origin="text_input:TOPIC->PREVIOUS_LESSON")

    elif current_state == PREVIOUS_LESSON:
        context.user_data['previous_lesson'] = cleaned_text
        # Ask for grammar (with skip)
        text = (
            "🆕 CURRENT LESSON\n 📝 Enter grammar:\n\n"
            "💡 <b>What to write:</b>\n• One grammar topic: <i>Present Perfect, Past Simple</i>\n"
            "• DO NOT write long explanations\n• DO NOT write multiple topics at once\n\n"
            "✅ <i>Examples: modal verbs, conditional sentences</i>"
        )
        await update.message.reply_text(text, reply_markup=get_skip_keyboard(), parse_mode='HTML')
        context.user_data['conversation_state'] = GRAMMAR
        logger.info(f"[TEXT_INPUT] Transition: PREVIOUS_LESSON -> GRAMMAR for user {user_id}")
        return GRAMMAR

    elif current_state == GRAMMAR:
        logger.info(f"[GRAMMAR_DEBUG] User {user_id} entered grammar: {cleaned_text[:50]}")
        context.user_data['grammar'] = cleaned_text
        # Ask for vocabulary (with skip)
        text = (
            "🆕 <b>CURRENT LESSON</b>\nEnter new vocabulary for this lesson:\n\n"
            "💡 <b>What to write:</b>\n• Simple topic words: <i>food vocabulary, travel words</i>\n"
            "• DO NOT write full sentences\n• DO NOT write translations\n\n"
            "✅ <i>Examples: family members, daily routine, shopping</i>"
        )
        msg = await update.message.reply_text(text, reply_markup=get_skip_keyboard(), parse_mode='HTML')
        context.user_data['last_bot_message_id'] = msg.message_id
        logger.info(f"[GRAMMAR_DEBUG] Saved last_bot_message_id: {msg.message_id}")
        return set_state(context, VOCABULARY, origin="text_input:GRAMMAR->VOCABULARY")

    elif current_state == VOCABULARY:
        logger.info(f"[VOCAB_DEBUG] User {user_id} entered vocabulary: {cleaned_text[:50]}")
        logger.info(f"[VOCAB_DEBUG] Action: {action}")
        logger.info(f"[VOCAB_DEBUG] Has individual_group: {context.user_data.get('individual_group')}")
        logger.info(f"[VOCAB_DEBUG] Has online_offline: {context.user_data.get('online_offline')}")
        logger.info(f"[VOCAB_DEBUG] last_bot_message_id: {context.user_data.get('last_bot_message_id')}")
        
        context.user_data['vocabulary'] = cleaned_text
        # Try to delete previous message with Skip button
        try:
            if 'last_bot_message_id' in context.user_data:
                logger.info(f"[VOCAB_DEBUG] Attempting to delete message {context.user_data['last_bot_message_id']}")
                await context.bot.delete_message(
                    chat_id=update.effective_chat.id,
                    message_id=context.user_data['last_bot_message_id']
                )
                logger.info(f"[VOCAB_DEBUG] Successfully deleted message")
        except Exception as e:
            logger.warning(f"[VOCAB_DEBUG] Could not delete previous message: {e}")
        
        # Next step depends on action (matching 0898.py exactly)
        if action == 'lesson_plan':
            logger.info(f"[VOCAB_DEBUG] Processing lesson_plan action")
            # Check if all data is collected for generation
            if (context.user_data.get('individual_group') and 
                context.user_data.get('online_offline')):
                logger.info(f"[VOCAB_DEBUG] All data collected, starting generation")
                # All data collected, start generation
                logger.info(f"[VOCAB_GEN] Editing msg {update.message.message_id} to status")
                status_msg = await update.message.reply_text("✨ Crafting wonderful lesson plan...")
                logger.info(f"[VOCAB_GEN] Created status msg {status_msg.message_id}")
                try:
                    from utils.helpers import generate_lesson_plan_with_timeout_handling
                    await generate_lesson_plan_with_timeout_handling(context.user_data, context.bot, update.effective_chat.id, None, status_msg)
                    context.user_data.clear()
                    return ConversationHandler.END
                except Exception as e:
                    logger.error(f"[TEXT_INPUT] Error generating lesson plan: {e}")
                    await context.bot.edit_message_text(
                        chat_id=update.effective_chat.id,
                        message_id=status_msg.message_id,
                        text="❌ An error occurred while generating the lesson plan. Please try again."
                    )
                    return ConversationHandler.END
            else:
                logger.info(f"[VOCAB_DEBUG] Not all data collected, asking for lesson format")
                # For lesson plans, proceed to lesson format selection (individual/group)
                await update.message.reply_text("Select lesson format:", reply_markup=individual_group_keyboard())
                return set_state(context, INDIVIDUAL_GROUP, origin="text_input:VOCABULARY->INDIVIDUAL_GROUP")
        elif action == 'exercises':
            # For exercises, proceed to exercise focus selection
            await update.message.reply_text("Select exercise focus:", reply_markup=exercise_focus_keyboard())
            return set_state(context, EXERCISE_FOCUS, origin="text_input:VOCABULARY->EXERCISE_FOCUS")
        elif action == 'games':
            # For games, proceed to game focus selection
            await update.message.reply_text("Select game focus:", reply_markup=game_focus_keyboard())
            return set_state(context, GAME_FOCUS, origin="text_input:VOCABULARY->GAME_FOCUS")

    elif current_state == EXERCISE_QUANTITY:
        # Validate quantity input
        if not cleaned_text.isdigit() or int(cleaned_text) < 1 or int(cleaned_text) > 5:
            await update.message.reply_text("Please enter a number from 1 to 5.")
            return EXERCISE_QUANTITY
        context.user_data['exercise_quantity'] = int(cleaned_text)
        
        # Set default values if missing
        if 'topic' not in context.user_data:
            context.user_data['topic'] = 'general topic'
        if 'grammar' not in context.user_data:
            context.user_data['grammar'] = 'general grammar'
        if 'vocabulary' not in context.user_data:
            context.user_data['vocabulary'] = 'general vocabulary'
        if 'previous_lesson' not in context.user_data:
            context.user_data['previous_lesson'] = 'not specified'
        if 'exercise_type' not in context.user_data:
            context.user_data['exercise_type'] = 'not specified'
        if 'exercise_difficulty' not in context.user_data:
            context.user_data['exercise_difficulty'] = 'medium'
        if 'skill' not in context.user_data:
            context.user_data['skill'] = 'not specified'
        if 'exam' not in context.user_data:
            context.user_data['exam'] = 'not specified'
        if 'style' not in context.user_data:
            context.user_data['style'] = 'neutral'
        
        # Start exercise generation
        status_message = await update.message.reply_text("⏳ Generating exercises... Please wait.")
        
        try:
            from utils.helpers import generate_exercises_async_with_fallback
            exercises = await generate_exercises_async_with_fallback(context.user_data, context.bot, update.effective_chat.id, status_message)
            
            if exercises:
                try:
                    await context.bot.delete_message(chat_id=update.effective_chat.id, message_id=status_message.message_id)
                except:
                    pass
                await update.message.reply_text(f"Here are your exercises:\n\n{exercises}")
            else:
                try:
                    await context.bot.edit_message_text(
                        chat_id=update.effective_chat.id,
                        message_id=status_message.message_id,
                        text="❌ Failed to generate exercises. Please try again."
                    )
                except:
                    await update.message.reply_text("❌ Failed to generate exercises. Please try again.")
        except Exception as e:
            logger.error(f"[TEXT_INPUT] Error generating exercises: {e}")
            try:
                if "timeout" in str(e).lower() or "502" in str(e):
                    await context.bot.edit_message_text(
                        chat_id=update.effective_chat.id,
                        message_id=status_message.message_id,
                        text="⚠️ Generation is taking longer than usual.\n\n💡 Try:\n• Simplify your request\n• Try again in a few minutes\n• Use shorter descriptions"
                    )
                else:
                    await context.bot.edit_message_text(
                        chat_id=update.effective_chat.id,
                        message_id=status_message.message_id,
                        text="❌ An error occurred while generating exercises. Please try again."
                    )
            except:
                await update.message.reply_text("❌ An error occurred while generating exercises. Please try again.")
        
        context.user_data.clear()
        return ConversationHandler.END
        
    elif current_state == GAME_DURATION:
        # Validate duration input
        if not cleaned_text.isdigit() or int(cleaned_text) < 5 or int(cleaned_text) > 30:
            await update.message.reply_text("Please enter a number from 5 to 30.")
            return GAME_DURATION
        context.user_data['game_duration'] = int(cleaned_text)
        
        # Set default values if missing
        if 'topic' not in context.user_data:
            context.user_data['topic'] = 'general topic'
        if 'grammar' not in context.user_data:
            context.user_data['grammar'] = 'general grammar'
        if 'vocabulary' not in context.user_data:
            context.user_data['vocabulary'] = 'general vocabulary'
        if 'previous_lesson' not in context.user_data:
            context.user_data['previous_lesson'] = 'not specified'
        if 'individual_group' not in context.user_data:
            context.user_data['individual_group'] = 'group'
        if 'online_offline' not in context.user_data:
            context.user_data['online_offline'] = 'online'
        
        # Start game generation
        status_message = await update.message.reply_text("⏳ Generating game... Please wait.")
        
        try:
            from utils.helpers import generate_game_async_with_fallback
            game = await generate_game_async_with_fallback(context.user_data, context.bot, update.effective_chat.id, status_message)
            
            if game:
                try:
                    await context.bot.delete_message(chat_id=update.effective_chat.id, message_id=status_message.message_id)
                except:
                    pass
                await update.message.reply_text(f"Here is your game:\n\n{game}")
            else:
                try:
                    await context.bot.edit_message_text(
                        chat_id=update.effective_chat.id,
                        message_id=status_message.message_id,
                        text="❌ Failed to generate game. Please try again."
                    )
                except:
                    await update.message.reply_text("❌ Failed to generate game. Please try again.")
        except Exception as e:
            logger.error(f"[TEXT_INPUT] Error generating game: {e}")
            try:
                if "timeout" in str(e).lower() or "502" in str(e):
                    await context.bot.edit_message_text(
                        chat_id=update.effective_chat.id,
                        message_id=status_message.message_id,
                        text="⚠️ Generation is taking longer than usual.\n\n💡 Try:\n• Simplify your request\n• Try again in a few minutes\n• Use shorter descriptions"
                    )
                else:
                    await context.bot.edit_message_text(
                        chat_id=update.effective_chat.id,
                        message_id=status_message.message_id,
                        text="❌ An error occurred while generating the game. Please try again."
                    )
            except:
                await update.message.reply_text("❌ An error occurred while generating the game. Please try again.")
        
        context.user_data.clear()
        return ConversationHandler.END
    
    logger.info(f"[TEXT_INPUT] User {user_id} entered: {cleaned_text} for state: {current_state}")
    
    # Return current state to continue conversation (for other states)
    return current_state

async def use_cases_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return
    query = update.callback_query
    await query.answer()
    # Lazy import to avoid circular dependency
    from handlers.join_and_invites import send_protected_images
    await send_protected_images(update, context)

@admin_only
async def test_subscription_system_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Comprehensive subscription system testing"""
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return
    query = update.callback_query
    await query.answer()

    keyboard = [
        [InlineKeyboardButton("🧪 Test Prodamus Subscription", callback_data='test_prodamus_subscription')],
        [InlineKeyboardButton("🎁 Test Gift Subscription", callback_data='test_gift_subscription')],
        [InlineKeyboardButton("🎯 Test Referral Bonuses", callback_data='test_referral_bonuses')],
        [InlineKeyboardButton("🔄 Test Sync", callback_data='test_sync_subscriptions')],
        [InlineKeyboardButton("📊 Test Limits", callback_data='test_limits_system')],
        [InlineKeyboardButton("🔙 Back", callback_data='admin_subscription_management')]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)

    message_text = (
        "🧪 <b>Subscription System Testing</b>\n\n"
        "Select component:\n\n"
        "🧪 <b>Prodamus</b> - paid subscription test\n"
        "🎁 <b>Gift</b> - admin gift test\n"
        "🎯 <b>Referral</b> - bonus system test\n"
        "🔄 <b>Sync</b> - status update test\n"
        "📊 <b>Limits</b> - restriction system test"
    )

    await query.edit_message_text(message_text, reply_markup=reply_markup, parse_mode='HTML')

async def test_activate_tariff_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Test tariff activation without real payment"""
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return
    query = update.callback_query
    await query.answer()

    tariff = query.data.split("_")[2]  # basic, standard, premium
    user_id = query.from_user.id

    logger.info(f"🧪 TEST tariff activation: user {user_id}, tariff {tariff}")

    session = Session()
    try:
        user = session.query(User).filter(User.telegram_id == user_id).first()
        if not user:
            await query.edit_message_text("User not found.")
            return

        # Activate tariff
        user.tariff = tariff
        user.payment_status = 'paid'
        user.tariff_purchased_at = datetime.utcnow()
        user.subscription_expires_at = datetime.utcnow() + timedelta(days=30)  # TESTING: 30 days instead of 30 days
        user.prodamus_order_id = f"TEST_{user_id}_{tariff}_{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}"
        session.commit()

        # Log test tariff activation
        security_logger.log_payment_event(user_id, "TEST_TARIFF_ACTIVATED", 0, user.prodamus_order_id)

        # Get tariff information
        tariff_config = TARIFF_CONFIGS.get(tariff, {})
        tariff_name = tariff_config.get('name', tariff.title())
        tariff_description = tariff_config.get('description', '')

        await query.edit_message_text(
            f"🧪 <b>TEST TARIFF ACTIVATED!</b>\n\n"
            f"📋 <b>{tariff_name}</b>\n"
            f"📝 {tariff_description}\n\n"
            f"✅ Tariff is valid for 30 days\n"
            f"🎉 Now you can use all bot functions!\n\n"
            f"⚠️ This is a test activation to check the system.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🏠 Main Menu", callback_data="main_menu")]]),
            parse_mode='HTML'
        )

        logger.info(f"✅ Test tariff {tariff} activated for user {user_id}")

    except Exception as e:
        logger.error(f"❌ Error during test tariff activation: {e}")
        await query.edit_message_text(
            "An error occurred while activating the test tariff. Please try again later.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🏠 Main Menu", callback_data="main_menu")]])
        )

    finally:
        session.close()

async def generation_menu_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Shows generation menu (delegates to main menu keyboard)"""
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return
    query = update.callback_query
    await query.answer()
    await query.edit_message_text("Select action:", reply_markup=main_menu_keyboard())

@rate_limit(max_calls=15, time_frame=60)
async def generate_invite_code(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Redirects to get_invite_code_callback function"""
    # Lazy import to avoid circular dependency
    from core.callbacks import get_invite_code_callback
    await get_invite_code_callback(update, context)

@admin_only
async def admin_instant_broadcast_prompt(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Shows instant broadcast prompt"""
    query = update.callback_query
    await query.answer()
    await safe_edit_message_text(query, "Send a message for instant broadcast (text, emojis, pictures):")
    return 'WAITING_INSTANT_BROADCAST_MESSAGE'
