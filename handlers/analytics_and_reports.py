# NOTE: Functions copied 1:1 from legacy files without modifications.
# Only imports were added to satisfy references. Do not edit function bodies.

import logging
from datetime import datetime, timedelta
from sqlalchemy import func
from openpyxl import Workbook
from openpyxl.styles import Font, Alignment, PatternFill
from openpyxl.chart import BarChart, Reference

from models import Session, User, Generation, Image, ChannelMember
from models.payments import RefundsHistory, PaymentsHistory

logger = logging.getLogger(__name__)

# --- Copied functions start (do not modify bodies) ---

# collect_comprehensive_statistics (from 0898_2.py lines 2883-3041)
def collect_comprehensive_statistics():
    """Collects all available statistics for extended Excel report"""
    try:
        session = Session()
        try:
            now = datetime.utcnow()
            week_ago = now - timedelta(days=7)
            month_ago = now - timedelta(days=30)

            stats = {}

            # User statistics
            stats['total_users'] = session.query(User).count()
            stats['active_users'] = session.query(User).filter(
                User.has_paid_access == True
            ).count()
            stats['new_users_week'] = session.query(User).filter(
                User.join_date >= week_ago
            ).count()
            stats['new_users_month'] = session.query(User).filter(
                User.join_date >= month_ago
            ).count()

            # Generation statistics
            stats['total_generations'] = session.query(Generation).count()
            stats['generations_week'] = session.query(Generation).filter(
                Generation.created_at >= week_ago
            ).count()
            stats['generations_month'] = session.query(Generation).filter(
                Generation.created_at >= month_ago
            ).count()

            # Image statistics
            stats['total_images'] = session.query(Image).count()
            stats['images_week'] = session.query(Image).filter(
                Image.created_at >= week_ago
            ).count()
            stats['images_month'] = session.query(Image).filter(
                Image.created_at >= month_ago
            ).count()

            # Payment statistics
            stats['total_payments'] = session.query(PaymentsHistory).count()
            stats['successful_payments'] = session.query(PaymentsHistory).filter(
                PaymentsHistory.status == 'success'
            ).count()

            # Refund statistics
            stats['total_refunds'] = session.query(RefundsHistory).count()

            # Channel member statistics
            stats['channel_members'] = session.query(ChannelMember).count()

            # Tariff distribution
            tariff_stats = session.query(
                User.tariff,
                func.count(User.id).label('count')
            ).filter(User.tariff.isnot(None)).group_by(User.tariff).all()

            stats['tariff_distribution'] = {tariff: count for tariff, count in tariff_stats}

            return stats

        finally:
            session.close()

    except Exception as e:
        logger.error(f"Error collecting statistics: {e}")
        return {}


# add_subscription_analysis_sheet (from 0898_3.py lines 1-204)
def add_subscription_analysis_sheet(workbook, stats):
    """Creates a sheet with subscription and revenue analysis (updated version with real data)"""
    try:
        sheet = workbook.create_sheet(title="Subscription Analysis")

        # Header
        sheet['A1'] = "Subscription Analysis Report"
        sheet['A1'].font = Font(bold=True, size=14)
        sheet['A1'].alignment = Alignment(horizontal='center')
        sheet.merge_cells('A1:E1')

        # Statistics
        sheet['A3'] = "Metric"
        sheet['B3'] = "Value"
        sheet['A3'].font = Font(bold=True)
        sheet['B3'].font = Font(bold=True)

        metrics = [
            ("Total Users", stats.get('total_users', 0)),
            ("Active Subscriptions", stats.get('active_users', 0)),
            ("New Users (Week)", stats.get('new_users_week', 0)),
            ("New Users (Month)", stats.get('new_users_month', 0)),
            ("Total Generations", stats.get('total_generations', 0)),
            ("Generations (Week)", stats.get('generations_week', 0)),
            ("Generations (Month)", stats.get('generations_month', 0)),
            ("Total Images", stats.get('total_images', 0)),
            ("Images (Week)", stats.get('images_week', 0)),
            ("Images (Month)", stats.get('images_month', 0)),
            ("Total Payments", stats.get('total_payments', 0)),
            ("Successful Payments", stats.get('successful_payments', 0)),
            ("Total Refunds", stats.get('total_refunds', 0)),
        ]

        row = 4
        for metric, value in metrics:
            sheet[f'A{row}'] = metric
            sheet[f'B{row}'] = value
            row += 1

        # Tariff distribution
        sheet['A20'] = "Tariff Distribution"
        sheet['A20'].font = Font(bold=True)
        sheet['A21'] = "Tariff"
        sheet['B21'] = "Users"

        row = 22
        for tariff, count in stats.get('tariff_distribution', {}).items():
            sheet[f'A{row}'] = tariff
            sheet[f'B{row}'] = count
            row += 1

        # Auto-adjust column widths
        sheet.column_dimensions['A'].width = 25
        sheet.column_dimensions['B'].width = 15

    except Exception as e:
        logger.error(f"Error creating subscription analysis sheet: {e}")


