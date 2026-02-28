def collect_comprehensive_statistics():
    """Collects all available statistics for extended Excel report"""
    session = Session()
    try:
        now = datetime.utcnow()
        today = now.date()
        week_ago = now - timedelta(days=7)
        month_ago = now - timedelta(days=30)

        stats = {}

        # === GENERAL STATISTICS ===
        stats['general'] = {
            'total_users': session.query(User).count(),
            'active_users_week': session.query(User).filter(User.first_join >= week_ago).count(),
            'active_users_month': session.query(User).filter(User.first_join >= month_ago).count(),
            'users_with_access': session.query(User).filter(User.has_access == True).count(),
            'total_generations': session.query(Generation).count(),
            'total_images': session.query(Image).count(),
            'total_referrals': session.query(User).filter(User.invited_by.isnot(None)).count(),
            'generation_date': now.strftime('%Y-%m-%d %H:%M:%S')
        }

        # === SUBSCRIPTION STATISTICS ===
        # Fixing queries according to real DB structure
        stats['subscriptions'] = {
            'telegram_payments_active': session.query(User).filter(
                User.subscription_type == 'telegram_payments',
                User.telegram_payments_status == 'active',
                User.payment_status == 'paid',
                User.subscription_expires_at > now
            ).count(),
            'prodamus_active': 0,  # Prodamus is no longer used
            'admin_gifts_active': session.query(User).filter(
                User.has_access == True,
                User.payment_status.is_(None)  # Gift subscriptions without payments
            ).count(),
            'free_users': session.query(User).filter(
                User.has_access == False
            ).count(),
            'basic_users': session.query(User).filter(User.tariff == 'basic').count(),
            'standard_users': session.query(User).filter(User.tariff == 'standard').count(),
            'premium_users': session.query(User).filter(User.tariff == 'premium').count(),
        }

        # === ACTIVITY STATISTICS ===
        stats['activity'] = {
            'generations_today': session.query(Generation).filter(
                Generation.created_at >= today
            ).count(),
            'generations_week': session.query(Generation).filter(
                Generation.created_at >= week_ago
            ).count(),
            'generations_month': session.query(Generation).filter(
                Generation.created_at >= month_ago
            ).count(),
            'images_today': session.query(Image).filter(
                Image.created_at >= today
            ).count(),
            'images_week': session.query(Image).filter(
                Image.created_at >= week_ago
            ).count(),
            'images_month': session.query(Image).filter(
                Image.created_at >= month_ago
            ).count(),
        }

        # === CONTENT TYPE STATISTICS ===
        try:
            from sqlalchemy import func
            content_types = session.query(
                Generation.generation_type,
                func.count(Generation.id).label('count')
            ).filter(
                Generation.generation_type.isnot(None)
            ).group_by(Generation.generation_type).all()

            stats['content_types'] = {
                content_type: count for content_type, count in content_types
            }

            # Language statistics
            languages = session.query(
                Generation.language,
                func.count(Generation.id).label('count')
            ).filter(
                Generation.language.isnot(None)
            ).group_by(Generation.language).all()

            stats['languages'] = {
                language: count for language, count in languages
            }
        except Exception as e:
            logger.warning(f"Failed to collect content type statistics: {e}")
            stats['content_types'] = {}
            stats['languages'] = {}

        # === REFERRAL STATISTICS ===
        stats['referrals'] = {
            'total_bonuses': session.query(ReferralBonus).count(),
            'active_bonuses': session.query(ReferralBonus).filter(
                ReferralBonus.used_count < ReferralBonus.amount
            ).count(),
            'generation_bonuses': session.query(ReferralBonus).filter(
                ReferralBonus.bonus_type == 'generation'
            ).count(),
            'image_bonuses': session.query(ReferralBonus).filter(
                ReferralBonus.bonus_type == 'image'
            ).count(),
        }

        # === TEMPORAL STATISTICS (by days for the last month) ===
        daily_stats = []
        for i in range(30):
            day = today - timedelta(days=i)
            day_start = datetime.combine(day, datetime.min.time())
            day_end = day_start + timedelta(days=1)

            daily_data = {
                'date': day.strftime('%Y-%m-%d'),
                'new_users': session.query(User).filter(
                    User.first_join >= day_start,
                    User.first_join < day_end
                ).count(),
                'generations': session.query(Generation).filter(
                    Generation.created_at >= day_start,
                    Generation.created_at < day_end
                ).count(),
                'images': session.query(Image).filter(
                    Image.created_at >= day_start,
                    Image.created_at < day_end
                ).count(),
            }
            daily_stats.append(daily_data)

        stats['daily_trends'] = daily_stats

        # === TOP USERS ===
        top_inviters = session.query(User).filter(
            User.invites_count > 0
        ).order_by(User.invites_count.desc()).limit(10).all()

        stats['top_inviters'] = [
            {
                'username': user.username or f"ID{user.telegram_id}",
                'invites_count': user.invites_count,
                'first_name': user.first_name or '',
                'last_name': user.last_name or ''
            }
            for user in top_inviters
        ]

        return stats

    except Exception as e:
        logger.error(f"Error collecting statistics: {e}")
        return {}
    finally:
        session.close()


def record_generation_with_details(user_id: int, generation_type: str, language: str, content: str = "", user_data: dict = None):
    """Records generation with detailed information for analytics"""
    session = Session()
    try:
        user = session.query(User).filter(User.telegram_id == user_id).first()
        if not user:
            logger.error(f"User {user_id} not found when recording generation")
            return False

        # First try to use referral bonus
        bonus_used = use_referral_bonus(user_id, 'generation')

        if not bonus_used:
            # Record detailed generation
            generation = Generation(
                user_id=user.id,
                generation_type=generation_type,
                language=language,
                content_length=len(content) if content else 0,
                parameters=json.dumps(user_data) if user_data else None
            )
            session.add(generation)

            # Update counter cache
            user.total_generations = (user.total_generations or 0) + 1

        # Update last activity
        user.last_activity = datetime.utcnow()

        session.commit()
        logger.info(f"Recorded generation {generation_type} ({language}) for user {user_id}")
        return True

    except Exception as e:
        logger.error(f"Error recording generation: {e}")
        session.rollback()
        return False
    finally:
        session.close()


def record_image_with_details(user_id: int, prompt: str, language: str, image_url: str = ""):
    """Records image generation with detailed information"""
    session = Session()
    try:
        user = session.query(User).filter(User.telegram_id == user_id).first()
        if not user:
            logger.error(f"User {user_id} not found when recording image")
            return False

        # First try to use referral bonus
        bonus_used = use_referral_bonus(user_id, 'image')

        if not bonus_used:
            # Record detailed image
            image = Image(
                user_id=user.id,
                prompt=prompt[:1000] if prompt else "",  # Limit length
                language=language,
                image_url=image_url
            )
            session.add(image)

            # Update counter cache
            user.total_images = (user.total_images or 0) + 1

        # Update last activity
        user.last_activity = datetime.utcnow()

        session.commit()
        logger.info(f"Recorded image ({language}) for user {user_id}")
        return True

    except Exception as e:
        logger.error(f"Error recording image: {e}")
        session.rollback()
        return False
    finally:
        session.close()


def update_user_activity(user_id: int):
    """Updates user's last activity time"""
    session = Session()
    try:
        user = session.query(User).filter(User.telegram_id == user_id).first()
        if user:
            user.last_activity = datetime.utcnow()
            session.commit()
    except Exception as e:
        logger.error(f"Error updating activity for user {user_id}: {e}")
    finally:
        session.close()


def add_channel_members_sheet(workbook):
    sheet = workbook.create_sheet(title="Channel Users")
    headers = ["ID", "User ID", "Username", "First Name", "Last Name", "Status", "Join Date",
               "Last Status Change"]
    for col, header in enumerate(headers, start=1):
        cell = sheet.cell(row=1, column=col, value=header)
        cell.font = Font(bold=True)

    session = Session()
    try:
        members = session.query(ChannelMember).all()
        for row, member in enumerate(members, start=2):
            sheet.cell(row=row, column=1, value=member.id)
            sheet.cell(row=row, column=2, value=member.user_id)
            sheet.cell(row=row, column=3, value=member.username)
            sheet.cell(row=row, column=4, value=member.first_name)
            sheet.cell(row=row, column=5, value=member.last_name)
            sheet.cell(row=row, column=6, value=member.status)
            sheet.cell(row=row, column=7,
                       value=member.joined_date.strftime("%Y-%m-%d %H:%M:%S") if member.joined_date else "")
            sheet.cell(row=row, column=8, value=member.last_status_change.strftime(
                "%Y-%m-%d %H:%M:%S") if member.last_status_change else "")
    finally:
        session.close()


def migrate_and_update_user_data():
    """Updates user caches and fills in missing data"""
    session = Session()
    try:
        logger.info("Starting user data migration...")

        users = session.query(User).all()
        updated_count = 0

        for user in users:
            updated = False

            # Update generation cache
            if user.total_generations is None:
                user.total_generations = session.query(Generation).filter(Generation.user_id == user.id).count()
                updated = True

            # Update image cache
            if user.total_images is None:
                user.total_images = session.query(Image).filter(Image.user_id == user.id).count()
                updated = True

            # Set last activity if not set
            if user.last_activity is None:
                # Look for the last generation or image
                last_generation = session.query(Generation).filter(
                    Generation.user_id == user.id
                ).order_by(Generation.created_at.desc()).first()

                last_image = session.query(Image).filter(
                    Image.user_id == user.id
                ).order_by(Image.created_at.desc()).first()

                last_activity = user.first_join  # Default to registration date

                if last_generation and last_generation.created_at > last_activity:
                    last_activity = last_generation.created_at

                if last_image and last_image.created_at > last_activity:
                    last_activity = last_image.created_at

                user.last_activity = last_activity
                updated = True

            # Set invited_by from invites table
            if user.invited_by is None:
                invite_record = session.query(Invite).filter(Invite.invited_user_id == user.id).first()
                if invite_record:
                    user.invited_by = invite_record.inviter_id
                    updated = True

            if updated:
                updated_count += 1

        session.commit()
        logger.info(f"Migration completed. Updated users: {updated_count}")
        return True

    except Exception as e:
        logger.error(f"Error during data migration: {e}")
        session.rollback()
        return False
    finally:
        session.close()


