from datetime import date


AI_DEV_PROGRAM_KEY = 'ai development associate'
EMBEDDED_SOC_PROGRAM_KEY = 'embedded & soc designer'


def _program_kind(program_name):
    name = ' '.join(str(program_name or '').strip().lower().split())
    if not name:
        return 'other'
    if AI_DEV_PROGRAM_KEY in name:
        return 'ai_development_associate'
    if EMBEDDED_SOC_PROGRAM_KEY in name or 'embedded and soc designer' in name:
        return 'embedded_soc_designer'
    return 'other'


def get_year_of_passing_rule(
    program_name='',
    applying_qualification='',
    completion_status='',
    qualification_name='',
    today=None,
):
    """
    Return label, supporting helper text, and valid passing year bounds
    for the existing `year_of_passing` field based on the selected program
    and qualification dependencies.
    """
    current_year = (today or date.today()).year
    kind = _program_kind(program_name)

    aq = ' '.join(str(applying_qualification or '').strip().lower().split())
    cs = str(completion_status or '').strip().lower()
    qn = str(qualification_name or '').strip().lower()

    is_12th = '12th' in aq
    is_diploma = '2yrs of 3 yr dip' in aq or 'diploma' in aq
    is_ug_3rd = '3rd yr' in aq and 'ug' in aq
    is_ug_completed = 'completed 3 year of ug' in aq
    is_ug = is_ug_3rd or is_ug_completed
    is_stream_diploma = 'diploma' in qn

    if kind == 'ai_development_associate':
        if is_ug:
            label = 'Diploma Year of Passing' if is_stream_diploma else '12th / Diploma Year of Passing'
            return {
                'program_kind': kind,
                'label': label,
                'helper': (
                    'For AI Development Associate, enter your 12th / Intermediate / PUC or '
                    'Diploma passing year (not your current UG academic year).'
                ),
                'min_year': 1950,
                'max_year': current_year,
                'error_message': (
                    'For AI Development Associate, enter your completed 12th / Intermediate / PUC '
                    'or Diploma passing year (cannot be greater than the current year).'
                ),
                'is_program_specific': True,
                'qualification_mismatch': False,
            }
        if is_diploma:
            if cs == 'ongoing':
                return {
                    'program_kind': kind,
                    'label': 'Diploma Year of Passing',
                    'helper': (
                        'For AI Development Associate, select the expected passing year of your '
                        'Diploma qualification.'
                    ),
                    'min_year': current_year,
                    'max_year': current_year + 5,
                    'error_message': (
                        'Expected Diploma passing year cannot be less than the current year '
                        'for Ongoing status.'
                    ),
                    'is_program_specific': True,
                    'qualification_mismatch': False,
                }
            return {
                'program_kind': kind,
                'label': 'Diploma Year of Passing',
                'helper': (
                    'For AI Development Associate, select the year you passed your '
                    'Diploma qualification.'
                ),
                'min_year': 1950,
                'max_year': current_year,
                'error_message': 'Diploma passing year cannot be greater than the current year.',
                'is_program_specific': True,
                'qualification_mismatch': False,
            }
        if is_12th:
            if cs == 'ongoing':
                return {
                    'program_kind': kind,
                    'label': '12th / Intermediate / PUC Year of Passing',
                    'helper': (
                        'For AI Development Associate, select the expected passing year of your '
                        '12th / Intermediate / PUC qualification.'
                    ),
                    'min_year': current_year,
                    'max_year': current_year + 5,
                    'error_message': (
                        'Expected 12th / Intermediate / PUC passing year cannot be less than '
                        'the current year for Ongoing status.'
                    ),
                    'is_program_specific': True,
                    'qualification_mismatch': False,
                }
            return {
                'program_kind': kind,
                'label': '12th / Intermediate / PUC Year of Passing',
                'helper': (
                    'For AI Development Associate, select the year you passed your '
                    '12th / Intermediate / PUC qualification.'
                ),
                'min_year': 1950,
                'max_year': current_year,
                'error_message': (
                    '12th / Intermediate / PUC passing year cannot be greater than the current year.'
                ),
                'is_program_specific': True,
                'qualification_mismatch': False,
            }
        # NSQF or Applying Qualification not selected yet
        if cs == 'ongoing':
            return {
                'program_kind': kind,
                'label': '12th / Diploma Year of Passing',
                'helper': (
                    'For AI Development Associate, enter your 12th / Intermediate / PUC or '
                    'Diploma passing year (or expected passing year if currently pursuing it).'
                ),
                'min_year': 1950,
                'max_year': current_year + 5,
                'error_message': f'Year of passing must be between 1950 and {current_year + 5}.',
                'is_program_specific': True,
                'qualification_mismatch': False,
            }
        return {
            'program_kind': kind,
            'label': '12th / Diploma Year of Passing',
            'helper': (
                'For AI Development Associate, enter your 12th / Intermediate / PUC or '
                'Diploma passing year.'
            ),
            'min_year': 1950,
            'max_year': current_year,
            'error_message': (
                'For AI Development Associate, 12th / Diploma passing year cannot be greater '
                'than the current year.'
            ),
            'is_program_specific': True,
            'qualification_mismatch': False,
        }

    if kind == 'embedded_soc_designer':
        if is_ug_3rd:
            return {
                'program_kind': kind,
                'label': '2nd Year (Previous Academic Year) Passing Year',
                'helper': (
                    'For Embedded & SoC Designer (3rd year UG), enter your completed 2nd-year '
                    'passing year — not your 12th or Diploma passing year.'
                ),
                'min_year': 1950,
                'max_year': current_year,
                'error_message': (
                    'For Embedded & SoC Designer (3rd year UG), enter your completed 2nd-year '
                    'passing year (cannot be greater than the current year).'
                ),
                'is_program_specific': True,
                'qualification_mismatch': False,
            }
        if is_ug_completed:
            return {
                'program_kind': kind,
                'label': 'Previous Academic Year Passing Year',
                'helper': (
                    'For Embedded & SoC Designer, enter the passing year of your previous '
                    'completed academic year in B.Tech / applicable UG qualification '
                    '(not 12th or Diploma).'
                ),
                'min_year': 1950,
                'max_year': current_year,
                'error_message': (
                    'For Embedded & SoC Designer, enter your previous completed academic year '
                    'passing year (cannot be greater than the current year).'
                ),
                'is_program_specific': True,
                'qualification_mismatch': False,
            }
        mismatch = bool(aq)
        helper = (
            'For Embedded & SoC Designer, enter your previous completed academic year passing '
            'year in B.Tech / applicable UG qualification (not 12th or Diploma). Please verify '
            'your Applying Qualification.'
            if mismatch
            else (
                'For Embedded & SoC Designer, enter the passing year of your previous completed '
                'academic year in your B.Tech / applicable UG qualification.'
            )
        )
        return {
            'program_kind': kind,
            'label': 'Previous Academic Year Passing Year',
            'helper': helper,
            'min_year': 1950,
            'max_year': current_year,
            'error_message': (
                'For Embedded & SoC Designer, enter your previous completed academic year '
                'passing year (cannot be greater than the current year).'
            ),
            'is_program_specific': True,
            'qualification_mismatch': mismatch,
        }

    # Default behavior for all other programs
    if cs == 'completed':
        return {
            'program_kind': kind,
            'label': 'Year of Passing',
            'helper': '',
            'min_year': 1950,
            'max_year': current_year,
            'error_message': 'Year cannot be greater than current year for Completed status.',
            'is_program_specific': False,
            'qualification_mismatch': False,
        }
    if cs == 'ongoing':
        return {
            'program_kind': kind,
            'label': 'Year of Passing',
            'helper': '',
            'min_year': current_year,
            'max_year': current_year + 5,
            'error_message': 'Year cannot be less than current year for Ongoing status.',
            'is_program_specific': False,
            'qualification_mismatch': False,
        }
    return {
        'program_kind': kind,
        'label': 'Year of Passing',
        'helper': '',
        'min_year': 1950,
        'max_year': current_year + 5,
        'error_message': f'Year of passing must be between 1950 and {current_year + 5}.',
        'is_program_specific': False,
        'qualification_mismatch': False,
    }


def validate_year_of_passing(
    yop,
    program_name='',
    applying_qualification='',
    completion_status='',
    qualification_name='',
    today=None,
):
    """
    Validate an integer passing year against global bounds and program-specific rules.
    Returns an error message string if invalid, or None if valid.
    """
    current_year = (today or date.today()).year
    if yop is None:
        return 'Year of passing is required.'
    if yop < 1950 or yop > current_year + 5:
        return f'Year of passing must be between 1950 and {current_year + 5}.'

    rule = get_year_of_passing_rule(
        program_name=program_name,
        applying_qualification=applying_qualification,
        completion_status=completion_status,
        qualification_name=qualification_name,
        today=today,
    )
    if yop < rule['min_year'] or yop > rule['max_year']:
        return rule['error_message']
    return None
