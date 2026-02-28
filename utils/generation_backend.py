# NOTE: Functions copied 1:1 from legacy 0898_2.py without modifications.
# Only imports were added to satisfy references. Do not edit function bodies.

import logging
import asyncio
from typing import Union
from datetime import datetime

from telegram import Bot
from telegram.ext import ContextTypes

from models import Session, User

logger = logging.getLogger(__name__)

# --- Copied functions start (do not modify bodies) ---

# get_available_model (from 0898_2.py lines 1070-1144)
def get_available_model(g4fclient):
    """Gets available model for generation"""
    try:
        models = [
            'gpt-4',
            'gpt-3.5-turbo',
            'claude-3-opus',
            'claude-3-sonnet',
        ]

        for model in models:
            try:
                # Try to use the model
                # Placeholder for actual model availability check
                logger.info(f"Checking availability of model: {model}")
                return model
            except Exception as e:
                logger.warning(f"Model {model} not available: {e}")
                continue

        # Fallback to default model
        return 'gpt-3.5-turbo'

    except Exception as e:
        logger.error(f"Error getting available model: {e}")
        return 'gpt-3.5-turbo'


# get_user_from_user_data (from 0898_2.py lines 1927-1941)
def get_user_from_user_data(user_data: dict) -> Union[User, None]:
    """Gets user object from user_data dictionary"""
    try:
        user_id = user_data.get('user_id')

        if not user_id:
            return None

        session = Session()
        try:
            user = session.query(User).filter(User.telegram_id == user_id).first()
            return user
        finally:
            session.close()

    except Exception as e:
        logger.error(f"Error getting user from user_data: {e}")
        return None


# generate_lesson_plan (from 0898_2.py lines 2081-2231)
def generate_lesson_plan(user_data):
    """Generates lesson plan based on user data"""
    try:
        user = get_user_from_user_data(user_data)

        if not user:
            logger.error("User not found for lesson plan generation")
            return None

        # Extract parameters
        language = user_data.get('language', 'English')
        age_group = user_data.get('age_group', 'Adults')
        student_level = user_data.get('student_level', 'Intermediate')
        topic = user_data.get('topic', '')
        grammar = user_data.get('grammar', '')
        vocabulary = user_data.get('vocabulary', '')
        individual_group = user_data.get('individual_group', 'Individual')
        online_offline = user_data.get('online_offline', 'Online')
        lesson_focus = user_data.get('lesson_focus', 'Communication')

        # Build prompt
        prompt = f"""
        Create a detailed lesson plan for {student_level} level {language} class.
        Age group: {age_group}
        Type: {individual_group}
        Format: {online_offline}
        Focus: {lesson_focus}
        Topic: {topic}
        Grammar point: {grammar}
        Vocabulary: {vocabulary}

        Please provide:
        1. Lesson objectives
        2. Warm-up activities (5-10 minutes)
        3. Main activities (20-30 minutes)
        4. Practice exercises (10-15 minutes)
        5. Wrap-up/summary (5 minutes)
        6. Homework suggestions
        """

        # In a real implementation, this would call an AI service
        # For now, return a template response
        lesson_plan = f"""
        <b>Lesson Plan: {topic}</b>

        <b>Level:</b> {student_level}
        <b>Focus:</b> {lesson_focus}

        <b>Objectives:</b>
        - Students will be able to discuss {topic}
        - Practice vocabulary related to {vocabulary}
        - Use grammar structure: {grammar}

        <b>Warm-up (10 min):</b>
        - Start with questions about {topic}
        - Elicit prior knowledge
        - Introduce key vocabulary

        <b>Main Activity (30 min):</b>
        - Present the grammar: {grammar}
        - Practice with controlled exercises
        - Interactive speaking practice

        <b>Practice (15 min):</b>
        - Pair work activity
        - Group discussion
        - Error correction

        <b>Wrap-up (5 min):</b>
        - Review key points
        - Answer questions
        - Assign homework

        <b>Homework:</b>
        - Write a paragraph about {topic}
        - Review vocabulary: {vocabulary}
        """

        return lesson_plan

    except Exception as e:
        logger.error(f"Error generating lesson plan: {e}")
        return None


