"""Admin statistics and analytics handlers"""
# Handlers for displaying subscription, payment, and usage statistics
# All functions extracted with 100% logic and naming preservation

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.constants import ChatType
from telegram.ext import ContextTypes
from models import Session, User
from models.content import Generation, Image
from config.settings import ADMIN_IDS
from utils.decorators import admin_only, rate_limit
from utils.helpers import safe_edit_message_text, admin_menu_keyboard
import logging
import time
from datetime import datetime, timedelta
from sqlalchemy import or_, and_

logger = logging.getLogger(__name__)

class PerformanceMonitor:
    """
    Class for monitoring performance of various call methods
    """
    def __init__(self):
        self.stats = {
            'async_success': 0,
            'async_failure': 0,
            'sync_success': 0,
            'sync_failure': 0,
            'worker_success': 0,
            'worker_failure': 0,
            'total_requests': 0,
            'avg_response_time': {},
            'last_reset': time.time()
        }

    def record_success(self, method: str, response_time: float):
        """Records successful call"""
        self.stats[f'{method}_success'] += 1
        self.stats['total_requests'] += 1

        if method not in self.stats['avg_response_time']:
            self.stats['avg_response_time'][method] = []

        self.stats['avg_response_time'][method].append(response_time)

        # Keep only the last 100 records for each method
        if len(self.stats['avg_response_time'][method]) > 100:
            self.stats['avg_response_time'][method] = self.stats['avg_response_time'][method][-100:]

    def record_failure(self, method: str):
        """Records failed call"""
        self.stats[f'{method}_failure'] += 1
        self.stats['total_requests'] += 1

    def get_stats(self) -> dict:
        """Returns performance statistics"""
        stats = self.stats.copy()

        # Calculate average response times
        for method, times in self.stats['avg_response_time'].items():
            if times:
                stats[f'{method}_avg_time'] = sum(times) / len(times)
                stats[f'{method}_min_time'] = min(times)
                stats[f'{method}_max_time'] = max(times)
            else:
                stats[f'{method}_avg_time'] = 0
                stats[f'{method}_min_time'] = 0
                stats[f'{method}_max_time'] = 0

        # Calculate success percentages
        for method in ['async', 'sync', 'worker']:
            total = stats[f'{method}_success'] + stats[f'{method}_failure']
            if total > 0:
                stats[f'{method}_success_rate'] = (stats[f'{method}_success'] / total) * 100
            else:
                stats[f'{method}_success_rate'] = 0

        return stats

    def reset_stats(self):
        """Resets statistics"""
        self.stats = {
            'async_success': 0,
            'async_failure': 0,
            'sync_success': 0,
            'sync_failure': 0,
            'worker_success': 0,
            'worker_failure': 0,
            'total_requests': 0,
            'avg_response_time': {},
            'last_reset': time_module.time()
        }

    def log_stats(self):
        """Logs current statistics"""
        stats = self.get_stats()
        logger.info(f"[PERFORMANCE] Performance statistics:")
        logger.info(f"[PERFORMANCE] Total requests: {stats['total_requests']}")
        logger.info(f"[PERFORMANCE] Async: {stats['async_success_rate']:.1f}% success, {stats.get('async_avg_time', 0):.2f}s average time")
        logger.info(f"[PERFORMANCE] Sync: {stats['sync_success_rate']:.1f}% success, {stats.get('sync_avg_time', 0):.2f}s average time")
        logger.info(f"[PERFORMANCE] Worker: {stats['worker_success_rate']:.1f}% success, {stats.get('worker_avg_time', 0):.2f}s average time")

performance_monitor = PerformanceMonitor()

async def log_performance_stats_periodically():
    """
    Periodically logs performance statistics (every 30 minutes)
    """
    while True:
        try:
            await asyncio.sleep(30 * 60)  # 30 minutes
            performance_monitor.log_stats()
        except Exception as e:
            logger.error(f"Error logging statistics: {e}")

def get_performance_stats() -> dict:
    """
    Returns current performance statistics for admins
    """
    return performance_monitor.get_stats()


