import io
import re
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib.auth.hashers import make_password
from django.core.paginator import Paginator
from django.core.validators import validate_email
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q
from django.db.models.functions import Lower, Trim
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST
import openpyxl
from openpyxl.styles import Font, PatternFill

from masterdata.models import EducationalInstitution, State

User = get_user_model()

VALID_TYPES = [choice[0] for choice in EducationalInstitution.INSTITUTION_TYPE_CHOICES]
TEMPLATE_HEADERS = [
    'Institution Name',
    'Institution Type',
    'Institution Address',
    'State',
    'Nodal Officer Name',
    'Nodal Officer Designation',
    'Nodal Officer Mobile Number',
    'Nodal Officer Email ID',
    'Username',
    'Password',
]
EMAIL_RE = re.compile(r'^[^@\s]+@[^@\s]+\.[^@\s]+$')


def _staff_check(user):
    return user.is_authenticated and user.is_staff


def _normalize_mobile(raw):
    digits = re.sub(r'\D', '', str(raw or ''))
    if len(digits) == 12 and digits.startswith('91'):
        digits = digits[2:]
    return digits


def _is_valid_mobile(raw):
    digits = _normalize_mobile(raw)
    return len(digits) == 10 and digits[0] in '6789'


def _is_valid_email(raw):
    val = str(raw or '').strip()
    if not val:
        return False
    try:
        validate_email(val)
        return True
    except ValidationError:
        return False


@login_required
@user_passes_test(_staff_check)
def institution_list(request):
    qs = EducationalInstitution.objects.select_related('state', 'user').all()

    q = (request.GET.get('q') or '').strip()
    inst_type = (request.GET.get('institution_type') or '').strip()
    state_id = (request.GET.get('state') or '').strip()
    sort = (request.GET.get('sort') or 'name').strip()

    if q:
        qs = qs.filter(Q(name__icontains=q) | Q(nodal_officer_name__icontains=q) | Q(user__username__icontains=q))
    if inst_type:
        qs = qs.filter(institution_type=inst_type)
    if state_id:
        try:
            qs = qs.filter(state_id=int(state_id))
        except (TypeError, ValueError):
            pass

    sort_map = {
        'name': (Lower('name').asc(), 'id'),
        '-name': (Lower('name').desc(), 'id'),
        'type': ('institution_type', Lower('name').asc()),
        '-type': ('-institution_type', Lower('name').asc()),
        'state': ('state__name', Lower('name').asc()),
        '-state': ('-state__name', Lower('name').asc()),
    }
    order_fields = sort_map.get(sort, sort_map['name'])
    qs = qs.order_by(*order_fields)

    paginator = Paginator(qs, 25)
    page_obj = paginator.get_page(request.GET.get('page'))

    context = {
        'page_obj': page_obj,
        'institution_types': VALID_TYPES,
        'states': State.objects.filter(is_active=True).order_by('name'),
        'filters': {
            'q': q,
            'institution_type': inst_type,
            'state': state_id,
            'sort': sort,
        },
        'total_count': qs.count(),
    }
    return render(request, 'dashboard/institutions_list.html', context)


@login_required
@user_passes_test(_staff_check)
def institution_detail(request, pk):
    inst = get_object_or_404(EducationalInstitution.objects.select_related('state', 'user'), pk=pk)
    return render(request, 'dashboard/institution_detail.html', {'inst': inst})


