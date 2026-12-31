import json
from django.contrib import messages
from django.contrib.auth.decorators import login_required, user_passes_test
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from dashboard.models import EmailConfiguration
from utils.email_service import send_portal_email


@login_required
@user_passes_test(lambda u: u.is_staff)
def email_settings_page(request):
    config = EmailConfiguration.get_solo()

    if request.method == 'POST':
        config.is_enabled = request.POST.get('is_enabled') == 'on'
        provider = (request.POST.get('provider') or 'zeptomail').strip()
        if provider in dict(EmailConfiguration.PROVIDER_CHOICES):
            config.provider = provider
        config.smtp_host = (request.POST.get('smtp_host') or '').strip()
        try:
            config.smtp_port = int(request.POST.get('smtp_port') or 587)
        except (TypeError, ValueError):
            config.smtp_port = 587
        config.use_tls = request.POST.get('use_tls') == 'on'
        config.use_ssl = request.POST.get('use_ssl') == 'on'
        config.username = (request.POST.get('username') or '').strip()

        # Crucial: only overwrite saved password if user typed a new non-empty value
        new_password = request.POST.get('password', '')
        if new_password and new_password.strip() and set(new_password.strip()) != {'*'}:
            config.password = new_password.strip()

        config.from_email = (request.POST.get('from_email') or 'nielit@cscindia.org.in').strip()
        config.from_name = (request.POST.get('from_name') or '').strip()
        config.reply_to_email = (request.POST.get('reply_to_email') or '').strip()
        config.updated_by = request.user
        config.save()

        messages.success(request, 'Email settings saved successfully.')
        return redirect('email_settings')

    return render(request, 'dashboard/email_settings.html', {
        'title': 'Email Settings',
        'config': config,
        'has_password': bool(config.password),
        'provider_choices': EmailConfiguration.PROVIDER_CHOICES,
    })


@login_required
@user_passes_test(lambda u: u.is_staff)
@require_POST
def email_settings_test(request):
    recipient = ''
    try:
        if request.content_type and 'application/json' in request.content_type:
            payload = json.loads(request.body.decode('utf-8') or '{}')
            recipient = (payload.get('recipient') or '').strip()
        else:
            recipient = (request.POST.get('recipient') or '').strip()
    except Exception:
        recipient = (request.POST.get('recipient') or '').strip()

    if not recipient or '@' not in recipient:
        return JsonResponse({'ok': False, 'message': 'Please enter a valid recipient email address.'}, status=400)

    ok, msg = send_portal_email(
        subject='CSC NIELIT Portal — Test Email',
        body='This is a test email sent from the CSC NIELIT Portal Admin Dashboard Email Settings.',
        to_emails=[recipient],
        ignore_toggle=True,  # Allow testing saved credentials even while master toggle is OFF
    )
    return JsonResponse({'ok': ok, 'message': msg}, status=200 if ok else 400)