# add_channel_members_sheet (from 0898_2.py lines 3139-3162)
def add_channel_members_sheet(workbook):
    """Creates a sheet with channel members information"""
    try:
        session = Session()
        try:
            sheet = workbook.create_sheet(title="Channel Users")

            # Header
            sheet['A1'] = "User ID"
            sheet['B1'] = "Channel ID"
            sheet['C1'] = "Joined At"
            sheet['A1'].font = Font(bold=True)
            sheet['B1'].font = Font(bold=True)
            sheet['C1'].font = Font(bold=True)

            # Get members
            members = session.query(ChannelMember).limit(1000).all()

            row = 2
            for member in members:
                sheet[f'A{row}'] = member.user_id
                sheet[f'B{row}'] = member.channel_id
                sheet[f'C{row}'] = member.joined_at.strftime('%Y-%m-%d %H:%M:%S') if member.joined_at else 'Unknown'
                row += 1

            # Auto-adjust column widths
            sheet.column_dimensions['A'].width = 15
            sheet.column_dimensions['B'].width = 15
            sheet.column_dimensions['C'].width = 25

        finally:
            session.close()

    except Exception as e:
        logger.error(f"Error creating channel members sheet: {e}")


# migrate_and_update_user_data (from 0898_2.py lines 3165-3228)
def migrate_and_update_user_data():
    """Updates user caches and fills in missing data"""
    try:
        session = Session()
        try:
            users = session.query(User).all()

            updated_count = 0
            for user in users:
                updated = False

                # Ensure username is set
                if not user.username:
                    # Try to get username from another source
                    # Placeholder for actual migration logic
                    pass

                if updated:
                    updated_count += 1

            session.commit()
            logger.info(f"Updated {updated_count} users")

        finally:
            session.close()

    except Exception as e:
        logger.error(f"Error migrating user data: {e}")


# add_refunds_analysis_sheet (from 0898_2.py lines 3231-3343)
def add_refunds_analysis_sheet(workbook):
    """Creates a sheet with refund analysis"""
    try:
        session = Session()
        try:
            sheet = workbook.create_sheet(title="Refunds Analysis")

            # Header
            sheet['A1'] = "Payment ID"
            sheet['B1'] = "User ID"
            sheet['C1'] = "Amount"
            sheet['D1'] = "Status"
            sheet['E1'] = "Created At"
            sheet['F1'] = "Processed At"
            sheet['A1'].font = Font(bold=True)
            sheet['B1'].font = Font(bold=True)
            sheet['C1'].font = Font(bold=True)
            sheet['D1'].font = Font(bold=True)
            sheet['E1'].font = Font(bold=True)
            sheet['F1'].font = Font(bold=True)

            # Get refunds
            refunds = session.query(RefundsHistory).limit(500).all()

            row = 2
            for refund in refunds:
                sheet[f'A{row}'] = refund.payment_id
                sheet[f'B{row}'] = refund.user_id
                sheet[f'C{row}'] = refund.amount
                sheet[f'D{row}'] = refund.status
                sheet[f'E{row}'] = refund.created_at.strftime('%Y-%m-%d %H:%M:%S') if refund.created_at else 'Unknown'
                sheet[f'F{row}'] = refund.processed_at.strftime('%Y-%m-%d %H:%M:%S') if refund.processed_at else 'Not processed'
                row += 1

            # Auto-adjust column widths
            sheet.column_dimensions['A'].width = 20
            sheet.column_dimensions['B'].width = 15
            sheet.column_dimensions['C'].width = 10
            sheet.column_dimensions['D'].width = 12
            sheet.column_dimensions['E'].width = 25
            sheet.column_dimensions['F'].width = 25

        finally:
            session.close()

    except Exception as e:
        logger.error(f"Error creating refunds analysis sheet: {e}")


