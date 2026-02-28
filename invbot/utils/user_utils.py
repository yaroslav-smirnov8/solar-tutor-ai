import logging
from datetime import datetime
from typing import Tuple, Optional
from sqlalchemy import or_
from ..models.user import User
from ..utils.database import Session

logger = logging.getLogger(__name__)


def get_user_by_telegram_id(session, telegram_id: int):
    """Safe user retrieval by Telegram ID"""
    try:
        return session.query(User).filter(User.telegram_id == telegram_id).first()
    except Exception as e:
        logger.error(f"Error getting user {telegram_id}: {e}")
        return None


def create_or_update_user(session, telegram_user):
    """Creating or updating user"""
    try:
        user = session.query(User).filter(User.telegram_id == telegram_user.id).first()

        if not user:
            user = User(
                telegram_id=telegram_user.id,
                username=telegram_user.username,
                first_name=telegram_user.first_name,
                last_name=telegram_user.last_name,
                invite_code_generated_at=datetime.utcnow()
            )
            session.add(user)
            logger.info(f"Created new user: {telegram_user.id}")
        else:
            # Update user information
            user.username = telegram_user.username
            user.first_name = telegram_user.first_name
            user.last_name = telegram_user.last_name
            logger.debug(f"Updated user information: {telegram_user.id}")

        return user
    except Exception as e:
        logger.error(f"Error creating/updating user {telegram_user.id}: {e}")
        raise


def update_user_access(session, telegram_id: int, has_access: bool, reason: str = None):
    """Safe user access update"""
    try:
        user = session.query(User).filter(User.telegram_id == telegram_id).first()
        if user:
            user.has_access = has_access
            if not has_access:
                user.unsubscribed_at = datetime.utcnow()
            logger.info(f"Updated user access {telegram_id}: {has_access}, reason: {reason}")
            return True
        return False
    except Exception as e:
        logger.error(f"Error updating user access {telegram_id}: {e}")
        raise


def get_users_batch(session, offset: int = 0, limit: int = 100, filter_condition=None):
    """Getting users in batches for memory optimization"""
    try:
        query = session.query(User)
        if filter_condition:
            query = query.filter(filter_condition)
        return query.offset(offset).limit(limit).all()
    except Exception as e:
        logger.error(f"Error getting user batch: {e}")
        return []


def bulk_update_users(session, updates: list):
    """Bulk user update for performance optimization"""
    try:
        for update_data in updates:
            user_id = update_data.get('user_id')
            fields = update_data.get('fields', {})

            session.query(User).filter(User.telegram_id == user_id).update(fields)

        logger.info(f"Bulk updated {len(updates)} users")
        return True
    except Exception as e:
        logger.error(f"Error in bulk user update: {e}")
        raise


def get_or_create_user_with_flag(session, user) -> Tuple[User, bool]:
    """Returns the user and a flag indicating whether they are new"""
    try:
        # First check if the user exists
        existing_user = get_user_by_telegram_id(session, user.id)
        is_new_user = existing_user is None

        # Create or update the user
        db_user = create_or_update_user(session, user)

        return db_user, is_new_user
    except Exception as e:
        logger.error(f"Error in get_or_create_user_with_flag for user {user.id}: {e}")
        # Fallback to the old method
        db_user = session.query(User).filter(User.telegram_id == user.id).first()
        is_new_user = False

        if not db_user:
            is_new_user = True
            db_user = User(
                telegram_id=user.id,
                username=user.username,
                first_name=user.first_name,
                last_name=user.last_name,
                invite_code_generated_at=datetime.utcnow()
            )
            session.add(db_user)
            session.commit()

        return db_user, is_new_user


def get_or_create_user(session, user):
    """DEPRECATED: Use create_or_update_user instead of this function"""
    try:
        # Use the new safe function
        return create_or_update_user(session, user)
    except Exception as e:
        logger.error(f"Error in get_or_create_user for user {user.id}: {e}")
        # Fallback to the old method if the new one doesn't work
        db_user = session.query(User).filter(User.telegram_id == user.id).first()
        if not db_user:
            db_user = User(
                telegram_id=user.id,
                username=user.username,
                first_name=user.first_name,
                last_name=user.last_name,
                invite_code_generated_at=datetime.utcnow()
            )
            session.add(db_user)
            session.commit()
        return db_user