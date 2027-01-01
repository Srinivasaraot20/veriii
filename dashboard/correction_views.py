import os
import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.mail import send_mail
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q
from django.db.models.functions import Lower, Trim
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from masterdata.models import EducationalInstitution
from registrations.models import (
    CorrectionNotificationLog,
    DocumentCorrectionRequest,
    DocumentVerification,
    StudentApplication,
    UploadedDocument,
)

DOC_TYPE_LABELS = {
    'passport_photo': 'Passport Size Photograph',
    'signature': 'Signature',
    'aadhaar': 'Aadhaar Card',
    'left_thumb': 'Thumb Impression',
    'abc_id': 'ABC ID (Apaar ID)',
    'father_signature': "Father's / Guardian's Signature",
    'community_certificate': 'Caste Certificate',
    'additional_documents': 'Other Documents',
    'parent_guardian_identity_proof': 'Parent / Guardian Consent ID Proof',
}

ALLOWED_UPLOAD_EXTS = {'.pdf', '.jpg', '.jpeg', '.png'}
MAX_UPLOAD_BYTES = 2 * 1024 * 1024  # 2 MB


def _get_user_role_and_institution(user):
    if not user.is_authenticated:
        return None, None
    if user.is_staff or user.is_superuser:
        return 'admin', None
    inst = getattr(user, 'institution_profile', None)
    if inst is not None:
        return 'nodal_officer', inst
    return None, None


def _ensure_application_access(user, application):
    role, inst = _get_user_role_and_institution(user)
    if role == 'admin':
        return role, inst
    if role == 'nodal_officer' and inst:
        app_inst = (application.institution or '').strip().lower()
        if app_inst and app_inst == inst.name.strip().lower():
            return role, inst
    raise PermissionDenied('You do not have permission to access this institution\'s records.')


def _scope_applications_for_user(qs, role, inst):
    if role == 'admin':
        return qs
    if role == 'nodal_officer' and inst:
        return qs.annotate(_norm_inst=Lower(Trim('institution'))).filter(
            _norm_inst=inst.name.strip().lower()
        )
    return qs.none()


def _send_correction_email(request, correction, sent_by):
    app = correction.application
    recipient = (app.email or '').strip()
    if not recipient:
        return CorrectionNotificationLog.objects.create(
            correction_request=correction,
            recipient_email='',
            sent_by=sent_by,
            status='failed',
            error_message='Student email address is missing.',
        )

    link_path = reverse('student_correction_upload', kwargs={'token': correction.access_token})
    portal_url = request.build_absolute_uri(link_path)
    subject = 'Action Required – Document Re-upload for Your NIELIT Application'
    reason_text = correction.reason.strip() if correction.reason else 'Please upload a clear, valid copy of the requested document.'
    body = (
        f"Dear {app.full_name or 'Student'},\n\n"
        "During the verification of your NIELIT registration application, an issue was identified with one of your uploaded documents.\n\n"
        f"Document requiring correction: {correction.document_label}\n\n"
        f"Reason for correction:\n{reason_text}\n\n"
        "Kindly review the correction request and upload the appropriate document through the secure application portal:\n"
        f"{portal_url}\n\n"
        "Please ensure that the replacement document is clear, valid, and meets the required upload specifications (PDF/JPG/PNG, max 2 MB).\n\n"
        "Once submitted, your corrected document will be available for verification.\n\n"
        "Regards,\nNIELIT Registration Support Team"
    )
    from_email = getattr(settings, 'DEFAULT_FROM_EMAIL', 'webmaster@localhost')
    try:
        send_mail(subject, body, from_email, [recipient], fail_silently=False)
        return CorrectionNotificationLog.objects.create(
            correction_request=correction,
            recipient_email=recipient,
            sent_by=sent_by,
            status='sent',
            error_message='',
        )
    except Exception as exc:
        return CorrectionNotificationLog.objects.create(
            correction_request=correction,
            recipient_email=recipient,
            sent_by=sent_by,
            status='failed',
            error_message=str(exc)[:500],
        )


def _validate_upload(file_obj):
    if not file_obj:
        return 'Please select a file to upload.'
    ext = os.path.splitext(file_obj.name)[1].lower()
    if ext not in ALLOWED_UPLOAD_EXTS:
        return 'Invalid file type. Allowed formats: PDF, JPG, JPEG, PNG.'
    if file_obj.size > MAX_UPLOAD_BYTES:
        return 'File size exceeds the 2 MB limit.'
    return None