def add_refunds_analysis_sheet(workbook):
    """Creates a sheet with refund analysis"""
    from openpyxl.styles import PatternFill, Alignment, Border, Side, Font
    
    sheet = workbook.create_sheet(title="🔄 Refunds", index=6)
    
    # Styles
    header_fill = PatternFill(start_color="FF6B73", end_color="FF6B73", fill_type="solid")
    subheader_fill = PatternFill(start_color="FFE66D", end_color="FFE66D", fill_type="solid")
    border = Border(left=Side(style='thin'), right=Side(style='thin'), 
                   top=Side(style='thin'), bottom=Side(style='thin'))
    header_font = Font(bold=True, color="FFFFFF")
    
    # Header
    sheet['A1'] = "🔄 REFUND ANALYSIS"
    sheet['A1'].font = Font(bold=True, size=16)
    sheet['A1'].fill = header_fill
    sheet['A1'].alignment = Alignment(horizontal='center')
    sheet.merge_cells('A1:H1')
    
    # Get refund data
    session = Session()
    try:
        # Overall refund statistics
        total_refunds = session.query(RefundsHistory).count()
        successful_refunds = session.query(RefundsHistory).filter(RefundsHistory.refund_success == True).count()
        failed_refunds = session.query(RefundsHistory).filter(RefundsHistory.refund_success == False).count()
        total_refund_amount = session.query(func.sum(RefundsHistory.refund_amount)).filter(
            RefundsHistory.refund_success == True).scalar() or 0
        
        # Daily statistics (last 30 days)
        thirty_days_ago = datetime.now() - timedelta(days=30)
        recent_refunds = session.query(RefundsHistory).filter(
            RefundsHistory.created_at >= thirty_days_ago).all()
        
        # Overall statistics headers
        sheet['A3'] = "📊 OVERALL STATISTICS"
        sheet['A3'].font = Font(bold=True, size=12)
        sheet['A3'].fill = subheader_fill
        sheet.merge_cells('A3:D3')
        
        # Overall metrics
        stats_data = [
            ("Total refunds:", total_refunds),
            ("Successful refunds:", successful_refunds),
            ("Failed refunds:", failed_refunds),
            ("Total refund amount:", f"{total_refund_amount:.2f} ₽"),
            ("Success rate:", f"{(successful_refunds/total_refunds*100):.1f}%" if total_refunds > 0 else "0%")
        ]
        
        for i, (label, value) in enumerate(stats_data, 4):
            sheet[f'A{i}'] = label
            sheet[f'B{i}'] = value
            sheet[f'A{i}'].font = Font(bold=True)
            for col in ['A', 'B']:
                sheet[f'{col}{i}'].border = border
        
        # Detailed refund table
        sheet['A10'] = "📋 DETAILED REFUND HISTORY"
        sheet['A10'].font = Font(bold=True, size=12)
        sheet['A10'].fill = subheader_fill
        sheet.merge_cells('A10:H10')
        
        # Table headers
        headers = ['Date', 'User ID', 'Payment ID', 'Refund ID', 'Amount', 'Status', 'Admin ID', 'Reason']
        for i, header in enumerate(headers, 1):
            cell = sheet.cell(row=11, column=i, value=header)
            cell.font = header_font
            cell.fill = header_fill
            cell.border = border
            cell.alignment = Alignment(horizontal='center')
        
        # Get last 100 refunds
        refunds = session.query(RefundsHistory).order_by(RefundsHistory.created_at.desc()).limit(100).all()
        
        for i, refund in enumerate(refunds, 12):
            row_data = [
                refund.created_at.strftime('%Y-%m-%d %H:%M') if refund.created_at else 'N/A',
                refund.user_id,
                refund.payment_id or 'N/A',
                refund.refund_id or 'N/A',
                f"{refund.refund_amount:.2f} ₽" if refund.refund_amount else 'N/A',
                '✅ Success' if refund.refund_success else '❌ Failed',
                refund.admin_id,
                refund.reason[:50] + '...' if refund.reason and len(refund.reason) > 50 else (refund.reason or 'N/A')
            ]
            
            for j, value in enumerate(row_data, 1):
                cell = sheet.cell(row=i, column=j, value=value)
                cell.border = border
                if j == 6:  # Status
                    if refund.refund_success:
                        cell.fill = PatternFill(start_color="C8E6C9", end_color="C8E6C9", fill_type="solid")
                    else:
                        cell.fill = PatternFill(start_color="FFCDD2", end_color="FFCDD2", fill_type="solid")
        
        # Auto column width
        for column in sheet.columns:
            max_length = 0
            column_letter = column[0].column_letter
            for cell in column:
                try:
                    if len(str(cell.value)) > max_length:
                        max_length = len(str(cell.value))
                except:
                    pass
            adjusted_width = min(max_length + 2, 50)
            sheet.column_dimensions[column_letter].width = adjusted_width
            
    except Exception as e:
        sheet['A3'] = f"Error loading refund data: {e}"
    finally:
        session.close()


def add_dashboard_sheet(workbook, stats):
    """Creates a sheet with overall statistics (Dashboard)"""
    from openpyxl.styles import PatternFill, Alignment, Border, Side, GradientFill
    from openpyxl.formatting.rule import ColorScaleRule, DataBarRule

    sheet = workbook.create_sheet(title="📊 Dashboard", index=0)

    # Extended styles
    header_fill = PatternFill(start_color="1F4E79", end_color="1F4E79", fill_type="solid")
    metric_fill = PatternFill(start_color="2E86AB", end_color="2E86AB", fill_type="solid")
    value_fill = PatternFill(start_color="F18F01", end_color="F18F01", fill_type="solid")
    success_fill = PatternFill(start_color="70AD47", end_color="70AD47", fill_type="solid")
    warning_fill = PatternFill(start_color="FFC000", end_color="FFC000", fill_type="solid")

    border = Border(
        left=Side(style='thin', color='000000'),
        right=Side(style='thin', color='000000'),
        top=Side(style='thin', color='000000'),
        bottom=Side(style='thin', color='000000')
    )

    # Header with gradient
    sheet.merge_cells('A1:F1')
    title_cell = sheet['A1']
    title_cell.value = f"📊 BOT REPORT - {stats['general']['generation_date']}"
    title_cell.fill = header_fill
    title_cell.font = Font(bold=True, size=18, color="FFFFFF")
    title_cell.alignment = Alignment(horizontal='center', vertical='center')
    title_cell.border = border

    # Set header row height
    sheet.row_dimensions[1].height = 30

    # KPI metrics with enhanced formatting
    row = 3
    kpi_data = [
        ("👥 Total users", stats['general']['total_users'], "info"),
        ("✅ Users with access", stats['general']['users_with_access'], "success"),
        ("📝 Total generations", stats['general']['total_generations'], "info"),
        ("🖼️ Total images", stats['general']['total_images'], "info"),
        ("🔗 Total referrals", stats['general']['total_referrals'], "warning"),
        ("📈 New this week", stats['general']['active_users_week'], "success"),
    ]

    for metric, value, style_type in kpi_data:
        # Metric name
        metric_cell = sheet.cell(row=row, column=1, value=metric)
        metric_cell.fill = metric_fill
        metric_cell.font = Font(bold=True, color="FFFFFF", size=11)
        metric_cell.border = border
        metric_cell.alignment = Alignment(horizontal='left', vertical='center')

        # Value with conditional formatting
        value_cell = sheet.cell(row=row, column=2, value=value)

        if style_type == "success":
            value_cell.fill = success_fill
        elif style_type == "warning":
            value_cell.fill = warning_fill
        else:
            value_cell.fill = value_fill

        value_cell.font = Font(bold=True, size=14, color="FFFFFF")
        value_cell.alignment = Alignment(horizontal='center', vertical='center')
        value_cell.border = border

        # Set row height
        sheet.row_dimensions[row].height = 25

        row += 1

    # Subscription statistics
    row += 2
    sheet.cell(row=row, column=1, value="💳 SUBSCRIPTION STATISTICS").font = Font(bold=True, size=14)
    row += 1

    subscription_data = [
        ("💳 Active Telegram Payments", stats['subscriptions']['telegram_payments_active']),
        ("🎁 Active gift subscriptions", stats['subscriptions']['admin_gifts_active']),
        ("🆓 Free users", stats['subscriptions']['free_users']),
        ("🥉 Basic", stats['subscriptions']['basic_users']),
        ("🥈 Standard", stats['subscriptions']['standard_users']),
        ("🥇 Premium", stats['subscriptions']['premium_users']),
    ]

    for metric, value in subscription_data:
        sheet.cell(row=row, column=1, value=metric)
        sheet.cell(row=row, column=2, value=value)
        row += 1

    # Enhanced auto column width
    column_widths = {
        'A': 35,  # Metrics
        'B': 20,  # Values
        'C': 15,  # Additional data
        'D': 15,  # Chart data
        'E': 15,  # Chart data
        'F': 15,  # Chart data
    }

    for column_letter, width in column_widths.items():
        sheet.column_dimensions[column_letter].width = width

    # Freeze panes (first 2 rows)
    sheet.freeze_panes = 'A3'

    # Add filters for data
    if sheet.max_row > 2:
        from openpyxl.utils import get_column_letter
        max_col_letter = get_column_letter(sheet.max_column)
        sheet.auto_filter.ref = f"A1:{max_col_letter}{sheet.max_row}"


def add_users_detailed_sheet(workbook):
    """Creates an extended sheet with users"""
    sheet = workbook.create_sheet(title="👥 Users")

    # Extended headers
    headers = [
        "ID", "Telegram ID", "Username", "First Name", "Last Name", "Invite Code",
        "Invited By", "Invite Count", "Has Access", "Subscription Type",
        "Tariff", "Payment Status", "Expiration Date", "Unsubscribe Date",
        "First Join Date", "Total Generations", "Total Images"
    ]

    # Enhanced header styles
    header_fill = PatternFill(start_color="1F4E79", end_color="1F4E79", fill_type="solid")
    border = Border(
        left=Side(style='thin'), right=Side(style='thin'),
        top=Side(style='thin'), bottom=Side(style='thin')
    )

    for col, header in enumerate(headers, start=1):
        cell = sheet.cell(row=1, column=col, value=header)
        cell.font = Font(bold=True, color="FFFFFF", size=10)
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal='center', wrap_text=True, vertical='center')
        cell.border = border

    # Set header row height
    sheet.row_dimensions[1].height = 40

    session = Session()
    try:
        users = session.query(User).all()
        for row, user in enumerate(users, start=2):
            # Count generations and images for each user
            user_generations = session.query(Generation).filter(Generation.user_id == user.id).count()
            user_images = session.query(Image).filter(Image.user_id == user.id).count()

            # Find inviter through invites table
            invite_record = session.query(Invite).filter(Invite.invited_user_id == user.id).first()
            inviter = None
            if invite_record:
                inviter = session.query(User).filter(User.id == invite_record.inviter_id).first()

            # Fill in data
            sheet.cell(row=row, column=1, value=user.id)
            sheet.cell(row=row, column=2, value=user.telegram_id)
            sheet.cell(row=row, column=3, value=user.username)
            sheet.cell(row=row, column=4, value=user.first_name)
            sheet.cell(row=row, column=5, value=user.last_name)
            sheet.cell(row=row, column=6, value=user.invite_code)
            sheet.cell(row=row, column=7, value=inviter.username if inviter else "")
            sheet.cell(row=row, column=8, value=user.invites_count)
            sheet.cell(row=row, column=9, value="Yes" if user.has_access else "No")
            sheet.cell(row=row, column=10, value=user.subscription_type or "free")
            sheet.cell(row=row, column=11, value=user.tariff or "")
            sheet.cell(row=row, column=12, value=user.payment_status or "")
            sheet.cell(row=row, column=13, value=user.subscription_expires_at.strftime("%Y-%m-%d") if user.subscription_expires_at else "")
            sheet.cell(row=row, column=14, value=user.unsubscribed_at.strftime("%Y-%m-%d %H:%M:%S") if user.unsubscribed_at else "")
            sheet.cell(row=row, column=15, value=user.first_join.strftime("%Y-%m-%d %H:%M:%S"))
            sheet.cell(row=row, column=16, value=user_generations)
            sheet.cell(row=row, column=17, value=user_images)

            # Extended conditional formatting
            # Access status
            access_cell = sheet.cell(row=row, column=9)
            if user.has_access:
                access_cell.fill = PatternFill(start_color="70AD47", end_color="70AD47", fill_type="solid")
                access_cell.font = Font(bold=True, color="FFFFFF")
            else:
                access_cell.fill = PatternFill(start_color="C55A5A", end_color="C55A5A", fill_type="solid")
                access_cell.font = Font(bold=True, color="FFFFFF")

            # Subscription type
            subscription_cell = sheet.cell(row=row, column=10)
            if user.subscription_type == 'prodamus':
                subscription_cell.fill = PatternFill(start_color="2E86AB", end_color="2E86AB", fill_type="solid")
                subscription_cell.font = Font(color="FFFFFF")
            elif user.subscription_type == 'admin_gift':
                subscription_cell.fill = PatternFill(start_color="F18F01", end_color="F18F01", fill_type="solid")
                subscription_cell.font = Font(color="FFFFFF")

            # Tariff
            tariff_cell = sheet.cell(row=row, column=11)
            if user.tariff == 'premium':
                tariff_cell.fill = PatternFill(start_color="FFD700", end_color="FFD700", fill_type="solid")
                tariff_cell.font = Font(bold=True)
            elif user.tariff == 'standard':
                tariff_cell.fill = PatternFill(start_color="C0C0C0", end_color="C0C0C0", fill_type="solid")
                tariff_cell.font = Font(bold=True)
            elif user.tariff == 'basic':
                tariff_cell.fill = PatternFill(start_color="CD7F32", end_color="CD7F32", fill_type="solid")
                tariff_cell.font = Font(bold=True, color="FFFFFF")

            # Activity (generations and images)
            gen_cell = sheet.cell(row=row, column=16)
            img_cell = sheet.cell(row=row, column=17)

            if user_generations > 50:
                gen_cell.fill = PatternFill(start_color="70AD47", end_color="70AD47", fill_type="solid")
            elif user_generations > 10:
                gen_cell.fill = PatternFill(start_color="FFC000", end_color="FFC000", fill_type="solid")

            if user_images > 20:
                img_cell.fill = PatternFill(start_color="70AD47", end_color="70AD47", fill_type="solid")
            elif user_images > 5:
                img_cell.fill = PatternFill(start_color="FFC000", end_color="FFC000", fill_type="solid")

    finally:
        session.close()

    # Optimized column width for users
    column_widths = {
        'A': 8,   # ID
        'B': 12,  # Telegram ID
        'C': 15,  # Username
        'D': 15,  # First Name
        'E': 15,  # Last Name
        'F': 25,  # Invite Code
        'G': 15,  # Invited By
        'H': 12,  # Invite Count
        'I': 12,  # Has Access
        'J': 15,  # Subscription Type
        'K': 10,  # Tariff
        'L': 12,  # Payment Status
        'M': 12,  # Expiration Date
        'N': 18,  # Unsubscribe Date
        'O': 18,  # Join Date
        'P': 12,  # Total Generations
        'Q': 12,  # Total Images
    }

    for column_letter, width in column_widths.items():
        sheet.column_dimensions[column_letter].width = width

    # Freeze panes (header)
    sheet.freeze_panes = 'A2'

    # Add filters
    if sheet.max_row > 1:
        from openpyxl.utils import get_column_letter
        max_col_letter = get_column_letter(sheet.max_column)
        sheet.auto_filter.ref = f"A1:{max_col_letter}{sheet.max_row}"