@admin_only
async def admin_subscription_stats_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Shows subscription statistics"""
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return
    query = update.callback_query
    await query.answer()

    session = Session()
    try:
        # Get statistics by subscription types
        total_users = session.query(User).count()

        # Telegram Payments subscriptions
        telegram_payments_active = session.query(User).filter(
            User.subscription_type == 'telegram_payments',
            User.telegram_payments_status == 'active',
            User.payment_status == 'paid',
            User.subscription_expires_at > datetime.utcnow()
        ).count()

        # Prodamus subscriptions are no longer used
        prodamus_active = 0

        admin_gifts_active = session.query(User).filter(
            User.subscription_type == 'admin_gift',
            User.admin_gift_expires_at > datetime.utcnow()
        ).count()

        referral_bonuses = session.query(User).filter(
            User.subscription_type == 'referral_bonus'
        ).count()

        free_users = session.query(User).filter(
            User.subscription_type == 'free'
        ).count()

        # Tariff statistics (only active systems)
        basic_count = session.query(User).filter(
            User.tariff == 'basic',
            or_(
                and_(User.subscription_type == 'telegram_payments', User.telegram_payments_status == 'active', User.subscription_expires_at > datetime.utcnow()),
                and_(User.subscription_type == 'admin_gift', User.admin_gift_expires_at > datetime.utcnow())
            )
        ).count()

        standard_count = session.query(User).filter(
            User.tariff == 'standard',
            or_(
                and_(User.subscription_type == 'telegram_payments', User.telegram_payments_status == 'active', User.subscription_expires_at > datetime.utcnow()),
                and_(User.subscription_type == 'admin_gift', User.admin_gift_expires_at > datetime.utcnow())
            )
        ).count()

        premium_count = session.query(User).filter(
            User.tariff == 'premium',
            or_(
                and_(User.subscription_type == 'telegram_payments', User.telegram_payments_status == 'active', User.subscription_expires_at > datetime.utcnow()),
                and_(User.subscription_type == 'admin_gift', User.admin_gift_expires_at > datetime.utcnow())
            )
        ).count()

        total_active_subscriptions = telegram_payments_active + prodamus_active + admin_gifts_active

        message_text = (
            f"📊 <b>Subscription Statistics</b>\n\n"
            f"👥 <b>Total users:</b> {total_users}\n\n"
            f"<b>By subscription types:</b>\n"
            f"📱 Telegram Payments: {telegram_payments_active}\n"
            f"🎁 Gift: {admin_gifts_active}\n"
            f"🎯 Referral bonuses: {referral_bonuses}\n"
            f"🆓 Free: {free_users}\n\n"
            f"<b>By tariffs:</b>\n"
            f"💎 Basic: {basic_count}\n"
            f"⭐ Standard: {standard_count}\n"
            f"🔥 Premium: {premium_count}\n\n"
            f"<b>Active subscriptions:</b> {total_active_subscriptions}\n"
            f"<i>Telegram Payments: {telegram_payments_active} | Gift: {admin_gifts_active}</i>"
        )

        keyboard = [
            [InlineKeyboardButton("🔄 Refresh", callback_data='admin_subscription_stats')],
            [InlineKeyboardButton("🔙 Back", callback_data='admin_subscription_management')]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)

        await query.edit_message_text(message_text, reply_markup=reply_markup, parse_mode='HTML')

    except Exception as e:
        logger.error(f"Error getting subscription statistics: {e}")
        await query.edit_message_text(
            "❌ Error getting subscription statistics.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data='admin_subscription_management')]])
        )
    finally:
        session.close()


@admin_only
async def admin_payments_stats_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Shows Telegram Payments statistics"""
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return
    query = update.callback_query
    await query.answer()

    session = Session()
    try:
        current_time = datetime.utcnow()

        # Telegram Payments statistics
        telegram_payments_active = session.query(User).filter(
            User.subscription_type == 'telegram_payments',
            User.telegram_payments_status == 'active',
            User.subscription_expires_at > current_time
        ).count()

        telegram_payments_expired = session.query(User).filter(
            User.subscription_type == 'telegram_payments',
            User.telegram_payments_status == 'expired'
        ).count()

        # Telegram Payments tariff statistics
        basic_tp = session.query(User).filter(
            User.subscription_type == 'telegram_payments',
            User.tariff == 'basic',
            User.telegram_payments_status == 'active',
            User.subscription_expires_at > current_time
        ).count()

        standard_tp = session.query(User).filter(
            User.subscription_type == 'telegram_payments',
            User.tariff == 'standard',
            User.telegram_payments_status == 'active',
            User.subscription_expires_at > current_time
        ).count()

        premium_tp = session.query(User).filter(
            User.subscription_type == 'telegram_payments',
            User.tariff == 'premium',
            User.telegram_payments_status == 'active',
            User.subscription_expires_at > current_time
        ).count()

        # Recent payments
        recent_payments = session.query(User).filter(
            User.subscription_type == 'telegram_payments',
            User.last_payment_date.isnot(None)
        ).order_by(User.last_payment_date.desc()).limit(5).all()

        message_text = (
            f"📱 <b>Telegram Payments Statistics</b>\n\n"
            f"<b>General statistics:</b>\n"
            f"✅ Active subscriptions: {telegram_payments_active}\n"
            f"❌ Expired subscriptions: {telegram_payments_expired}\n\n"
            f"<b>By tariffs:</b>\n"
            f"💎 Basic: {basic_tp}\n"
            f"⭐ Standard: {standard_tp}\n"
            f"🔥 Premium: {premium_tp}\n\n"
        )

        if recent_payments:
            message_text += "<b>Recent payments:</b>\n"
            for user in recent_payments:
                payment_date = user.last_payment_date.strftime('%d.%m.%Y %H:%M') if user.last_payment_date else "Unknown"
                tariff_display = user.tariff.upper() if user.tariff else "Unknown"
                message_text += f"• {user.telegram_id} | {tariff_display} | {payment_date}\n"
        else:
            message_text += "<b>No payments yet</b>"

        keyboard = [
            [InlineKeyboardButton("🔄 Refresh", callback_data='admin_payments_stats')],
            [InlineKeyboardButton("🔙 Back", callback_data='admin_telegram_payments')]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)

        await query.edit_message_text(message_text, reply_markup=reply_markup, parse_mode='HTML')

    except Exception as e:
        logger.error(f"Error getting Telegram Payments statistics: {e}")
        await query.edit_message_text(
            "❌ Error getting payment statistics.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data='admin_telegram_payments')]])
        )
    finally:
        session.close()