@login_required
@user_passes_test(_staff_check)
def institution_create(request):
    states = State.objects.filter(is_active=True).order_by('name')
    if request.method == 'POST':
        name = (request.POST.get('name') or '').strip()
        inst_type = (request.POST.get('institution_type') or '').strip()
        address = (request.POST.get('address') or '').strip()
        state_id = (request.POST.get('state') or '').strip()
        officer_name = (request.POST.get('nodal_officer_name') or '').strip()
        officer_desig = (request.POST.get('nodal_officer_designation') or '').strip()
        officer_mobile = (request.POST.get('nodal_officer_mobile') or '').strip()
        officer_email = (request.POST.get('nodal_officer_email') or '').strip()
        username = (request.POST.get('username') or '').strip()
        password = request.POST.get('password') or ''
        is_active = request.POST.get('is_active') == 'on'

        errors = []
        if not name:
            errors.append('Institution Name is required.')
        else:
            dup = EducationalInstitution.objects.annotate(
                norm_name=Lower(Trim('name'))
            ).filter(norm_name=name.lower()).first()
            if dup:
                errors.append(f'A potentially duplicate institution already exists: "{dup.name}".')
        if inst_type not in VALID_TYPES:
            errors.append('Please select a valid Institution Type.')
        if not address:
            errors.append('Institution Address is required.')
        state_obj = State.objects.filter(pk=state_id).first() if state_id.isdigit() else None
        if not state_obj:
            errors.append('Please select a valid State.')
        if not officer_name:
            errors.append('Nodal Officer Name is required.')
        if not officer_desig:
            errors.append('Nodal Officer Designation is required.')
        if not _is_valid_mobile(officer_mobile):
            errors.append('Enter a valid 10-digit Nodal Officer Mobile Number.')
        if not _is_valid_email(officer_email):
            errors.append('Enter a valid Nodal Officer Email ID.')
        if not username:
            errors.append('Username is required.')
        elif User.objects.filter(username__iexact=username).exists():
            errors.append(f'Username "{username}" is already taken.')
        if len(password) < 6:
            errors.append('Password must be at least 6 characters long.')

        if errors:
            for e in errors:
                messages.error(request, e)
            return render(request, 'dashboard/institution_form.html', {
                'mode': 'create',
                'institution_types': VALID_TYPES,
                'states': states,
                'form_data': request.POST,
            })

        with transaction.atomic():
            user = User.objects.create_user(
                username=username,
                email=officer_email,
                password=password,
                first_name=officer_name[:30],
                is_active=is_active,
            )
            inst = EducationalInstitution.objects.create(
                name=name,
                institution_type=inst_type,
                address=address,
                state=state_obj,
                nodal_officer_name=officer_name,
                nodal_officer_designation=officer_desig,
                nodal_officer_mobile=_normalize_mobile(officer_mobile),
                nodal_officer_email=officer_email,
                user=user,
                is_active=is_active,
            )
        messages.success(request, f'Institution "{inst.name}" created successfully.')
        return redirect('institution_detail', pk=inst.pk)

    return render(request, 'dashboard/institution_form.html', {
        'mode': 'create',
        'institution_types': VALID_TYPES,
        'states': states,
        'form_data': {'is_active': 'on'},
    })


