from django.db import models
from django.contrib.auth.models import User
from masterdata.models import (
    Country, State, District, Religion, Qualification, Program, 
    Occupation, Community, MaritalStatus, ApplicationStatus,
    YearOfStudy, ExServiceStatus, VerificationStatus, TrainingPartner
)
from utilities.folder_manager import get_upload_path, get_acknowledgement_path
from .validators import (
    validate_person_name,
    validate_indian_mobile,
    validate_indian_pincode,
    validate_hall_ticket,
    validate_aadhaar
)

# Statuses that represent an officially submitted application.
# Draft/Incomplete applications (INCOMPLETE) are excluded so that a draft
# never blocks a new application from using the same mobile/aadhaar/email/etc.
# The current workflow is DRAFT -> SUBMITTED only; the legacy codes below are
# kept so pre-existing records still count as officially submitted.
SUBMITTED_STATUS_CODES = ('SUBMITTED', 'PENDING', 'APPROVED', 'REJECTED', 'CORRECTION')

class StudentApplication(models.Model):
    GENDER_CHOICES = [('Male', 'Male'), ('Female', 'Female'), ('Other', 'Other')]

    application_number = models.CharField(max_length=50, unique=True, blank=True)
    storage_folder = models.CharField(max_length=255, blank=True, null=True, help_text="Stable media folder name based on Aadhaar and Name")
    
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
        ('2yrs of 3 yr dip in ECE/EE/CS/IT and allied branches after 10th', '2yrs of 3 yr dip in ECE/EE/CS/IT and allied branches after 10th'),
        ('Previous relevant Qualification of NSQF Level 3', 'Previous relevant Qualification of NSQF Level 3'),
        ('Previous relevant Qualification of NSQF Level 5', 'Previous relevant Qualification of NSQF Level 5'),
        ('Pursing 3rd yr of UG in CS/IT /ECE/EE/allied branches', 'Pursing 3rd yr of UG in CS/IT /ECE/EE/allied branches'),
        ('Completed 3 year of UG in CS/IT/ECE/EE/allied branches', 'Completed 3 year of UG in CS/IT/ECE/EE/allied branches'),
    ]

    MODE_OF_QUALIFICATION_CHOICES = [
        ('Full Time', 'Full Time'),
        ('Part Time', 'Part Time'),
        ('Distance', 'Distance'),
        ('Online', 'Online')
    ]

    COMPLETION_STATUS_CHOICES = [
        ('Ongoing', 'Ongoing'),
        ('Completed', 'Completed')
    ]

    # Personal
    full_name = models.CharField(max_length=150, null=True, blank=True, validators=[validate_person_name])
    father_name = models.CharField(max_length=150, null=True, blank=True, validators=[validate_person_name])
    mother_name = models.CharField(max_length=150, null=True, blank=True, validators=[validate_person_name])
    dob = models.DateField(null=True, blank=True)
    gender = models.CharField(max_length=10, choices=GENDER_CHOICES, null=True, blank=True)
    religion = models.ForeignKey(Religion, on_delete=models.RESTRICT, null=True, blank=True)
    marital_status = models.ForeignKey(MaritalStatus, on_delete=models.RESTRICT, null=True, blank=True)
    community = models.ForeignKey(Community, on_delete=models.RESTRICT, null=True, blank=True)
    ex_serviceman = models.ForeignKey(ExServiceStatus, on_delete=models.RESTRICT, null=True, blank=True)
    occupation = models.ForeignKey(Occupation, on_delete=models.RESTRICT, null=True, blank=True)
    
    nationality = models.CharField(max_length=50, choices=NATIONALITY_CHOICES, default='Indian', null=True, blank=True)
    physically_handicapped = models.CharField(max_length=10, choices=YES_NO_CHOICES, default='No', null=True, blank=True)
    annual_income = models.PositiveIntegerField(default=0, null=True, blank=True)

    # Contact
    mobile_number = models.CharField(max_length=10, null=True, blank=True, validators=[validate_indian_mobile])
    alternative_mobile = models.CharField(max_length=10, blank=True, null=True, validators=[validate_indian_mobile])
    email = models.EmailField(null=True, blank=True)
    communication_address = models.TextField()
    country = models.ForeignKey(Country, on_delete=models.RESTRICT, null=True, blank=True)
    state = models.ForeignKey(State, on_delete=models.RESTRICT, null=True, blank=True)
    district = models.ForeignKey(District, on_delete=models.RESTRICT, null=True, blank=True)
    pincode = models.CharField(max_length=6, null=True, blank=True, validators=[validate_indian_pincode])
    area_village_name = models.CharField(max_length=255, null=True, blank=True)

    # Educational
    education_level = models.CharField(max_length=50, blank=True, null=True)
    education_branch = models.CharField(max_length=255, blank=True, null=True, verbose_name='Stream of Qualification')
    year_of_study = models.PositiveSmallIntegerField(blank=True, null=True)
    applying_qualification = models.CharField(max_length=100, choices=APPLYING_QUALIFICATION_CHOICES, default='12th or equivalent')
    qualification = models.ForeignKey(Qualification, on_delete=models.RESTRICT, null=True, blank=True)
    custom_stream = models.CharField(max_length=100, blank=True, null=True)
    mode_of_qualification = models.CharField(max_length=20, choices=MODE_OF_QUALIFICATION_CHOICES, default='Full Time')
    completion_status = models.CharField(max_length=20, choices=COMPLETION_STATUS_CHOICES, default='Completed')
    percentage = models.DecimalField(max_digits=5, decimal_places=2, blank=True, null=True)
    year_of_passing = models.IntegerField(default=2024, null=True, blank=True)
    training_partner = models.ForeignKey(TrainingPartner, on_delete=models.RESTRICT, null=True, blank=True)
    batch_code = models.CharField(max_length=50, blank=True, null=True)
    program_opting = models.ForeignKey(Program, on_delete=models.RESTRICT, null=True, blank=True)
    
    # Old fields removed or replaced: year_of_study
    institution = models.CharField(max_length=200, null=True, blank=True)
    hall_ticket_number = models.CharField(max_length=50, null=True, blank=True, validators=[validate_hall_ticket])
    registration_number = models.CharField(max_length=50, null=True, blank=True)
    # Optional NIELIT registration number (introduced for integrations).
    # Stored as optional/nullable text; accepts alphanumeric values.
    nielit_registration_number = models.CharField(max_length=50, null=True, blank=True)

    # Identification
    aadhaar_number = models.CharField(max_length=12, null=True, blank=True, validators=[validate_aadhaar])
    abc_id = models.CharField(max_length=12, null=True, blank=True)
    distinguishing_mark = models.CharField(max_length=255, null=True, blank=True)

    # Status
    status = models.ForeignKey(ApplicationStatus, on_delete=models.SET_NULL, null=True)
    verification_status = models.ForeignKey(VerificationStatus, on_delete=models.SET_NULL, null=True, blank=True)
    is_archived = models.BooleanField(default=False, help_text="Archived applications are kept but hidden from routine workflow.")
    remarks = models.TextField(blank=True, null=True)
    approved_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    approval_date = models.DateTimeField(blank=True, null=True)
    
    # Tracking
    submission_date = models.DateTimeField(auto_now_add=True)
    submitted_at = models.DateTimeField(null=True, blank=True)
    last_updated = models.DateTimeField(auto_now=True)
    ip_address = models.GenericIPAddressField(blank=True, null=True)
    browser_info = models.TextField(blank=True, null=True)
    
    # Consent
    consent_given = models.BooleanField(default=False)
    parent_consent_relation = models.CharField(max_length=20, blank=True, default='')
    parent_consent_provider_name = models.CharField(max_length=150, blank=True, default='')
    parent_consent_auth_mode = models.CharField(max_length=30, blank=True, default='')
    parent_consent_auth_id = models.CharField(max_length=30, blank=True, default='')

    @property
    def masked_parent_consent_auth_id(self):
        value = str(self.parent_consent_auth_id or '')
        if not value:
            return ''
        if len(value) <= 4:
            return '*' * len(value)
        return '*' * (len(value) - 4) + value[-4:]

    # Acknowledgement Files
    acknowledgement_pdf = models.FileField(upload_to=get_acknowledgement_path, blank=True, null=True)
    acknowledgement_png = models.FileField(upload_to=get_acknowledgement_path, blank=True, null=True)
    acknowledgement_jpg = models.FileField(upload_to=get_acknowledgement_path, blank=True, null=True)

    def __str__(self):
        return f"{self.application_number} - {self.full_name}"

    @property
    def is_submitted(self):
        """True once the application has been officially final-submitted."""
        return bool(self.status and self.status.code in SUBMITTED_STATUS_CODES)

    @property
    def is_draft(self):
        """True while the application is only an auto-saved/preview draft."""
        return not self.is_submitted