@admin_only
async def admin_prodamus_stats_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Shows Prodamus subscription statistics"""
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return
    query = update.callback_query
    await query.answer()

    session = Session()
    try:
        # Get statistics for Prodamus subscriptions
        current_time = datetime.utcnow()

        # Active Prodamus subscriptions
        active_prodamus = session.query(User).filter(
            User.subscription_type == 'prodamus',
            User.payment_status == 'paid',
            User.subscription_expires_at > current_time
        ).count()

        # Expired Prodamus subscriptions
        expired_prodamus = session.query(User).filter(
            User.subscription_type == 'prodamus',
            User.payment_status == 'paid',
            User.subscription_expires_at <= current_time
        ).count()

        # Cancelled subscriptions
        cancelled_prodamus = session.query(User).filter(
            User.subscription_type == 'prodamus',
            User.payment_status == 'cancelled'
        ).count()

        # Subscriptions awaiting payment
        pending_prodamus = session.query(User).filter(
            User.subscription_type == 'prodamus',
            User.payment_status == 'pending'
        ).count()

        # Tariff statistics among active Prodamus subscriptions
        active_basic = session.query(User).filter(
            User.subscription_type == 'prodamus',
            User.payment_status == 'paid',
            User.subscription_expires_at > current_time,
            User.tariff == 'basic'
        ).count()

        active_standard = session.query(User).filter(
            User.subscription_type == 'prodamus',
            User.payment_status == 'paid',
            User.subscription_expires_at > current_time,
            User.tariff == 'standard'
        ).count()

        active_premium = session.query(User).filter(
            User.subscription_type == 'prodamus',
            User.payment_status == 'paid',
            User.subscription_expires_at > current_time,
            User.tariff == 'premium'
        ).count()

        # General statistics
        total_prodamus = active_prodamus + expired_prodamus + cancelled_prodamus + pending_prodamus

        message_text = (
            f"📊 <b>Prodamus Statistics</b>\n\n"
            f"<b>General statistics:</b>\n"
            f"📈 Total subscriptions: {total_prodamus}\n"
            f"✅ Active: {active_prodamus}\n"
            f"⏰ Expired: {expired_prodamus}\n"
            f"❌ Cancelled: {cancelled_prodamus}\n"
            f"🔄 Pending: {pending_prodamus}\n\n"
            f"<b>Active by tariffs:</b>\n"
            f"💎 Basic: {active_basic}\n"
            f"⭐ Standard: {active_standard}\n"
            f"🔥 Premium: {active_premium}\n\n"
            f"<b>Conversion:</b>\n"
            f"📊 Activity: {(active_prodamus/total_prodamus*100):.1f}%" if total_prodamus > 0 else "📊 Activity: 0%"
        )

        keyboard = [
            [InlineKeyboardButton("🔄 Refresh", callback_data='admin_prodamus_stats')],
            [InlineKeyboardButton("🔙 Back", callback_data='admin_subscription_management')]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)

        await query.edit_message_text(message_text, reply_markup=reply_markup, parse_mode='HTML')

    except Exception as e:
        logger.error(f"Error getting Prodamus statistics: {e}")
        await query.edit_message_text(
            "❌ Error getting Prodamus statistics.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data='admin_subscription_management')]])
        )
    finally:
        session.close()


@rate_limit(max_calls=5, time_frame=60)
@admin_only
async def admin_stats_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    session = Session()
    try:
        total_users = session.query(User).count()
        users_with_access = session.query(User).filter_by(has_access=True).count()
        stats_message = f"Total users: {total_users}\n"
        stats_message += f"Users with access: {users_with_access}\n"
        stats_message += f"Request time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
        await safe_edit_message_text(query, stats_message, reply_markup=admin_menu_keyboard())
    except Exception as e:
        logger.error(f"Error getting statistics: {e}")
        await safe_edit_message_text(query, "An error occurred while getting statistics.",
                                     reply_markup=admin_menu_keyboard())
    finally:
        session.close()


@rate_limit(max_calls=5, time_frame=60)
@admin_only
async def admin_hourly_report_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Generates hourly report on demand"""
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return

    query = update.callback_query
    await query.answer()

    session = Session()
    try:
        # Get data for last hour
        now = datetime.utcnow()
        hour_ago = now - timedelta(hours=1)

        # User statistics for hour
        new_users_hour = session.query(User).filter(User.first_join >= hour_ago).count()
        active_users_hour = session.query(User).filter(User.last_activity >= hour_ago).count()

        # Generation statistics for hour
        generations_hour = session.query(Generation).filter(Generation.created_at >= hour_ago).count()
        images_hour = session.query(Image).filter(Image.created_at >= hour_ago).count()

        # Performance statistics
        perf_stats = get_performance_stats()

        report_text = f"""⏰ <b>Hourly Report</b>
📅 Period: {hour_ago.strftime('%H:%M')} - {now.strftime('%H:%M')}

👥 <b>Users:</b>
• New: {new_users_hour}
• Active: {active_users_hour}

📝 <b>Generations:</b>
• Text: {generations_hour}
• Images: {images_hour}

⚡ <b>Performance:</b>
• Total requests: {perf_stats.get('total_requests', 0)}
• Async success: {perf_stats.get('async_success_rate', 0):.1f}%
• Sync success: {perf_stats.get('sync_success_rate', 0):.1f}%
• Worker success: {perf_stats.get('worker_success_rate', 0):.1f}%

🕐 Generation time: {now.strftime('%d.%m.%Y %H:%M:%S')}"""

        await safe_edit_message_text(query, report_text, reply_markup=admin_menu_keyboard())

    except Exception as e:
        logger.error(f"Error generating hourly report: {e}")
        await safe_edit_message_text(query, "❌ Error generating hourly report.",
                                   reply_markup=admin_menu_keyboard())
    finally:
        session.close()