@login_required
@user_passes_test(_staff_check)
def institution_edit(request, pk):
    inst = get_object_or_404(EducationalInstitution.objects.select_related('state', 'user'), pk=pk)
    states = State.objects.filter(is_active=True).order_by('name')

    if request.method == 'POST':
        name = (request.POST.get('name') or '').strip()
        inst_type = (request.POST.get('institution_type') or '').strip()
        address = (request.POST.get('address') or '').strip()
        state_id = (request.POST.get('state') or '').strip()
        officer_name = (request.POST.get('nodal_officer_name') or '').strip()
        officer_desig = (request.POST.get('nodal_officer_designation') or '').strip()
        officer_mobile = (request.POST.get('nodal_officer_mobile') or '').strip()
        officer_email = (request.POST.get('nodal_officer_email') or '').strip()
        username = (request.POST.get('username') or '').strip()
        new_password = request.POST.get('password') or ''
        is_active = request.POST.get('is_active') == 'on'

        errors = []
        if not name:
            errors.append('Institution Name is required.')
        elif name.lower() != inst.name.lower():
            dup = EducationalInstitution.objects.exclude(pk=inst.pk).annotate(
                norm_name=Lower(Trim('name'))
            ).filter(norm_name=name.lower()).first()
            if dup:
                errors.append(f'A potentially duplicate institution already exists: "{dup.name}".')
        if inst_type not in VALID_TYPES:
            errors.append('Please select a valid Institution Type.')
        if not address:
            errors.append('Institution Address is required.')
        state_obj = State.objects.filter(pk=state_id).first() if state_id.isdigit() else None
        if not state_obj:
            errors.append('Please select a valid State.')
        if not officer_name:
            errors.append('Nodal Officer Name is required.')
        if not officer_desig:
            errors.append('Nodal Officer Designation is required.')
        if not _is_valid_mobile(officer_mobile):
            errors.append('Enter a valid 10-digit Nodal Officer Mobile Number.')
        if not _is_valid_email(officer_email):
            errors.append('Enter a valid Nodal Officer Email ID.')
        if not username:
            errors.append('Username is required.')
        else:
            existing_user_qs = User.objects.filter(username__iexact=username)
            if inst.user_id:
                existing_user_qs = existing_user_qs.exclude(pk=inst.user_id)
            if existing_user_qs.exists():
                errors.append(f'Username "{username}" is already taken.')
        if not inst.user_id and len(new_password) < 6:
            errors.append('Password is required (min 6 characters) when creating new login credentials.')
        elif new_password and len(new_password) < 6:
            errors.append('New password must be at least 6 characters long.')

        if errors:
            for e in errors:
                messages.error(request, e)
            return render(request, 'dashboard/institution_form.html', {
                'mode': 'edit',
                'inst': inst,
                'institution_types': VALID_TYPES,
                'states': states,
                'form_data': request.POST,
            })

        with transaction.atomic():
            if inst.user:
                inst.user.username = username
                inst.user.email = officer_email
                inst.user.first_name = officer_name[:30]
                inst.user.is_active = is_active
                if new_password:
                    inst.user.set_password(new_password)
                inst.user.save()
            else:
                inst.user = User.objects.create_user(
                    username=username,
                    email=officer_email,
                    password=new_password,
                    first_name=officer_name[:30],
                    is_active=is_active,
                )
            inst.name = name
            inst.institution_type = inst_type
            inst.address = address
            inst.state = state_obj
            inst.nodal_officer_name = officer_name
            inst.nodal_officer_designation = officer_desig
            inst.nodal_officer_mobile = _normalize_mobile(officer_mobile)
            inst.nodal_officer_email = officer_email
            inst.is_active = is_active
            inst.save()

        messages.success(request, f'Institution "{inst.name}" updated successfully.')
        return redirect('institution_detail', pk=inst.pk)

    form_data = {
        'name': inst.name,
        'institution_type': inst.institution_type or '',
        'address': inst.address or '',
        'state': str(inst.state_id) if inst.state_id else '',
        'nodal_officer_name': inst.nodal_officer_name or '',
        'nodal_officer_designation': inst.nodal_officer_designation or '',
        'nodal_officer_mobile': inst.nodal_officer_mobile or '',
        'nodal_officer_email': inst.nodal_officer_email or '',
        'username': inst.user.username if inst.user else '',
        'is_active': 'on' if inst.is_active else '',
    }
    return render(request, 'dashboard/institution_form.html', {
        'mode': 'edit',
        'inst': inst,
        'institution_types': VALID_TYPES,
        'states': states,
        'form_data': form_data,
    })


@login_required
@user_passes_test(_staff_check)
@require_POST
def institution_toggle_status(request, pk):
    inst = get_object_or_404(EducationalInstitution, pk=pk)
    inst.is_active = not inst.is_active
    inst.save(update_fields=['is_active'])
    if inst.user:
        inst.user.is_active = inst.is_active
        inst.user.save(update_fields=['is_active'])
    label = 'activated' if inst.is_active else 'deactivated'
    messages.success(request, f'Institution "{inst.name}" {label}.')
    return redirect('institution_list')


