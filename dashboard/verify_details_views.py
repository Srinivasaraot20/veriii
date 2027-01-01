import os
from datetime import date, timedelta
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required, user_passes_test
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from masterdata.models import Program, TrainingPartner
from registrations.age import is_minor
from registrations.constants import EDUCATION_CONFIG, PROGRAM_APPLYING_QUALIFICATION_MAP
from registrations.models import (
    DocumentCorrectionRequest,
    DocumentVerification,
    SUBMITTED_STATUS_CODES,
    StudentApplication,
    UploadedDocument,
)
from dashboard.correction_views import _get_user_role_and_institution, _ensure_application_access, _scope_applications_for_user, DOC_TYPE_LABELS


def _staff_or_nodal_check(user):
    role, _ = _get_user_role_and_institution(user)
    return bool(role)


def get_application_documents(application):
    """Discover all uploaded documents for a StudentApplication and ensure DocumentVerification rows exist."""
    label_map = {
        'passport_photo': 'Passport Size Photograph',
        'signature': 'Signature',
        'aadhaar': 'Aadhaar Card',
        'left_thumb': 'Thumb Impression',
        'abc_id': 'ABC ID (Apaar ID)',
        'father_signature': "Father's / Guardian's Signature",
        'community_certificate': 'Caste / Category Certificate',
        'additional_documents': 'Other / Additional Documents',
        'parent_guardian_identity_proof': 'Parent / Guardian Consent ID Proof',
    }
    image_exts = {'.jpg', '.jpeg', '.png', '.webp', '.gif'}
    minor_flag = is_minor(application.dob)

    discovered = []
    docs = UploadedDocument.objects.filter(application=application).order_by('doc_type', 'id')
    for doc in docs:
        file_field = doc.original_file or doc.compressed_file
        if not file_field or not getattr(file_field, 'name', ''):
            continue
        doc_key = (doc.doc_type or '').strip().lower()
        if doc_key == 'parent_guardian_identity_proof' and not minor_flag:
            continue
        label = label_map.get(doc_key, doc.doc_type_display or doc_key.replace('_', ' ').title())
        ext = os.path.splitext(file_field.name)[1].lower()
        verification, _ = DocumentVerification.objects.get_or_create(
            application=application,
            document_type=doc_key,
            defaults={'document_label': label},
        )
        if verification.document_label != label:
            verification.document_label = label
            verification.save(update_fields=['document_label'])
        discovered.append({
            'verification': verification,
            'document_type': doc_key,
            'label': label,
            'url': file_field.url,
            'filename': os.path.basename(file_field.name),
            'is_image': ext in image_exts,
            'is_pdf': ext == '.pdf',
        })
    return discovered