@rate_limit(max_calls=5, time_frame=60)
@admin_only
async def admin_daily_report_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Generates daily report on demand"""
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return

    query = update.callback_query
    await query.answer()

    session = Session()
    try:
        # Get data for last 24 hours
        now = datetime.utcnow()
        day_ago = now - timedelta(days=1)

        # User statistics for day
        new_users_day = session.query(User).filter(User.first_join >= day_ago).count()
        active_users_day = session.query(User).filter(User.last_activity >= day_ago).count()
        paid_users_day = session.query(User).filter(
            User.payment_status == 'paid',
            User.tariff_purchased_at >= day_ago
        ).count()

        # Generation statistics for day
        generations_day = session.query(Generation).filter(Generation.created_at >= day_ago).count()
        lesson_plans_day = session.query(Generation).filter(
            Generation.created_at >= day_ago,
            Generation.generation_type == 'lesson_plan'
        ).count()
        exercises_day = session.query(Generation).filter(
            Generation.created_at >= day_ago,
            Generation.generation_type == 'exercises'
        ).count()
        games_day = session.query(Generation).filter(
            Generation.created_at >= day_ago,
            Generation.generation_type == 'games'
        ).count()
        images_day = session.query(Image).filter(Image.created_at >= day_ago).count()

        # Performance statistics
        perf_stats = get_performance_stats()

        # Approximate revenue
        estimated_revenue = paid_users_day * 500  # Average tariff cost

        report_text = f"""📅 <b>Daily Report</b>
📅 Period: {day_ago.strftime('%d.%m %H:%M')} - {now.strftime('%d.%m %H:%M')}