# add_dashboard_sheet (from 0898_2.py lines 3346-3456)
def add_dashboard_sheet(workbook, stats):
    """Creates a dashboard sheet with key metrics"""
    try:
        sheet = workbook.create_sheet(title="Dashboard")

        # Title
        sheet['A1'] = "Bot Dashboard"
        sheet['A1'].font = Font(bold=True, size=16)
        sheet['A1'].alignment = Alignment(horizontal='center')
        sheet.merge_cells('A1:D1')

        # Key Metrics
        metrics = [
            ("Total Users", stats.get('total_users', 0), 'A3'),
            ("Active Subscriptions", stats.get('active_users', 0), 'A5'),
            ("Total Generations", stats.get('total_generations', 0), 'C3'),
            ("Total Images", stats.get('total_images', 0), 'C5'),
        ]

        for metric, value, cell in metrics:
            sheet[cell] = metric
            sheet[cell].font = Font(bold=True)
            value_cell = cell.replace('A', 'B').replace('C', 'D')
            sheet[value_cell] = value
            sheet[value_cell].font = Font(size=12, color='0066CC')

        # Summary
        sheet['A8'] = "Summary"
        sheet['A8'].font = Font(bold=True)

        summary_text = (
            f"Report generated: {datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S')}\n"
            f"Active users: {stats.get('active_users', 0)} out of {stats.get('total_users', 0)} total\n"
            f"Generation activity: {stats.get('generations_week', 0)} this week"
        )

        sheet['A9'] = summary_text
        sheet['A9'].alignment = Alignment(wrap_text=True)

        # Auto-adjust column widths
        sheet.column_dimensions['A'].width = 20
        sheet.column_dimensions['B'].width = 15
        sheet.column_dimensions['C'].width = 20
        sheet.column_dimensions['D'].width = 15

    except Exception as e:
        logger.error(f"Error creating dashboard sheet: {e}")


# add_users_detailed_sheet (from 0898_2.py lines 3459-3600)
def add_users_detailed_sheet(workbook):
    """Creates an extended sheet with users"""
    try:
        session = Session()
        try:
            sheet = workbook.create_sheet(title="Users Detailed")

            # Header
            headers = [
                "User ID", "Username", "Join Date", "Has Paid Access",
                "Tariff", "Subscription Type", "Expires At"
            ]

            for col, header in enumerate(headers, start=1):
                cell = sheet.cell(row=1, column=col)
                cell.value = header
                cell.font = Font(bold=True)

            # Get users
            users = session.query(User).limit(1000).all()

            row = 2
            for user in users:
                sheet.cell(row=row, column=1).value = user.telegram_id
                sheet.cell(row=row, column=2).value = user.username
                sheet.cell(row=row, column=3).value = user.join_date.strftime('%Y-%m-%d %H:%M:%S') if user.join_date else 'Unknown'
                sheet.cell(row=row, column=4).value = 'Yes' if user.has_paid_access else 'No'
                sheet.cell(row=row, column=5).value = user.tariff
                sheet.cell(row=row, column=6).value = user.subscription_type
                sheet.cell(row=row, column=7).value = (
                    user.subscription_expires_at.strftime('%Y-%m-%d') if user.subscription_expires_at else 'Unknown'
                )
                row += 1

            # Auto-adjust column widths
            for col in range(1, 8):
                sheet.column_dimensions[chr(64 + col)].width = 15

        finally:
            session.close()

    except Exception as e:
        logger.error(f"Error creating users detailed sheet: {e}")