@login_required
@user_passes_test(_staff_or_nodal_check)
def verify_details_list(request):
    role, assigned_inst = _get_user_role_and_institution(request.user)
    base_qs = (
        StudentApplication.objects
        .select_related('status', 'program_opting', 'training_partner', 'community', 'state', 'district', 'assigned_to')
        .prefetch_related('document_verifications')
        .filter(is_archived=False)
    )
    base_qs = _scope_applications_for_user(base_qs, role, assigned_inst)

    active_tab = (request.GET.get('tab') or 'submitted').strip().lower()
    if active_tab not in ('submitted', 'draft'):
        active_tab = 'submitted'

    submitted_base = base_qs.filter(status__code__in=SUBMITTED_STATUS_CODES)
    draft_base = base_qs.exclude(status__code__in=SUBMITTED_STATUS_CODES)

    submitted_count = submitted_base.count()
    draft_count = draft_base.count()
    has_pending_submitted = submitted_base.filter(
        document_verifications__status='pending'
    ).exists()

    if active_tab == 'draft':
        qs = draft_base.order_by('-submission_date', '-id')
        date_field = 'submission_date'
    else:
        qs = submitted_base.order_by('-submitted_at', '-submission_date', '-id')
        date_field = 'submitted_at'

    college = (request.GET.get('college') or '').strip()
    edu_level = (request.GET.get('education_level') or '').strip()
    edu_branch = (request.GET.get('education_branch') or '').strip()
    year_study = (request.GET.get('year_of_study') or '').strip()
    v_status = (request.GET.get('verification_status') or '').strip()
    q = (request.GET.get('q') or '').strip()
    program_id = (request.GET.get('program') or '').strip()
    training_partner_id = (request.GET.get('training_partner') or '').strip()
    batch_code = (request.GET.get('batch_code') or '').strip()
    assigned_to_filter = (request.GET.get('assigned_to') or '').strip()
    if not request.user.is_superuser and 'assigned_to' not in request.GET:
        assigned_to_filter = str(request.user.id)
    age_group = (request.GET.get('age_group') or '').strip()
    date_range = (request.GET.get('date_range') or '').strip()
    date_from = (request.GET.get('date_from') or '').strip()
    date_to = (request.GET.get('date_to') or '').strip()

    if college:
        qs = qs.filter(institution__icontains=college)
    if edu_level:
        qs = qs.filter(education_level=edu_level)
    if edu_branch:
        qs = qs.filter(education_branch__icontains=edu_branch)
    if year_study:
        try:
            qs = qs.filter(year_of_study=int(year_study))
        except (TypeError, ValueError):
            pass
    if program_id:
        qs = qs.filter(program_opting_id=program_id)
    if training_partner_id:
        qs = qs.filter(training_partner_id=training_partner_id)
    if assigned_to_filter == 'unassigned':
        qs = qs.filter(assigned_to__isnull=True)
    elif assigned_to_filter.isdigit():
        qs = qs.filter(assigned_to_id=int(assigned_to_filter))

    if batch_code == '__unassigned__':
        qs = qs.filter(Q(batch_code__isnull=True) | Q(batch_code=''))
    elif batch_code:
        qs = qs.filter(batch_code=batch_code)
    if age_group in ('below_18', '18_and_above'):
        today_ist = timezone.localdate()
        try:
            cutoff_18 = today_ist.replace(year=today_ist.year - 18)
        except ValueError:
            cutoff_18 = today_ist.replace(year=today_ist.year - 18, day=28)
        if age_group == 'below_18':
            qs = qs.filter(dob__gt=cutoff_18)
        else:
            qs = qs.filter(dob__lte=cutoff_18)

    if date_range == 'today':
        today_ist = timezone.localdate()
        qs = qs.filter(**{f'{date_field}__date': today_ist})
    elif date_range == 'last24h':
        since_24h = timezone.now() - timedelta(hours=24)
        qs = qs.filter(**{f'{date_field}__gte': since_24h})
    elif date_range == 'last7':
        today_ist = timezone.localdate()
        qs = qs.filter(**{f'{date_field}__date__gte': today_ist - timedelta(days=6)})
    elif date_range == 'custom' or date_from or date_to:
        if date_from:
            try:
                d_from = timezone.datetime.strptime(date_from, '%Y-%m-%d').date()
                qs = qs.filter(**{f'{date_field}__date__gte': d_from})
            except ValueError:
                pass
        if date_to:
            try:
                d_to = timezone.datetime.strptime(date_to, '%Y-%m-%d').date()
                qs = qs.filter(**{f'{date_field}__date__lte': d_to})
            except ValueError:
                pass

    if q:
        qs = qs.filter(
            Q(full_name__icontains=q)
            | Q(aadhaar_number__icontains=q)
            | Q(mobile_number__icontains=q)
            | Q(email__icontains=q)
            | Q(application_number__icontains=q)
        )

    apps = list(qs)
    rows = []
    for app in apps:
        verifs = list(app.document_verifications.all())
        total = len(verifs)
        verified_count = sum(1 for v in verifs if v.status == 'verified')
        rejected_count = sum(1 for v in verifs if v.status == 'not_verified')
        pending_count = sum(1 for v in verifs if v.status == 'pending')

        if rejected_count > 0:
            overall = 'has_not_verified'
        elif total > 0 and verified_count == total:
            overall = 'verified'
        else:
            overall = 'pending'

        if v_status and overall != v_status:
            continue

        edu_cfg = EDUCATION_CONFIG.get(app.education_level or '', {})
        rows.append({
            'app': app,
            'education_level_label': edu_cfg.get('label', app.education_level or '—'),
            'total_docs': total,
            'verified_count': verified_count,
            'rejected_count': rejected_count,
            'pending_count': pending_count,
            'overall': overall,
        })

    paginator = Paginator(rows, 25)
    page_obj = paginator.get_page(request.GET.get('page'))

    colleges = (
        base_qs
        .exclude(institution__isnull=True)
        .exclude(institution='')
        .values_list('institution', flat=True)
        .distinct()
        .order_by('institution')
    )
    batch_codes = sorted(set(
        base_qs
        .exclude(batch_code__isnull=True)
        .exclude(batch_code='')
        .values_list('batch_code', flat=True)
        .distinct()
    ))

    filter_params = {
        'tab': active_tab,
        'college': college,
        'education_level': edu_level,
        'education_branch': edu_branch,
        'year_of_study': year_study,
        'verification_status': v_status,
        'q': q,
        'program': program_id,
        'training_partner': training_partner_id,
        'batch_code': batch_code,
        'assigned_to': assigned_to_filter,
        'age_group': age_group,
        'date_range': date_range,
        'date_from': date_from,
        'date_to': date_to,
    }
    query_string = urlencode({k: v for k, v in filter_params.items() if v})

    from django.contrib.auth import get_user_model
    UserModel = get_user_model()
    staff_users = list(
        UserModel.objects.filter(is_staff=True, is_active=True)
        .prefetch_related('groups')
        .order_by('first_name', 'username')
    )
    for su in staff_users:
        full = su.get_full_name().strip()
        grp = su.groups.first()
        su.display_label = f"{full or su.username} — {grp.name}" if grp else (full or su.username)

    context = {
        'staff_users': staff_users,
        'page_obj': page_obj,
        'active_tab': active_tab,
        'submitted_count': submitted_count,
        'draft_count': draft_count,
        'has_pending_submitted': has_pending_submitted,
        'colleges': colleges,
        'programs': Program.objects.filter(is_active=True).order_by('name'),
        'training_partners': TrainingPartner.objects.filter(is_active=True).order_by('name'),
        'batch_codes': batch_codes,
        'education_config': EDUCATION_CONFIG,
        'doc_type_labels': DOC_TYPE_LABELS,
        'query_string': query_string,
        'filters': filter_params,
    }
    return render(request, 'dashboard/verify_details_list.html', context)


