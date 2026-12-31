from django.conf import settings
from django.db import models
from django.db.models.functions import Lower, Trim

class MasterBaseModel(models.Model):
    display_order = models.IntegerField(default=0)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True
        ordering = ['display_order', 'id']

class Country(MasterBaseModel):
    name = models.CharField(max_length=100, unique=True)
    code = models.CharField(max_length=10, unique=True)
    iso_code = models.CharField(max_length=3, unique=True, blank=True, null=True)
    
    def __str__(self):
        return self.name

class State(MasterBaseModel):
    country = models.ForeignKey(Country, on_delete=models.CASCADE, related_name='states', null=True, blank=True)
    name = models.CharField(max_length=100)
    code = models.CharField(max_length=10, unique=True)
    
    def __str__(self):
        return self.name

class District(MasterBaseModel):
    state = models.ForeignKey(State, on_delete=models.CASCADE, related_name='districts')
    name = models.CharField(max_length=100)
    code = models.CharField(max_length=10, unique=True)
    
    def __str__(self):
        return f"{self.name} ({self.state.name})"

class Religion(MasterBaseModel):
    name = models.CharField(max_length=100, unique=True)
    code = models.CharField(max_length=20, unique=True, blank=True, null=True)
    
    def __str__(self):
        return self.name

class MaritalStatus(MasterBaseModel):
    name = models.CharField(max_length=50, unique=True)
    
    def __str__(self):
        return self.name

class ExServiceStatus(MasterBaseModel):
    name = models.CharField(max_length=50, unique=True)
    
    def __str__(self):
        return self.name

class Community(MasterBaseModel):
    name = models.CharField(max_length=100, unique=True)
    short_name = models.CharField(max_length=20, blank=True, null=True)
    
    def __str__(self):
        return self.name

class Occupation(MasterBaseModel):
    name = models.CharField(max_length=100, unique=True)
    
    def __str__(self):
        return self.name

class Qualification(MasterBaseModel):
    name = models.CharField(max_length=150, unique=True)
    code = models.CharField(max_length=50, blank=True, null=True)
    
    def __str__(self):
        return self.name

class YearOfStudy(MasterBaseModel):
    name = models.CharField(max_length=50, unique=True)
    
    def __str__(self):
        return self.name

class Program(MasterBaseModel):
    name = models.CharField(max_length=200, unique=True)
    duration = models.CharField(max_length=50, blank=True, null=True)
    description = models.TextField(blank=True, null=True)
    
    def __str__(self):
        return self.name

class ApplicationStatus(MasterBaseModel):
    name = models.CharField(max_length=50, unique=True)
    code = models.CharField(max_length=20, unique=True)
    
    def __str__(self):
        return self.name

class VerificationStatus(MasterBaseModel):
    name = models.CharField(max_length=50, unique=True)
    code = models.CharField(max_length=20, unique=True)
    
    def __str__(self):
        return self.name

class TrainingPartner(MasterBaseModel):
    name = models.CharField(max_length=200, unique=True)
    code = models.CharField(max_length=50, unique=True, blank=True, null=True)
    
    def __str__(self):
        return self.name

class BatchCode(MasterBaseModel):
    training_partner = models.ForeignKey(TrainingPartner, on_delete=models.CASCADE, related_name='batches')
    code = models.CharField(max_length=100, unique=True)
    
    def __str__(self):
        return self.code