@login_required
def correction_dashboard(request):
    role, inst = _get_user_role_and_institution(request.user)
    if not role:
        raise PermissionDenied('Authorized access required.')

    qs = DocumentCorrectionRequest.objects.select_related(
        'application', 'requested_by', 'reviewed_by', 'institution'
    ).prefetch_related('notifications')

    if role == 'nodal_officer':
        qs = qs.annotate(_norm_app_inst=Lower(Trim('application__institution'))).filter(
            Q(institution=inst) | Q(_norm_app_inst=inst.name.strip().lower())
        )

    inst_filter = (request.GET.get('institution') or '').strip()
    doc_filter = (request.GET.get('document_type') or '').strip()
    status_filter = (request.GET.get('status') or '').strip()
    q = (request.GET.get('q') or '').strip()
    date_range = (request.GET.get('date_range') or '').strip()
    date_from = (request.GET.get('date_from') or '').strip()
    date_to = (request.GET.get('date_to') or '').strip()
    assigned_to = (request.GET.get('assigned_to') or '').strip()
    app_status = (request.GET.get('app_status') or '').strip()
    state_id = (request.GET.get('state') or '').strip()
    district_id = (request.GET.get('district') or '').strip()
    program_id = (request.GET.get('program') or '').strip()
    applying_qual = (request.GET.get('applying_qualification') or '').strip()
    partner_id = (request.GET.get('training_partner') or '').strip()
    category_id = (request.GET.get('category') or '').strip()
    gender = (request.GET.get('gender') or '').strip()
    occupation_id = (request.GET.get('occupation') or '').strip()
    education_level = (request.GET.get('education_level') or '').strip()
    stream = (request.GET.get('stream') or '').strip()
    year_of_study = (request.GET.get('year_of_study') or '').strip()
    year_of_passing = (request.GET.get('year_of_passing') or '').strip()
    completion_status = (request.GET.get('completion_status') or '').strip()
    mode_of_qualification = (request.GET.get('mode_of_qualification') or '').strip()
    batch_code = (request.GET.get('batch_code') or '').strip()
    sort_by = (request.GET.get('sort_by') or 'newest').strip()

    if role == 'admin' and inst_filter:
        qs = qs.filter(Q(institution_id=inst_filter) if inst_filter.isdigit() else Q(application__institution__icontains=inst_filter))
    if doc_filter:
        qs = qs.filter(document_type=doc_filter)
    if status_filter:
        qs = qs.filter(status=status_filter)
    if q:
        qs = qs.filter(
            Q(application__full_name__icontains=q)
            | Q(application__email__icontains=q)
            | Q(application__application_number__icontains=q)
            | Q(application__mobile_number__icontains=q)
            | Q(application__aadhaar_number__icontains=q)
        )

    # Date range filtering in strict IST (Asia/Kolkata)
    from zoneinfo import ZoneInfo
    from datetime import datetime, time, timedelta
    ist_tz = ZoneInfo('Asia/Kolkata')
    now_ist = timezone.localtime(timezone.now(), ist_tz)
    if date_from or date_to:
        if date_from:
            try:
                d_from = datetime.strptime(date_from, '%Y-%m-%d').date()
                qs = qs.filter(created_at__gte=timezone.make_aware(datetime.combine(d_from, time.min), ist_tz))
            except ValueError:
                pass
        if date_to:
            try:
                d_to = datetime.strptime(date_to, '%Y-%m-%d').date()
                qs = qs.filter(created_at__lte=timezone.make_aware(datetime.combine(d_to, time.max), ist_tz))
            except ValueError:
                pass
    elif date_range == 'today':
        qs = qs.filter(created_at__gte=timezone.make_aware(datetime.combine(now_ist.date(), time.min), ist_tz))
    elif date_range == 'last24h':
        qs = qs.filter(created_at__gte=timezone.now() - timedelta(hours=24))
    elif date_range == 'last7':
        qs = qs.filter(created_at__gte=timezone.now() - timedelta(days=7))
    elif date_range == 'last30':
        qs = qs.filter(created_at__gte=timezone.now() - timedelta(days=30))

    if assigned_to == 'unassigned':
        qs = qs.filter(application__assigned_to__isnull=True)
    elif assigned_to == 'me':
        qs = qs.filter(application__assigned_to=request.user)
    elif assigned_to.isdigit():
        qs = qs.filter(application__assigned_to_id=int(assigned_to))

    if app_status == 'draft':
        qs = qs.filter(application__status__code='INCOMPLETE')
    elif app_status == 'submitted':
        qs = qs.exclude(application__status__code='INCOMPLETE')

    if state_id.isdigit():
        qs = qs.filter(application__state_id=int(state_id))
    if district_id.isdigit():
        qs = qs.filter(application__district_id=int(district_id))
    if program_id.isdigit():
        qs = qs.filter(application__program_opting_id=int(program_id))
    if applying_qual:
        qs = qs.filter(application__applying_qualification__iexact=applying_qual)
    if partner_id.isdigit():
        qs = qs.filter(application__training_partner_id=int(partner_id))
    if category_id.isdigit():
        qs = qs.filter(application__community_id=int(category_id))
    if gender:
        qs = qs.filter(application__gender__iexact=gender)
    if occupation_id.isdigit():
        qs = qs.filter(application__occupation_id=int(occupation_id))
    if education_level:
        qs = qs.filter(application__education_level__iexact=education_level)
    if stream:
        qs = qs.filter(application__education_branch__iexact=stream)
    if year_of_study.isdigit():
        qs = qs.filter(application__year_of_study=int(year_of_study))
    if year_of_passing.isdigit():
        qs = qs.filter(application__year_of_passing=int(year_of_passing))
    if completion_status:
        qs = qs.filter(application__completion_status__iexact=completion_status)
    if mode_of_qualification:
        qs = qs.filter(application__mode_of_qualification__iexact=mode_of_qualification)
    if batch_code:
        qs = qs.filter(application__batch_code__iexact=batch_code)

    if sort_by == 'oldest':
        qs = qs.order_by('created_at')
    elif sort_by == 'name_asc':
        qs = qs.order_by('application__full_name', '-created_at')
    elif sort_by == 'app_no_asc':
        qs = qs.order_by('application__application_number', '-created_at')
    elif sort_by == 'app_no_desc':
        qs = qs.order_by('-application__application_number', '-created_at')
    else:
        qs = qs.order_by('-created_at')

    all_for_counts = qs
    summary = {
        'total': all_for_counts.count(),
        'pending_reupload': all_for_counts.filter(status__in=['reupload_requested', 'pending_reupload']).count(),
        'submitted_for_review': all_for_counts.filter(status='submitted_for_review').count(),
        'rejected': all_for_counts.filter(status='rejected').count(),
        'verified': all_for_counts.filter(status__in=['verified', 'resolved']).count(),
    }

    paginator = Paginator(qs, 25)
    page_obj = paginator.get_page(request.GET.get('page'))

    from urllib.parse import urlencode
    from django.contrib.auth import get_user_model
    from masterdata.models import (
        State, District, Program, ApplyingQualification,
        TrainingPartner, Community, Occupation,
    )
    from registrations.models import StudentApplication

    institutions = EducationalInstitution.objects.order_by(Lower('name')) if role == 'admin' else [inst]
    staff_users = get_user_model().objects.filter(is_staff=True, is_active=True).order_by('first_name', 'username')
    aq_qs = ApplyingQualification.objects.filter(is_active=True).order_by('display_order', 'name')
    if program_id.isdigit():
        aq_qs = aq_qs.filter(Q(program_id=int(program_id)) | Q(program__isnull=True))

    filter_params = {
        'institution': inst_filter,
        'document_type': doc_filter,
        'status': status_filter,
        'q': q,
        'date_range': date_range,
        'date_from': date_from,
        'date_to': date_to,
        'assigned_to': assigned_to,
        'app_status': app_status,
        'state': state_id,
        'district': district_id,
        'program': program_id,
        'applying_qualification': applying_qual,
        'training_partner': partner_id,
        'category': category_id,
        'gender': gender,
        'occupation': occupation_id,
        'education_level': education_level,
        'stream': stream,
        'year_of_study': year_of_study,
        'year_of_passing': year_of_passing,
        'completion_status': completion_status,
        'mode_of_qualification': mode_of_qualification,
        'batch_code': batch_code,
        'sort_by': sort_by,
    }
    query_string = urlencode({k: v for k, v in filter_params.items() if v})

    context = {
        'page_obj': page_obj,
        'summary': summary,
        'role': role,
        'assigned_institution': inst,
        'institutions': institutions,
        'doc_types': DOC_TYPE_LABELS,
        'status_choices': DocumentCorrectionRequest.STATUS_CHOICES,
        'states': State.objects.filter(is_active=True).order_by('name'),
        'districts': District.objects.filter(is_active=True).order_by('name'),
        'programs': Program.objects.filter(is_active=True).order_by('display_order', 'name'),
        'applying_qualifications': aq_qs,
        'training_partners': TrainingPartner.objects.filter(is_active=True).order_by('display_order', 'name'),
        'categories': Community.objects.filter(is_active=True).order_by('display_order', 'name'),
        'genders': StudentApplication.GENDER_CHOICES,
        'occupations': Occupation.objects.filter(is_active=True).order_by('display_order', 'name'),
        'staff_users': staff_users,
        'years': sorted(set(
            StudentApplication.objects.exclude(year_of_passing__isnull=True).values_list('year_of_passing', flat=True).distinct()
        ), reverse=True),
        'batch_codes': sorted(set(
            StudentApplication.objects.exclude(batch_code__isnull=True).exclude(batch_code='').values_list('batch_code', flat=True).distinct()
        )),
        'query_string': query_string,
        'filters': filter_params,
    }
    return render(request, 'dashboard/corrections_dashboard.html', context)