def send_assignment_notification_email(request, target_user, apps, assignment_note='', assigned_at=None):
    """Send one consolidated assignment email to target_user for all assigned applications."""
    from collections import Counter
    from html import escape
    from zoneinfo import ZoneInfo
    from django.urls import reverse
    from utils.email_service import send_portal_email

    apps_list = list(apps)
    count = len(apps_list)
    target_label = target_user.get_full_name().strip() or target_user.username
    college_counts = Counter(
        ((app.institution or '').strip() or 'Not Specified') for app in apps_list
    )
    sorted_colleges = sorted(college_counts.items(), key=lambda x: (-x[1], x[0].lower()))
    college_summary = '; '.join(f'{col}: {cnt}' for col, cnt in sorted_colleges[:10])
    if len(sorted_colleges) > 10:
        college_summary += f'; +{len(sorted_colleges) - 10} more'

    recipient_email = (target_user.email or '').strip()
    if not recipient_email:
        return (
            False,
            'no_email',
            f'Assigned {count} application(s) to {target_label}, but no email was sent because their account has no email address configured.',
            college_summary,
        )

    ist_tz = ZoneInfo('Asia/Kolkata')
    assigned_dt = timezone.localtime(assigned_at or timezone.now(), ist_tz).strftime('%d %b %Y, %I:%M %p IST')
    assigned_by = request.user.get_full_name().strip() or request.user.username
    dashboard_url = request.build_absolute_uri(
        reverse('verify_details_list') + f'?assigned_to={target_user.id}'
    )

    subject = f'[CSC Portal] {count} Student Application(s) Assigned to You'

    # Plain-text body
    college_lines = '\n'.join(f'  - {col}: {cnt}' for col, cnt in sorted_colleges)
    note_line = f'Admin Note / Remarks: {assignment_note}\n' if assignment_note else ''
    student_lines = ''
    if count <= 20:
        student_lines = '\nAssigned Students:\n' + '\n'.join(
            f"  - {app.application_number or app.id} | {app.full_name or '-'} | {(app.institution or '').strip() or 'Not Specified'}"
            for app in apps_list
        ) + '\n'
    else:
        student_lines = '\n(Full student list is available inside the portal.)\n'

    plain_body = (
        f'Hello {target_label},\n\n'
        f'{count} student application(s) have been assigned to you on the CSC Portal.\n\n'
        f'Assigned By: {assigned_by}\n'
        f'Assigned Date & Time: {assigned_dt}\n'
        f'Total Allocated: {count} application(s)\n'
        f'{note_line}\n'
        f'College-wise Breakdown:\n{college_lines}\n'
        f'{student_lines}\n'
        f'Open your assigned queue directly:\n{dashboard_url}\n\n'
        f'Regards,\nCSC Portal Admin Team'
    )

    # HTML body
    college_rows_html = ''.join(
        f'<tr><td style="padding:6px 10px;border:1px solid #e5e7eb;">{escape(col)}</td>'
        f'<td style="padding:6px 10px;border:1px solid #e5e7eb;text-align:right;font-weight:600;">{cnt}</td></tr>'
        for col, cnt in sorted_colleges
    )
    note_html = (
        f'<p style="margin:8px 0;"><strong>Admin Note / Remarks:</strong> {escape(assignment_note)}</p>'
        if assignment_note else ''
    )
    if count <= 20:
        student_rows_html = ''.join(
            f'<tr>'
            f'<td style="padding:6px 10px;border:1px solid #e5e7eb;">{escape(str(app.application_number or app.id))}</td>'
            f'<td style="padding:6px 10px;border:1px solid #e5e7eb;">{escape(app.full_name or "-")}</td>'
            f'<td style="padding:6px 10px;border:1px solid #e5e7eb;">{escape((app.institution or "").strip() or "Not Specified")}</td>'
            f'</tr>'
            for app in apps_list
        )
        student_section_html = (
            '<h3 style="margin:18px 0 8px;font-size:15px;color:#111827;">Assigned Students</h3>'
            '<table style="border-collapse:collapse;width:100%;font-size:13px;">'
            '<thead><tr style="background:#f3f4f6;">'
            '<th style="padding:6px 10px;border:1px solid #e5e7eb;text-align:left;">App No</th>'
            '<th style="padding:6px 10px;border:1px solid #e5e7eb;text-align:left;">Student Name</th>'
            '<th style="padding:6px 10px;border:1px solid #e5e7eb;text-align:left;">College</th>'
            '</tr></thead>'
            f'<tbody>{student_rows_html}</tbody></table>'
        )
    else:
        student_section_html = (
            '<p style="margin:14px 0;color:#4b5563;font-size:13px;">'
            'The full list of assigned students is available inside the CSC Portal.'
            '</p>'
        )

    html_body = (
        '<div style="font-family:Arial,sans-serif;color:#1f2937;max-width:680px;margin:0 auto;">'
        '<h2 style="color:#0d6efd;margin-bottom:8px;">Student Applications Assigned</h2>'
        f'<p>Hello <strong>{escape(target_label)}</strong>,</p>'
        f'<p><strong>{count}</strong> student application(s) have been assigned to you on the CSC Portal.</p>'
        '<div style="background:#f9fafb;border:1px solid #e5e7eb;border-radius:6px;padding:12px 14px;margin:12px 0;font-size:14px;">'
        f'<p style="margin:4px 0;"><strong>Assigned By:</strong> {escape(assigned_by)}</p>'
        f'<p style="margin:4px 0;"><strong>Assigned Date &amp; Time:</strong> {escape(assigned_dt)}</p>'
        f'<p style="margin:4px 0;"><strong>Total Allocated:</strong> {count} application(s)</p>'
        f'{note_html}'
        '</div>'
        '<h3 style="margin:16px 0 8px;font-size:15px;color:#111827;">College-wise Breakdown</h3>'
        '<table style="border-collapse:collapse;width:100%;font-size:13px;">'
        '<thead><tr style="background:#f3f4f6;">'
        '<th style="padding:6px 10px;border:1px solid #e5e7eb;text-align:left;">College</th>'
        '<th style="padding:6px 10px;border:1px solid #e5e7eb;text-align:right;">Count</th>'
        '</tr></thead>'
        f'<tbody>{college_rows_html}</tbody></table>'
        f'{student_section_html}'
        '<div style="margin:20px 0;">'
        f'<a href="{escape(dashboard_url)}" style="display:inline-block;background:#0d6efd;color:#ffffff;text-decoration:none;padding:10px 18px;border-radius:6px;font-weight:600;">Open Assigned Applications</a>'
        '</div>'
        '<p style="font-size:12px;color:#6b7280;">Regards,<br>CSC Portal Admin Team</p>'
        '</div>'
    )

    email_ok, email_msg = send_portal_email(
        subject,
        plain_body,
        [recipient_email],
        html_body=html_body,
    )
    return email_ok, ('sent' if email_ok else 'failed'), email_msg, college_summary