def add_activity_sheet(workbook, stats):
    """Creates a sheet with activity analysis"""
    sheet = workbook.create_sheet(title="📈 Activity")

    # Header
    sheet.merge_cells('A1:D1')
    title_cell = sheet['A1']
    title_cell.value = "📈 USER ACTIVITY ANALYSIS"
    title_cell.font = Font(bold=True, size=14)
    title_cell.alignment = Alignment(horizontal='center')

    # Overall activity statistics
    row = 3
    activity_data = [
        ("📝 Generations today", stats['activity']['generations_today']),
        ("📝 Generations this week", stats['activity']['generations_week']),
        ("📝 Generations this month", stats['activity']['generations_month']),
        ("🖼️ Images today", stats['activity']['images_today']),
        ("🖼️ Images this week", stats['activity']['images_week']),
        ("🖼️ Images this month", stats['activity']['images_month']),
    ]

    for metric, value in activity_data:
        sheet.cell(row=row, column=1, value=metric).font = Font(bold=True)
        sheet.cell(row=row, column=2, value=value)
        row += 1

    # Add content type statistics
    if 'content_types' in stats and stats['content_types']:
        row += 2
        sheet.cell(row=row, column=1, value="📝 CONTENT TYPE STATISTICS").font = Font(bold=True, size=12)
        row += 1

        for content_type, count in stats['content_types'].items():
            type_name = {
                'lesson': '📚 Lesson Plans',
                'exercise': '✏️ Exercises',
                'game': '🎮 Games',
                'other': '📄 Other'
            }.get(content_type, content_type)

            sheet.cell(row=row, column=1, value=type_name)
            sheet.cell(row=row, column=2, value=count)
            row += 1

    # Add language statistics
    if 'languages' in stats and stats['languages']:
        row += 2
        sheet.cell(row=row, column=1, value="🌍 LANGUAGE STATISTICS").font = Font(bold=True, size=12)
        row += 1

        for language, count in stats['languages'].items():
            language_name = {
                'english': '🇺🇸 English',
                'spanish': '🇪🇸 Spanish',
                'french': '🇫🇷 French',
                'german': '🇩🇪 German',
                'italian': '🇮🇹 Italian',
                'russian': '🇷🇺 Russian'
            }.get(language, f"🌐 {language.title()}")

            sheet.cell(row=row, column=1, value=language_name)
            sheet.cell(row=row, column=2, value=count)
            row += 1

    # Daily trends (last 30 days)
    row += 2
    sheet.cell(row=row, column=1, value="📊 DAILY TRENDS (last 30 days)").font = Font(bold=True, size=12)
    row += 1

    # Headers for trends
    trend_headers = ["Date", "New Users", "Generations", "Images"]
    for col, header in enumerate(trend_headers, start=1):
        cell = sheet.cell(row=row, column=col, value=header)
        cell.font = Font(bold=True)
        cell.fill = PatternFill(start_color="E6E6FA", end_color="E6E6FA", fill_type="solid")

    row += 1

    # Trend data
    for day_data in stats['daily_trends']:
        sheet.cell(row=row, column=1, value=day_data['date'])
        sheet.cell(row=row, column=2, value=day_data['new_users'])
        sheet.cell(row=row, column=3, value=day_data['generations'])
        sheet.cell(row=row, column=4, value=day_data['images'])
        row += 1

    # Auto column width
    for column in sheet.columns:
        max_length = 0
        column_letter = get_column_letter(column[0].column)

        for cell in column:
            try:
                if hasattr(cell, 'value') and len(str(cell.value)) > max_length:
                    max_length = len(str(cell.value))
            except:
                pass
        adjusted_width = min(max_length + 2, 25)
        sheet.column_dimensions[column_letter].width = adjusted_width

    # Add activity chart to sheet
    try:
        from openpyxl.chart import LineChart, Reference

        # Create trend chart
        chart = LineChart()
        chart.title = "Activity Trends"
        chart.y_axis.title = "Count"
        chart.x_axis.title = "Date"
        chart.width = 20
        chart.height = 12

        # Chart data (using trend data)
        data_start_row = row - len(stats['daily_trends'])
        data = Reference(sheet, min_col=2, min_row=data_start_row-1, max_row=row-1, max_col=4)
        categories = Reference(sheet, min_col=1, min_row=data_start_row, max_row=row-1, max_col=1)

        chart.add_data(data, titles_from_data=True)
        chart.set_categories(categories)

        # Place chart
        sheet.add_chart(chart, "F5")

    except ImportError:
        logger.warning("Chart creation modules are unavailable")
    except Exception as e:
        logger.error(f"Error creating activity chart: {e}")


def add_referrals_sheet(workbook, stats):
    """Creates a sheet with referral system analysis"""
    sheet = workbook.create_sheet(title="🔗 Referrals")

    # Header
    sheet.merge_cells('A1:D1')
    title_cell = sheet['A1']
    title_cell.value = "🔗 REFERRAL SYSTEM ANALYSIS"
    title_cell.font = Font(bold=True, size=14)
    title_cell.alignment = Alignment(horizontal='center')

    # Overall referral statistics
    row = 3
    referral_data = [
        ("🎁 Total bonuses", stats['referrals']['total_bonuses']),
        ("✅ Active bonuses", stats['referrals']['active_bonuses']),
        ("📝 Generation bonuses", stats['referrals']['generation_bonuses']),
        ("🖼️ Image bonuses", stats['referrals']['image_bonuses']),
        ("👥 Total referrals", stats['general']['total_referrals']),
    ]

    for metric, value in referral_data:
        sheet.cell(row=row, column=1, value=metric).font = Font(bold=True)
        sheet.cell(row=row, column=2, value=value)
        row += 1

    # Top inviters
    row += 2
    sheet.cell(row=row, column=1, value="🏆 TOP-10 INVITERS").font = Font(bold=True, size=12)
    row += 1

    # Headers for top
    top_headers = ["Place", "Username", "Name", "Invite Count"]
    for col, header in enumerate(top_headers, start=1):
        cell = sheet.cell(row=row, column=col, value=header)
        cell.font = Font(bold=True)
        cell.fill = PatternFill(start_color="FFD700", end_color="FFD700", fill_type="solid")

    row += 1

    # Top data
    for i, inviter in enumerate(stats['top_inviters'], 1):
        sheet.cell(row=row, column=1, value=f"#{i}")
        sheet.cell(row=row, column=2, value=inviter['username'])
        sheet.cell(row=row, column=3, value=f"{inviter['first_name']} {inviter['last_name']}".strip())
        sheet.cell(row=row, column=4, value=inviter['invites_count'])

        # Highlight top-3
        if i <= 3:
            for col in range(1, 5):
                cell = sheet.cell(row=row, column=col)
                if i == 1:
                    cell.fill = PatternFill(start_color="FFD700", end_color="FFD700", fill_type="solid")  # Gold
                elif i == 2:
                    cell.fill = PatternFill(start_color="C0C0C0", end_color="C0C0C0", fill_type="solid")  # Silver
                elif i == 3:
                    cell.fill = PatternFill(start_color="CD7F32", end_color="CD7F32", fill_type="solid")  # Bronze

        row += 1

    # Auto column width
    for column in sheet.columns:
        max_length = 0
        column_letter = get_column_letter(column[0].column)
        for cell in column:
            try:
                if len(str(cell.value)) > max_length:
                    max_length = len(str(cell.value))
            except:
                pass
        adjusted_width = min(max_length + 2, 25)
        sheet.column_dimensions[column_letter].width = adjusted_width