@login_required
@require_POST
def request_document_reupload(request, application_id):
    app = get_object_or_404(StudentApplication, pk=application_id)
    role, inst = _ensure_application_access(request.user, app)

    doc_type = (request.POST.get('document_type') or '').strip().lower()
    reason = (request.POST.get('reason') or '').strip()
    if not doc_type:
        messages.error(request, 'Please select a document to request re-upload.')
        return redirect('verify_details_student', application_id=app.id)

    label = DOC_TYPE_LABELS.get(doc_type, doc_type.replace('_', ' ').title())

    # Prevent accidental duplicate open requests for same app + document
    existing_open = DocumentCorrectionRequest.objects.filter(
        application=app,
        document_type=doc_type,
        status__in=['reupload_requested', 'pending_reupload'],
    ).first()
    if existing_open:
        messages.warning(request, f'A re-upload request for {label} is already pending.')
        return redirect('verify_details_student', application_id=app.id)

    prev_doc = UploadedDocument.objects.filter(
        application=app,
        doc_type__iexact=doc_type,
    ).first()
    prev_path = prev_doc.original_file.name if (prev_doc and prev_doc.original_file) else ''

    matched_inst = inst or EducationalInstitution.objects.annotate(
        norm_name=Lower(Trim('name'))
    ).filter(norm_name=(app.institution or '').strip().lower()).first()

    correction = DocumentCorrectionRequest.objects.create(
        application=app,
        document_type=doc_type,
        document_label=label,
        reason=reason,
        status='pending_reupload',
        access_token=secrets.token_urlsafe(32),
        token_expires_at=timezone.now() + timedelta(days=14),
        requested_by=request.user,
        requested_by_role=role,
        institution=matched_inst,
        previous_document_path=prev_path,
    )

    log = _send_correction_email(request, correction, request.user)
    if log.status == 'sent':
        messages.success(request, f'Re-upload request saved and email sent to {log.recipient_email} for {label}.')
    else:
        messages.warning(
            request,
            f'Re-upload request saved for {label}, but email delivery failed ({log.error_message}). You can retry from the Corrections Dashboard.'
        )

    return redirect('verify_details_student', application_id=app.id)