@login_required
@user_passes_test(_staff_or_nodal_check)
@require_POST
def verify_details_bulk_action(request):
    """Execute bulk operations on selected StudentApplications from /dashboard/verify-details/."""
    import csv
    import io
    import zipfile
    from django.http import HttpResponse
    from django.urls import reverse
    from masterdata.models import ApplicationStatus

    next_url = (request.POST.get('next') or '').strip()
    if not next_url.startswith('/dashboard/verify-details/'):
        next_url = reverse('verify_details_list')

    raw_ids = request.POST.getlist('selected_ids')
    if not raw_ids:
        csv_ids = (request.POST.get('selected_ids_csv') or '').strip()
        if csv_ids:
            raw_ids = [x.strip() for x in csv_ids.split(',') if x.strip()]
    selected_ids = []
    for val in raw_ids:
        try:
            selected_ids.append(int(val))
        except (TypeError, ValueError):
            pass

    if not selected_ids:
        messages.warning(request, 'Please select at least one student application.')
        return redirect(next_url)

    role, assigned_inst = _get_user_role_and_institution(request.user)
    qs = StudentApplication.objects.filter(id__in=selected_ids, is_archived=False)
    qs = _scope_applications_for_user(qs, role, assigned_inst)
    apps = list(
        qs.select_related(
            'status', 'program_opting', 'training_partner', 'state', 'district',
            'community', 'religion', 'marital_status', 'ex_serviceman',
            'occupation', 'qualification',
        )
        .prefetch_related('document_verifications', 'documents')
    )
    if not apps:
        messages.warning(request, 'No accessible applications found for the selected IDs.')
        return redirect(next_url)

    action = (request.POST.get('action') or '').strip()
    now = timezone.now()

    if action == 'assign_user':
        from django.contrib.auth import get_user_model
        from dashboard.models import AuditLog

        assigned_to_id = (request.POST.get('assigned_to') or '').strip()
        assignment_note = (request.POST.get('assignment_note') or '').strip()
        UserModel = get_user_model()
        target_user = None
        if assigned_to_id.isdigit():
            target_user = UserModel.objects.filter(
                pk=int(assigned_to_id), is_staff=True, is_active=True
            ).first()
        if not target_user:
            messages.error(request, 'Please select a valid active staff user.')
            return redirect(next_url)

        app_ids = [a.id for a in apps]
        StudentApplication.objects.filter(id__in=app_ids).update(
            assigned_to=target_user,
            assigned_by=request.user,
            assigned_at=now,
            assignment_note=assignment_note,
        )
        target_label = target_user.get_full_name().strip() or target_user.username
        email_ok, email_status, email_msg, college_summary = send_assignment_notification_email(
            request, target_user, apps, assignment_note=assignment_note, assigned_at=now
        )
        AuditLog.objects.create(
            user=request.user,
            action='APPLICATION_ASSIGNED',
            detail=(
                f"Assigned {len(apps)} application(s) to {target_label}"
                + (f" (Note: {assignment_note})" if assignment_note else '')
                + f" | Colleges: {college_summary}"
                + f" | Email: {email_status} ({email_msg})"
            ),
            application_ids=','.join(str(aid) for aid in app_ids),
        )
        if email_status == 'no_email':
            messages.warning(request, email_msg)
        elif email_ok:
            messages.success(
                request,
                f'Assigned {len(apps)} application(s) to {target_label}. Notification email sent to {target_user.email}.',
            )
        else:
            messages.warning(
                request,
                f'Assigned {len(apps)} application(s) to {target_label}, but notification email failed: {email_msg}',
            )
        return redirect(next_url)

    if action == 'mark_verified':
        updated_apps = 0
        skipped_apps = 0
        for app in apps:
            docs = get_application_documents(app)
            if not docs:
                skipped_apps += 1
                continue
            verif_ids = [d['verification'].id for d in docs]
            DocumentVerification.objects.filter(id__in=verif_ids).update(
                status='verified',
                verified_by=request.user,
                verified_at=now,
            )
            updated_apps += 1
        msg = f'Marked all documents Verified for {updated_apps} application(s).'
        if skipped_apps:
            msg += f' Skipped {skipped_apps} with no uploaded documents.'
        messages.success(request, msg)
        return redirect(next_url)

    if action == 'mark_pending':
        updated_apps = 0
        skipped_apps = 0
        for app in apps:
            verifs = list(app.document_verifications.all())
            if not verifs:
                skipped_apps += 1
                continue
            DocumentVerification.objects.filter(application=app).update(
                status='pending',
                verified_by=None,
                verified_at=None,
            )
            updated_apps += 1
        msg = f'Reset document verification to Pending for {updated_apps} application(s).'
        if skipped_apps:
            msg += f' Skipped {skipped_apps} with no uploaded documents.'
        messages.success(request, msg)
        return redirect(next_url)

    if action == 'request_reupload':
        target_doc = (request.POST.get('doc_type') or 'all_pending').strip()
        reason = (request.POST.get('reason') or '').strip()
        from dashboard.correction_views import send_correction_email
        sent_count = 0
        skipped_count = 0
        for app in apps:
            if not app.email:
                skipped_count += 1
                continue
            if target_doc == 'all_pending':
                target_verifs = [
                    v for v in app.document_verifications.all()
                    if v.status in ('pending', 'not_verified')
                ]
                if not target_verifs:
                    skipped_count += 1
                    continue
                for v in target_verifs:
                    cr = DocumentCorrectionRequest.objects.create(
                        application=app,
                        document_type=v.document_type,
                        document_label=v.document_label or DOC_TYPE_LABELS.get(v.document_type, v.document_type),
                        reason=reason,
                        requested_by=request.user,
                        requested_by_role=role or 'admin',
                    )
                    try:
                        send_correction_email(request, cr)
                    except Exception:
                        pass
                sent_count += 1
            else:
                label = DOC_TYPE_LABELS.get(target_doc, target_doc.replace('_', ' ').title())
                cr = DocumentCorrectionRequest.objects.create(
                    application=app,
                    document_type=target_doc,
                    document_label=label,
                    reason=reason,
                    requested_by=request.user,
                    requested_by_role=role or 'admin',
                )
                try:
                    send_correction_email(request, cr)
                except Exception:
                    pass
                sent_count += 1
        msg = f'Sent re-upload request(s) for {sent_count} application(s).'
        if skipped_count:
            msg += f' Skipped {skipped_count} (missing email or no matching documents).'
        messages.success(request, msg)
        return redirect(next_url)

    if action == 'assign_batch':
        batch_code = (request.POST.get('batch_code') or '').strip()
        if not batch_code:
            messages.warning(request, 'Please enter a Batch Code.')
            return redirect(next_url)
        count = qs.update(batch_code=batch_code)
        messages.success(request, f'Assigned batch code "{batch_code}" to {count} application(s).')
        return redirect(next_url)

    if action == 'update_status':
        target_status = (request.POST.get('target_status') or '').strip().upper()
        if target_status not in ('SUBMITTED', 'INCOMPLETE'):
            messages.warning(request, 'Invalid target status.')
            return redirect(next_url)
        status_obj, _ = ApplicationStatus.objects.get_or_create(
            code=target_status,
            defaults={'name': 'Submitted' if target_status == 'SUBMITTED' else 'Incomplete'},
        )
        updated = 0
        for app in apps:
            app.status = status_obj
            update_fields = ['status']
            if target_status == 'SUBMITTED' and not app.submitted_at:
                app.submitted_at = now
                update_fields.append('submitted_at')
            app.save(update_fields=update_fields)
            updated += 1
        messages.success(request, f'Updated status to {status_obj.name} for {updated} application(s).')
        return redirect(next_url)

    if action in ('download_compressed', 'download_original'):
        buf = io.BytesIO()
        files_added = 0
        use_compressed = (action == 'download_compressed')
        with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as zf:
            for app in apps:
                folder = (app.application_number or app.aadhaar_number or f'app_{app.id}').strip()
                for doc in app.documents.all():
                    file_field = (doc.compressed_file or doc.original_file) if use_compressed else (doc.original_file or doc.compressed_file)
                    if not file_field or not getattr(file_field, 'name', ''):
                        continue
                    try:
                        with file_field.open('rb') as fh:
                            arc_name = f'{folder}/{os.path.basename(file_field.name)}'
                            zf.writestr(arc_name, fh.read())
                            files_added += 1
                    except Exception:
                        continue
        if files_added == 0:
            messages.warning(request, 'No downloadable documents found for the selected applications.')
            return redirect(next_url)
        buf.seek(0)
        suffix = 'compressed' if use_compressed else 'original'
        response = HttpResponse(buf.getvalue(), content_type='application/zip')
        response['Content-Disposition'] = f'attachment; filename="verify_documents_{suffix}_{timezone.localtime(now).strftime("%Y%m%d_%H%M")}.zip"'
        return response

    if action in ('export_csv', 'export_excel'):
        import openpyxl
        from openpyxl.styles import Font, PatternFill, Alignment
        from openpyxl.utils import get_column_letter

        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = 'Selected Students'

        doc_slots = [
            ('aadhaar', 'Aadhaar Card'),
            ('passport_photo', 'Passport Size Photograph'),
            ('signature', 'Signature'),
            ('left_thumb', 'Thumb Impression'),
            ('father_signature', "Father's / Guardian's Signature"),
            ('community_certificate', 'Caste / Category Certificate'),
            ('abc_id', 'ABC ID Document'),
            ('additional_documents', 'Other / Additional Documents'),
            ('parent_guardian_identity_proof', 'Guardian Consent ID Proof'),
        ]

        headers = [
            # 1. Application Metadata & Quick Links
            'Application No / ID', 'Application Status', 'Submission Date (IST)',
            'Created / Draft Date (IST)', 'Last Updated Date (IST)', 'Admin Verify Page URL',
            # 2. Personal Details
            'Full Name (as per Aadhaar)', 'Date of Birth (as per Aadhaar)', 'Age',
            'Gender', "Father's Name (as per Aadhaar)", "Mother's Name (as per Aadhaar)",
            'Marital Status', 'Category / Caste', 'Religion', 'Nationality',
            'Ex-Service Man', 'Physically Handicapped (PwD)', 'Annual Income', 'Occupation',
            'Minor (< 18)', 'Minor Consent Relation', 'Minor Consent Provider Name',
            'Minor Consent Auth Mode', 'Minor Consent Auth ID',
            # 3. Contact Details
            'Mobile Number', 'Alternate Phone Number', 'Email Address', 'Aadhaar Number',
            'Complete Address', 'State', 'District', 'Pincode',
            # 4. Educational Details
            'Name of the Program Opting', 'Applying Qualification',
            'Name of Educational Institution (College)', 'Education Level / Qualification',
            'Stream / Branch', 'Year of Study', 'Mode of Qualification',
            'Completion Status', 'Percentage (%)', 'Year of Passing',
            'Training Partner / ATC', 'Batch Code', 'Hall Ticket Number',
            'ABC ID (APAAR ID)', 'NIELIT Registration Number',
            # 5. Document Verification Summary
            'Total Uploaded Docs', 'Verified Docs Count', 'Pending Docs Count',
            'Rejected Docs Count', 'Overall Verification Status',
        ]
        for _, label in doc_slots:
            headers.append(f'{label} URL')
            headers.append(f'{label} Status')

        ws.append(headers)

        header_fill = PatternFill(start_color='1E3A8A', end_color='1E3A8A', fill_type='solid')
        header_font = Font(color='FFFFFF', bold=True, size=10)
        link_font = Font(color='2563EB', underline='single')
        for col_idx in range(1, len(headers) + 1):
            cell = ws.cell(row=1, column=col_idx)
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(vertical='center', wrap_text=True)

        ws.row_dimensions[1].height = 28
        ws.freeze_panes = 'A2'

        text_id_cols = {
            headers.index('Mobile Number') + 1,
            headers.index('Alternate Phone Number') + 1,
            headers.index('Aadhaar Number') + 1,
            headers.index('Pincode') + 1,
            headers.index('ABC ID (APAAR ID)') + 1,
        }
        today_ist = timezone.localdate()

        def _fmt_dt(dt):
            return timezone.localtime(dt).strftime('%Y-%m-%d %H:%M:%S') if dt else '—'

        for row_idx, app in enumerate(apps, start=2):
            age_val = '—'
            minor_flag = 'No'
            if app.dob:
                age_num = today_ist.year - app.dob.year - (
                    (today_ist.month, today_ist.day) < (app.dob.month, app.dob.day)
                )
                age_val = age_num
                minor_flag = 'Yes' if age_num < 18 else 'No'

            verifs_map = {v.document_type: v for v in app.document_verifications.all()}
            docs_map = {}
            for d in app.documents.all():
                key = (d.doc_type or '').strip().lower()
                if key and key not in docs_map:
                    docs_map[key] = d

            verifs = list(verifs_map.values())
            total = len(verifs)
            verified_c = sum(1 for v in verifs if v.status == 'verified')
            pending_c = sum(1 for v in verifs if v.status == 'pending')
            rejected_c = sum(1 for v in verifs if v.status == 'not_verified')
            if rejected_c > 0:
                overall = 'Has Rejected'
            elif total > 0 and verified_c == total:
                overall = 'Verified'
            elif total == 0:
                overall = 'No Docs'
            else:
                overall = 'Pending'

            verify_url = request.build_absolute_uri(
                reverse('verify_details_student', args=[app.id])
            )

            row_vals = [
                app.application_number or str(app.id),
                app.status.name if app.status else 'Draft',
                _fmt_dt(app.submitted_at),
                _fmt_dt(app.submission_date),
                _fmt_dt(app.last_updated),
                verify_url,
                app.full_name or '—',
                app.dob.strftime('%Y-%m-%d') if app.dob else '—',
                age_val,
                app.get_gender_display() if hasattr(app, 'get_gender_display') and app.gender else (app.gender or '—'),
                app.father_name or '—',
                app.mother_name or '—',
                str(app.marital_status) if app.marital_status else '—',
                str(app.community) if app.community else '—',
                str(app.religion) if app.religion else '—',
                app.nationality or '—',
                str(app.ex_serviceman) if app.ex_serviceman else '—',
                app.physically_handicapped or '—',
                app.annual_income if app.annual_income not in (None, '') else '—',
                str(app.occupation) if app.occupation else '—',
                minor_flag,
                app.parent_consent_relation or '—',
                app.parent_consent_provider_name or '—',
                app.parent_consent_auth_mode or '—',
                app.parent_consent_auth_id or '—',
                str(app.mobile_number or '—'),
                str(app.alternative_mobile or '—'),
                app.email or '—',
                str(app.aadhaar_number or '—'),
                app.communication_address or '—',
                str(app.state) if app.state else '—',
                str(app.district) if app.district else '—',
                str(app.pincode or '—'),
                app.program_opting.name if app.program_opting else '—',
                app.applying_qualification or '—',
                app.institution or '—',
                EDUCATION_CONFIG.get(app.education_level or '', {}).get('label', app.education_level or '—'),
                app.education_branch or '—',
                app.year_of_study if app.year_of_study not in (None, '') else '—',
                app.mode_of_qualification or '—',
                app.completion_status or '—',
                app.percentage if app.percentage not in (None, '') else '—',
                app.year_of_passing if app.year_of_passing not in (None, '') else '—',
                app.training_partner.name if app.training_partner else '—',
                app.batch_code or '—',
                app.hall_ticket_number or '—',
                str(app.abc_id or '—'),
                app.nielit_registration_number or '—',
                total,
                verified_c,
                pending_c,
                rejected_c,
                overall,
            ]

            hyperlink_cols = [(6, verify_url)]
            for key, _ in doc_slots:
                doc_obj = docs_map.get(key)
                file_field = (doc_obj.original_file or doc_obj.compressed_file) if doc_obj else None
                doc_url = ''
                if file_field and getattr(file_field, 'name', ''):
                    try:
                        doc_url = request.build_absolute_uri(file_field.url)
                    except Exception:
                        doc_url = ''
                verif_obj = verifs_map.get(key)
                doc_status = verif_obj.get_status_display() if (verif_obj and hasattr(verif_obj, 'get_status_display')) else (verif_obj.status.title() if verif_obj else '—')
                col_num = len(row_vals) + 1
                row_vals.append(doc_url or '—')
                if doc_url:
                    hyperlink_cols.append((col_num, doc_url))
                row_vals.append(doc_status if doc_url else '—')

            ws.append(row_vals)

            for c_idx in text_id_cols:
                cell = ws.cell(row=row_idx, column=c_idx)
                cell.number_format = '@'

            for c_idx, url_val in hyperlink_cols:
                cell = ws.cell(row=row_idx, column=c_idx)
                cell.hyperlink = url_val
                cell.font = link_font

        ws.auto_filter.ref = f'A1:{get_column_letter(len(headers))}{len(apps) + 1}'

        for col_idx in range(1, len(headers) + 1):
            col_letter = get_column_letter(col_idx)
            max_len = len(str(headers[col_idx - 1]))
            for r_idx in range(2, min(len(apps) + 2, 102)):
                val = ws.cell(row=r_idx, column=col_idx).value
                if val is not None:
                    max_len = max(max_len, len(str(val)))
            ws.column_dimensions[col_letter].width = min(max(max_len + 3, 12), 45)

        out = io.BytesIO()
        wb.save(out)
        out.seek(0)
        date_str = timezone.localtime(now).strftime('%Y-%m-%d')
        response = HttpResponse(
            out.getvalue(),
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )
        response['Content-Disposition'] = f'attachment; filename="CSC_Selected_Students_{date_str}.xlsx"'
        return response

    if action == 'delete':
        if role != 'admin':
            messages.error(request, 'Only Admin users can delete applications.')
            return redirect(next_url)
        count = len(apps)
        qs.delete()
        messages.success(request, f'Deleted {count} application(s).')
        return redirect(next_url)

    messages.warning(request, f'Unknown bulk action: {action}')
    return redirect(next_url)