# add_activity_sheet (from 0898_2.py lines 3603-3730)
def add_activity_sheet(workbook, stats):
    """Creates a sheet with activity analysis"""
    try:
        session = Session()
        try:
            sheet = workbook.create_sheet(title="Activity Analysis")

            # Header
            sheet['A1'] = "Activity Analysis Report"
            sheet['A1'].font = Font(bold=True, size=14)
            sheet['A1'].alignment = Alignment(horizontal='center')
            sheet.merge_cells('A1:D1')

            # Activity metrics
            sheet['A3'] = "Metric"
            sheet['B3'] = "Value"
            sheet['A3'].font = Font(bold=True)
            sheet['B3'].font = Font(bold=True)

            activity_metrics = [
                ("Total Generations", stats.get('total_generations', 0)),
                ("Generations This Week", stats.get('generations_week', 0)),
                ("Generations This Month", stats.get('generations_month', 0)),
                ("Total Images", stats.get('total_images', 0)),
                ("Images This Week", stats.get('images_week', 0)),
                ("Images This Month", stats.get('images_month', 0)),
            ]

            row = 4
            for metric, value in activity_metrics:
                sheet[f'A{row}'] = metric
                sheet[f'B{row}'] = value
                row += 1

            # Auto-adjust column widths
            sheet.column_dimensions['A'].width = 25
            sheet.column_dimensions['B'].width = 15

        finally:
            session.close()

    except Exception as e:
        logger.error(f"Error creating activity sheet: {e}")


# add_referrals_sheet (from 0898_2.py lines 3733-3804)
def add_referrals_sheet(workbook, stats):
    """Creates a sheet with referral statistics"""
    try:
        session = Session()
        try:
            sheet = workbook.create_sheet(title="Referrals")

            # Header
            sheet['A1'] = "Referral Statistics"
            sheet['A1'].font = Font(bold=True, size=14)
            sheet['A1'].alignment = Alignment(horizontal='center')
            sheet.merge_cells('A1:D1')

            # Get users with referrals
            users_with_referrals = session.query(User).filter(
                User.referred_by.isnot(None)
            ).all()

            # Count referrals
            referral_counts = {}
            for user in users_with_referrals:
                referrer = user.referred_by
                if referrer:
                    referral_counts[referrer] = referral_counts.get(referrer, 0) + 1

            # Top referrers
            sheet['A3'] = "Referrer ID"
            sheet['B3'] = "Referrals Count"
            sheet['A3'].font = Font(bold=True)
            sheet['B3'].font = Font(bold=True)

            row = 4
            for referrer, count in sorted(referral_counts.items(), key=lambda x: x[1], reverse=True)[:50]:
                sheet[f'A{row}'] = referrer
                sheet[f'B{row}'] = count
                row += 1

            sheet[f'A{row+1}'] = "Total Referred Users"
            sheet[f'B{row+1}'] = len(users_with_referrals)
            sheet[f'A{row+1}'].font = Font(bold=True)

            # Auto-adjust column widths
            sheet.column_dimensions['A'].width = 15
            sheet.column_dimensions['B'].width = 15

        finally:
            session.close()

    except Exception as e:
        logger.error(f"Error creating referrals sheet: {e}")


# add_charts_to_dashboard (from 0898_2.py lines 3807-3916)
def add_charts_to_dashboard(sheet, stats):
    """Adds charts to Dashboard sheet"""
    try:
        # This is a placeholder for adding charts
        # In a full implementation, this would create charts using openpyxl

        # Example: Create a bar chart for tariff distribution
        tariff_dist = stats.get('tariff_distribution', {})

        if tariff_dist:
            # Find first empty row after data
            row = 20

            sheet[f'A{row}'] = "Tariff Distribution"
            sheet[f'A{row}'].font = Font(bold=True)
            row += 1

            for tariff, count in tariff_dist.items():
                sheet[f'A{row}'] = tariff
                sheet[f'B{row}'] = count
                row += 1

            # Note: Chart creation would require additional setup
            # This is kept simple to avoid complexity in the migration

    except Exception as e:
        logger.error(f"Error adding charts to dashboard: {e}")