@login_required
@require_POST
def retry_correction_email(request, correction_id):
    correction = get_object_or_404(DocumentCorrectionRequest.objects.select_related('application'), pk=correction_id)
    _ensure_application_access(request.user, correction.application)

    log = _send_correction_email(request, correction, request.user)
    if log.status == 'sent':
        messages.success(request, f'Notification email resent to {log.recipient_email}.')
    else:
        messages.error(request, f'Email retry failed: {log.error_message}')
    return redirect('correction_dashboard')


@login_required
@require_POST
def review_correction_request(request, correction_id):
    correction = get_object_or_404(DocumentCorrectionRequest.objects.select_related('application'), pk=correction_id)
    _ensure_application_access(request.user, correction.application)

    decision = (request.POST.get('decision') or '').strip()
    remarks = (request.POST.get('reviewer_remarks') or '').strip()
    if decision not in ('verified', 'rejected', 'resolved'):
        messages.error(request, 'Invalid review decision.')
        return redirect('correction_dashboard')

    with transaction.atomic():
        correction.status = decision
        correction.reviewed_by = request.user
        correction.reviewed_at = timezone.now()
        correction.reviewer_remarks = remarks
        correction.save()

        dv, _ = DocumentVerification.objects.get_or_create(
            application=correction.application,
            document_type=correction.document_type,
            defaults={'document_label': correction.document_label},
        )
        dv.status = 'verified' if decision in ('verified', 'resolved') else 'not_verified'
        dv.remark = remarks if decision == 'rejected' else ''
        dv.verified_by = request.user
        dv.save()

    messages.success(request, f'Correction #{correction.id} marked as {correction.get_status_display()}.')
    return redirect('correction_dashboard')


