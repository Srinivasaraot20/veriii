"""Single source of truth for student registration and admin dropdown choices."""

from datetime import date

from .age import AUTH_MODE_CHOICES, RELATION_CHOICES
from .constants import EDUCATION_CONFIG, PROGRAM_APPLYING_QUALIFICATION_MAP

GENDER_CHOICES = [
    ('Male', 'Male'),
    ('Female', 'Female'),
    ('Other', 'Other'),
]

NATIONALITY_CHOICES = [
    ('Indian', 'Indian'),
    ('Other', 'Other'),
]

YES_NO_CHOICES = [
    ('Yes', 'Yes'),
    ('No', 'No'),
]

APPLYING_QUALIFICATION_CHOICES = [
    ('12th or equivalent', '12th or equivalent'),
    (
        '2yrs of 3 yr dip in ECE/EE/CS/IT and allied branches after 10th',
        '2yrs of 3 yr dip in ECE/EE/CS/IT and allied branches after 10th',
    ),
    (
        'Previous relevant Qualification of NSQF Level 3',
        'Previous relevant Qualification of NSQF Level 3',
    ),
    (
        'Previous relevant Qualification of NSQF Level 5',
        'Previous relevant Qualification of NSQF Level 5',
    ),
    (
        'Pursing 3rd yr of UG in CS/IT /ECE/EE/allied branches',
        'Pursing 3rd yr of UG in CS/IT /ECE/EE/allied branches',
    ),
    (
        'Completed 3 year of UG in CS/IT/ECE/EE/allied branches',
        'Completed 3 year of UG in CS/IT/ECE/EE/allied branches',
    ),
]

MODE_OF_QUALIFICATION_CHOICES = [
    ('Full Time', 'Full Time'),
    ('Part Time', 'Part Time'),
    ('Distance', 'Distance'),
    ('Online', 'Online'),
]

COMPLETION_STATUS_CHOICES = [
    ('Ongoing', 'Ongoing'),
    ('Completed', 'Completed'),
]

EDUCATION_LEVEL_CHOICES = [
    (key, cfg['label']) for key, cfg in EDUCATION_CONFIG.items()
]

YEAR_OF_STUDY_CHOICES = [
    (1, '1st Year'),
    (2, '2nd Year'),
    (3, '3rd Year'),
    (4, '4th Year'),
]


def get_all_applying_qualification_choices():
    """Return deduplicated applying_qualification choices across all programs."""
    seen = set()
    choices = []
    for value, label in APPLYING_QUALIFICATION_CHOICES:
        if value not in seen:
            seen.add(value)
            choices.append((value, label))
    for opts in PROGRAM_APPLYING_QUALIFICATION_MAP.values():
        for opt in opts:
            value = opt['value']
            label = opt['label']
            if value not in seen:
                seen.add(value)
                choices.append((value, label))
    return choices


def get_all_education_branch_choices():
    """Return deduplicated stream/branch choices across all education levels."""
    seen = set()
    choices = []
    for cfg in EDUCATION_CONFIG.values():
        for branch in cfg.get('branches', []):
            if branch not in seen:
                seen.add(branch)
                choices.append((branch, branch))
    return choices


def get_year_of_passing_choices(min_year=1950, max_year=None):
    """Return descending year choices from max_year down to min_year."""
    if max_year is None:
        max_year = date.today().year + 5
    return [(year, str(year)) for year in range(max_year, min_year - 1, -1)]


def get_institution_choices(current_value=None):
    """Return active EducationalInstitution choices + Other, preserving any saved value."""
    from masterdata.models import EducationalInstitution

    try:
        institutions = EducationalInstitution.objects.filter(is_active=True).order_by('name')
        inst_choices = [(inst.name, inst.name) for inst in institutions]
    except Exception:
        inst_choices = []

    existing_values = {c[0] for c in inst_choices}
    if current_value and current_value not in existing_values and current_value != 'Other':
        inst_choices.append((current_value, current_value))

    return inst_choices


def ensure_choice_present(choices, current_value):
    """Ensure an existing saved value is present in choices so editing never blanks it out."""
    choice_list = list(choices)
    if current_value not in (None, ''):
        existing_values = {str(c[0]) for c in choice_list}
        if str(current_value) not in existing_values:
            choice_list.append((current_value, f"{current_value} (Saved)"))
    return choice_list


__all__ = [
    'AUTH_MODE_CHOICES',
    'RELATION_CHOICES',
    'GENDER_CHOICES',
    'NATIONALITY_CHOICES',
    'YES_NO_CHOICES',
    'APPLYING_QUALIFICATION_CHOICES',
    'MODE_OF_QUALIFICATION_CHOICES',
    'COMPLETION_STATUS_CHOICES',
    'EDUCATION_LEVEL_CHOICES',
    'YEAR_OF_STUDY_CHOICES',
    'get_all_applying_qualification_choices',
    'get_all_education_branch_choices',
    'get_year_of_passing_choices',
    'get_institution_choices',
    'ensure_choice_present',
]