def add_charts_to_dashboard(sheet, stats):
    """Adds charts to Dashboard sheet"""
    try:
        from openpyxl.chart import PieChart, LineChart, BarChart, Reference
        from openpyxl.chart.series import DataPoint

        # === SUBSCRIPTION PIE CHART ===
        # Subscription chart data
        subscription_data = [
            ["Subscription Type", "Count"],
            ["Payment", stats['subscriptions']['telegram_payments_active']],
            ["Gift", stats['subscriptions']['admin_gifts_active']],
            ["Free", stats['subscriptions']['free_users']],
        ]

        # Place data on sheet
        start_row = 15
        for row_idx, row_data in enumerate(subscription_data):
            for col_idx, value in enumerate(row_data):
                sheet.cell(row=start_row + row_idx, column=4 + col_idx, value=value)

        # Create pie chart
        pie_chart = PieChart()
        pie_chart.title = "Subscription Type Distribution"
        pie_chart.width = 15
        pie_chart.height = 10

        # Data and categories
        data = Reference(sheet, min_col=5, min_row=start_row+1, max_row=start_row+3, max_col=5)
        categories = Reference(sheet, min_col=4, min_row=start_row+1, max_row=start_row+3, max_col=4)

        pie_chart.add_data(data, titles_from_data=False)
        pie_chart.set_categories(categories)

        # Place chart
        sheet.add_chart(pie_chart, "H3")

        # === ACTIVITY LINE CHART ===
        # Activity chart data (last 14 days)
        activity_data = [["Date", "Generations", "Images", "New Users"]]
        for day_data in stats['daily_trends'][:14]:  # Last 14 days
            activity_data.append([
                day_data['date'][-5:],  # Month-day only
                day_data['generations'],
                day_data['images'],
                day_data['new_users']
            ])

        # Place data
        start_row = 25
        for row_idx, row_data in enumerate(activity_data):
            for col_idx, value in enumerate(row_data):
                sheet.cell(row=start_row + row_idx, column=4 + col_idx, value=value)

        # Create line chart
        line_chart = LineChart()
        line_chart.title = "Activity for Last 14 Days"
        line_chart.y_axis.title = "Count"
        line_chart.x_axis.title = "Date"
        line_chart.width = 20
        line_chart.height = 12

        # Chart data
        data = Reference(sheet, min_col=5, min_row=start_row, max_row=start_row+14, max_col=7)
        categories = Reference(sheet, min_col=4, min_row=start_row+1, max_row=start_row+14, max_col=4)

        line_chart.add_data(data, titles_from_data=True)
        line_chart.set_categories(categories)

        # Place chart
        sheet.add_chart(line_chart, "H18")

        # === TARIFF BAR CHART ===
        # Tariff chart data
        tariff_data = [
            ["Tariff", "Users"],
            ["Basic", stats['subscriptions']['basic_users']],
            ["Standard", stats['subscriptions']['standard_users']],
            ["Premium", stats['subscriptions']['premium_users']],
        ]

        # Place data
        start_row = 45
        for row_idx, row_data in enumerate(tariff_data):
            for col_idx, value in enumerate(row_data):
                sheet.cell(row=start_row + row_idx, column=4 + col_idx, value=value)

        # Create bar chart
        bar_chart = BarChart()
        bar_chart.title = "Tariff Distribution"
        bar_chart.y_axis.title = "Number of Users"
        bar_chart.x_axis.title = "Tariff"
        bar_chart.width = 15
        bar_chart.height = 10

        # Chart data
        data = Reference(sheet, min_col=5, min_row=start_row+1, max_row=start_row+3, max_col=5)
        categories = Reference(sheet, min_col=4, min_row=start_row+1, max_row=start_row+3, max_col=4)

        bar_chart.add_data(data, titles_from_data=False)
        bar_chart.set_categories(categories)

        # Place chart (shift down to avoid overlapping with line chart)
        sheet.add_chart(bar_chart, "A35")

    except ImportError:
        # If chart modules are unavailable, just skip
        logger.warning("Chart creation modules are unavailable")
    except Exception as e:
        logger.error(f"Error creating charts: {e}")


def add_subscription_analysis_sheet(workbook, stats):
    """Creates a sheet with subscription and revenue analysis (updated version with real data)"""
    from openpyxl.styles import PatternFill, Alignment, Border, Side, Font
    
    sheet = workbook.create_sheet(title="💰 Subscriptions")
    
    # Styles
    header_fill = PatternFill(start_color="4CAF50", end_color="4CAF50", fill_type="solid")
    subheader_fill = PatternFill(start_color="81C784", end_color="81C784", fill_type="solid")
    border = Border(left=Side(style='thin'), right=Side(style='thin'), 
                   top=Side(style='thin'), bottom=Side(style='thin'))
    header_font = Font(bold=True, color="FFFFFF")

    # Header
    sheet.merge_cells('A1:F1')
    title_cell = sheet['A1']
    title_cell.value = "💰 SUBSCRIPTION AND REVENUE ANALYSIS"
    title_cell.font = Font(bold=True, size=16)
    title_cell.fill = header_fill
    title_cell.alignment = Alignment(horizontal='center')

    # Get real data from database
    session = Session()
    try:
        # Subscription type statistics
        row = 3
        sheet.cell(row=row, column=1, value="📊 SUBSCRIPTION STATISTICS").font = Font(bold=True, size=12)
        sheet.cell(row=row, column=1).fill = subheader_fill
        sheet.merge_cells(f'A{row}:D{row}')
        row += 1
        
        subscription_details = [
            ("💳 Payment Subscriptions", stats['subscriptions']['telegram_payments_active']),
            ("🎁 Gift Subscriptions", stats['subscriptions']['admin_gifts_active']),
            ("🆓 Free Users", stats['subscriptions']['free_users']),
            ("", ""),  # Empty line
            ("🥉 Basic Tariff", stats['subscriptions']['basic_users']),
            ("🥈 Standard Tariff", stats['subscriptions']['standard_users']),
            ("🥇 Premium Tariff", stats['subscriptions']['premium_users']),
        ]

        for metric, value in subscription_details:
            if metric:  # Skip empty lines
                sheet.cell(row=row, column=1, value=metric).font = Font(bold=True)
                sheet.cell(row=row, column=2, value=value)
                for col in ['A', 'B']:
                    sheet.cell(row=row, column=ord(col) - ord('A') + 1).border = border
            row += 1

        # REAL REVENUE BASED ON PAYMENT DATA
        row += 2
        sheet.cell(row=row, column=1, value="💰 REAL REVENUE").font = Font(bold=True, size=12)
        sheet.cell(row=row, column=1).fill = subheader_fill
        sheet.merge_cells(f'A{row}:F{row}')
        row += 1

        # Get real payment amounts from database
        # Total amount of all successful payments (in kopecks, convert to rubles)
        total_payments_kopecks = session.query(func.sum(User.payment_amount)).filter(
            User.payment_amount.isnot(None),
            User.payment_status == 'paid'
        ).scalar() or 0
        total_payments_rubles = total_payments_kopecks / 100

        # Subscription amounts (subscription_amount)
        total_subscription_amount = session.query(func.sum(User.subscription_amount)).filter(
            User.subscription_amount.isnot(None),
            User.has_access == True
        ).scalar() or 0

        # Average payment amount
        avg_payment = session.query(func.avg(User.payment_amount)).filter(
            User.payment_amount.isnot(None),
            User.payment_status == 'paid'
        ).scalar() or 0
        avg_payment_rubles = avg_payment / 100 if avg_payment else 0

        # Number of paying users
        paid_users_count = session.query(User).filter(
            User.payment_status == 'paid',
            User.has_access == True
        ).count()

        # Revenue by tariffs based on real data
        basic_real_revenue = session.query(func.sum(User.payment_amount)).filter(
            User.tariff == 'basic',
            User.payment_amount.isnot(None),
            User.payment_status == 'paid'
        ).scalar() or 0
        basic_real_revenue = basic_real_revenue / 100

        standard_real_revenue = session.query(func.sum(User.payment_amount)).filter(
            User.tariff == 'standard',
            User.payment_amount.isnot(None),
            User.payment_status == 'paid'
        ).scalar() or 0
        standard_real_revenue = standard_real_revenue / 100

        premium_real_revenue = session.query(func.sum(User.payment_amount)).filter(
            User.tariff == 'premium',
            User.payment_amount.isnot(None),
            User.payment_status == 'paid'
        ).scalar() or 0
        premium_real_revenue = premium_real_revenue / 100

        # Show real revenue
        real_revenue_data = [
            ("Total payment amount:", f"{total_payments_rubles:.2f} ₽", "💳"),
            ("Active subscription amount:", f"{total_subscription_amount:.2f} ₽", "📊"),
            ("Average payment:", f"{avg_payment_rubles:.2f} ₽", "📈"),
            ("Number of paying users:", f"{paid_users_count} ppl.", "👥"),
            ("", "", ""),  # Empty line
            ("Basic income (real):", f"{basic_real_revenue:.2f} ₽", "🥉"),
            ("Standard income (real):", f"{standard_real_revenue:.2f} ₽", "🥈"),
            ("Premium income (real):", f"{premium_real_revenue:.2f} ₽", "🥇"),
        ]

        for metric, value, icon in real_revenue_data:
            if metric:  # Skip empty lines
                sheet.cell(row=row, column=1, value=f"{icon} {metric}").font = Font(bold=True)
                sheet.cell(row=row, column=2, value=value)
                if "income" in metric or "amount" in metric.lower():
                    sheet.cell(row=row, column=2).font = Font(bold=True, color="2E7D32")
                for col in ['A', 'B']:
                    sheet.cell(row=row, column=ord(col) - ord('A') + 1).border = border
            row += 1

        # Discount analysis
        users_with_discounts = session.query(User).filter(
            User.subscription_discount.isnot(None),
            User.subscription_discount > 0
        ).count()
        
        if users_with_discounts > 0:
            row += 1
            sheet.cell(row=row, column=1, value="🏷️ DISCOUNTS").font = Font(bold=True, size=12)
            sheet.cell(row=row, column=1).fill = PatternFill(start_color="FFB74D", end_color="FFB74D", fill_type="solid")
            sheet.merge_cells(f'A{row}:D{row}')
            row += 1
            
            avg_discount = session.query(func.avg(User.subscription_discount)).filter(
                User.subscription_discount.isnot(None),
                User.subscription_discount > 0
            ).scalar() or 0
            
            max_discount = session.query(func.max(User.subscription_discount)).filter(
                User.subscription_discount.isnot(None)
            ).scalar() or 0
            
            discount_data = [
                ("Users with discounts:", f"{users_with_discounts} ppl.", "👥"),
                ("Average discount:", f"{avg_discount:.1f}%", "📊"),
                ("Maximum discount:", f"{max_discount:.1f}%", "🔥"),
            ]
            
            for metric, value, icon in discount_data:
                sheet.cell(row=row, column=1, value=f"{icon} {metric}").font = Font(bold=True)
                sheet.cell(row=row, column=2, value=value)
                for col in ['A', 'B']:
                    sheet.cell(row=row, column=ord(col) - ord('A') + 1).border = border
                row += 1

        # Refunds (if any)
        total_refunds = session.query(func.sum(RefundsHistory.refund_amount)).filter(
            RefundsHistory.refund_success == True
        ).scalar() or 0

        if total_refunds > 0:
            row += 1
            sheet.cell(row=row, column=1, value="🔄 REFUNDS").font = Font(bold=True, size=12)
            sheet.cell(row=row, column=1).fill = PatternFill(start_color="FF6B73", end_color="FF6B73", fill_type="solid")
            sheet.merge_cells(f'A{row}:D{row}')
            row += 1
            
            sheet.cell(row=row, column=1, value="❌ Total refund amount:").font = Font(bold=True)
            sheet.cell(row=row, column=2, value=f"{total_refunds:.2f} ₽").font = Font(bold=True, color="D32F2F")
            for col in ['A', 'B']:
                sheet.cell(row=row, column=ord(col) - ord('A') + 1).border = border
            row += 1
            
            # Net revenue
            net_revenue = total_payments_rubles - total_refunds
            sheet.cell(row=row, column=1, value="💰 NET REVENUE:").font = Font(bold=True, size=12)
            sheet.cell(row=row, column=2, value=f"{net_revenue:.2f} ₽").font = Font(bold=True, size=12, color="2E7D32")
            for col in ['A', 'B']:
                sheet.cell(row=row, column=ord(col) - ord('A') + 1).border = border

        # Auto column width
        for column in sheet.columns:
            max_length = 0
            column_letter = column[0].column_letter
            for cell in column:
                try:
                    if len(str(cell.value)) > max_length:
                        max_length = len(str(cell.value))
                except:
                    pass
            adjusted_width = min(max_length + 2, 40)
            sheet.column_dimensions[column_letter].width = adjusted_width
            
    except Exception as e:
        sheet.cell(row=3, column=1, value=f"Error loading real revenue data: {e}")
    finally:
        session.close()