@login_required
@require_POST
def upload_on_behalf(request, application_id):
    app = get_object_or_404(StudentApplication, pk=application_id)
    role, inst = _ensure_application_access(request.user, app)

    doc_type = (request.POST.get('document_type') or '').strip().lower()
    uploaded = request.FILES.get('replacement_file')
    remarks = (request.POST.get('reason') or 'Uploaded on behalf of student').strip()

    err = _validate_upload(uploaded)
    if err:
        messages.error(request, err)
        return redirect('verify_details_student', application_id=app.id)

    label = DOC_TYPE_LABELS.get(doc_type, doc_type.replace('_', ' ').title())
    prev_doc = UploadedDocument.objects.filter(application=app, doc_type__iexact=doc_type).first()
    prev_path = prev_doc.original_file.name if (prev_doc and prev_doc.original_file) else ''

    matched_inst = inst or EducationalInstitution.objects.annotate(
        norm_name=Lower(Trim('name'))
    ).filter(norm_name=(app.institution or '').strip().lower()).first()

    with transaction.atomic():
        correction = DocumentCorrectionRequest.objects.create(
            application=app,
            document_type=doc_type,
            document_label=label,
            reason=remarks,
            status='submitted_for_review',
            access_token=secrets.token_urlsafe(32),
            token_expires_at=timezone.now() + timedelta(days=14),
            requested_by=request.user,
            requested_by_role=role,
            institution=matched_inst,
            previous_document_path=prev_path,
            replacement_file=uploaded,
            replacement_uploaded_at=timezone.now(),
        )
        if prev_doc:
            prev_doc.original_file = correction.replacement_file
            prev_doc.save(update_fields=['original_file'])
        else:
            UploadedDocument.objects.create(
                application=app,
                doc_type=doc_type,
                original_file=correction.replacement_file,
            )

    messages.success(request, f'Replacement document for {label} uploaded and queued for review.')
    return redirect('verify_details_student', application_id=app.id)


def student_correction_upload(request, token):
    correction = DocumentCorrectionRequest.objects.select_related('application', 'institution').filter(
        access_token=token
    ).first()
    if not correction:
        raise Http404('Invalid correction link.')

    is_expired = correction.token_expires_at and correction.token_expires_at < timezone.now()
    can_upload = (not is_expired) and correction.status in ('reupload_requested', 'pending_reupload', 'rejected')

    if request.method == 'POST' and can_upload:
        uploaded = request.FILES.get('replacement_file')
        err = _validate_upload(uploaded)
        if err:
            messages.error(request, err)
        else:
            prev_doc = UploadedDocument.objects.filter(
                application=correction.application,
                doc_type__iexact=correction.document_type,
            ).first()
            with transaction.atomic():
                if prev_doc and prev_doc.original_file and not correction.previous_document_path:
                    correction.previous_document_path = prev_doc.original_file.name
                correction.replacement_file = uploaded
                correction.replacement_uploaded_at = timezone.now()
                correction.status = 'submitted_for_review'
                correction.save()

                if prev_doc:
                    prev_doc.original_file = correction.replacement_file
                    prev_doc.save(update_fields=['original_file'])
                else:
                    UploadedDocument.objects.create(
                        application=correction.application,
                        doc_type=correction.document_type,
                        original_file=correction.replacement_file,
                    )

                dv, _ = DocumentVerification.objects.get_or_create(
                    application=correction.application,
                    document_type=correction.document_type,
                    defaults={'document_label': correction.document_label},
                )
                dv.status = 'pending'
                dv.save(update_fields=['status'])

            # Notify nodal officer if email is available
            officer_email = (correction.institution.nodal_officer_email if correction.institution else '') or ''
            if officer_email:
                try:
                    send_mail(
                        'Document Correction Submitted for Review',
                        f'A student has uploaded a replacement document ({correction.document_label}) for review.',
                        getattr(settings, 'DEFAULT_FROM_EMAIL', 'webmaster@localhost'),
                        [officer_email],
                        fail_silently=True,
                    )
                except Exception:
                    pass

            messages.success(request, 'Your corrected document has been submitted for verification.')
            return redirect('student_correction_upload', token=token)

    return render(request, 'registration/document_correction.html', {
        'correction': correction,
        'app': correction.application,
        'is_expired': is_expired,
        'can_upload': can_upload,
    })