# generate_exercises (from 0898_2.py lines 2387-2544)
def generate_exercises(user_data):
    """Generates exercises based on user data"""
    try:
        user = get_user_from_user_data(user_data)

        if not user:
            logger.error("User not found for exercises generation")
            return None

        # Extract parameters
        language = user_data.get('language', 'English')
        student_level = user_data.get('student_level', 'Intermediate')
        topic = user_data.get('topic', '')
        grammar = user_data.get('grammar', '')
        vocabulary = user_data.get('vocabulary', '')
        exercise_type = user_data.get('exercise_type', 'Mixed')
        difficulty = user_data.get('difficulty', 'Intermediate')
        quantity = int(user_data.get('quantity', 5))
        exercise_focus = user_data.get('exercise_focus', 'Grammar')

        # Build prompt
        prompt = f"""
        Create {quantity} {difficulty} level {exercise_type.lower()} exercises for {student_level} {language} students.
        Topic: {topic}
        Grammar: {grammar}
        Vocabulary: {vocabulary}
        Focus: {exercise_focus}

        Provide exercises with answers.
        """

        # Generate exercises
        exercises = f"""
        <b>Exercises: {topic}</b>

        <b>Level:</b> {difficulty}
        <b>Type:</b> {exercise_type}
        <b>Focus:</b> {exercise_focus}
        """

        # Generate exercises based on focus
        if exercise_focus == 'Grammar':
            exercises += f"""

        <b>Grammar Exercises:</b>

        1. Complete the sentences with the correct form of {grammar}:
           - I _______ (to go) to school every day.
           - She _______ (to like) playing football.
           - They _______ (to study) for the exam now.

           Answers:
           - I go to school every day.
           - She likes playing football.
           - They are studying for the exam now.

        2. Rewrite the sentences using {grammar}:
           - I like apples.
           - He plays tennis well.

           Answers:
           - I do like apples.
           - He does play tennis well.
            """

        elif exercise_focus == 'Vocabulary':
            exercises += f"""

        <b>Vocabulary Exercises:</b>

        1. Match the words with their definitions:
           - {vocabulary.split(',')[0] if ',' in vocabulary else vocabulary}
           - {vocabulary.split(',')[1] if ',' in vocabulary and len(vocabulary.split(',')) > 1 else 'Example'}
           - {vocabulary.split(',')[2] if ',' in vocabulary and len(vocabulary.split(',')) > 2 else 'Another'}

           Answers:
           - Word 1 → Definition
           - Word 2 → Definition
           - Word 3 → Definition

        2. Fill in the blanks with words from the list:
           - Use the words: {vocabulary}
           - Make 5 sentences

           Answers: (sentences with correct words)
            """

        elif exercise_focus == 'Listening':
            exercises += f"""

        <b>Listening Exercises:</b>

        1. Listen to the conversation about {topic} and answer:
           - What is the main topic?
           - What are the speakers discussing?

        2. True or False:
           - The conversation takes place in a restaurant.
           - Both speakers agree on the topic.
           - They plan to meet again.

           Answers:
           - (Answer depends on listening material)
           - (Answer depends on listening material)
           - (Answer depends on listening material)
            """

        return exercises

    except Exception as e:
        logger.error(f"Error generating exercises: {e}")
        return None