async def admin_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id not in ADMIN_IDS:
        if update.callback_query:
            await update.callback_query.answer("You don't have access to this command.")
        else:
            await update.message.reply_text("You don't have access to this command.")
        return

    if update.callback_query:
        await safe_edit_message_text(update.callback_query, "Administrator Menu:", reply_markup=admin_menu_keyboard())
    else:
        await update.message.reply_text("Administrator Menu:", reply_markup=admin_menu_keyboard())


@rate_limit(max_calls=10, time_frame=60)
async def gmenu_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/gmenu command - shows generation menu for admins and users with access"""
    if update.message.chat.type != ChatType.PRIVATE:
        return

    user = update.effective_user
    user_id = user.id

    session = Session()
    try:
        # Check if user is administrator
        if user_id in ADMIN_IDS:
            await update.message.reply_text(
                "🎯 <b>Generation Menu (Admin)</b>\n\nSelect an action:",
                reply_markup=main_menu_keyboard(),
                parse_mode='HTML'
            )
            return

        # For regular users, get or create DB record
        db_user, is_new_user = await get_or_create_user_with_flag(session, user)

        # Check channel subscription
        is_fully_subscribed_user = await is_fully_subscribed(user_id, context.bot)

        if not is_fully_subscribed_user:
            sub1, sub2 = await check_both_subscriptions(user_id, context.bot)

            missing_channels = []
            if not sub1:
                missing_channels.append(CHANNEL_ID)
            if not sub2:
                missing_channels.append(CHANNEL_ID_2)

            keyboard = []
            for channel in missing_channels:
                keyboard.append([InlineKeyboardButton(f"Subscribe to {channel}", url=f"https://t.me/{channel[1:]}")])

            keyboard.append([InlineKeyboardButton("✅ Check subscription", callback_data='check_subscription')])
            reply_markup = InlineKeyboardMarkup(keyboard)

            await update.message.reply_text(
                f"📢 To access the generation menu, subscribe to our channels:\n" +
                "\n".join([f"• {channel}" for channel in missing_channels]),
                reply_markup=reply_markup,
                parse_mode='HTML'
            )
            return

        # Check access with mandatory channel subscription verification
        has_access, access_info = await check_user_access_with_channels(user_id, db_user, context.bot)

        if has_access:
            # User has access - show generation menu
            await update.message.reply_text(
                "🎯 <b>Generation Menu</b>\n\nSelect an action:",
                reply_markup=main_menu_keyboard(),
                parse_mode='HTML'
            )
        else:
            # User without access - show purchase and invitation menu
            keyboard = [
                [InlineKeyboardButton("🛒 Get Access", callback_data="buy_access")],
                [InlineKeyboardButton("🎁 Invite Friend", callback_data='get_invite_code'),
                 InlineKeyboardButton("👥 My Invitations", callback_data='check_invites')]
            ]
            reply_markup = InlineKeyboardMarkup(keyboard)

            await update.message.reply_text(
                "🔒 <b>Access to the generation menu is limited</b>\n\n"
                "To use the generation functions, you need:\n"
                "• Get Access to the bot\n"
                "• Or invite friends to get free generations\n\n"
                "Select an action:",
                reply_markup=reply_markup,
                parse_mode='HTML'
            )

    except Exception as e:
        logger.error(f"Error in /gmenu command for user {user_id}: {e}")
        await update.message.reply_text(
            "An error occurred while processing the command. Please try again later."
        )

    finally:
        session.close()


@admin_only
async def admin_edit_messages_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    session = Session()
    try:
        scheduled_messages = session.query(ScheduledMessage).filter(ScheduledMessage.is_sent == False).all()

        if scheduled_messages:
            message_text = "📋 <b>List of scheduled messages:</b>\n\n"
            for i, message in enumerate(scheduled_messages, start=1):
                # Show more information about message
                text_preview = message.message_text[:50] + "..." if len(message.message_text) > 50 else message.message_text
                has_image = "📷" if message.message_photo_path else ""
                message_text += f"{i}. {message.scheduled_at.strftime('%d.%m.%Y %H:%M')} {has_image}\n"
                message_text += f"   {text_preview}\n\n"

            # Create keyboard with edit and delete buttons for each message
            keyboard = []
            for i, message in enumerate(scheduled_messages, start=1):
                # Add row with edit and delete buttons for each message
                keyboard.append([
                    InlineKeyboardButton(f"✏️ Edit {i}", callback_data=f"edit_message_{message.id}"),
                    InlineKeyboardButton(f"🗑️ Delete {i}", callback_data=f"delete_message_{message.id}")
                ])

            # Add "Back" button
            keyboard.append([InlineKeyboardButton("🔙 Back", callback_data='admin_menu')])
            reply_markup = InlineKeyboardMarkup(keyboard)

            new_message = await query.message.reply_text(message_text, reply_markup=reply_markup)
            await query.message.delete()
            context.user_data['admin_message_id'] = new_message.message_id
        else:
            await query.message.reply_text("No scheduled messages.", reply_markup=admin_menu_keyboard())
            await query.message.delete()

    except Exception as e:
        logger.error(f"Error getting list of scheduled messages: {e}")
        await query.message.reply_text("An error occurred while getting the message list.",
                                       reply_markup=admin_menu_keyboard())
        await query.message.delete()

    finally:
        session.close()


@admin_only
async def admin_stats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return
    session = Session()
    try:
        total_users = session.query(User).count()
        users_with_access = session.query(User).filter_by(has_access=True).count()
        users_with_paid_access = session.query(User).filter_by(payment_status='paid').count()

        invite_counts = session.query(User.invites_count, func.count(User.id).label('user_count')) \
            .group_by(User.invites_count).order_by(User.invites_count).all()

        total_invited_users = session.query(func.sum(User.invites_count)).scalar() or 0

        stats_message = f"Total number of users: {total_users}\n"
        stats_message += f"Users with access: {users_with_access}\n"
        stats_message += f"Users with paid access: {users_with_paid_access}\n\n"

        stats_message += f"Total users invited to the channel: {total_invited_users}\n\n"

        stats_message += "Invitation statistics:\n"
        for invite_count, user_count in invite_counts:
            stats_message += f"{user_count} users invited {invite_count} people\n"

        await update.message.reply_text(stats_message)
    except Exception as e:
        logger.error(f"Error getting statistics: {e}")
        await update.message.reply_text("An error occurred while getting statistics.")
    finally:
        session.close()


async def safe_edit_message_text(query, text, reply_markup=None, parse_mode=None):
    try:
        # If parse_mode is not specified, use HTML by default
        if parse_mode is None:
            parse_mode = 'HTML'
        return await query.edit_message_text(text, reply_markup=reply_markup, parse_mode=parse_mode)
    except BadRequest as e:
        if str(e).startswith("Message is not modified"):
            # Ignore this error
            return query.message
        else:
            # If this is another BadRequest error, log it
            logger.warning(f"BadRequest error in safe_edit_message_text: {e}")
            return None
    except Exception as e:
        # Log all other exceptions
        logger.exception(f"Exception in safe_edit_message_text: {e}")
        return None


async def safe_edit_or_send_message(context, update, text, reply_markup=None, delete_user_message=False):
    last_bot_message_id = context.user_data.get('last_bot_message_id')
    logger.info(f"[SAFE_EDIT] last_bot_message_id: {last_bot_message_id}")

    # Delete user message if required
    if delete_user_message and update.message:
        try:
            await context.bot.delete_message(
                chat_id=update.effective_chat.id,
                message_id=update.message.message_id
            )
            logger.info(f"[SAFE_EDIT] Deleted user message")
        except Exception as e:
            logger.warning(f"[SAFE_EDIT] Failed to delete user message: {e}")

    # Try to edit existing message
    if last_bot_message_id:
        try:
            logger.info(f"[SAFE_EDIT] Trying to edit message {last_bot_message_id}")
            message = await context.bot.edit_message_text(
                chat_id=update.effective_chat.id,
                message_id=last_bot_message_id,
                text=text,
                reply_markup=reply_markup,
                parse_mode='HTML'
            )
            logger.info(f"[SAFE_EDIT] Successfully edited message")
            return message
        except BadRequest as e:
            logger.error(f"[SAFE_EDIT] Editing error: {e}")

            # If message not found, try to find last bot message in chat
            if "Message to edit not found" in str(e) or "Message_id_invalid" in str(e):
                try:
                    # Get last messages from chat
                    chat_id = update.effective_chat.id

                    # Find last message from bot (simple way)
                    # Try to edit messages with IDs close to current
                    current_msg_id = update.message.message_id if update.message else last_bot_message_id

                    for offset in range(1, 10):  # Check 9 previous messages
                        try_msg_id = current_msg_id - offset
                        try:
                            message = await context.bot.edit_message_text(
                                chat_id=chat_id,
                                message_id=try_msg_id,
                                text=text,
                                reply_markup=reply_markup,
                                parse_mode='HTML'
                            )
                            logger.info(f"[SAFE_EDIT] Found and edited message {try_msg_id}")
                            context.user_data['last_bot_message_id'] = try_msg_id
                            return message
                        except:
                            continue

                    logger.warning(f"[SAFE_EDIT] Could not find message to edit")
                except Exception as e2:
                    logger.error(f"[SAFE_EDIT] Message search error: {e2}")

    # If all editing attempts failed, create new message as last resort
    logger.warning(f"[SAFE_EDIT] Creating new message as last resort")
    message = await context.bot.send_message(
        chat_id=update.effective_chat.id,
        text=text,
        reply_markup=reply_markup,
        parse_mode='HTML'
    )
    logger.info(f"[SAFE_EDIT] Created new message {message.message_id}")
    return message


@admin_only
async def test_referral_system(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Tests referral system (admins only)"""
    if update.message.chat.type != ChatType.PRIVATE:
        return

    user_id = update.effective_user.id
    if user_id not in ADMIN_IDS:
        await update.message.reply_text("You don't have permission to execute this command.")
        return

    session = Session()
    try:
        # Create test inviting user
        test_inviter = User(
            telegram_id=999999001,
            username="test_inviter",
            first_name="Test",
            last_name="Inviter",
            invite_code=str(uuid.uuid4())[:8],
            invite_code_generated_at=datetime.utcnow(),
            tariff="basic"
        )
        session.add(test_inviter)

        # Create test invited user
        test_invited = User(
            telegram_id=999999002,
            username="test_invited",
            first_name="Test",
            last_name="Invited",
            invite_code=str(uuid.uuid4())[:8],
            invite_code_generated_at=datetime.utcnow()
        )
        session.add(test_invited)
        session.commit()

        # Test bonus allocation
        add_referral_bonus(test_inviter.id, 'generation', 5, 'invited_user', test_invited.id)
        add_referral_bonus(test_inviter.id, 'image', 5, 'invited_user', test_invited.id)
        add_referral_bonus(test_invited.id, 'generation', 10, 'was_invited', test_inviter.id)
        add_referral_bonus(test_invited.id, 'image', 3, 'was_invited', test_inviter.id)

        # Check limits
        inviter_gen_limit = get_generation_limit(test_inviter)
        inviter_img_limit = get_image_limit(test_inviter)
        invited_gen_limit = get_generation_limit(test_invited)
        invited_img_limit = get_image_limit(test_invited)

        # Test bonus usage
        bonus_used_gen = use_referral_bonus(test_invited.id, 'generation')
        bonus_used_img = use_referral_bonus(test_invited.id, 'image')

        # Generate report
        report = f"🧪 <b>Referral System Test</b>\n\n"
        report += f"<b>Inviting User (basic tariff):</b>\n"
        report += f"• Generations: {inviter_gen_limit} (8 basic + 5 bonus)\n"
        report += f"• Images: {inviter_img_limit} (4 basic + 5 bonus)\n\n"
        report += f"<b>Invited User (no tariff):</b>\n"
        report += f"• Generations: {invited_gen_limit} (0 basic + 10 bonus)\n"
        report += f"• Images: {invited_img_limit} (0 basic + 3 bonus)\n\n"
        report += f"<b>Bonus Usage Test:</b>\n"
        report += f"• Generation bonus used: {'✅' if bonus_used_gen else '❌'}\n"
        report += f"• Image bonus used: {'✅' if bonus_used_img else '❌'}\n\n"

        # Check remaining bonuses after usage
        remaining_gen = get_referral_bonus_limit(test_invited, 'generation')
        remaining_img = get_referral_bonus_limit(test_invited, 'image')
        report += f"<b>After Usage:</b>\n"
        report += f"• Remaining bonus generations: {remaining_gen}\n"
        report += f"• Remaining bonus images: {remaining_img}\n\n"

        # Clean up test data
        session.query(ReferralBonus).filter(
            ReferralBonus.user_id.in_([test_inviter.id, test_invited.id])
        ).delete()
        session.delete(test_inviter)
        session.delete(test_invited)
        session.commit()

        report += "✅ Test completed, test data cleared"

        await update.message.reply_text(report, parse_mode='HTML')

    except Exception as e:
        session.rollback()
        logger.error(f"Error testing referral system: {e}")
        await update.message.reply_text(f"Error during testing: {e}")
    finally:
        session.close()