👥 <b>Users:</b>
• New: {new_users_day}
• Active: {active_users_day}
• New subscriptions: {paid_users_day}

📝 <b>Generations:</b>
• Lesson plans: {lesson_plans_day}
• Exercises: {exercises_day}
• Games: {games_day}
• Images: {images_day}
• Total text: {generations_day}

💰 <b>Revenue:</b>
• Estimated revenue: {estimated_revenue}₽

⚡ <b>Performance:</b>
• Total requests: {perf_stats.get('total_requests', 0)}
• Async success: {perf_stats.get('async_success_rate', 0):.1f}%
• Sync success: {perf_stats.get('sync_success_rate', 0):.1f}%
• Worker success: {perf_stats.get('worker_success_rate', 0):.1f}%

🕐 Generation time: {now.strftime('%d.%m.%Y %H:%M:%S')}"""

        await safe_edit_message_text(query, report_text, reply_markup=admin_menu_keyboard())

    except Exception as e:
        logger.error(f"Error generating daily report: {e}")
        await safe_edit_message_text(query, "❌ Error generating daily report.",
                                   reply_markup=admin_menu_keyboard())
    finally:
        session.close()


@rate_limit(max_calls=5, time_frame=60)
@admin_only
async def admin_payment_stats_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Shows payment and subscription statistics"""
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return

    query = update.callback_query
    await query.answer()

    session = Session()
    try:
        now = datetime.utcnow()
        month_ago = now - timedelta(days=30)
        week_ago = now - timedelta(days=7)

        # General user statistics
        total_users = session.query(User).count()
        users_with_access = session.query(User).filter_by(has_access=True).count()
        users_with_paid_access = session.query(User).filter_by(payment_status='paid').count()

        # Subscription statistics (if subscription fields exist)
        try:
            active_subscriptions = session.query(User).filter(
                User.subscription_expires_at.isnot(None),
                User.subscription_expires_at > now
            ).count()
        except:
            active_subscriptions = 0

        try:
            expired_subscriptions = session.query(User).filter(
                User.subscription_expires_at.isnot(None),
                User.subscription_expires_at <= now
            ).count()
        except:
            expired_subscriptions = 0

        # New users for period
        new_users_week = session.query(User).filter(User.first_join >= week_ago).count()
        new_users_month = session.query(User).filter(User.first_join >= month_ago).count()

        # User activity
        active_users_week = session.query(User).filter(User.last_activity >= week_ago).count()

        # Payment status statistics
        paid_users = session.query(User).filter_by(payment_status='paid').count()
        pending_users = session.query(User).filter_by(payment_status='pending').count()
        failed_users = session.query(User).filter_by(payment_status='failed').count()
        cancelled_users = session.query(User).filter_by(payment_status='cancelled').count()

        # Tariff statistics
        basic_users = session.query(User).filter_by(tariff='basic').count()
        standard_users = session.query(User).filter_by(tariff='standard').count()
        premium_users = session.query(User).filter_by(tariff='premium').count()

        # Approximate revenue calculation (if tariff information exists)
        estimated_monthly_revenue = users_with_paid_access * 500  # Estimated cost

        report_text = f"""💰 <b>Payment Statistics</b>

👥 <b>Users:</b>
• Total users: {total_users}
• With access: {users_with_access}
• With paid access: {users_with_paid_access}

💳 <b>Payment Statuses:</b>
• Paid: {paid_users}
• Pending payment: {pending_users}
• Failed payments: {failed_users}
• Cancelled: {cancelled_users}

📊 <b>Subscriptions:</b>
• Active subscriptions: {active_subscriptions}
• Expired subscriptions: {expired_subscriptions}

🎯 <b>Tariffs:</b>
• Basic: {basic_users}
• Standard: {standard_users}
• Premium: {premium_users}

📈 <b>Growth Over Period:</b>
• New in week: {new_users_week}
• New in month: {new_users_month}
• Active in week: {active_users_week}

💰 <b>Estimated Revenue:</b>
• Monthly: ~{estimated_monthly_revenue:,}₽

🕐 Generation time: {now.strftime('%d.%m.%Y %H:%M:%S')}"""

        await safe_edit_message_text(query, report_text, reply_markup=admin_menu_keyboard())

    except Exception as e:
        logger.error(f"Error generating payment statistics: {e}")
        await safe_edit_message_text(query, "❌ Error generating payment statistics.",
                                   reply_markup=admin_menu_keyboard())
    finally:
        session.close()
