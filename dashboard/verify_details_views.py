import os
from datetime import date

from django.contrib import messages
from django.contrib.auth.decorators import login_required, user_passes_test
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from registrations.age import is_minor
from registrations.constants import EDUCATION_CONFIG, PROGRAM_APPLYING_QUALIFICATION_MAP
from registrations.models import DocumentVerification, StudentApplication, UploadedDocument


def _staff_check(user):
    return user.is_authenticated and user.is_staff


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
@user_passes_test(_staff_check)
def verify_details_list(request):
    qs = (
        StudentApplication.objects
        .select_related('status', 'program_opting', 'community', 'state', 'district')
        .prefetch_related('document_verifications')
        .filter(is_archived=False)
        .order_by('-submission_date', '-id')
    )

    college = (request.GET.get('college') or '').strip()
    edu_level = (request.GET.get('education_level') or '').strip()
    edu_branch = (request.GET.get('education_branch') or '').strip()
    year_study = (request.GET.get('year_of_study') or '').strip()
    v_status = (request.GET.get('verification_status') or '').strip()
    q = (request.GET.get('q') or '').strip()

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
        StudentApplication.objects
        .exclude(institution__isnull=True)
        .exclude(institution='')
        .values_list('institution', flat=True)
        .distinct()
        .order_by('institution')
    )

    context = {
        'page_obj': page_obj,
        'colleges': colleges,
        'education_config': EDUCATION_CONFIG,
        'filters': {
            'college': college,
            'education_level': edu_level,
            'education_branch': edu_branch,
            'year_of_study': year_study,
            'verification_status': v_status,
            'q': q,
        },
    }
    return render(request, 'dashboard/verify_details_list.html', context)


@login_required
@user_passes_test(_staff_check)
def verify_details_student(request, application_id):
    app = get_object_or_404(
        StudentApplication.objects.select_related(
            'community', 'program_opting', 'country', 'state', 'district',
            'religion', 'marital_status', 'occupation', 'ex_serviceman',
            'training_partner', 'status', 'qualification',
        ),
        id=application_id,
    )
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
    context = {
        'app': app,
        'documents': documents,
        'is_minor_student': minor_flag,
        'age_years': age_years,
        'education_level_label': edu_cfg.get('label', app.education_level or '—'),
        'applying_qualification_label': applying_qual_labels.get(app.applying_qualification, app.applying_qualification or '—'),
    }
    return render(request, 'dashboard/verify_details_student.html', context)


@login_required
@user_passes_test(_staff_check)
@require_POST
def save_single_document(request, application_id):
    app = get_object_or_404(StudentApplication, id=application_id)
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
@user_passes_test(_staff_check)
@require_POST
def save_all_documents(request, application_id):
    app = get_object_or_404(StudentApplication, id=application_id)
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