@admin_only
async def unblock_user_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Command to unblock user from DDoS protection (admins only)"""
    if update.message.chat.type != ChatType.PRIVATE:
        return

    user_id = update.effective_user.id
    if user_id not in ADMIN_IDS:
        await update.message.reply_text("You don't have permission to execute this command.")
        return

    # Get command arguments
    args = context.args
    if not args:
        await update.message.reply_text(
            "Usage: /unblock_user <user_id>\n"
            "Example: /unblock_user 1068750649"
        )
        return

    try:
        target_user_id = int(args[0])
    except ValueError:
        await update.message.reply_text("Error: User ID must be a number.")
        return

    try:
        # Unblock user
        ddos_protection.unblock_user(target_user_id)

        # Clear all patterns for this user
        with ddos_protection.lock:
            patterns_to_remove = [key for key in ddos_protection.pattern_detection.keys() if key.startswith(f"{target_user_id}_")]
            for pattern_key in patterns_to_remove:
                del ddos_protection.pattern_detection[pattern_key]

        # Also unblock from old security systems
        if hasattr(security_protection, 'unblock_user'):
            security_protection.unblock_user(target_user_id)

        if hasattr(centralized_security_logger, 'unblock_user'):
            centralized_security_logger.unblock_user(target_user_id)

        await update.message.reply_text(
            f"✅ User {target_user_id} successfully unblocked!\n"
            f"• Removed from DDoS block\n"
            f"• Cleared all request patterns\n"
            f"• Cleared request history\n"
            f"• Unblocked in all security systems"
        )

        logger.info(f"Admin {user_id} unblocked user {target_user_id}")

    except Exception as e:
        logger.error(f"Error unblocking user {target_user_id}: {e}")
        await update.message.reply_text(f"Error unblocking user: {e}")


async def give_trial_generations_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Command to grant free generations to existing users (admins only)"""
    if update.message.chat.type != ChatType.PRIVATE:
        return

    user_id = update.effective_user.id
    if user_id not in ADMIN_IDS:
        await update.message.reply_text("You don't have permission to execute this command.")
        return

    # Get command arguments
    args = context.args
    if not args:
        await update.message.reply_text(
            "Usage: /give_trial_generations <user_id_or_username>\n\n"
            "Examples:\n"
            "• /give_trial_generations 1068750649\n"
            "• /give_trial_generations @username\n\n"
            "This command resets the counter of used free generations,\n"
            "allowing the user to use 3 free generations of any type again."
        )
        return

    session = Session()
    try:
        # Determine what to search user by
        search_param = args[0].strip()
        target_user = None
        
        if search_param.startswith('@'):
            # Search by username
            username = search_param[1:]  # Remove @
            target_user = session.query(User).filter(User.username == username).first()
            if not target_user:
                await update.message.reply_text(f"❌ User with username @{username} not found.")
                return
        else:
            # Search by Telegram ID
            try:
                telegram_id = int(search_param)
                target_user = session.query(User).filter(User.telegram_id == telegram_id).first()
                if not target_user:
                    await update.message.reply_text(f"❌ User with ID {telegram_id} not found.")
                    return
            except ValueError:
                await update.message.reply_text("❌ Invalid user ID format. Use a number or @username.")
                return

        # Check if user has active subscription
        subscription_info = get_user_subscription_info(target_user)
        if subscription_info['active']:
            await update.message.reply_text(
                f"⚠️ User {target_user.username or target_user.telegram_id} already has an active subscription:\n"
                f"Type: {subscription_info['type']}\n"
                f"Tariff: {subscription_info['tariff']}\n\n"
                f"Issuing free generations is not required."
            )
            return

        # Reset used free generations counter
        old_used = target_user.initial_free_generations_used or 0
        target_user.initial_free_generations_used = 0
        session.commit()

        # Log the action
        logger.info(
            f"Admin {user_id} granted free generations to user {target_user.telegram_id} "
            f"(previously used: {old_used}/{INITIAL_FREE_GENERATIONS})"
        )
        
        security_logger.log_security_event(
            "ADMIN_GRANT_TRIAL_GENERATIONS", 
            user_id,
            {
                "target_user_id": target_user.telegram_id,
                "target_username": target_user.username,
                "previous_used": old_used,
                "granted_generations": INITIAL_FREE_GENERATIONS
            },
            "INFO"
        )

        # Send confirmation to admin
        user_display = f"@{target_user.username}" if target_user.username else f"ID {target_user.telegram_id}"
        name_display = f"{target_user.first_name or ''} {target_user.last_name or ''}".strip()
        if name_display:
            user_display += f" ({name_display})"

        await update.message.reply_text(
            f"✅ Free generations successfully granted!\n\n"
            f"👤 User: {user_display}\n"
            f"🎁 Granted: {INITIAL_FREE_GENERATIONS} free generations\n"
            f"📝 Previously used: {old_used}/{INITIAL_FREE_GENERATIONS}\n\n"
            f"User can now use any {INITIAL_FREE_GENERATIONS} generations:\n"
            f"• Lesson Plan\n"
            f"• Exercises\n" 
            f"• Images"
        )

        # Notify user
        try:
            await context.bot.send_message(
                chat_id=target_user.telegram_id,
                text=(
                    f"🎁 <b>Great news!</b>\n\n"
                    f"You received {INITIAL_FREE_GENERATIONS} free generations from the administrator!\n\n"
                    f"Now you can:\n"
                    f"📝 Create a lesson plan\n"
                    f"✏️ Create Exercises\n"
                    f"🖼️ Generate images\n\n"
                    f"After using {INITIAL_FREE_GENERATIONS} generations, you can receive "
                    f"additional free generations by inviting friends!"
                ),
                parse_mode='HTML'
            )
        except Exception as notify_error:
            logger.warning(f"Failed to notify user {target_user.telegram_id}: {notify_error}")
            await update.message.reply_text(
                f"⚠️ Generations granted, but failed to notify user (possibly blocked the bot)."
            )

    except Exception as e:
        logger.error(f"Error granting free generations: {e}")
        await update.message.reply_text(f"❌ Error granting free generations: {e}")
    finally:
        session.close()


@rate_limit_decorator(max_calls=5, time_frame=60)
@block_check_decorator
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


@rate_limit_decorator(max_calls=5, time_frame=60)
@block_check_decorator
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


@rate_limit_decorator(max_calls=5, time_frame=60)
@block_check_decorator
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


@rate_limit_decorator(max_calls=5, time_frame=60)
@block_check_decorator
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


