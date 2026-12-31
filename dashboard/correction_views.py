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
        )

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

    institutions = EducationalInstitution.objects.order_by(Lower('name')) if role == 'admin' else [inst]
    context = {
        'page_obj': page_obj,
        'summary': summary,
        'role': role,
        'assigned_institution': inst,
        'institutions': institutions,
        'doc_types': DOC_TYPE_LABELS,
        'status_choices': DocumentCorrectionRequest.STATUS_CHOICES,
        'filters': {
            'institution': inst_filter,
            'document_type': doc_filter,
            'status': status_filter,
            'q': q,
        },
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
