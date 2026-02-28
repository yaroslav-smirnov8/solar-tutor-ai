import logging
from datetime import datetime, timedelta
from typing import Dict
from sqlalchemy import func
from ..models.user import User
from ..models.content import Generation, Image
from ..models.referral import ReferralBonus
from ..utils.database import Session

logger = logging.getLogger(__name__)


def cleanup_old_data(session, days_to_keep: int = 30) -> Dict[str, int]:
    """Cleans up old data for performance optimization"""
    try:
        cutoff_date = datetime.utcnow() - timedelta(days=days_to_keep)
        cleanup_stats = {
            'generations_deleted': 0,
            'images_deleted': 0,
            'old_bonuses_deleted': 0
        }

        # Delete old generations (keep only statistics)
        old_generations = session.query(Generation).filter(
            Generation.created_at < cutoff_date
        ).count()

        if old_generations > 0:
            session.query(Generation).filter(
                Generation.created_at < cutoff_date
            ).delete()
            cleanup_stats['generations_deleted'] = old_generations

        # Delete old images
        old_images = session.query(Image).filter(
            Image.created_at < cutoff_date
        ).count()

        if old_images > 0:
            session.query(Image).filter(
                Image.created_at < cutoff_date
            ).delete()
            cleanup_stats['images_deleted'] = old_images

        # Delete completely used old bonuses
        old_bonuses = session.query(ReferralBonus).filter(
            ReferralBonus.created_at < cutoff_date,
            ReferralBonus.used_count >= ReferralBonus.amount
        ).count()

        if old_bonuses > 0:
            session.query(ReferralBonus).filter(
                ReferralBonus.created_at < cutoff_date,
                ReferralBonus.used_count >= ReferralBonus.amount
            ).delete()
            cleanup_stats['old_bonuses_deleted'] = old_bonuses

        logger.info(f"Database cleanup completed: {cleanup_stats}")
        return cleanup_stats

    except Exception as e:
        logger.error(f"Error cleaning up old data: {e}")
        raise


def check_database_health(session) -> Dict:
    """Checks database health and returns statistics"""
    try:
        health_info = {
            'status': 'healthy',
            'connection_test': False,
            'table_counts': {},
            'recent_activity': {},
            'errors': []
        }

        # Connection test
        try:
            session.execute("SELECT 1")
            health_info['connection_test'] = True
        except Exception as e:
            health_info['status'] = 'unhealthy'
            health_info['errors'].append(f"Connection test failed: {e}")

        # Count records in main tables
        try:
            health_info['table_counts']['users'] = session.query(User).count()
            health_info['table_counts']['generations'] = session.query(Generation).count()
            health_info['table_counts']['images'] = session.query(Image).count()
            health_info['table_counts']['referral_bonuses'] = session.query(ReferralBonus).count()
        except Exception as e:
            health_info['status'] = 'degraded'
            health_info['errors'].append(f"Table count failed: {e}")

        # Check recent activity (last 24 hours)
        try:
            yesterday = datetime.utcnow() - timedelta(days=1)
            health_info['recent_activity']['new_users'] = session.query(User).filter(
                User.first_join >= yesterday
            ).count()
            health_info['recent_activity']['generations'] = session.query(Generation).filter(
                Generation.created_at >= yesterday
            ).count()
            health_info['recent_activity']['images'] = session.query(Image).filter(
                Image.created_at >= yesterday
            ).count()
        except Exception as e:
            health_info['errors'].append(f"Recent activity check failed: {e}")

        return health_info
    except Exception as e:
        logger.error(f"Error checking DB health: {e}")
        return {
            'status': 'error',
            'connection_test': False,
            'errors': [str(e)]
        }