@rate_limit_decorator(max_calls=5, time_frame=60)
@block_check_decorator
@admin_only
async def admin_security_stats_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Shows security statistics"""
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return

    query = update.callback_query
    await query.answer()

    try:
        # Get security statistics from all systems
        old_security_stats = security_protection.get_security_stats()
        old_logger_stats = security_logger.get_security_stats()

        # New security systems
        centralized_stats = centralized_security_logger.get_security_stats()
        ddos_stats = ddos_protection.get_stats()

        message = "🛡️ <b>EXTENDED SECURITY STATISTICS</b>\n\n"

        # DDoS protection statistics
        message += "🚫 <b>DDoS PROTECTION:</b>\n"
        message += f"• Blocked users: {ddos_stats.get('blocked_users', 0)}\n"
        message += f"• Blocked IPs: {ddos_stats.get('blocked_ips', 0)}\n"
        message += f"• Active users: {ddos_stats.get('active_users', 0)}\n"
        message += f"• Tracked requests: {ddos_stats.get('total_requests_tracked', 0)}\n"
        message += f"• Detected patterns: {ddos_stats.get('detected_patterns', 0)}\n\n"

        # Centralized logging
        message += "📊 <b>CENTRALIZED LOGGING:</b>\n"
        message += f"• Total events: {centralized_stats.get('total_events', 0)}\n"
        message += f"• Events in last hour: {centralized_stats.get('recent_events_1h', 0)}\n"
        message += f"• Queue size: {centralized_stats.get('queue_size', 0)}\n"
        message += f"• Pending alerts: {centralized_stats.get('pending_alerts', 0)}\n\n"

        # Old system (for compatibility)
        message += "⚠️ <b>LEGACY SYSTEMS:</b>\n"
        message += f"• Blocked (legacy): {old_security_stats.get('blocked_users_count', 0)}\n"
        message += f"• Rate limit violations: {old_security_stats.get('total_rate_limit_violations', 0)}\n"
        message += f"• Events (legacy logger): {old_logger_stats.get('total_events', 0)}\n\n"

        # Event counters
        event_counters = centralized_stats.get('event_counters', {})
        if event_counters:
            message += "📈 <b>TOP EVENTS:</b>\n"
            for event_type, count in sorted(event_counters.items(), key=lambda x: x[1], reverse=True)[:5]:
                message += f"• {event_type}: {count}\n"
            message += "\n"

        message += "📝 Detailed logs: security.log, security_critical.log"

        keyboard = [
            [InlineKeyboardButton("🔓 Unblock User", callback_data='admin_unblock_user')],
            [InlineKeyboardButton("📋 Blocked Users", callback_data='admin_blocked_users')],
            [InlineKeyboardButton("📋 Recent Events", callback_data='admin_recent_events')],
            [InlineKeyboardButton("🚨 Error Stats", callback_data='admin_error_stats')],
            [InlineKeyboardButton("🔄 Refresh", callback_data='admin_security_stats')],
            [InlineKeyboardButton("🏠 Admin Menu", callback_data='admin_menu')]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)

        await query.edit_message_text(
            message,
            reply_markup=reply_markup,
            parse_mode='HTML'
        )

    except Exception as e:
        logger.error(f"Error getting security statistics: {e}")
        await query.edit_message_text(
            "An error occurred while getting security statistics.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🏠 Admin Menu", callback_data='admin_menu')]])
        )


@admin_only
async def admin_recent_events_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Shows recent security events"""
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return

    query = update.callback_query
    await query.answer()

    try:
        # Get recent events from centralized logger
        recent_events = centralized_security_logger.get_recent_events(limit=20)

        message = "📋 <b>RECENT SECURITY EVENTS</b>\n\n"

        if recent_events:
            for event in recent_events[-10:]:  # Show last 10 events
                timestamp = event.get('timestamp', 'N/A')
                event_type = event.get('event_type', 'UNKNOWN')
                user_id = event.get('user_id', 'N/A')
                severity = event.get('severity', 'INFO')

                # Format time
                if isinstance(timestamp, str):
                    time_str = timestamp[:19]  # Take only date and time without microseconds
                else:
                    time_str = str(timestamp)[:19]

                # Emojis for different event types
                emoji = {
                    'CRITICAL': '🔴',
                    'ERROR': '🟠',
                    'WARNING': '🟡',
                    'INFO': '🟢'
                }.get(severity, '⚪')

                message += f"{emoji} <code>{time_str}</code>\n"
                message += f"   {event_type} | User: {user_id}\n\n"
        else:
            message += "📭 No recent security events"

        keyboard = [
            [InlineKeyboardButton("🔄 Refresh", callback_data='admin_recent_events')],
            [InlineKeyboardButton("🛡️ Back to Security", callback_data='admin_security_stats')]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)

        await query.edit_message_text(
            message,
            reply_markup=reply_markup,
            parse_mode='HTML'
        )

    except Exception as e:
        logger.error(f"Error getting recent events: {e}")
        await query.edit_message_text(
            "❌ Error getting recent security events",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🛡️ Back to Security", callback_data='admin_security_stats')]])
        )


@admin_only
async def admin_unblock_user_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Shows interface for unblocking user"""
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return

    query = update.callback_query
    await query.answer()

    message = "🔓 <b>UNBLOCK USER</b>\n\n"
    message += "Enter user ID to unblock:\n"
    message += "Example: <code>123456789</code>\n\n"
    message += "💡 <i>You can find the ID in the blocked users list</i>"

    keyboard = [
        [InlineKeyboardButton("📋 Blocked List", callback_data='admin_blocked_users')],
        [InlineKeyboardButton("🛡️ Back to Security", callback_data='admin_security_stats')]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)

    await query.edit_message_text(
        message,
        reply_markup=reply_markup,
        parse_mode='HTML'
    )

    # Set user ID waiting state
    context.user_data['waiting_for_unblock_user_id'] = True


@admin_only
async def admin_blocked_users_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Shows list of blocked users"""
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return

    query = update.callback_query
    await query.answer()

    try:
        # Get blocked users from DDoS protection
        blocked_users = ddos_protection.get_blocked_users()

        message = "📋 <b>BLOCKED USERS</b>\n\n"

        if blocked_users:
            message += f"🔒 Total blocked: <b>{len(blocked_users)}</b>\n\n"

            for user_id, block_info in list(blocked_users.items())[:20]:  # Show first 20
                block_time = block_info.get('blocked_until', 'N/A')
                reason = block_info.get('reason', 'Unknown')

                # Format block time
                if isinstance(block_time, (int, float)):
                    import time
                    remaining = block_time - time.time()
                    if remaining > 0:
                        hours = int(remaining // 3600)
                        minutes = int((remaining % 3600) // 60)
                        time_str = f"{hours}h {minutes}m"
                    else:
                        time_str = "Expired"
                else:
                    time_str = str(block_time)

                message += f"👤 <code>{user_id}</code>\n"
                message += f"   ⏰ {time_str} | 📝 {reason}\n\n"

            if len(blocked_users) > 20:
                message += f"... and {len(blocked_users) - 20} more users"
        else:
            message += "✅ No blocked users"

        keyboard = [
            [InlineKeyboardButton("🔓 Unblock User", callback_data='admin_unblock_user')],
            [InlineKeyboardButton("🔄 Refresh", callback_data='admin_blocked_users')],
            [InlineKeyboardButton("🛡️ Back to Security", callback_data='admin_security_stats')]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)

        # Check if new message differs from current
        current_text = query.message.text if query.message.text else ""
        if current_text != message:
            await query.edit_message_text(
                message,
                reply_markup=reply_markup,
                parse_mode='HTML'
            )
        else:
            logger.debug("Blocked users list message hasn't changed, skipping update")

    except Exception as e:
        logger.error(f"Error getting blocked users list: {e}")
        await query.edit_message_text(
            "❌ Error getting blocked users list",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🛡️ Back to Security", callback_data='admin_security_stats')]])
        )


@admin_only
async def admin_model_stats_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Shows AI model usage statistics"""
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return

    query = update.callback_query
    await query.answer()

    try:
        # Get Gemini statistics
        gemini_stats = gemini_handler.get_usage_stats() if gemini_handler.is_available() else "❌ Gemini unavailable"

        # Get Cloudflare SDXL statistics
        cloudflare_stats = f"""🎨 Cloudflare AI SDXL Statistics:
• Available: {'✅' if cloudflare_sdxl_handler.is_available() else '❌'}
• Model: Stable Diffusion XL Base 1.0
"""

        # Get LLM7 statistics
        llm7_stats = f"""🧠 LLM7 Statistics:
• API key: {'✅ Present' if llm7_handler.api_key else '❌ Missing'}
• Availability: {'✅' if llm7_handler.is_available() else '❌'}
• Priority models: {', '.join(llm7_handler.priority_models[:2])}...
"""

        # Get Groq Moderation statistics
        groq_stats = f"""🛡️ Groq Moderation Statistics:
• Available keys: {len(groq_moderation.api_keys)}
• Clients: {len(groq_moderation.clients)}
• Current key: #{groq_moderation.current_key_index + 1}
• Availability: {'✅' if groq_moderation.is_available() else '❌'}
• Main model: {groq_moderation.default_model}
"""

        full_stats = f"""{gemini_stats}

{cloudflare_stats}

{llm7_stats}

{groq_stats}

🔄 Last update: {datetime.now().strftime('%H:%M:%S')}"""

        await send_message_safe(context.bot, query.message.chat_id, full_stats)

        # Return to admin menu
        await query.edit_message_text("Model statistics sent above ⬆️", reply_markup=admin_menu_keyboard())

    except Exception as e:
        logger.error(f"Error getting model statistics: {e}")
        await query.edit_message_text("An error occurred while getting model statistics.",
                                     reply_markup=admin_menu_keyboard())


@admin_only
async def admin_check_api_keys_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handler for checking API key status"""
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return
    
    query = update.callback_query
    await query.answer()
    
    # Show key check menu
    keyboard = [
        [InlineKeyboardButton("📋 Show Key Status", callback_data='admin_show_key_status')],
        [InlineKeyboardButton("🔍 Check All Keys", callback_data='admin_validate_all_keys')],
        [InlineKeyboardButton("🔙 Back", callback_data='admin_menu')]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    message_text = (
        "🔑 **Gemini API Key Management**\n\n"
        "📋 **Show Key Status** - view current status of all keys\n"
        "🔍 **Check All Keys** - perform full validation of all keys\n\n"
        f"📊 Total keys in system: {len(gemini_handler.api_keys)}\n"
        f"✅ Valid: {len(gemini_handler.get_valid_keys())}\n"
        f"🕒 Last check: {gemini_handler.last_validation_date.strftime('%d.%m.%Y %H:%M') if gemini_handler.last_validation_date else 'Not performed'}"
    )
    
    await safe_edit_message_text(query, message_text, reply_markup=reply_markup, parse_mode='Markdown')

@admin_only
async def admin_show_key_status_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Shows status of all API keys"""
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return
    
    query = update.callback_query
    await query.answer()
    
    try:
        # Get key status report
        status_report = gemini_handler.get_key_status_report()
        
        keyboard = [
            [InlineKeyboardButton("🔍 Check All Keys", callback_data='admin_validate_all_keys')],
            [InlineKeyboardButton("🔙 Back", callback_data='admin_check_api_keys')]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)
        
        await safe_edit_message_text(query, status_report, reply_markup=reply_markup, parse_mode='Markdown')
        
    except Exception as e:
        logger.error(f"Error showing key status: {e}")
        await safe_edit_message_text(
            query, 
            f"❌ Error getting key status: {e}",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data='admin_check_api_keys')]])
        )

@admin_only
async def admin_validate_all_keys_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Performs validation of all API keys"""
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return
    
    query = update.callback_query
    await query.answer()
    
    try:
        await safe_edit_message_text(query, "🔍 Checking all Gemini API keys...\n\nThis may take up to a minute. Please wait.")
        
        # Perform validation in separate thread
        import asyncio
        
        def validate_keys():
            return gemini_handler.validate_all_keys_with_db()
        
        loop = asyncio.get_event_loop()
        results = await loop.run_in_executor(None, validate_keys)
        
        # Generate results report
        report = f"✅ **API key check completed!**\n\n"
        report += f"📊 **Results:**\n"
        report += f"• Total keys: {results['total']}\n"
        report += f"• ✅ Valid: {results['valid']}\n"
        report += f"• ⚠️ Quota exceeded: {results['quota_exceeded']}\n"
        report += f"• ❌ Invalid: {results['invalid']}\n\n"
        
        if results['errors']:
            report += f"❌ **Errors:**\n"
            for error in results['errors'][:5]:  # Show only first 5 errors
                report += f"• {error}\n"
            if len(results['errors']) > 5:
                report += f"• ... and {len(results['errors']) - 5} more errors\n"
        
        report += f"\n🕒 Check time: {datetime.now().strftime('%d.%m.%Y %H:%M')}"
        
        keyboard = [
            [InlineKeyboardButton("📋 Show Detailed Status", callback_data='admin_show_key_status')],
            [InlineKeyboardButton("🔙 Back", callback_data='admin_check_api_keys')]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)
        
        await safe_edit_message_text(query, report, reply_markup=reply_markup, parse_mode='Markdown')
        
        logger.info(f"Admin {query.from_user.id} performed API key check: {results['valid']}/{results['total']} valid")
        
    except Exception as e:
        logger.error(f"Error checking API keys: {e}")
        await safe_edit_message_text(
            query, 
            f"❌ Error checking keys: {e}",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data='admin_check_api_keys')]])
        )