@login_required
@user_passes_test(_staff_or_nodal_check)
def verify_details_student(request, application_id):
    app = get_object_or_404(
        StudentApplication.objects.select_related(
            'community', 'program_opting', 'country', 'state', 'district',
            'religion', 'marital_status', 'occupation', 'ex_serviceman',
            'training_partner', 'status', 'qualification',
        ),
        id=application_id,
    )
    _ensure_application_access(request.user, app)
    documents = get_application_documents(app)
    minor_flag = is_minor(app.dob)
    age_years = None
    if app.dob:
        today = date.today()
        age_years = today.year - app.dob.year - ((today.month, today.day) < (app.dob.month, app.dob.day))

    applying_qual_labels = dict(StudentApplication.APPLYING_QUALIFICATION_CHOICES)
    for opts in PROGRAM_APPLYING_QUALIFICATION_MAP.values():
        for opt in opts:
            applying_qual_labels.setdefault(opt['value'], opt['label'])

    edu_cfg = EDUCATION_CONFIG.get(app.education_level or '', {})
    correction_history = DocumentCorrectionRequest.objects.filter(application=app).select_related(
        'requested_by', 'reviewed_by'
    ).prefetch_related('notifications')
    from django.contrib.auth import get_user_model
    UserModel = get_user_model()
    staff_users = list(
        UserModel.objects.filter(is_staff=True, is_active=True)
        .prefetch_related('groups')
        .order_by('first_name', 'username')
    )
    for su in staff_users:
        full = su.get_full_name().strip()
        grp = su.groups.first()
        su.display_label = f"{full or su.username} — {grp.name}" if grp else (full or su.username)

    context = {
        'staff_users': staff_users,
        'app': app,
        'documents': documents,
        'is_minor_student': minor_flag,
        'age_years': age_years,
        'education_level_label': edu_cfg.get('label', app.education_level or '—'),
        'applying_qualification_label': applying_qual_labels.get(app.applying_qualification, app.applying_qualification or '—'),
        'correction_history': correction_history,
        'doc_type_labels': DOC_TYPE_LABELS,
    }
    return render(request, 'dashboard/verify_details_student.html', context)