class EducationalInstitution(MasterBaseModel):
    INSTITUTION_TYPE_CHOICES = [
        ('Private University', 'Private University'),
        ('Government University', 'Government University'),
        ('Deemed University', 'Deemed University'),
        ('Central University', 'Central University'),
    ]

    name = models.CharField(max_length=200, db_index=True)
    institution_type = models.CharField(
        max_length=50,
        choices=INSTITUTION_TYPE_CHOICES,
        blank=True,
        null=True,
    )
    address = models.TextField(blank=True, null=True)
    state = models.ForeignKey(
        State,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='institutions',
    )
    nodal_officer_name = models.CharField(max_length=150, blank=True, null=True)
    nodal_officer_designation = models.CharField(max_length=150, blank=True, null=True)
    nodal_officer_mobile = models.CharField(max_length=20, blank=True, null=True)
    nodal_officer_email = models.EmailField(blank=True, null=True)
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='institution_profile',
    )

    class Meta(MasterBaseModel.Meta):
        verbose_name = "Educational Institution"
        verbose_name_plural = "Educational Institutions"
        constraints = [
            models.UniqueConstraint(
                Lower(Trim('name')),
                name='unique_educational_institution_name_normalized'
            )
        ]

    def clean(self):
        super().clean()
        if self.name:
            self.name = self.name.strip()

    def save(self, *args, **kwargs):
        if self.name:
            self.name = self.name.strip()
        super().save(*args, **kwargs)

    @classmethod
    def get_or_create_institution(cls, raw_name):
        if not raw_name:
            return None
        trimmed_name = raw_name.strip()
        if not trimmed_name or trimmed_name.lower() == 'other':
            return None

        # 1. Look for existing case-insensitive & trimmed match
        existing = cls.objects.annotate(
            norm_name=Lower(Trim('name'))
        ).filter(norm_name=trimmed_name.lower()).first()

        if existing:
            return existing

        # 2. Concurrently-safe creation with IntegrityError fallback
        from django.db import transaction, IntegrityError
        try:
            with transaction.atomic():
                inst = cls.objects.create(
                    name=trimmed_name,
                    is_active=True
                )
                return inst
        except IntegrityError:
            # Another process inserted the same institution concurrently
            existing = cls.objects.annotate(
                norm_name=Lower(Trim('name'))
            ).filter(norm_name=trimmed_name.lower()).first()
            if existing:
                return existing
            return cls.objects.filter(name__iexact=trimmed_name).first()

    def __str__(self):
        return self.name


class Gender(MasterBaseModel):
    name = models.CharField(max_length=50, unique=True)
    short_name = models.CharField(max_length=20, blank=True, null=True)

    class Meta(MasterBaseModel.Meta):
        verbose_name_plural = "Genders"

    def __str__(self):
        return self.name


class PhysicallyHandicappedOption(MasterBaseModel):
    name = models.CharField(max_length=50, unique=True)

    class Meta(MasterBaseModel.Meta):
        verbose_name_plural = "Physically Handicapped Options"

    def __str__(self):
        return self.name


class ApplyingQualification(MasterBaseModel):
    program = models.ForeignKey(
        Program,
        on_delete=models.CASCADE,
        related_name='applying_qualifications',
        null=True,
        blank=True,
    )
    name = models.CharField(max_length=255)
    value = models.CharField(max_length=255, blank=True, help_text="Stored value (defaults to name if blank)")

    class Meta(MasterBaseModel.Meta):
        verbose_name_plural = "Applying Qualifications"

    def save(self, *args, **kwargs):
        if not self.value:
            self.value = self.name
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.name} ({self.program.name})" if self.program else self.name


class QualificationStream(MasterBaseModel):
    qualification = models.ForeignKey(
        Qualification,
        on_delete=models.CASCADE,
        related_name='streams',
        null=True,
        blank=True,
    )
    education_level = models.CharField(
        max_length=50,
        blank=True,
        default='',
        help_text="Education level key (e.g., btech, diploma, degree)",
    )
    name = models.CharField(max_length=255)

    class Meta(MasterBaseModel.Meta):
        verbose_name_plural = "Streams of Qualification"

    def __str__(self):
        return self.name


class ModeOfQualification(MasterBaseModel):
    name = models.CharField(max_length=50, unique=True)

    class Meta(MasterBaseModel.Meta):
        verbose_name_plural = "Modes of Qualification"

    def __str__(self):
        return self.name


class CompletionStatus(MasterBaseModel):
    name = models.CharField(max_length=50, unique=True)

    class Meta(MasterBaseModel.Meta):
        verbose_name_plural = "Completion Statuses"

    def __str__(self):
        return self.name


class YearOfPassing(MasterBaseModel):
    year = models.IntegerField(unique=True)
    name = models.CharField(max_length=20, blank=True)

    class Meta(MasterBaseModel.Meta):
        verbose_name_plural = "Years of Passing"

    def save(self, *args, **kwargs):
        if not self.name and self.year is not None:
            self.name = str(self.year)
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name or str(self.year)