@admin_only
async def admin_broadcast_prompt(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return
    query = update.callback_query
    await query.answer()

    current_date = datetime.now()
    await safe_edit_message_text(query, "Select date for broadcast:",
                                 reply_markup=calendar_keyboard(current_date.year, current_date.month))
    return 'WAITING_BROADCAST_DATE'


async def prev_month_selected(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    year, month = map(int, query.data.split("_")[2].split("-"))
    await safe_edit_message_text(query, "Select date for broadcast:", reply_markup=calendar_keyboard(year, month))
    return 'WAITING_BROADCAST_DATE'


async def next_month_selected(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    year, month = map(int, query.data.split("_")[2].split("-"))
    await safe_edit_message_text(query, "Select date for broadcast:", reply_markup=calendar_keyboard(year, month))
    return 'WAITING_BROADCAST_DATE'


async def broadcast_date_selected(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    selected_date = datetime.strptime(query.data.split("_")[1], "%Y-%m-%d").date()
    context.user_data['broadcast_date'] = selected_date

    await safe_edit_message_text(query,
                                 f"Selected date: {selected_date.strftime('%d.%m.%Y')}. Select time for broadcast:",
                                 reply_markup=time_keyboard())
    return 'WAITING_BROADCAST_TIME'


async def broadcast_time_selected(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    selected_time = int(query.data.split("_")[1])
    from datetime import time as datetime_time
    broadcast_datetime = datetime.combine(context.user_data['broadcast_date'], datetime_time(hour=selected_time))
    context.user_data['broadcast_datetime'] = broadcast_datetime

    await safe_edit_message_text(query,
                                 f"Selected time: {broadcast_datetime.strftime('%d.%m.%Y %H:%M')}. Enter message text for broadcast:")
    return 'WAITING_BROADCAST_MESSAGE'


async def send_scheduled_message(context: ContextTypes.DEFAULT_TYPE):
    scheduled_message_id = context.job.data

    session = Session()
    try:
        # Get scheduled message
        scheduled_message = session.query(ScheduledMessage).filter(
            ScheduledMessage.id == scheduled_message_id
        ).first()

        if not scheduled_message:
            logger.error(f"Scheduled message with ID {scheduled_message_id} not found")
            return

        if scheduled_message.is_sent:
            logger.info(f"Message {scheduled_message_id} has already been sent")
            return

        logger.info(f"Starting to send scheduled message {scheduled_message_id}")

        # Check image file if specified
        photo_file_data = None
        if scheduled_message.message_photo_path:
            if os.path.exists(scheduled_message.message_photo_path):
                try:
                    with open(scheduled_message.message_photo_path, 'rb') as photo_file:
                        photo_file_data = photo_file.read()
                    logger.info(f"Image file loaded: {scheduled_message.message_photo_path}")
                except Exception as file_error:
                    logger.error(f"Error reading image file {scheduled_message.message_photo_path}: {file_error}")
                    photo_file_data = None
            else:
                logger.warning(f"Image file not found: {scheduled_message.message_photo_path}")

        # Get active users in batches for memory optimization
        batch_size = 100
        offset = 0
        total_sent = 0
        total_errors = 0

        while True:
            # Get user batch
            users_batch = session.query(User).offset(offset).limit(batch_size).all()

            if not users_batch:
                break  # No more users

            logger.info(f"Processing user batch: {offset + 1}-{offset + len(users_batch)}")

            # Send messages to users in batch
            for user in users_batch:
                try:
                    # Send image if present (create new BytesIO for each user)
                    if photo_file_data:
                        photo_io = BytesIO(photo_file_data)
                        photo_io.name = 'image.jpg'

                        if scheduled_message.message_photo_caption:
                            await context.bot.send_photo(
                                chat_id=user.telegram_id,
                                photo=photo_io,
                                caption=scheduled_message.message_photo_caption
                            )
                        else:
                            await context.bot.send_photo(
                                chat_id=user.telegram_id,
                                photo=photo_io
                            )

                    # Send text message if present
                    if scheduled_message.message_text:
                        await context.bot.send_message(
                            chat_id=user.telegram_id,
                            text=scheduled_message.message_text
                        )

                    total_sent += 1

                except Exception as user_error:
                    total_errors += 1
                    logger.error(f"Error sending message to user {user.telegram_id}: {user_error}")
                    continue

            offset += batch_size

            # Small pause between batches to reduce API load
            if users_batch and len(users_batch) == batch_size:
                await asyncio.sleep(0.5)

        # Mark message as sent
        scheduled_message.is_sent = True
        session.commit()

        logger.info(f"Sending scheduled message {scheduled_message_id} completed. "
                   f"Success: {total_sent}, Errors: {total_errors}")

    except Exception as e:
        logger.error(f"Error sending scheduled message {scheduled_message_id}: {e}")
        session.rollback()
    finally:
        session.close()


@limit_message_length(max_length=5000)
@admin_only
async def admin_broadcast_send(update: Update, context: ContextTypes.DEFAULT_TYPE):
    logger.info("Starting admin_broadcast_send execution")

    broadcast_message = update.message.text
    broadcast_datetime = context.user_data.get('broadcast_datetime')
    broadcast_photo = await update.message.photo[-1].get_file() if update.message.photo else None
    broadcast_photo_caption = update.message.caption

    logger.info(f"Message text: {broadcast_message}")
    logger.info(f"Send date and time: {broadcast_datetime}")

    if not broadcast_datetime:
        logger.error("Error: broadcast_datetime not found in context.user_data")
        await update.message.reply_text("An error occurred: send date not specified.")
        return ConversationHandler.END

    session = Session()
    try:
        photo_path = None
        if broadcast_photo:
            # Generate unique filename with collision protection
            max_attempts = 5
            for attempt in range(max_attempts):
                photo_name = f"{uuid4()}.jpg"
                photo_path = os.path.join(IMAGES_FOLDER, photo_name)
                        
                # Check that file doesn't exist
                if not os.path.exists(photo_path):
                    break
                            
                if attempt == max_attempts - 1:
                    logger.error("Failed to create unique filename after 5 attempts")
                    await update.message.reply_text("An error occurred while saving the image.")
                    return ConversationHandler.END
            
            await broadcast_photo.download_to_drive(photo_path)

        scheduled_message = ScheduledMessage(
            message_text=broadcast_message,
            message_photo_path=photo_path,
            message_photo_caption=broadcast_photo_caption,
            scheduled_at=broadcast_datetime
        )
        session.add(scheduled_message)
        session.commit()
        logger.info(f"Message {scheduled_message.id} successfully added to database")

        # Format date without using locale
        formatted_date = broadcast_datetime.strftime('%d.%m.%Y')
        formatted_time = broadcast_datetime.strftime('%H:%M')
        
        await update.message.reply_text(
            f"Message saved and will be sent on {formatted_date} at {formatted_time}.",
            reply_markup=admin_menu_keyboard()
        )

        try:
            # Calculate time until sending
            delay_seconds = broadcast_datetime.timestamp() - datetime.now().timestamp()
            logger.info(f"Scheduling task with delay of {delay_seconds} seconds for message ID {scheduled_message.id}")
            
            context.job_queue.run_once(
                send_scheduled_message,
                delay_seconds,
                data=scheduled_message.id,
                name=f"msg_{scheduled_message.id}"  # Short English name
            )
            logger.info(f"Task to send message {scheduled_message.id} successfully scheduled")
        except Exception as job_error:
            logger.error(f"Error scheduling send task: {job_error}")
            logger.error(f"Error type: {type(job_error)}")
            await update.message.reply_text("Message saved, but an error occurred while scheduling sending.")

    except Exception as e:
        session.rollback()
        # Delete uploaded file on DB save error
        if photo_path and os.path.exists(photo_path):
            try:
                os.remove(photo_path)
                logger.info(f"Deleted image file after error: {photo_path}")
            except Exception as cleanup_error:
                logger.warning(f"Failed to delete file after error {photo_path}: {cleanup_error}")
        
        logger.error(f"Error saving scheduled message: {e}")
        await update.message.reply_text("An error occurred while saving the message.")
        return ConversationHandler.END

    finally:
        session.close()

    context.user_data.clear()
    logger.info("Finishing admin_broadcast_send execution")
    return ConversationHandler.END


@admin_only
async def admin_report_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Generates extended Excel report with detailed statistics and charts"""
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return
    query = update.callback_query
    await query.answer()

    try:
        # Notify about start of generation
        await safe_edit_message_text(query, "🔄 Updating data...")

        # Run data migration (update caches)
        migrate_and_update_user_data()

        await safe_edit_message_text(query, "📊 Collecting statistics...")

        # Collect all statistics
        stats = collect_comprehensive_statistics()
        if not stats:
            await safe_edit_message_text(query, "❌ Error collecting statistics.", reply_markup=admin_menu_keyboard())
            return

        await safe_edit_message_text(query, "📊 Creating report sheets...")

        # Create new workbook
        workbook = openpyxl.Workbook()

        # Remove default sheet
        default_sheet = workbook.active
        workbook.remove(default_sheet)

        # === CREATE ALL SHEETS ===

        # 1. Dashboard with general statistics and charts
        add_dashboard_sheet(workbook, stats)

        # 2. Extended user sheet
        add_users_detailed_sheet(workbook)

        # 3. Activity analysis
        add_activity_sheet(workbook, stats)

        # 4. Subscription and revenue analysis
        add_subscription_analysis_sheet(workbook, stats)

        # 5. Referral system analysis
        add_referrals_sheet(workbook, stats)

        # 6. Channel users (existing functionality)
        add_channel_members_sheet(workbook)

        # 7. Refund analysis
        add_refunds_analysis_sheet(workbook)

        await safe_edit_message_text(query, "📈 Adding charts...")

        # Add charts to Dashboard
        dashboard_sheet = workbook["📊 Dashboard"]
        add_charts_to_dashboard(dashboard_sheet, stats)

        await safe_edit_message_text(query, "💾 Saving file...")

        # Save file
        excel_file = BytesIO()
        workbook.save(excel_file)
        excel_file.seek(0)

        # Generate filename with date
        current_date = datetime.now().strftime("%Y-%m-%d_%H-%M")
        filename = f"bot_analytics_report_{current_date}.xlsx"

        # Generate detailed report description
        caption = f"""📊 <b>EXTENDED ANALYTICAL REPORT</b>

📅 Date: {stats['general']['generation_date']}
👥 Total users: {stats['general']['total_users']}
✅ With access: {stats['general']['users_with_access']}
📝 Generations: {stats['general']['total_generations']}
🖼️ Images: {stats['general']['total_images']}

📋 <b>Report Sheets:</b>
• 📊 Dashboard - general statistics and charts
• 👥 Users - detailed information
• 📈 Activity - usage analysis
• 💰 Subscriptions - revenues and tariffs
• 🔗 Referrals - referral system
• 📺 Channel Users - channel participants"""

        # Send file
        await context.bot.send_document(
            chat_id=query.message.chat_id,
            document=excel_file,
            filename=filename,
            caption=caption,
            parse_mode='HTML'
        )

        await safe_edit_message_text(
            query,
            "✅ Extended analytical report successfully generated and sent!",
            reply_markup=admin_menu_keyboard()
        )

        logger.info(f"Extended Excel report successfully generated for admin {query.from_user.id}")

    except Exception as e:
        logger.error(f"Error creating extended report: {e}")
        await safe_edit_message_text(
            query,
            f"❌ An error occurred while creating the report: {str(e)[:100]}...",
            reply_markup=admin_menu_keyboard()
        )


async def generation_menu_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.callback_query.message.chat.type != ChatType.PRIVATE:
        return
    query = update.callback_query
    await query.answer()