@login_required
@user_passes_test(_staff_check)
def institution_bulk_template(request):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'Institutions Template'

    header_fill = PatternFill(start_color='0D6EFD', end_color='0D6EFD', fill_type='solid')
    header_font = Font(color='FFFFFF', bold=True)

    for col_idx, heading in enumerate(TEMPLATE_HEADERS, start=1):
        cell = ws.cell(row=1, column=col_idx, value=heading)
        cell.fill = header_fill
        cell.font = header_font
        ws.column_dimensions[openpyxl.utils.get_column_letter(col_idx)].width = 24

    sample_row = [
        'Sample State University',
        'Government University',
        '123 University Road, City Center',
        'Andhra Pradesh',
        'Dr. A. Kumar',
        'Professor & Nodal Officer',
        '9876543210',
        'nodal@sampleuniv.edu.in',
        'sample_univ_01',
        'StrongPass@123',
    ]
    ws.append(sample_row)

    notes_ws = wb.create_sheet(title='Instructions')
    notes_ws.append(['Field', 'Allowed / Notes'])
    notes_ws.append(['Institution Name', 'Required. Exact casing will be preserved.'])
    notes_ws.append(['Institution Type', 'Must be one of: ' + ', '.join(VALID_TYPES)])
    notes_ws.append(['Institution Address', 'Required. Full postal address.'])
    notes_ws.append(['State', 'Required. Must match an active State name in the portal.'])
    notes_ws.append(['Nodal Officer Name', 'Required.'])
    notes_ws.append(['Nodal Officer Designation', 'Required.'])
    notes_ws.append(['Nodal Officer Mobile Number', 'Required. Valid 10-digit Indian mobile number.'])
    notes_ws.append(['Nodal Officer Email ID', 'Required. Valid email address.'])
    notes_ws.append(['Username', 'Required. Must be unique.'])
    notes_ws.append(['Password', 'Required. Minimum 6 characters. Securely hashed on import.'])

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    response = HttpResponse(
        buf.getvalue(),
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    )
    response['Content-Disposition'] = 'attachment; filename="institutions_bulk_upload_template.xlsx"'
    return response