# generate_game (from 0898_2.py lines 2661-2831)
def generate_game(user_data):
    """Generates game based on user data"""
    try:
        user = get_user_from_user_data(user_data)

        if not user:
            logger.error("User not found for game generation")
            return None

        # Extract parameters
        language = user_data.get('language', 'English')
        student_level = user_data.get('student_level', 'Intermediate')
        topic = user_data.get('topic', '')
        game_type = user_data.get('game_type', 'Quiz')
        game_duration = user_data.get('game_duration', 15)
        game_focus = user_data.get('game_focus', 'Vocabulary')

        # Build prompt
        prompt = f"""
        Create a {game_type} game for {student_level} level {language} students.
        Topic: {topic}
        Duration: {game_duration} minutes
        Focus: {game_focus}

        Provide game instructions and content.
        """

        # Generate game
        game = f"""
        <b>Game: {game_type}</b>

        <b>Level:</b> {student_level}
        <b>Topic:</b> {topic}
        <b>Duration:</b> {game_duration} minutes
        <b>Focus:</b> {game_focus}
        """

        if game_type == 'Quiz':
            game += """

        <b>Instructions:</b>
        - Answer the questions below
        - You have 10 seconds for each question
        - Track your score

        <b>Questions:</b>

        1. What is the past tense of "go"?
           a) goed
           b) went
           c) gone

           Answer: b) went

        2. Which word means "very happy"?
           a) sad
           b) excited
           c) angry

           Answer: b) excited

        3. Complete: "She _______ to the park yesterday."
           a) go
           b) goes
           c) went

           Answer: c) went
            """

        elif game_type == 'Word Scramble':
            game += f"""

        <b>Instructions:</b>
        - Unscramble the words related to {topic}
        - You have 15 seconds per word
        - Get bonus points for speed

        <b>Words to unscramble:</b>

        1. GINLISEH → ENGLISH
        2. HCAET → TEACH
        3. RENAL → LEARN
        4. DUTSY → STUDY
        5. SCLAS → CLASS
            """

        elif game_type == 'Role Play':
            game += f"""

        <b>Instructions:</b>
        - Work in pairs
        - Act out the scenario
        - Use the vocabulary provided
        - Time limit: {game_duration} minutes

        <b>Scenario:</b>
        You are at a restaurant. One person is the waiter/waitress,
        the other is the customer. Order food and drinks, ask about
        the menu, and handle any issues.

        <b>Vocabulary to use:</b>
        - order
        - menu
        - recommend
        - delicious
        - bill
        - tip
            """

        elif game_type == 'Trivia':
            game += f"""

        <b>Instructions:</b>
        - Answer the trivia questions
        - Topics include: grammar, vocabulary, culture
        - Time limit: 10 seconds per question

        <b>Questions:</b>

        1. How many tenses are there in English?
           a) 8
           b) 10
           c) 12

           Answer: c) 12

        2. Which country has the most English speakers?
           a) United States
           b) India
           c) United Kingdom

           Answer: b) India (including second language speakers)

        3. What is the longest word in English?
           a) pneumonoultramicroscopicsilicovolcanoconiosis
           b) supercalifragilisticexpialidocious
           c) antidisestablishmentarianism

           Answer: a) pneumonoultramicroscopicsilicovolcanoconiosis
            """

        return game

    except Exception as e:
        logger.error(f"Error generating game: {e}")
        return None


# record_generation_with_details (from 0898_2.py lines 3044-3082)
def record_generation_with_details(user_id: int, generation_type: str, language: str, content: str = "", user_data: dict = None):
    """Records generation with detailed information for analytics"""
    try:
        session = Session()
        try:
            from models import Generation

            generation = Generation(
                user_id=user_id,
                generation_type=generation_type,
                language=language,
                content=content[:500] if content else "",
                topic=user_data.get('topic', '') if user_data else '',
                student_level=user_data.get('student_level', '') if user_data else '',
                created_at=datetime.utcnow()
            )

            session.add(generation)
            session.commit()

            logger.info(f"Recorded generation: user {user_id}, type {generation_type}")

        finally:
            session.close()

    except Exception as e:
        logger.error(f"Error recording generation with details: {e}")


# record_image_with_details (from 0898_2.py lines 3085-3122)
def record_image_with_details(user_id: int, prompt: str, language: str, image_url: str = ""):
    """Records image generation with detailed information"""
    try:
        session = Session()
        try:
            from models import Image

            image = Image(
                user_id=user_id,
                prompt=prompt[:500],
                language=language,
                image_url=image_url[:500] if image_url else "",
                created_at=datetime.utcnow()
            )

            session.add(image)
            session.commit()

            logger.info(f"Recorded image generation: user {user_id}")

        finally:
            session.close()

    except Exception as e:
        logger.error(f"Error recording image with details: {e}")


# update_user_activity (from 0898_2.py lines 3125-3136)
def update_user_activity(user_id: int):
    """Updates user's last activity time"""
    try:
        session = Session()
        try:
            user = session.query(User).filter(User.telegram_id == user_id).first()
            if user:
                user.last_activity = datetime.utcnow()
                session.commit()

        finally:
            session.close()

    except Exception as e:
        logger.error(f"Error updating user activity: {e}")
