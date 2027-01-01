from datetime import datetime
from io import BytesIO

from django.contrib.auth import get_user_model
from django.test import Client, RequestFactory, TestCase
from django.urls import reverse
from django.utils import timezone
from openpyxl import load_workbook

from dashboard.models import AuditLog
from dashboard.views import _filtered_applications
from masterdata.models import ApplicationStatus
from registrations.models import DocumentVerification, StudentApplication, UploadedDocument


class ApplicationsFilterAndBulkActionTests(TestCase):
    def setUp(self):
        self.staff = get_user_model().objects.create_user(
            username='applications-admin',
            password='test-password',
            is_staff=True,
        )
        self.submitted_status, _ = ApplicationStatus.objects.get_or_create(
            code='SUBMITTED', defaults={'name': 'Submitted'}
        )
        self.factory = RequestFactory()

    def create_application(self, number, submitted_at=None):
        return StudentApplication.objects.create(
            application_number=number,
            full_name=f'Student {number}',
            communication_address='Test address',
            status=self.submitted_status,
            submitted_at=submitted_at,
        )

    def create_document(self, application, status=None):
        UploadedDocument.objects.create(
            application=application,
            doc_type='aadhaar',
            original_file='test-documents/aadhaar.pdf',
        )
        if status:
            DocumentVerification.objects.create(
                application=application,
                document_type='aadhaar',
                document_label='Aadhaar Card',
                status=status,
            )

    def test_custom_range_uses_ist_and_includes_the_entire_to_date(self):
        start = timezone.make_aware(datetime(2026, 1, 1, 0, 0, 0))
        last_second = timezone.make_aware(datetime(2026, 1, 5, 23, 59, 59))
        next_day = timezone.make_aware(datetime(2026, 1, 6, 0, 0, 0))
        in_range = self.create_application('RANGE-IN', last_second)
        outside_range = self.create_application('RANGE-OUT', next_day)
        start_application = self.create_application('RANGE-START', start)
        draft_status, _ = ApplicationStatus.objects.get_or_create(
            code='INCOMPLETE', defaults={'name': 'Incomplete'}
        )
        draft = StudentApplication.objects.create(
            application_number='RANGE-DRAFT',
            communication_address='Test address',
            status=draft_status,
        )
        StudentApplication.objects.filter(pk=draft.pk).update(
            submission_date=timezone.make_aware(datetime(2026, 1, 4, 12, 0, 0))
        )

        request = self.factory.get('/dashboard/applications/', {
            'date_range': 'custom',
            'date_from': '2026-01-01',
            'date_to': '2026-01-05',
        })

        found_ids = set(_filtered_applications(request).values_list('id', flat=True))
        self.assertIn(in_range.id, found_ids)
        self.assertIn(start_application.id, found_ids)
        self.assertIn(draft.id, found_ids)
        self.assertNotIn(outside_range.id, found_ids)

    def test_verification_status_filter_separates_document_states_and_no_docs(self):
        verified = self.create_application('VERIFY-OK')
        pending = self.create_application('VERIFY-PENDING')
        rejected = self.create_application('VERIFY-REJECTED')
        no_docs = self.create_application('VERIFY-NO-DOCS')
        self.create_document(verified, 'verified')
        self.create_document(pending)
        self.create_document(rejected, 'not_verified')
        DocumentVerification.objects.create(
            application=pending,
            document_type='previously-uploaded',
            document_label='Previously Uploaded',
            status='verified',
        )

        expected = {
            'verified': verified.id,
            'pending': pending.id,
            'rejected': rejected.id,
            'no_docs': no_docs.id,
        }
        for filter_value, application_id in expected.items():
            with self.subTest(verification_status=filter_value):
                request = self.factory.get('/dashboard/applications/', {
                    'verification_status': filter_value,
                })
                found_ids = set(_filtered_applications(request).values_list('id', flat=True))
                self.assertIn(application_id, found_ids)
                self.assertEqual(found_ids, {application_id})

    def test_application_list_renders_verification_badge_and_internal_links(self):
        application = self.create_application('LIST-RENDER')
        self.client.force_login(self.staff)

        response = self.client.get(reverse('application_list'), {'verification_status': 'no_docs'})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Verification Status')
        self.assertContains(response, 'No Docs')
        self.assertContains(
            response,
            reverse('verify_details_student', args=[application.id]),
        )

    def test_bulk_verify_updates_documents_skips_no_docs_and_audits_selection(self):
        with_docs = self.create_application('BULK-DOCS')
        without_docs = self.create_application('BULK-NONE')
        self.create_document(with_docs)
        self.client.force_login(self.staff)

        response = self.client.post(reverse('applications_bulk_action'), {
            'action': 'mark_verified',
            'selected_ids': [str(with_docs.id), str(without_docs.id)],
            'confirmed': 'yes',
            'next': reverse('application_list'),
        }, follow=True)

        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            'Marked documents Verified for 1 application(s). Skipped 1 with no uploaded documents.',
        )
        self.assertEqual(
            DocumentVerification.objects.get(application=with_docs).status,
            'verified',
        )
        audit = AuditLog.objects.get(action='BULK_DOCUMENT_MARK_VERIFIED')
        self.assertEqual(audit.user, self.staff)
        self.assertEqual(audit.application_ids, f'{with_docs.id},{without_docs.id}')
        self.assertIn('Affected count: 2', audit.detail)

    def test_bulk_action_requires_a_csrf_token(self):
        application = self.create_application('CSRF-CHECK')
        self.create_document(application)
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.staff)

        response = client.post(reverse('applications_bulk_action'), {
            'action': 'mark_verified',
            'selected_ids': [str(application.id)],
            'confirmed': 'yes',
            'next': reverse('application_list'),
        })

        self.assertEqual(response.status_code, 403)
        self.assertFalse(DocumentVerification.objects.filter(application=application).exists())

    def test_bulk_assignment_records_staff_user_and_timestamp(self):
        application = self.create_application('ASSIGNMENT-CHECK')
        assigned_staff = get_user_model().objects.create_user(
            username='assigned-staff',
            first_name='Assigned',
            is_staff=True,
            is_active=True,
        )
        self.client.force_login(self.staff)

        response = self.client.post(reverse('applications_bulk_action'), {
            'action': 'assign_user',
            'selected_ids': [str(application.id)],
            'confirmed': 'yes',
            'assigned_to': str(assigned_staff.id),
            'assignment_note': 'Review documents',
            'next': reverse('application_list'),
        })

        self.assertEqual(response.status_code, 302)
        application.refresh_from_db()
        self.assertEqual(application.assigned_to, assigned_staff)
        self.assertEqual(application.assigned_by, self.staff)
        self.assertIsNotNone(application.assigned_at)
        self.assertEqual(application.assignment_note, 'Review documents')

    def test_complete_excel_export_contains_clickable_document_and_verify_links(self):
        application = self.create_application('EXPORT-CHECK')
        self.create_document(application, 'verified')
        self.client.force_login(self.staff)

        response = self.client.post(reverse('applications_bulk_action'), {
            'action': 'export_excel',
            'selected_ids': [str(application.id)],
            'confirmed': 'yes',
            'next': reverse('application_list'),
        })

        self.assertEqual(response.status_code, 200)
        workbook = load_workbook(BytesIO(response.content))
        worksheet = workbook.active
        headers = [cell.value for cell in worksheet[1]]
        document_column = headers.index('aadhaar Document URL') + 1
        verify_column = headers.index('Admin Verify URL') + 1
        self.assertTrue(worksheet.cell(row=2, column=document_column).hyperlink)
        self.assertTrue(worksheet.cell(row=2, column=verify_column).hyperlink)
        self.assertIn('BULK_EXPORT_EXCEL', AuditLog.objects.values_list('action', flat=True))