@login_required
@user_passes_test(_staff_check)
def institution_bulk_upload(request):
    if request.method == 'POST':
        uploaded_file = request.FILES.get('excel_file')
        if not uploaded_file:
            messages.error(request, 'Please select an Excel (.xlsx) file to upload.')
            return render(request, 'dashboard/institution_bulk_upload.html', {'step': 'upload'})
        if not uploaded_file.name.lower().endswith('.xlsx'):
            messages.error(request, 'Only .xlsx Excel files are supported.')
            return render(request, 'dashboard/institution_bulk_upload.html', {'step': 'upload'})

        try:
            wb = openpyxl.load_workbook(uploaded_file, data_only=True)
            ws = wb.active
        except Exception:
            messages.error(request, 'Could not read the uploaded Excel file. Please use the standard template.')
            return render(request, 'dashboard/institution_bulk_upload.html', {'step': 'upload'})

        rows_iter = list(ws.iter_rows(values_only=True))
        if not rows_iter:
            messages.error(request, 'The uploaded Excel file is empty.')
            return render(request, 'dashboard/institution_bulk_upload.html', {'step': 'upload'})

        existing_names = {
            (n or '').strip().lower()
            for n in EducationalInstitution.objects.values_list('name', flat=True)
        }
        existing_usernames = {
            (u or '').strip().lower()
            for u in User.objects.values_list('username', flat=True)
        }
        states_by_name = {
            s.name.strip().lower(): s.id
            for s in State.objects.filter(is_active=True)
        }

        seen_names = set()
        seen_usernames = set()
        preview_rows = []
        valid_payload = []

        for idx, raw_row in enumerate(rows_iter[1:], start=2):
            if not raw_row or all(c is None or str(c).strip() == '' for c in raw_row):
                continue
            padded = list(raw_row) + [''] * max(0, 10 - len(raw_row))
            name = str(padded[0] or '').strip()
            inst_type = str(padded[1] or '').strip()
            address = str(padded[2] or '').strip()
            state_name = str(padded[3] or '').strip()
            officer_name = str(padded[4] or '').strip()
            officer_desig = str(padded[5] or '').strip()
            officer_mobile = str(padded[6] or '').strip()
            officer_email = str(padded[7] or '').strip()
            username = str(padded[8] or '').strip()
            password = str(padded[9] or '')

            errors = []
            status = 'valid'

            if not name:
                errors.append('Missing Institution Name.')
            elif name.lower() in existing_names:
                status = 'duplicate'
                errors.append('Duplicate: institution already exists in database.')
            elif name.lower() in seen_names:
                status = 'duplicate'
                errors.append('Duplicate: institution name repeated in uploaded file.')
            else:
                seen_names.add(name.lower())

            if inst_type not in VALID_TYPES:
                errors.append('Invalid Institution Type.')
            if not address:
                errors.append('Missing Institution Address.')
            state_id = states_by_name.get(state_name.lower())
            if not state_id:
                errors.append(f'Invalid or unknown State: "{state_name}".')
            if not officer_name:
                errors.append('Missing Nodal Officer Name.')
            if not officer_desig:
                errors.append('Missing Nodal Officer Designation.')
            if not _is_valid_mobile(officer_mobile):
                errors.append('Invalid 10-digit Mobile Number.')
            if not _is_valid_email(officer_email):
                errors.append('Invalid Email ID.')

            if not username:
                errors.append('Missing Username.')
            elif username.lower() in existing_usernames:
                status = 'duplicate'
                errors.append(f'Duplicate username "{username}" already exists.')
            elif username.lower() in seen_usernames:
                status = 'duplicate'
                errors.append(f'Duplicate username "{username}" repeated in file.')
            else:
                seen_usernames.add(username.lower())

            if len(password) < 6:
                errors.append('Password must be at least 6 characters.')

            if errors and status != 'duplicate':
                status = 'invalid'

            row_summary = {
                'row_num': idx,
                'name': name,
                'institution_type': inst_type,
                'address': address,
                'state_name': state_name,
                'nodal_officer_name': officer_name,
                'nodal_officer_designation': officer_desig,
                'nodal_officer_mobile': _normalize_mobile(officer_mobile),
                'nodal_officer_email': officer_email,
                'username': username,
                'status': status,
                'errors': errors,
            }
            preview_rows.append(row_summary)

            if status == 'valid':
                # Hash password immediately; never retain plaintext password in session.
                valid_payload.append({
                    'row_num': idx,
                    'name': name,
                    'institution_type': inst_type,
                    'address': address,
                    'state_id': state_id,
                    'nodal_officer_name': officer_name,
                    'nodal_officer_designation': officer_desig,
                    'nodal_officer_mobile': _normalize_mobile(officer_mobile),
                    'nodal_officer_email': officer_email,
                    'username': username,
                    'password_hash': make_password(password),
                })

        request.session['inst_bulk_preview'] = preview_rows
        request.session['inst_bulk_valid'] = valid_payload
        request.session.modified = True

        counts = {
            'total': len(preview_rows),
            'valid': sum(1 for r in preview_rows if r['status'] == 'valid'),
            'duplicate': sum(1 for r in preview_rows if r['status'] == 'duplicate'),
            'invalid': sum(1 for r in preview_rows if r['status'] == 'invalid'),
        }
        return render(request, 'dashboard/institution_bulk_upload.html', {
            'step': 'preview',
            'preview_rows': preview_rows,
            'counts': counts,
        })

    return render(request, 'dashboard/institution_bulk_upload.html', {'step': 'upload'})