@login_required
@user_passes_test(_staff_or_nodal_check)
@require_POST
def save_single_document(request, application_id):
    app = get_object_or_404(StudentApplication, id=application_id)
    _ensure_application_access(request.user, app)
    doc_type = (request.POST.get('document_type') or '').strip().lower()
    status = (request.POST.get('status') or '').strip()
    remark = (request.POST.get('remark') or '').strip()

    if status not in ('pending', 'verified', 'not_verified'):
        return JsonResponse({'ok': False, 'error': 'Invalid status value.'}, status=400)
    if status == 'not_verified' and not remark:
        return JsonResponse({'ok': False, 'error': 'Remark is required when marking a document as Not Verified.'}, status=400)

    verification = get_object_or_404(DocumentVerification, application=app, document_type=doc_type)
    verification.status = status
    verification.remark = remark if status == 'not_verified' else ('' if status == 'verified' else remark)
    verification.verified_by = request.user
    verification.save()

    return JsonResponse({
        'ok': True,
        'status': verification.status,
        'status_label': verification.get_status_display(),
        'remark': verification.remark,
        'updated_at': verification.updated_at.strftime('%Y-%m-%d %H:%M:%S'),
    })


@login_required
@user_passes_test(_staff_or_nodal_check)
@require_POST
def save_all_documents(request, application_id):
    app = get_object_or_404(StudentApplication, id=application_id)
    _ensure_application_access(request.user, app)
    documents = get_application_documents(app)

    updates = []
    errors = []
    for doc in documents:
        dt = doc['document_type']
        status = (request.POST.get(f'status_{dt}') or 'pending').strip()
        remark = (request.POST.get(f'remark_{dt}') or '').strip()
        if status not in ('pending', 'verified', 'not_verified'):
            errors.append(f"{doc['label']}: invalid status.")
            continue
        if status == 'not_verified' and not remark:
            errors.append(f"{doc['label']}: remark is required when marked Not Verified.")
            continue
        updates.append((doc['verification'], status, remark))

    if errors:
        for err in errors:
            messages.error(request, err)
        return redirect('verify_details_student', application_id=app.id)

    with transaction.atomic():
        for verification, status, remark in updates:
            verification.status = status
            verification.remark = remark if status == 'not_verified' else ('' if status == 'verified' else remark)
            verification.verified_by = request.user
            verification.save()

    messages.success(request, f"Saved verification status for {len(updates)} document(s).")
    return redirect('verify_details_student', application_id=app.id)
