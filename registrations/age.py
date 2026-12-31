from datetime import date
import re


def calculate_age(dob, today=None):
    if not dob:
        return None
    today = today or date.today()
    return today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))


def is_minor(dob, today=None):
    age = calculate_age(dob, today=today)
    return age is not None and age < 18


RELATION_CHOICES = (
    ('Father', 'Father'),
    ('Mother', 'Mother'),
)

AUTH_MODE_CHOICES = (
    ('PAN Card', 'PAN Card'),
    ('Driving Licence', 'Driving Licence'),
    ('Passport', 'Passport'),
    ('Voter ID', 'Voter ID'),
)


def normalize_parent_consent_name(value):
    value = re.sub(r'\s+', ' ', str(value or '').strip())
    if not value:
        return ''
    if len(value) < 2 or len(value) > 150:
        raise ValueError('Consent provider name must be between 2 and 150 characters.')
    if any(ch.isdigit() or (not ch.isalpha() and ch not in " .'-") for ch in value):
        raise ValueError(
            'Consent provider name may contain letters, spaces, periods, apostrophes, and hyphen characters only.'
        )
    return value


def normalize_auth_id(mode, value):
    raw = re.sub(r'\s+', '', str(value or '').strip()).upper()
    if mode == 'PAN Card':
        normalized = raw
        if not re.fullmatch(r'[A-Z]{5}[0-9]{4}[A-Z]', normalized):
            raise ValueError('Enter a valid PAN number in format ABCDE1234F.')
        return normalized
    if mode == 'Driving Licence':
        normalized = re.sub(r'[\s\-\/]', '', str(value or '').strip()).upper()
        if not re.fullmatch(r'[A-Z]{2}[0-9]{2}[A-Z0-9]{4,16}', normalized):
            raise ValueError(
                'Enter a valid Indian Driving Licence number, including the state code and RTO number.'
            )
        if len(normalized) < 8 or len(normalized) > 20:
            raise ValueError('Enter a valid Indian Driving Licence number.')
        return normalized
    if mode == 'Passport':
        normalized = raw
        if not re.fullmatch(r'[A-Z][0-9]{7}', normalized):
            raise ValueError('Enter a valid Passport number in format A1234567.')
        return normalized
    if mode == 'Voter ID':
        normalized = raw
        if not re.fullmatch(r'[A-Z]{3}[0-9]{7}', normalized):
            raise ValueError('Enter a valid Voter ID/EPIC number in format ABC1234567.')
        return normalized
    raise ValueError('Select a valid consent provider authentication mode.')


def validate_parent_consent(dob, data):
    """Validate and normalize consent fields only for a minor."""
    if not is_minor(dob):
        return {
            'parent_consent_relation': '',
            'parent_consent_provider_name': '',
            'parent_consent_auth_mode': '',
            'parent_consent_auth_id': '',
        }, {}

    normalized = {
        'parent_consent_relation': str(data.get('parent_consent_relation') or '').strip(),
        'parent_consent_provider_name': str(data.get('parent_consent_provider_name') or '').strip(),
        'parent_consent_auth_mode': str(data.get('parent_consent_auth_mode') or '').strip(),
        'parent_consent_auth_id': str(data.get('parent_consent_auth_id') or '').strip(),
    }
    errors = {}

    if normalized['parent_consent_relation'] not in dict(RELATION_CHOICES):
        errors['parent_consent_relation'] = ['Select Father or Mother.']

    try:
        normalized['parent_consent_provider_name'] = normalize_parent_consent_name(
            normalized['parent_consent_provider_name']
        )
        if not normalized['parent_consent_provider_name']:
            errors['parent_consent_provider_name'] = ['Consent provider name is required.']
    except ValueError as exc:
        errors['parent_consent_provider_name'] = [str(exc)]

    if normalized['parent_consent_auth_mode'] not in dict(AUTH_MODE_CHOICES):
        errors['parent_consent_auth_mode'] = ['Select one authentication mode.']
    else:
        try:
            normalized['parent_consent_auth_id'] = normalize_auth_id(
                normalized['parent_consent_auth_mode'],
                normalized['parent_consent_auth_id'],
            )
        except ValueError as exc:
            errors['parent_consent_auth_id'] = [str(exc)]

    if not normalized['parent_consent_auth_id'] and 'parent_consent_auth_id' not in errors:
        errors['parent_consent_auth_id'] = ['Authentication ID number is required.']

    return normalized, errors