class UploadedDocument(models.Model):
    application = models.ForeignKey(StudentApplication, on_delete=models.CASCADE, related_name='documents')
    doc_type = models.CharField(max_length=50)
    original_file = models.FileField(upload_to=get_upload_path)
    compressed_file = models.FileField(upload_to=get_upload_path, blank=True, null=True)
    
    # Audit Metadata
    original_file_size = models.PositiveIntegerField(blank=True, null=True, help_text="Size in bytes")
    optimized_file_size = models.PositiveIntegerField(blank=True, null=True, help_text="Size in bytes")
    image_width = models.PositiveIntegerField(blank=True, null=True)
    image_height = models.PositiveIntegerField(blank=True, null=True)
    mime_type = models.CharField(max_length=100, blank=True, null=True)
    compression_percentage = models.DecimalField(max_digits=5, decimal_places=2, blank=True, null=True)
    jpeg_quality = models.PositiveIntegerField(blank=True, null=True)
    validation_status = models.CharField(max_length=20, blank=True, null=True)
    processing_policy = models.CharField(max_length=50, blank=True, null=True)
    
    uploaded_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.application.application_number} - {self.doc_type}"

    @property
    def original_size_kb(self):
        if self.original_file_size:
            return round(self.original_file_size / 1024.0, 2)
        return None

    @property
    def optimized_size_kb(self):
        if self.optimized_file_size:
            return round(self.optimized_file_size / 1024.0, 2)
        return None

    @property
    def actual_dpi(self):
        if not self.mime_type or not self.mime_type.startswith('image/'):
            return None
        file_field = self.compressed_file if self.compressed_file else self.original_file
        if not file_field:
            return None
        try:
            from PIL import Image
            with Image.open(file_field.path) as img:
                dpi = img.info.get('dpi')
                if dpi:
                    return f'{int(dpi[0])} x {int(dpi[1])}'
        except Exception:
            pass
        return None

    @property
    def original_filename(self):
        if not self.original_file:
            return ""
        from pathlib import Path
        return Path(self.original_file.name).name

    @property
    def compressed_filename(self):
        if not self.compressed_file:
            return ""
        from pathlib import Path
        return Path(self.compressed_file.name).name

    @property
    def compressed_size_kb(self):
        if not self.compressed_file:
            return None
        try:
            return round(self.compressed_file.size / 1024.0, 2)
        except (FileNotFoundError, OSError):
            return None

    @property
    def doc_type_display(self):
        return self.doc_type.replace('_', ' ').title()


