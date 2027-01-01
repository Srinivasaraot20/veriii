import json

from django.contrib.auth.decorators import login_required, user_passes_test
from django.http import JsonResponse
from django.views.decorators.http import require_GET, require_POST

from .models import FilterVisibilityConfig


def _staff_check(user):
    return user.is_authenticated and user.is_staff


@login_required
@user_passes_test(_staff_check)
@require_GET
def get_filter_visibility(request):
    """Return saved filter visibility config for the current user and page_key."""
    page_key = (request.GET.get('page_key') or '').strip()
    if not page_key:
        return JsonResponse({'error': 'page_key is required'}, status=400)

    config = FilterVisibilityConfig.objects.filter(
        user=request.user,
        page_key=page_key,
    ).first()
    if not config:
        return JsonResponse({
            'page_key': page_key,
            'visible_filters': {},
            'custom_filters': [],
        })
    return JsonResponse({
        'page_key': config.page_key,
        'visible_filters': config.visible_filters or {},
        'custom_filters': config.custom_filters or [],
    })


@login_required
@user_passes_test(_staff_check)
@require_POST
def save_filter_visibility(request):
    """Persist filter visibility config for the current user and page_key."""
    try:
        payload = json.loads(request.body.decode('utf-8') or '{}')
    except (ValueError, UnicodeDecodeError):
        return JsonResponse({'error': 'Invalid JSON payload'}, status=400)

    page_key = (payload.get('page_key') or '').strip()
    if not page_key:
        return JsonResponse({'error': 'page_key is required'}, status=400)

    visible_filters = payload.get('visible_filters')
    if not isinstance(visible_filters, dict):
        visible_filters = {}

    custom_filters = payload.get('custom_filters')
    if not isinstance(custom_filters, list):
        custom_filters = []

    config, _ = FilterVisibilityConfig.objects.update_or_create(
        user=request.user,
        page_key=page_key,
        defaults={
            'visible_filters': visible_filters,
            'custom_filters': custom_filters,
        },
    )
    return JsonResponse({
        'status': 'ok',
        'page_key': config.page_key,
        'visible_filters': config.visible_filters,
        'custom_filters': config.custom_filters,
    })