@login_required
@user_passes_test(_staff_check)
@require_POST
def institution_bulk_confirm(request):
    preview_rows = request.session.pop('inst_bulk_preview', [])
    valid_payload = request.session.pop('inst_bulk_valid', [])

    imported = 0
    skipped = 0
    failed = 0
    duplicates = sum(1 for r in preview_rows if r['status'] == 'duplicate')
    error_rows = [r for r in preview_rows if r['status'] != 'valid']

    for item in valid_payload:
        try:
            with transaction.atomic():
                if EducationalInstitution.objects.annotate(
                    norm_name=Lower(Trim('name'))
                ).filter(norm_name=item['name'].lower()).exists():
                    skipped += 1
                    duplicates += 1
                    error_rows.append({
                        **item,
                        'state_name': '',
                        'status': 'duplicate',
                        'errors': ['Duplicate: institution already exists in database.'],
                    })
                    continue
                if User.objects.filter(username__iexact=item['username']).exists():
                    skipped += 1
                    duplicates += 1
                    error_rows.append({
                        **item,
                        'state_name': '',
                        'status': 'duplicate',
                        'errors': ['Duplicate username already exists in database.'],
                    })
                    continue

                user = User(
                    username=item['username'],
                    email=item['nodal_officer_email'],
                    password=item['password_hash'],
                    first_name=item['nodal_officer_name'][:30],
                    is_active=True,
                )
                user.save()
                EducationalInstitution.objects.create(
                    name=item['name'],
                    institution_type=item['institution_type'],
                    address=item['address'],
                    state_id=item['state_id'],
                    nodal_officer_name=item['nodal_officer_name'],
                    nodal_officer_designation=item['nodal_officer_designation'],
                    nodal_officer_mobile=item['nodal_officer_mobile'],
                    nodal_officer_email=item['nodal_officer_email'],
                    user=user,
                    is_active=True,
                )
                imported += 1
        except Exception as exc:
            failed += 1
            error_rows.append({
                'row_num': item.get('row_num', ''),
                'name': item.get('name', ''),
                'institution_type': item.get('institution_type', ''),
                'address': item.get('address', ''),
                'state_name': '',
                'nodal_officer_name': item.get('nodal_officer_name', ''),
                'nodal_officer_designation': item.get('nodal_officer_designation', ''),
                'nodal_officer_mobile': item.get('nodal_officer_mobile', ''),
                'nodal_officer_email': item.get('nodal_officer_email', ''),
                'username': item.get('username', ''),
                'status': 'invalid',
                'errors': [f'Import error: {exc.__class__.__name__}'],
            })

    request.session['inst_bulk_error_rows'] = error_rows
    request.session.modified = True

    summary = {
        'total': len(preview_rows),
        'imported': imported,
        'skipped': skipped + sum(1 for r in preview_rows if r['status'] == 'duplicate'),
        'failed': failed + sum(1 for r in preview_rows if r['status'] == 'invalid'),
        'duplicates': duplicates,
        'has_errors': bool(error_rows),
    }
    return render(request, 'dashboard/institution_bulk_upload.html', {
        'step': 'summary',
        'summary': summary,
    })


@login_required
@user_passes_test(_staff_check)
def institution_bulk_error_report(request):
    error_rows = request.session.get('inst_bulk_error_rows', [])
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'Import Errors'
    ws.append([
        'Row #',
        'Institution Name',
        'Institution Type',
        'Institution Address',
        'State',
        'Nodal Officer Name',
        'Nodal Officer Designation',
        'Nodal Officer Mobile Number',
        'Nodal Officer Email ID',
        'Username',
        'Status',
        'Reason / Errors',
    ])
    for r in error_rows:
        ws.append([
            r.get('row_num', ''),
            r.get('name', ''),
            r.get('institution_type', ''),
            r.get('address', ''),
            r.get('state_name', ''),
            r.get('nodal_officer_name', ''),
            r.get('nodal_officer_designation', ''),
            r.get('nodal_officer_mobile', ''),
            r.get('nodal_officer_email', ''),
            r.get('username', ''),
            r.get('status', ''),
            '; '.join(r.get('errors', [])),
        ])
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    response = HttpResponse(
        buf.getvalue(),
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    )
    response['Content-Disposition'] = 'attachment; filename="institutions_import_error_report.xlsx"'
    return response