class DocumentVerification(models.Model):
    STATUS_CHOICES = [
        ('pending', 'Pending'),
        ('verified', 'Verified'),
        ('not_verified', 'Not Verified'),
    ]

    application = models.ForeignKey(
        StudentApplication,
        on_delete=models.CASCADE,
        related_name='document_verifications',
    )
    document_type = models.CharField(max_length=60)
    document_label = models.CharField(max_length=120)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending')
    remark = models.TextField(blank=True, default='')
    verified_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ('application', 'document_type')
        ordering = ['id']

    def __str__(self):
        return f"{self.application_id} - {self.document_label} ({self.status})"


class DocumentCorrectionRequest(models.Model):
    STATUS_CHOICES = [
        ('reupload_requested', 'Re-upload Requested'),
        ('pending_reupload', 'Pending Re-upload'),
        ('submitted_for_review', 'Submitted for Review'),
        ('verified', 'Verified'),
        ('rejected', 'Rejected'),
        ('resolved', 'Resolved'),
    ]

    application = models.ForeignKey(
        StudentApplication,
        on_delete=models.CASCADE,
        related_name='correction_requests',
    )
    document_type = models.CharField(max_length=60)
    document_label = models.CharField(max_length=120)
    reason = models.TextField(blank=True, default='')
    status = models.CharField(max_length=30, choices=STATUS_CHOICES, default='pending_reupload')
    access_token = models.CharField(max_length=128, unique=True, db_index=True)
    token_expires_at = models.DateTimeField(null=True, blank=True)
    requested_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='corrections_requested',
    )
    requested_by_role = models.CharField(max_length=40, default='admin')
    institution = models.ForeignKey(
        'masterdata.EducationalInstitution',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='correction_requests',
    )
    previous_document_path = models.CharField(max_length=500, blank=True, default='')
    replacement_file = models.FileField(upload_to='document_corrections/', null=True, blank=True)
    replacement_uploaded_at = models.DateTimeField(null=True, blank=True)
    reviewed_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='corrections_reviewed',
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    reviewer_remarks = models.TextField(blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at', '-id']

    def __str__(self):
        return f"Correction #{self.id} - App {self.application_id} - {self.document_label} ({self.status})"


class CorrectionNotificationLog(models.Model):
    STATUS_CHOICES = [
        ('sent', 'Sent'),
        ('failed', 'Failed'),
    ]

    correction_request = models.ForeignKey(
        DocumentCorrectionRequest,
        on_delete=models.CASCADE,
        related_name='notifications',
    )
    recipient_email = models.EmailField()
    sent_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    status = models.CharField(max_length=20, choices=STATUS_CHOICES)
    error_message = models.TextField(blank=True, default='')
    sent_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-sent_at', '-id']

    def __str__(self):
        return f"Email {self.status} to {self.recipient_email} for Correction #{self.correction_request_id}"

