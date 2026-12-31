from django import forms
from registrations.models import StudentApplication


class AdminStudentApplicationForm(forms.ModelForm):
    """Admin Dashboard form for editing a StudentApplication in-place."""

    PERSONAL_FIELDS = [
        'full_name', 'father_name', 'mother_name', 'dob', 'gender',
        'aadhaar_number', 'community', 'occupation',
    ]
    CONTACT_FIELDS = [
        'mobile_number', 'email', 'state', 'district', 'pincode',
    ]
    EDUCATION_FIELDS = [
        'applying_qualification', 'qualification', 'education_level',
        'education_branch', 'year_of_study', 'year_of_passing',
        'completion_status', 'institution', 'custom_stream',
    ]
    ADMIN_FIELDS = [
        'program_opting', 'training_partner', 'batch_code',
        'status', 'verification_status',
    ]

    class Meta:
        model = StudentApplication
        fields = [
            # Personal
            'full_name', 'father_name', 'mother_name', 'dob', 'gender',
            'aadhaar_number', 'community', 'occupation',
            # Contact
            'mobile_number', 'email', 'state', 'district', 'pincode',
            # Education
            'applying_qualification', 'qualification', 'education_level',
            'education_branch', 'year_of_study', 'year_of_passing',
            'completion_status', 'institution', 'custom_stream',
            # Admin
            'program_opting', 'training_partner', 'batch_code',
            'status', 'verification_status',
        ]
        widgets = {
            'dob': forms.DateInput(attrs={'type': 'date'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name, field in self.fields.items():
            widget = field.widget
            if isinstance(widget, forms.Select):
                widget.attrs.setdefault('class', 'form-select')
            elif isinstance(widget, forms.CheckboxInput):
                widget.attrs.setdefault('class', 'form-check-input')
            else:
                widget.attrs.setdefault('class', 'form-control')

    def get_personal_fields(self):
        return [self[f] for f in self.PERSONAL_FIELDS if f in self.fields]

    def get_contact_fields(self):
        return [self[f] for f in self.CONTACT_FIELDS if f in self.fields]

    def get_education_fields(self):
        return [self[f] for f in self.EDUCATION_FIELDS if f in self.fields]

    def get_admin_fields(self):
        return [self[f] for f in self.ADMIN_FIELDS if f in self.fields]
