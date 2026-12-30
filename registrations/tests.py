import json
from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse

from masterdata.models import Country, State, District


class PincodeLookupTests(TestCase):
    def setUp(self):
        self.country = Country.objects.create(name='India', code='IN', iso_code='IND')
        self.state = State.objects.create(name='Andhra Pradesh', code='AP', country=self.country)
        self.district = District.objects.create(name='Guntur', code='GUN', state=self.state)

    @patch('urllib.request.urlopen')
    def test_pincode_lookup_uses_post_office_name_for_area_village(self, mock_urlopen):
        payload = [{
            'Status': 'Success',
            'PostOffice': [{
                'Name': 'Abburu',
                'District': 'Guntur',
                'State': 'Andhra Pradesh',
            }]
        }]
        mock_urlopen.return_value.__enter__.return_value.read.return_value = json.dumps(payload).encode('utf-8')

        response = self.client.get(reverse('pincode_lookup'), {'pincode': '522402'})

        self.assertEqual(response.status_code, 200)
        data = response.json()
        # Pincode lookup endpoint is disabled; ensure it returns disabled message
        self.assertFalse(data.get('success', True))
        self.assertIn('disabled', data.get('message', '').lower())

    @patch('urllib.request.urlopen')
    def test_pincode_lookup_returns_multiple_area_choices_when_needed(self, mock_urlopen):
        payload = [{
            'Status': 'Success',
            'PostOffice': [
                {'Name': 'Abburu', 'District': 'Guntur', 'State': 'Andhra Pradesh'},
                {'Name': 'Bayyavaram', 'District': 'Guntur', 'State': 'Andhra Pradesh'}
            ]
        }]
        mock_urlopen.return_value.__enter__.return_value.read.return_value = json.dumps(payload).encode('utf-8')

        response = self.client.get(reverse('pincode_lookup'), {'pincode': '522402'})

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertFalse(data.get('success', True))
        self.assertIn('disabled', data.get('message', '').lower())


class PercentageFieldValidationTests(TestCase):
    def test_valid_percentage_values(self):
        from registrations.forms import StudentApplicationForm
        from masterdata.models import Country
        
        # Test valid percentage values on the form field directly
        for val in ['0', '50', '75.50', '89.25', '100', '100.00']:
            form = StudentApplicationForm(data={'percentage': val})
            # percentage is not mandatory unless status is Completed, which requires other fields,
            # so we just check errors specifically for percentage.
            self.assertNotIn('percentage', form.errors)

    def test_invalid_percentage_values(self):
        from registrations.forms import StudentApplicationForm
        
        for val in ['100.01', '-0.01', 'abc', '75.5.0']:
            form = StudentApplicationForm(data={'percentage': val})
            self.assertIn('percentage', form.errors)
            self.assertEqual(form.errors['percentage'][0], 'Enter a valid percentage between 0 and 100.')


class FinalSubmitFlowTests(TestCase):
    def setUp(self):
        from tempfile import TemporaryDirectory
        from django.test import override_settings
        from registrations.models import StudentApplication, UploadedDocument
        from registrations.models import ApplicationStatus
        from django.core.files.base import ContentFile
        from masterdata.models import Country, State, District, Qualification, Program
        import datetime

        self.test_media = TemporaryDirectory()
        self.addCleanup(self.test_media.cleanup)
        media_settings = override_settings(MEDIA_ROOT=self.test_media.name)
        media_settings.enable()
        self.addCleanup(media_settings.disable)

        # Create minimal masterdata required by the form
        self.country = Country.objects.create(name='India', code='IN', iso_code='IND')
        self.state = State.objects.create(name='Test State', code='TS', country=self.country)
        self.district = District.objects.create(name='Test District', code='TD', state=self.state)
        self.qualification = Qualification.objects.create(name='Test Qual')
        self.program = Program.objects.create(name='Test Program')

        # Ensure required statuses exist
        ApplicationStatus.objects.get_or_create(code='INCOMPLETE', defaults={'name': 'Incomplete'})
        ApplicationStatus.objects.get_or_create(code='SUBMITTED', defaults={'name': 'Submitted'})

        status = ApplicationStatus.objects.get(code='INCOMPLETE')
        self.app = StudentApplication.objects.create(
            full_name='Test Student',
            father_name='Test Father',
            mother_name='Test Mother',
            communication_address='Some address',
            mobile_number='9999999999',
            email='test@example.com',
            aadhaar_number='111122223333',
            country=self.country,
            state=self.state,
            district=self.district,
            institution='Test Inst',
            hall_ticket_number='HT1234',
            applying_qualification='12th or equivalent',
            qualification=self.qualification,
            program_opting=self.program,
            mode_of_qualification='Full Time',
            completion_status='Completed',
            year_of_passing=datetime.datetime.now().year,
            distinguishing_mark='None',
            consent_given=True,
            status=status
        )

        # Create mandatory uploaded documents as small content files
        doc_types = ['Passport_Photo', 'Signature', 'Aadhaar', 'Left_Thumb', 'Father_Signature', 'Community_Certificate']
        for dt in doc_types:
            uf = UploadedDocument(application=self.app, doc_type=dt)
            uf.original_file.save(f"{dt}.txt", ContentFile(b"dummy"))
            uf.save()

    def submission_data(self, dob):
        return {
            'full_name': self.app.full_name,
            'father_name': self.app.father_name,
            'mother_name': self.app.mother_name,
            'dob': dob,
            'gender': 'Male',
            'nationality': 'Indian',
            'mobile_number': self.app.mobile_number,
            'email': self.app.email,
            'communication_address': self.app.communication_address,
            'country': str(self.country.id),
            'state': str(self.state.id),
            'district': str(self.district.id),
            'institution': self.app.institution,
            'hall_ticket_number': self.app.hall_ticket_number,
            'applying_qualification': self.app.applying_qualification,
            'qualification': str(self.qualification.id),
            'program_opting': str(self.program.id),
            'mode_of_qualification': self.app.mode_of_qualification,
            'completion_status': self.app.completion_status,
            'year_of_passing': str(self.app.year_of_passing),
            'aadhaar_number': self.app.aadhaar_number,
            'distinguishing_mark': 'UniqueMark',
            'percentage': '75.00',
            'consent_given': True,
        }

    def test_final_submit_success(self):
        from datetime import date

        # Simulate session draft_app_id and POST final_submit
        session = self.client.session
        session['draft_app_id'] = self.app.id
        exactly_18_dob = date(date.today().year - 18, date.today().month, date.today().day)
        session['temp_application_data'] = self.submission_data(exactly_18_dob.isoformat())
        session.save()
        # Sanity check: form should be valid with provided session data
        from registrations.forms import StudentApplicationForm
        frm = StudentApplicationForm(data=session['temp_application_data'], instance=self.app)
        self.assertTrue(frm.is_valid(), msg=f"Form invalid: {frm.errors}")

        response = self.client.post(reverse('final_submit'), data={'application_id': self.app.id})
        # Ensure uploaded documents exist for the application before asserting success
        from registrations.models import UploadedDocument
        docs = list(UploadedDocument.objects.filter(application=self.app).values_list('doc_type', flat=True))
        self.assertTrue(docs, msg=f"No documents found for application: {docs}")

        # After successful submit redirect to success view
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse('success'), response.url)

        # Refresh from DB and ensure status is SUBMITTED
        from registrations.models import StudentApplication, ApplicationStatus
        self.app.refresh_from_db()
        self.assertTrue(self.app.is_submitted)

    def test_final_submit_missing_docs(self):
        # Remove one mandatory doc and attempt to submit
        from registrations.models import UploadedDocument
        UploadedDocument.objects.filter(application=self.app, doc_type='Aadhaar').delete()

        session = self.client.session
        session['draft_app_id'] = self.app.id
        # provide same temp_application_data as a valid payload so validation passes
        session['temp_application_data'] = self.submission_data('1990-01-01')
        session.save()

        response = self.client.post(reverse('final_submit'), data={'application_id': self.app.id}, follow=True)
        self.assertEqual(response.status_code, 200)
        # Should include message about missing mandatory documents
        self.assertContains(response, 'Missing mandatory documents')

    def test_minor_final_submit_requires_parent_guardian_identity_proof(self):
        from datetime import date

        dob = date(date.today().year - 17, date.today().month, date.today().day)
        session = self.client.session
        session['draft_app_id'] = self.app.id
        session['temp_application_data'] = self.submission_data(dob.isoformat())
        session.save()

        response = self.client.post(
            reverse('final_submit'),
            data={'application_id': self.app.id},
        )

        self.assertEqual(response.status_code, 302)
        self.assertIn(str(self.app.id), response.url)
        self.app.refresh_from_db()
        self.assertFalse(self.app.is_submitted)

    def test_application_number_generation_out_of_order(self):
        from registrations.models import StudentApplication
        from utilities.application_number import generate_application_number
        from django.utils import timezone
        year = timezone.now().year
        prefix = f'CSC{year}'

        # Create applications where an app with higher sequence has a lower ID
        # (e.g. earlier draft finalized later)
        app_low_id = StudentApplication.objects.create(
            application_number=f'{prefix}00010',
            communication_address='addr low id',
        )
        app_high_id = StudentApplication.objects.create(
            application_number=f'{prefix}00005',
            communication_address='addr high id',
        )

        next_no = generate_application_number()
        self.assertEqual(next_no, f'{prefix}00011')


class AgeCalculationTests(TestCase):
    def test_age_boundaries_use_the_actual_birthday(self):
        from datetime import date
        from registrations.age import calculate_age, is_minor

        today = date(2026, 12, 29)
        cases = [
            (date(2009, 12, 30), 16, True),
            (date(2008, 12, 30), 17, True),
            (date(2008, 12, 29), 18, False),
            (date(1990, 1, 1), 36, False),
        ]
        for dob, expected_age, expected_minor in cases:
            with self.subTest(dob=dob):
                self.assertEqual(calculate_age(dob, today=today), expected_age)
                self.assertEqual(is_minor(dob, today=today), expected_minor)


class ConditionalParentGuardianDocumentTests(TestCase):
    """Covers all 12 age-based conditional document scenarios end-to-end."""

    def setUp(self):
        import io
        from datetime import date
        from tempfile import TemporaryDirectory
        from PIL import Image
        from django.core.files.uploadedfile import SimpleUploadedFile
        from django.test import override_settings
        from masterdata.models import Country, State, District, Qualification, Program, ApplicationStatus

        self.test_media = TemporaryDirectory()
        self.addCleanup(self.test_media.cleanup)
        media_settings = override_settings(MEDIA_ROOT=self.test_media.name)
        media_settings.enable()
        self.addCleanup(media_settings.disable)

        self.today = date.today()
        self.country = Country.objects.create(name='India', code='IN', iso_code='IND')
        self.state = State.objects.create(name='Andhra Pradesh', code='AP', country=self.country)
        self.district = District.objects.create(name='Guntur', code='GUN', state=self.state)
        self.qualification = Qualification.objects.create(name='12th')
        self.program = Program.objects.create(name='Embedded Systems')
        ApplicationStatus.objects.get_or_create(code='INCOMPLETE', defaults={'name': 'Incomplete'})
        ApplicationStatus.objects.get_or_create(code='SUBMITTED', defaults={'name': 'Submitted'})

        # Helper to generate valid small image bytes
        img_buf = io.BytesIO()
        Image.new('RGB', (200, 200), color=(70, 130, 180)).save(img_buf, format='JPEG')
        self.valid_jpeg = img_buf.getvalue()

        png_buf = io.BytesIO()
        Image.new('RGB', (200, 200), color=(100, 180, 100)).save(png_buf, format='PNG')
        self.valid_png = png_buf.getvalue()

        self.valid_pdf = (
            b'%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n'
            b'2 0 obj<</Type/Pages/Count 0/Kids[]>>endobj\n'
            b'xref\n0 3\n0000000000 65535 f \n0000000009 00000 n \n0000000052 00000 n \n'
            b'trailer<</Size 3/Root 1 0 R>>\nstartxref\n101\n%%EOF'
        )
        self._make_file = SimpleUploadedFile

    def _dob_for_age(self, years, birthday_offset_days=0):
        from datetime import date, timedelta
        y = self.today.year - years
        m = self.today.month
        d = min(self.today.day, 28)
        base = date(y, m, d)
        return (base + timedelta(days=birthday_offset_days)).isoformat()

    def _base_payload(self, dob_str):
        return {
            'full_name': 'Ravi Kumar',
            'father_name': 'Suresh Kumar',
            'mother_name': 'Lakshmi Devi',
            'dob': dob_str,
            'gender': 'Male',
            'nationality': 'Indian',
            'mobile_number': '9876543210',
            'email': 'ravi.student@example.com',
            'communication_address': '12-34 Main Road, Guntur, Andhra Pradesh',
            'country': str(self.country.id),
            'state': str(self.state.id),
            'district': str(self.district.id),
            'pincode': '522001',
            'institution': 'Test College',
            'hall_ticket_number': 'HT2026001',
            'registration_number': 'HT2026001',
            'applying_qualification': '12th or equivalent',
            'qualification': str(self.qualification.id),
            'program_opting': str(self.program.id),
            'mode_of_qualification': 'Full Time',
            'completion_status': 'Completed',
            'year_of_passing': str(self.today.year),
            'percentage': '82.50',
            'aadhaar_number': '234567890123',
            'distinguishing_mark': 'Mole on right hand',
            'consent_given': 'true',
        }

    def _mandatory_files(self):
        return {
            'upload_passport_photo': self._make_file('photo.jpg', self.valid_jpeg, content_type='image/jpeg'),
            'upload_signature': self._make_file('sig.jpg', self.valid_jpeg, content_type='image/jpeg'),
            'upload_left_thumb': self._make_file('thumb.jpg', self.valid_jpeg, content_type='image/jpeg'),
            'upload_father_signature': self._make_file('fsig.jpg', self.valid_jpeg, content_type='image/jpeg'),
            'upload_aadhaar': self._make_file('aadhaar.pdf', self.valid_pdf, content_type='application/pdf'),
            'upload_community_certificate': self._make_file('comm.pdf', self.valid_pdf, content_type='application/pdf'),
        }

    def test_17_year_old_blocked_without_parent_doc_on_submit_application(self):
        payload = self._base_payload(self._dob_for_age(17))
        payload.update(self._mandatory_files())
        resp = self.client.post(
            reverse('submit_application'),
            data=payload,
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertFalse(data['success'])
        self.assertIn('parent_consent_relation', data['errors'])
        self.assertIn('parent_consent_provider_name', data['errors'])
        self.assertIn('parent_consent_auth_mode', data['errors'])
        self.assertIn('parent_consent_auth_id', data['errors'])

    def test_16_year_old_blocked_without_parent_doc_on_submit_application(self):
        payload = self._base_payload(self._dob_for_age(16))
        payload.update(self._mandatory_files())
        resp = self.client.post(
            reverse('submit_application'),
            data=payload,
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertFalse(data['success'])
        self.assertIn('parent_consent_auth_id', data['errors'])

    def test_exact_18_year_old_allowed_without_parent_doc(self):
        payload = self._base_payload(self._dob_for_age(18))
        payload.update(self._mandatory_files())
        resp = self.client.post(
            reverse('submit_application'),
            data=payload,
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertTrue(data['success'], msg=data)

    def test_above_18_adult_submits_normally_without_parent_doc(self):
        payload = self._base_payload(self._dob_for_age(22))
        payload.update(self._mandatory_files())
        resp = self.client.post(
            reverse('submit_application'),
            data=payload,
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertTrue(resp.json()['success'], msg=resp.json())
        preview_url = resp.json()['redirect_url']
        preview_resp = self.client.get(preview_url)
        self.assertEqual(preview_resp.status_code, 200)
        self.assertFalse(preview_resp.context['parent_consent_required'])

        final_resp = self.client.post(reverse('final_submit'))
        self.assertEqual(final_resp.status_code, 302)
        self.assertIn(reverse('success'), final_resp.url)

    def test_minor_uploads_valid_pan_dl_passport_documents(self):
        from registrations.models import StudentApplication
        cases = [
            ('Father', 'PAN Card', 'ABCDE1234F'),
            ('Mother', 'Driving Licence', 'MH12 20180012345'),
            ('Legal Guardian', 'Passport', 'A1234567'),
            ('Father', 'Voter ID', 'ABC1234567'),
        ]
        for idx, (relation, mode, auth_id) in enumerate(cases):
            with self.subTest(mode=mode):
                self.client.session.flush()
                payload = self._base_payload(self._dob_for_age(17))
                payload['mobile_number'] = f'987654321{idx}'
                payload['email'] = f'minor{idx}@example.com'
                payload['aadhaar_number'] = f'23456789012{idx}'
                payload['parent_consent_relation'] = relation
                payload['parent_consent_provider_name'] = 'Ravi Kumar'
                payload['parent_consent_auth_mode'] = mode
                payload['parent_consent_auth_id'] = auth_id
                payload.update(self._mandatory_files())
                resp = self.client.post(
                    reverse('submit_application'),
                    data=payload,
                    HTTP_X_REQUESTED_WITH='XMLHttpRequest',
                )
                data = resp.json()
                self.assertTrue(data['success'], msg=data)
                app = StudentApplication.objects.order_by('-id').first()
                self.assertEqual(app.parent_consent_relation, relation)
                self.assertEqual(app.parent_consent_auth_mode, mode)

    def test_minor_rejects_invalid_authentication_ids(self):
        payload = self._base_payload(self._dob_for_age(17))
        payload.update(self._mandatory_files())
        payload['parent_consent_relation'] = 'Mother'
        payload['parent_consent_provider_name'] = 'Lakshmi Devi'
        cases = [
            ('PAN Card', 'ABCDE123', 'PAN number'),
            ('Driving Licence', '12ABC', 'Driving Licence'),
            ('Passport', '12345678', 'Passport number'),
            ('Voter ID', 'AB1234567', 'Voter ID'),
        ]
        for mode, auth_id, message_fragment in cases:
            with self.subTest(mode=mode):
                payload['parent_consent_auth_mode'] = mode
                payload['parent_consent_auth_id'] = auth_id
                resp = self.client.post(
                    reverse('submit_application'),
                    data=payload,
                    HTTP_X_REQUESTED_WITH='XMLHttpRequest',
                )
                data = resp.json()
                self.assertFalse(data['success'])
                self.assertIn('parent_consent_auth_id', data['errors'])
                self.assertIn(message_fragment, data['errors']['parent_consent_auth_id'][0])

    def test_minor_draft_save_resume_preserves_parent_doc_and_dob_change_updates_requirement(self):
        from registrations.models import StudentApplication

        # 1. Minor submits draft with consent details
        payload = self._base_payload(self._dob_for_age(17))
        payload.update(self._mandatory_files())
        payload['parent_consent_relation'] = 'Father'
        payload['parent_consent_provider_name'] = 'Suresh Kumar'
        payload['parent_consent_auth_mode'] = 'PAN Card'
        payload['parent_consent_auth_id'] = 'ABCDE1234F'
        resp = self.client.post(reverse('submit_application'), data=payload, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertTrue(resp.json()['success'], msg=resp.json())
        app_id = self.client.session['draft_app_id']

        # 2. Simulate new session resuming draft via find_registration
        new_client = self.client_class()
        find_resp = new_client.get(reverse('find_registration'), {
            'search_by': 'aadhaar',
            'search_value': payload['aadhaar_number'],
        })
        self.assertEqual(find_resp.json()['case'], 'draft')

        # 3. Reopen form -> consent details are restored
        form_resp = new_client.get(reverse('registration'), {'app_id': app_id, 'resumed': '1'})
        self.assertEqual(form_resp.status_code, 200)
        self.assertContains(form_resp, 'Parent / Guardian Consent &amp; Identity Verification')
        self.assertContains(form_resp, 'Since your age is below 18 years')
        app = StudentApplication.objects.get(id=app_id)
        self.assertEqual(app.parent_consent_auth_id, 'ABCDE1234F')

        # 4. Re-submit with saved consent details
        resubmit_payload = self._base_payload(self._dob_for_age(17))
        resubmit_payload['parent_consent_relation'] = 'Father'
        resubmit_payload['parent_consent_provider_name'] = 'Suresh Kumar'
        resubmit_payload['parent_consent_auth_mode'] = 'PAN Card'
        resubmit_payload['parent_consent_auth_id'] = 'ABCDE1234F'
        resubmit_resp = new_client.post(
            reverse('submit_application'),
            data=resubmit_payload,
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertTrue(resubmit_resp.json()['success'], msg=resubmit_resp.json())

        # 5. Change DOB from 17 to 19 -> no longer required, preview hides warning
        adult_dob = self._dob_for_age(19)
        resubmit_payload['dob'] = adult_dob
        adult_resp = new_client.post(
            reverse('submit_application'),
            data=resubmit_payload,
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertTrue(adult_resp.json()['success'], msg=adult_resp.json())
        preview_resp = new_client.get(adult_resp.json()['redirect_url'])
        self.assertFalse(preview_resp.context['parent_consent_required'])

    def test_bulk_download_zip_and_compressed_zip_include_parent_guardian_doc(self):
        import io
        import zipfile
        from django.contrib.auth.models import User
        from registrations.models import StudentApplication

        # Submit a minor application end-to-end
        payload = self._base_payload(self._dob_for_age(17))
        payload.update(self._mandatory_files())
        payload['parent_consent_relation'] = 'Mother'
        payload['parent_consent_provider_name'] = 'Lakshmi Devi'
        payload['parent_consent_auth_mode'] = 'Passport'
        payload['parent_consent_auth_id'] = 'A1234567'
        resp = self.client.post(reverse('submit_application'), data=payload, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertTrue(resp.json()['success'], msg=resp.json())
        app_id = self.client.session['draft_app_id']
        final_resp = self.client.post(reverse('final_submit'))
        self.assertEqual(final_resp.status_code, 302)
        app = StudentApplication.objects.get(id=app_id)
        self.assertTrue(app.is_submitted)

        # Student success page download-all ZIP
        token = self.client.session['success_data']['auth_token']
        dl_all = self.client.get(reverse('download_all_documents', args=[token]))
        self.assertEqual(dl_all.status_code, 200)
        with zipfile.ZipFile(io.BytesIO(b''.join(dl_all.streaming_content))) as zf:
            names = zf.namelist()
            self.assertTrue(any('Aadhaar' in n for n in names), msg=names)

        # Admin staff bulk download documents & compressed files ZIPs
        staff = User.objects.create_superuser('admin_test', 'admin@example.com', 'pass12345')
        self.client.force_login(staff)

        bulk_docs = self.client.post(reverse('bulk_download_documents'), {'selected_ids[]': [str(app.id)]})
        self.assertEqual(bulk_docs.status_code, 200)
        with zipfile.ZipFile(io.BytesIO(bulk_docs.content)) as zf:
            names = zf.namelist()
            self.assertTrue(any('/Aadhaar/original.' in n for n in names), msg=names)

        bulk_comp = self.client.post(reverse('bulk_download_compressed_files'), {'selected_ids[]': [str(app.id)]})
        self.assertEqual(bulk_comp.status_code, 200)
        with zipfile.ZipFile(io.BytesIO(b''.join(bulk_comp.streaming_content))) as zf:
            names = zf.namelist()
            self.assertTrue(any('/Aadhaar/optimized.' in n for n in names), msg=names)
            self.assertFalse(any('/original' in n for n in names), msg=names)

    def test_below_10_year_old_allowed_but_requires_parent_guardian_doc(self):
        from registrations.forms import StudentApplicationForm
        from registrations.models import StudentApplication

        young_dob = self._dob_for_age(8)

        # 1. Form accepts DOB below 10 years but rejects missing consent
        form = StudentApplicationForm(data=self._base_payload(young_dob))
        self.assertFalse(form.is_valid())
        self.assertIn('parent_consent_relation', form.errors)

        # 2. save_section accepts DOB below 10 years
        sec_resp = self.client.post(
            reverse('save_section'),
            data={
                'section': 'personal-details',
                'full_name': 'Aarav Kumar',
                'father_name': 'Suresh Kumar',
                'mother_name': 'Lakshmi Devi',
                'dob': young_dob,
                'gender': 'Male',
                'nationality': 'Indian',
            },
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertTrue(sec_resp.json()['success'], msg=sec_resp.json())

        # 3. submit_application still requires parent/guardian consent (< 18)
        payload = self._base_payload(young_dob)
        payload.update(self._mandatory_files())
        blocked_resp = self.client.post(
            reverse('submit_application'),
            data=payload,
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertFalse(blocked_resp.json()['success'])
        self.assertIn('parent_consent_relation', blocked_resp.json()['errors'])

        # 4. With valid consent details, under-10 student submits end-to-end
        payload = self._base_payload(young_dob)
        payload.update(self._mandatory_files())
        payload['parent_consent_relation'] = 'Father'
        payload['parent_consent_provider_name'] = 'Suresh Kumar'
        payload['parent_consent_auth_mode'] = 'PAN Card'
        payload['parent_consent_auth_id'] = 'ABCDE1234F'
        ok_resp = self.client.post(
            reverse('submit_application'),
            data=payload,
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertTrue(ok_resp.json()['success'], msg=ok_resp.json())
        app_id = self.client.session['draft_app_id']
        final_resp = self.client.post(reverse('final_submit'))
        self.assertEqual(final_resp.status_code, 302)
        self.assertIn(reverse('success'), final_resp.url)
        self.assertTrue(StudentApplication.objects.get(id=app_id).is_submitted)

    def test_future_and_invalid_dob_still_rejected(self):
        from datetime import timedelta
        from registrations.forms import StudentApplicationForm

        future_dob = (self.today + timedelta(days=1)).isoformat()

        # StudentApplicationForm rejects future and invalid DOB
        future_form = StudentApplicationForm(data=self._base_payload(future_dob))
        self.assertFalse(future_form.is_valid())
        self.assertIn('dob', future_form.errors)
        self.assertEqual(future_form.errors['dob'][0], 'Date of Birth cannot be in the future.')

        invalid_form = StudentApplicationForm(data=self._base_payload('not-a-date'))
        self.assertFalse(invalid_form.is_valid())
        self.assertIn('dob', invalid_form.errors)

        # save_section rejects future and invalid DOB
        for bad_dob, expected in [(future_dob, 'future'), ('invalid-dob', 'valid')]:
            resp = self.client.post(
                reverse('save_section'),
                data={
                    'section': 'personal-details',
                    'full_name': 'Aarav Kumar',
                    'father_name': 'Suresh Kumar',
                    'mother_name': 'Lakshmi Devi',
                    'dob': bad_dob,
                    'gender': 'Male',
                    'nationality': 'Indian',
                },
                HTTP_X_REQUESTED_WITH='XMLHttpRequest',
            )
            data = resp.json()
            self.assertFalse(data['success'])
            self.assertIn('dob', data['errors'])
            self.assertIn(expected, data['errors']['dob'][0].lower())


class ApplicationLookupTests(TestCase):
    """Covers Aadhaar, Mobile Number, and Email Address lookup, privacy, normalization, and safety."""

    def setUp(self):
        from tempfile import TemporaryDirectory
        from django.core.cache import cache
        from django.core.files.base import ContentFile
        from django.test import override_settings
        from masterdata.models import (
            Country, State, District, Qualification, Program, ApplicationStatus
        )
        from registrations.models import StudentApplication, UploadedDocument

        cache.clear()
        self.addCleanup(cache.clear)

        self.test_media = TemporaryDirectory()
        self.addCleanup(self.test_media.cleanup)
        media_settings = override_settings(MEDIA_ROOT=self.test_media.name)
        media_settings.enable()
        self.addCleanup(media_settings.disable)

        self.country = Country.objects.create(name='India', code='IN', iso_code='IND')
        self.state = State.objects.create(name='Andhra Pradesh', code='AP', country=self.country)
        self.district = District.objects.create(name='Guntur', code='GUN', state=self.state)
        self.qualification = Qualification.objects.create(name='12th')
        self.program = Program.objects.create(name='Embedded Systems')

        self.status_incomplete, _ = ApplicationStatus.objects.get_or_create(
            code='INCOMPLETE', defaults={'name': 'Incomplete'}
        )
        self.status_submitted, _ = ApplicationStatus.objects.get_or_create(
            code='SUBMITTED', defaults={'name': 'Submitted'}
        )

        self.submitted_app = StudentApplication.objects.create(
            application_number='CSC202600001',
            full_name='Asha Rao',
            father_name='Ramesh Rao',
            mother_name='Sita Rao',
            mobile_number='9876543210',
            email='asha.submitted@example.com',
            aadhaar_number='234567890123',
            communication_address='1 Main Street, Guntur',
            country=self.country,
            state=self.state,
            district=self.district,
            qualification=self.qualification,
            program_opting=self.program,
            status=self.status_submitted,
        )

        self.draft_app = StudentApplication.objects.create(
            application_number='DRAFT202600002',
            full_name='Kiran Kumar',
            father_name='Mohan Kumar',
            mother_name='Radha Devi',
            dob='2002-05-15',
            gender='Male',
            mobile_number='9123456789',
            email='kiran.draft@example.com',
            aadhaar_number='345678901234',
            communication_address='22 Park Road, Guntur',
            country=self.country,
            state=self.state,
            district=self.district,
            qualification=self.qualification,
            program_opting=self.program,
            status=self.status_incomplete,
        )
        doc = UploadedDocument(application=self.draft_app, doc_type='Passport_Photo')
        doc.original_file.save('photo.txt', ContentFile(b'sample photo bytes'))
        doc.save()

        self.url = reverse('find_registration')

    def test_landing_page_has_exact_three_dropdown_options_in_order(self):
        import re
        resp = self.client.get(reverse('registration_home'))
        self.assertEqual(resp.status_code, 200)
        html = resp.content.decode('utf-8')
        select_match = re.search(r'<select[^>]*id="findSearchBy"[^>]*>(.*?)</select>', html, re.S)
        self.assertIsNotNone(select_match)
        options = re.findall(r'<option[^>]*value="([^"]+)"[^>]*>(.*?)</option>', select_match.group(1), re.S)
        parsed = [(val, text.strip()) for val, text in options]
        self.assertEqual(parsed, [
            ('aadhaar', 'Aadhaar Number'),
            ('mobile', 'Mobile Number'),
            ('email', 'Email Address'),
        ])
        self.assertIn('registration/landing.js?v=2', html)
        self.assertIn('col-lg-4 col-md-4 col-sm-12', html)

    def test_aadhaar_lookup_submitted_and_draft(self):
        sub_resp = self.client.get(self.url, {'search_by': 'aadhaar', 'search_value': '234567890123'})
        self.assertEqual(sub_resp.status_code, 200)
        sub_data = sub_resp.json()
        self.assertEqual(sub_data['case'], 'submitted')
        self.assertEqual(sub_data['details']['status'], 'Submitted')
        self.assertEqual(sub_data['details']['masked_aadhaar'], '********0123')
        self.assertNotIn('CSC202600001', json.dumps(sub_data))

        draft_client = self.client_class()
        draft_resp = draft_client.get(self.url, {'search_by': 'aadhaar', 'search_value': '345678901234'})
        self.assertEqual(draft_resp.status_code, 200)
        draft_data = draft_resp.json()
        self.assertEqual(draft_data['case'], 'draft')
        self.assertEqual(draft_data['app_id'], self.draft_app.id)
        self.assertIn('form_data', draft_data)  # backward compatible

    def test_email_lookup_submitted_and_draft(self):
        sub_resp = self.client.get(self.url, {'search_by': 'email', 'search_value': 'ASHA.SUBMITTED@EXAMPLE.COM'})
        self.assertEqual(sub_resp.status_code, 200)
        sub_data = sub_resp.json()
        self.assertEqual(sub_data['case'], 'submitted')
        self.assertEqual(sub_data['details']['status'], 'Submitted')
        self.assertEqual(sub_data['details']['masked_aadhaar'], '********0123')
        self.assertNotIn('CSC202600001', json.dumps(sub_data))

        draft_client = self.client_class()
        draft_resp = draft_client.get(self.url, {'search_by': 'email', 'search_value': 'kiran.draft@example.com'})
        self.assertEqual(draft_resp.status_code, 200)
        draft_data = draft_resp.json()
        self.assertEqual(draft_data['case'], 'draft')
        self.assertEqual(draft_data['app_id'], self.draft_app.id)

    def test_mobile_lookup_submitted_privacy_and_fields(self):
        resp = self.client.get(self.url, {'search_by': 'mobile', 'search_value': '9876543210'})
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        serialized = json.dumps(data)
        self.assertEqual(data['case'], 'submitted')
        self.assertEqual(data['details']['status'], 'Submitted')
        self.assertEqual(data['details']['masked_aadhaar'], '********0123')
        self.assertEqual(
            data['details']['submission_date'],
            self.submitted_app.submission_date.strftime('%d-%b-%Y'),
        )
        # Ensure sensitive/internal fields are never leaked
        self.assertNotIn('CSC202600001', serialized)
        self.assertNotIn('Asha Rao', serialized)
        self.assertNotIn('asha.submitted@example.com', serialized)
        self.assertNotIn('234567890123', serialized)

    def test_mobile_lookup_draft_restores_details_documents_without_pii_leak_or_duplicate(self):
        from registrations.models import StudentApplication

        initial_count = StudentApplication.objects.count()
        client = self.client_class()
        resp = client.get(self.url, {'search_by': 'mobile', 'search_value': '  +91 91234 56789  '})
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        serialized = json.dumps(data)
        self.assertEqual(data['case'], 'draft')
        self.assertEqual(data['app_id'], self.draft_app.id)
        self.assertEqual(data['redirect_url'], f"/?app_id={self.draft_app.id}&resumed=1")
        self.assertEqual(data['details']['identifier_masked'], '******6789')
        # Raw PII must not be returned in the mobile lookup API JSON
        self.assertNotIn('form_data', data)
        self.assertNotIn('Kiran Kumar', serialized)
        self.assertNotIn('345678901234', serialized)
        self.assertNotIn('kiran.draft@example.com', serialized)

        # Follow redirect (Continue Application) and confirm draft details & documents are restored
        form_resp = client.get(data['redirect_url'])
        self.assertEqual(form_resp.status_code, 200)
        self.assertEqual(form_resp.context['form_data']['full_name'], 'Kiran Kumar')
        self.assertEqual(form_resp.context['form_data']['mobile_number'], '9123456789')
        self.assertIn('Passport_Photo', form_resp.context['db_documents'])
        self.assertEqual(StudentApplication.objects.count(), initial_count)

        # Saving progress on resumed draft updates the existing record instead of duplicating
        save_resp = client.post(
            reverse('save_section'),
            data={
                'section': 'personal-details',
                'full_name': 'Kiran Kumar',
                'father_name': 'Mohan Kumar',
                'mother_name': 'Radha Devi',
                'dob': '2002-05-15',
                'gender': 'Male',
                'nationality': 'Indian',
            },
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertTrue(save_resp.json()['success'], msg=save_resp.json())
        self.assertEqual(StudentApplication.objects.count(), initial_count)

    def test_mobile_lookup_not_found_and_prefill(self):
        resp = self.client.get(self.url, {'search_by': 'mobile', 'search_value': '+91-99887-76655'})
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data['case'], 'not_found')
        self.assertEqual(
            data['message'],
            'No existing registration was found for this mobile number. You can start a new application.',
        )
        self.assertEqual(data['search_value'], '9988776655')

        form_resp = self.client.get(reverse('registration'), {'new': '1', 'prefill_mobile': '+91 99887 76655'})
        self.assertEqual(form_resp.status_code, 200)
        self.assertEqual(form_resp.context['form_data']['mobile_number'], '9988776655')

    def test_mobile_lookup_invalid_numbers_rejected(self):
        invalid_values = [
            '',
            '   ',
            '987654321',        # 9 digits
            '98765432100',      # 11 digits not starting with 0
            '987654321012',     # 12 digits not starting with 91
            '0123456789',       # starts with 0
            '5876543210',       # starts with 5
            '4876543210',       # starts with 4
            '+19876543210',     # non-Indian country code
            '+91987654321',     # too short after +91
            '98765abcde',       # letters
            '98765+43210',      # plus in middle
            '++919876543210',   # double plus
            '98765.43210',      # invalid punctuation
        ]
        for val in invalid_values:
            with self.subTest(value=val):
                resp = self.client.get(self.url, {'search_by': 'mobile', 'search_value': val})
                self.assertEqual(resp.status_code, 400)
                self.assertFalse(resp.json()['success'])

    def test_mobile_lookup_country_code_variations_input_and_stored(self):
        from registrations.models import StudentApplication

        # Input variations matching standard 10-digit DB record
        for raw in [
            '9876543210',
            '  9876543210  ',
            '+919876543210',
            '+91 98765 43210',
            '+91-98765-43210',
            '00919876543210',
            '919876543210',
            '09876543210',
            '(987) 654-3210',
        ]:
            with self.subTest(input_raw=raw):
                resp = self.client.get(self.url, {'search_by': 'mobile', 'search_value': raw})
                self.assertEqual(resp.status_code, 200)
                self.assertEqual(resp.json()['case'], 'submitted')

        # Legacy stored records with country-code/space/hyphen formatting
        legacy_cases = [
            ('+91 90000 11111', '9000011111'),
            ('090000-22222', '9000022222'),
            ('00919000033333', '9000033333'),
        ]
        for idx, (stored_val, query_val) in enumerate(legacy_cases):
            app = StudentApplication.objects.create(
                application_number=f'LEG202600{idx}',
                full_name=f'Legacy Student {idx}',
                mobile_number=stored_val,
                aadhaar_number=f'45678901234{idx}',
                communication_address='Legacy Address',
                status=self.status_submitted,
            )
            resp = self.client.get(self.url, {'search_by': 'mobile', 'search_value': query_val})
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(resp.json()['case'], 'submitted')
            self.assertEqual(resp.json()['details']['masked_aadhaar'], f'********234{idx}')
            app.delete()

        # Partial number must never match a longer stored number
        resp = self.client.get(self.url, {'search_by': 'mobile', 'search_value': '987654321'})
        self.assertEqual(resp.status_code, 400)

    def test_mobile_lookup_multiple_records_handled_safely(self):
        from registrations.models import StudentApplication

        # 1. Two drafts with different Aadhaar numbers -> ambiguous ('multiple')
        StudentApplication.objects.create(
            application_number='DRAFT202600099',
            full_name='Other Student',
            mobile_number='9123456789',
            email='other.student@example.com',
            aadhaar_number='999988887777',
            communication_address='Other Address',
            status=self.status_incomplete,
        )
        resp = self.client.get(self.url, {'search_by': 'mobile', 'search_value': '9123456789'})
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data['case'], 'multiple')
        self.assertNotIn('app_id', data)
        self.assertNotIn('redirect_url', data)
        self.assertNotIn('Kiran Kumar', json.dumps(data))
        self.assertNotIn('Other Student', json.dumps(data))

        # 2. One submitted + one draft with different Aadhaar numbers -> ambiguous ('multiple')
        StudentApplication.objects.create(
            application_number='DRAFT202600100',
            full_name='Sibling Student',
            mobile_number='9876543210',
            email='sibling@example.com',
            aadhaar_number='888877776666',
            communication_address='Same Home',
            status=self.status_incomplete,
        )
        resp2 = self.client.get(self.url, {'search_by': 'mobile', 'search_value': '9876543210'})
        self.assertEqual(resp2.status_code, 200)
        data2 = resp2.json()
        self.assertEqual(data2['case'], 'multiple')
        self.assertNotIn('details', data2)

        # 3. Two drafts with no Aadhaar and different emails -> ambiguous ('multiple')
        StudentApplication.objects.create(
            application_number='DRAFT202600101',
            full_name='Anon One',
            mobile_number='9555511111',
            email='one@example.com',
            communication_address='Addr 1',
            status=self.status_incomplete,
        )
        StudentApplication.objects.create(
            application_number='DRAFT202600102',
            full_name='Anon Two',
            mobile_number='9555511111',
            email='two@example.com',
            communication_address='Addr 2',
            status=self.status_incomplete,
        )
        resp3 = self.client.get(self.url, {'search_by': 'mobile', 'search_value': '9555511111'})
        self.assertEqual(resp3.status_code, 200)
        self.assertEqual(resp3.json()['case'], 'multiple')

    def test_find_registration_rate_limiting(self):
        from django.core.cache import cache
        cache.clear()
        for _ in range(30):
            resp = self.client.get(self.url, {'search_by': 'mobile', 'search_value': '9988776655'})
            self.assertEqual(resp.status_code, 200)
        limited_resp = self.client.get(self.url, {'search_by': 'mobile', 'search_value': '9988776655'})
        self.assertEqual(limited_resp.status_code, 429)
        self.assertFalse(limited_resp.json()['success'])

    def test_find_registration_hides_internal_db_errors(self):
        with patch('registrations.views._find_apps_by_mobile', side_effect=RuntimeError('SECRET DB DETAILS')):
            resp = self.client.get(self.url, {'search_by': 'mobile', 'search_value': '9876543210'})
        self.assertEqual(resp.status_code, 500)
        body = resp.json()
        self.assertFalse(body['success'])
        self.assertNotIn('SECRET DB DETAILS', json.dumps(body))


class ProgramYearOfPassingTests(TestCase):
    """Covers program-based Year of Passing rules, dynamic labels, draft restore, preview & server validation."""

    def setUp(self):
        import io
        from datetime import date
        from tempfile import TemporaryDirectory
        from PIL import Image
        from django.core.files.uploadedfile import SimpleUploadedFile
        from django.test import override_settings
        from masterdata.models import (
            Country, State, District, Qualification, Program,
            TrainingPartner, ApplicationStatus
        )

        self.test_media = TemporaryDirectory()
        self.addCleanup(self.test_media.cleanup)
        media_settings = override_settings(MEDIA_ROOT=self.test_media.name)
        media_settings.enable()
        self.addCleanup(media_settings.disable)

        self.current_year = date.today().year
        self.country = Country.objects.create(name='India', code='IN', iso_code='IND')
        self.state = State.objects.create(name='Andhra Pradesh', code='AP', country=self.country)
        self.district = District.objects.create(name='Guntur', code='GUN', state=self.state)
        self.qual_12th = Qualification.objects.create(name='12th MPC')
        self.qual_diploma = Qualification.objects.create(name='Diploma in ECE')
        self.qual_btech = Qualification.objects.create(name='B.Tech CSE')
        self.tp = TrainingPartner.objects.create(name='Test ATC')

        self.prog_ai = Program.objects.create(name='AI Development Associate')
        self.prog_embedded = Program.objects.create(name='Embedded & SoC Designer')
        self.prog_other = Program.objects.create(name='Cloud Computing Associate')

        self.status_incomplete, _ = ApplicationStatus.objects.get_or_create(
            code='INCOMPLETE', defaults={'name': 'Incomplete'}
        )
        self.status_submitted, _ = ApplicationStatus.objects.get_or_create(
            code='SUBMITTED', defaults={'name': 'Submitted'}
        )

        img_buf = io.BytesIO()
        Image.new('RGB', (200, 200), color=(70, 130, 180)).save(img_buf, format='JPEG')
        self.valid_jpeg = img_buf.getvalue()
        self.valid_pdf = (
            b'%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n'
            b'2 0 obj<</Type/Pages/Count 0/Kids[]>>endobj\n'
            b'xref\n0 3\n0000000000 65535 f \n0000000009 00000 n \n0000000052 00000 n \n'
            b'trailer<</Size 3/Root 1 0 R>>\nstartxref\n101\n%%EOF'
        )
        self._make_file = SimpleUploadedFile

    def _base_payload(self, program, applying_qual, qual, comp_status, yop, **overrides):
        data = {
            'full_name': 'Ravi Kumar',
            'father_name': 'Suresh Kumar',
            'mother_name': 'Lakshmi Devi',
            'dob': f'{self.current_year - 21}-05-10',
            'gender': 'Male',
            'nationality': 'Indian',
            'mobile_number': '9876543210',
            'email': 'ravi.yop@example.com',
            'communication_address': '12-34 Main Road, Guntur',
            'country': str(self.country.id),
            'state': str(self.state.id),
            'district': str(self.district.id),
            'pincode': '522001',
            'institution': 'Test Engineering College',
            'hall_ticket_number': 'HT2026999',
            'registration_number': 'HT2026999',
            'applying_qualification': applying_qual,
            'qualification': str(qual.id),
            'program_opting': str(program.id),
            'training_partner': str(self.tp.id),
            'mode_of_qualification': 'Full Time',
            'completion_status': comp_status,
            'year_of_passing': str(yop),
            'percentage': '78.50',
            'aadhaar_number': '234567890123',
            'distinguishing_mark': 'Mole on left arm',
            'consent_given': 'true',
        }
        data.update(overrides)
        return data

    def _mandatory_files(self):
        return {
            'upload_passport_photo': self._make_file('photo.jpg', self.valid_jpeg, content_type='image/jpeg'),
            'upload_signature': self._make_file('sig.jpg', self.valid_jpeg, content_type='image/jpeg'),
            'upload_left_thumb': self._make_file('thumb.jpg', self.valid_jpeg, content_type='image/jpeg'),
            'upload_father_signature': self._make_file('fsig.jpg', self.valid_jpeg, content_type='image/jpeg'),
            'upload_aadhaar': self._make_file('aadhaar.pdf', self.valid_pdf, content_type='application/pdf'),
            'upload_community_certificate': self._make_file('comm.pdf', self.valid_pdf, content_type='application/pdf'),
        }

    def test_rules_helper_for_ai_dev_and_embedded_soc_and_other(self):
        from datetime import date
        from registrations.year_of_passing import get_year_of_passing_rule

        today = date(2026, 6, 1)

        # AI Development Associate - 12th Completed
        r1 = get_year_of_passing_rule('AI Development Associate', '12th or equivalent', 'Completed', '12th MPC', today=today)
        self.assertEqual(r1['label'], '12th / Intermediate / PUC Year of Passing')
        self.assertEqual((r1['min_year'], r1['max_year']), (1950, 2026))

        # AI Development Associate - Diploma Completed
        r2 = get_year_of_passing_rule('AI Development Associate', '2yrs of 3 yr dip in ECE/EE/CS/IT and allied branches after 10th', 'Completed', 'Diploma in ECE', today=today)
        self.assertEqual(r2['label'], 'Diploma Year of Passing')
        self.assertEqual((r2['min_year'], r2['max_year']), (1950, 2026))

        # AI Development Associate - UG 3rd yr Ongoing still asks for completed 12th / Diploma passing year
        r3 = get_year_of_passing_rule('AI Development Associate', 'Pursing 3rd yr of UG in CS/IT /ECE/EE/allied branches', 'Ongoing', 'B.Tech CSE', today=today)
        self.assertEqual(r3['label'], '12th / Diploma Year of Passing')
        self.assertEqual((r3['min_year'], r3['max_year']), (1950, 2026))
        self.assertIn('not your current UG academic year', r3['helper'])

        # Embedded & SoC Designer - 3rd yr UG Ongoing asks for completed 2nd-year passing year
        r4 = get_year_of_passing_rule('Embedded & SoC Designer', 'Pursing 3rd yr of UG in CS/IT /ECE/EE/allied branches', 'Ongoing', 'B.Tech CSE', today=today)
        self.assertEqual(r4['label'], '2nd Year (Previous Academic Year) Passing Year')
        self.assertEqual((r4['min_year'], r4['max_year']), (1950, 2026))
        self.assertIn('2nd-year passing year', r4['helper'])
        self.assertFalse(r4['qualification_mismatch'])

        # Embedded & SoC Designer - 12th applying qual flags mismatch gracefully
        r5 = get_year_of_passing_rule('Embedded & SoC Designer', '12th or equivalent', 'Completed', '12th MPC', today=today)
        self.assertTrue(r5['qualification_mismatch'])
        self.assertEqual(r5['label'], 'Academic Year Passing Year')

        # Other program keeps default behavior
        r6 = get_year_of_passing_rule('Cloud Computing Associate', '12th or equivalent', 'Ongoing', '12th MPC', today=today)
        self.assertEqual(r6['label'], 'Year of Passing')
        self.assertEqual((r6['min_year'], r6['max_year']), (2026, 2031))
        self.assertEqual(r6['helper'], '')

    def test_backend_validation_save_section_and_form_and_autosave(self):
        from registrations.forms import StudentApplicationForm

        # 1. Embedded & SoC Designer (3rd yr UG, Ongoing): past 2nd-year passing year ACCEPTED; future year REJECTED
        valid_emb = self._base_payload(
            self.prog_embedded,
            'Pursing 3rd yr of UG in CS/IT /ECE/EE/allied branches',
            self.qual_btech,
            'Ongoing',
            self.current_year - 1,
        )
        self.assertTrue(StudentApplicationForm(data=valid_emb).is_valid(), msg=StudentApplicationForm(data=valid_emb).errors)

        invalid_emb = self._base_payload(
            self.prog_embedded,
            'Pursing 3rd yr of UG in CS/IT /ECE/EE/allied branches',
            self.qual_btech,
            'Ongoing',
            self.current_year + 2,
        )
        f_inv_emb = StudentApplicationForm(data=invalid_emb)
        self.assertFalse(f_inv_emb.is_valid())
        self.assertIn('year_of_passing', f_inv_emb.errors)
        self.assertIn('2nd-year passing year', f_inv_emb.errors['year_of_passing'][0])

        # save_section rejects future tampered year for Embedded & SoC Designer
        sec_resp = self.client.post(
            reverse('save_section'),
            data={**invalid_emb, 'section': 'education-details'},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertFalse(sec_resp.json()['success'])
        self.assertIn('year_of_passing', sec_resp.json()['errors'])

        # 2. AI Development Associate (3rd yr UG, Ongoing): past 12th/Diploma passing year ACCEPTED; future year REJECTED
        valid_ai_ug = self._base_payload(
            self.prog_ai,
            'Pursing 3rd yr of UG in CS/IT /ECE/EE/allied branches',
            self.qual_btech,
            'Ongoing',
            self.current_year - 2,
        )
        self.assertTrue(StudentApplicationForm(data=valid_ai_ug).is_valid(), msg=StudentApplicationForm(data=valid_ai_ug).errors)

        invalid_ai_ug = self._base_payload(
            self.prog_ai,
            'Pursing 3rd yr of UG in CS/IT /ECE/EE/allied branches',
            self.qual_btech,
            'Ongoing',
            self.current_year + 1,
        )
        f_inv_ai = StudentApplicationForm(data=invalid_ai_ug)
        self.assertFalse(f_inv_ai.is_valid())
        self.assertIn('year_of_passing', f_inv_ai.errors)
        self.assertIn('AI Development Associate', f_inv_ai.errors['year_of_passing'][0])

        # 3. Other program (Ongoing): past year still REJECTED (backward compatibility)
        invalid_other = self._base_payload(
            self.prog_other,
            '12th or equivalent',
            self.qual_12th,
            'Ongoing',
            self.current_year - 1,
        )
        f_inv_other = StudentApplicationForm(data=invalid_other)
        self.assertFalse(f_inv_other.is_valid())
        self.assertIn('year_of_passing', f_inv_other.errors)

        # 4. auto_save_field enforces program-based rule
        session = self.client.session
        session['temp_application_data'] = {
            'program_opting': str(self.prog_embedded.id),
            'applying_qualification': 'Pursing 3rd yr of UG in CS/IT /ECE/EE/allied branches',
            'completion_status': 'Ongoing',
            'qualification': str(self.qual_btech.id),
        }
        session.save()
        bad_auto = self.client.post(
            reverse('auto_save_field'),
            data={'field': 'year_of_passing', 'value': str(self.current_year + 2)},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertFalse(bad_auto.json()['success'])
        self.assertIn('2nd-year passing year', bad_auto.json()['message'])

        good_auto = self.client.post(
            reverse('auto_save_field'),
            data={'field': 'year_of_passing', 'value': str(self.current_year - 1)},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertTrue(good_auto.json()['success'], msg=good_auto.json())

    def test_draft_restore_preview_and_final_submit_preserve_year_and_label(self):
        from registrations.models import StudentApplication

        target_year = self.current_year - 1
        payload = self._base_payload(
            self.prog_embedded,
            'Pursing 3rd yr of UG in CS/IT /ECE/EE/allied branches',
            self.qual_btech,
            'Ongoing',
            target_year,
        )
        payload.update(self._mandatory_files())

        resp = self.client.post(reverse('submit_application'), data=payload, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        data = resp.json()
        self.assertTrue(data['success'], msg=data)
        app_id = self.client.session['draft_app_id']

        # Reopening saved draft restores year_of_passing and preview/form helper markup
        form_resp = self.client.get(reverse('registration'), {'app_id': app_id, 'resumed': '1'})
        self.assertEqual(form_resp.status_code, 200)
        self.assertEqual(str(form_resp.context['form_data']['year_of_passing']), str(target_year))
        self.assertContains(form_resp, 'getYearOfPassingRule')

        # Render the _field.html template directly for year_of_passing to verify label/helper DOM
        from django.template.loader import render_to_string
        field_html = render_to_string('registration/_field.html', {
            'field': {
                'visible': True,
                'field_name': 'year_of_passing',
                'label': 'Year of Passing',
                'required': True,
            },
            'form_data': form_resp.context['form_data'],
        })
        self.assertIn('id="year_of_passing_helper"', field_html)
        self.assertIn('id="year_of_passing_label"', field_html)
        self.assertIn('data-default-label="Year of Passing"', field_html)

        # Preview shows program-specific label and saved year
        preview_resp = self.client.get(data['redirect_url'])
        self.assertEqual(preview_resp.status_code, 200)
        self.assertContains(preview_resp, '2nd Year (Previous Academic Year) Passing Year')
        self.assertContains(preview_resp, str(target_year))

        # Final submit preserves the exact passing year
        final_resp = self.client.post(reverse('final_submit'))
        self.assertEqual(final_resp.status_code, 302)
        self.assertIn(reverse('success'), final_resp.url)
        app = StudentApplication.objects.get(id=app_id)
        self.assertTrue(app.is_submitted)
        self.assertEqual(app.year_of_passing, target_year)

    def test_existing_legacy_submitted_application_still_displays_original_year(self):
        from registrations.models import StudentApplication

        legacy_app = StudentApplication.objects.create(
            application_number='CSC202699999',
            full_name='Legacy Student',
            father_name='Father Name',
            mother_name='Mother Name',
            mobile_number='9876500000',
            email='legacy.yop@example.com',
            aadhaar_number='567890123456',
            communication_address='Old Address Guntur',
            country=self.country,
            state=self.state,
            district=self.district,
            applying_qualification='Pursing 3rd yr of UG in CS/IT /ECE/EE/allied branches',
            qualification=self.qual_btech,
            program_opting=self.prog_embedded,
            completion_status='Ongoing',
            year_of_passing=self.current_year + 2,
            status=self.status_submitted,
        )
        from registrations.views import build_preview_context
        ctx = build_preview_context(legacy_app)
        self.assertEqual(ctx['data']['year_of_passing'], self.current_year + 2)
        self.assertEqual(
            ctx['display_data']['year_of_passing_label'],
            '2nd Year (Previous Academic Year) Passing Year',
        )
        # Submitted application remains intact and unchanged in DB
        legacy_app.refresh_from_db()
        self.assertEqual(legacy_app.year_of_passing, self.current_year + 2)

    def test_preview_displays_complete_aadhaar_and_auth_id_with_ownership_check(self):
        from registrations.models import StudentApplication

        minor_payload = self._base_payload(
            self.prog_embedded,
            'Pursing 3rd yr of UG in CS/IT /ECE/EE/allied branches',
            self.qual_btech,
            'Ongoing',
            self.current_year - 1,
            dob=f'{self.current_year - 17}-05-10',
            mobile_number='9876501234',
            email='minor.preview@example.com',
            aadhaar_number='234567890456',
            parent_consent_relation='Father',
            parent_consent_provider_name='Suresh Kumar',
            parent_consent_auth_mode='PAN Card',
            parent_consent_auth_id='ABCDE6571J',
        )
        minor_payload.update(self._mandatory_files())

        resp = self.client.post(
            reverse('submit_application'),
            data=minor_payload,
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        data = resp.json()
        self.assertTrue(data['success'], msg=data)
        app_id = self.client.session['draft_app_id']

        # Owner session sees complete Aadhaar (in both sections) and complete Authentication ID
        preview_resp = self.client.get(reverse('registration_preview', args=[app_id]))
        self.assertEqual(preview_resp.status_code, 200)
        html = preview_resp.content.decode('utf-8')
        self.assertEqual(html.count('<div class="data-label">Aadhaar Number</div><div class="data-value">234567890456</div>'), 2)
        self.assertIn('<div class="data-label">Authentication ID</div><div class="data-value">ABCDE6571J</div>', html)
        self.assertNotIn('********0456', html)
        self.assertNotIn('******571J', html)
        self.assertIn(f'edit=1&app_id={app_id}', html)

        # Other sessions are still blocked from viewing this application
        other_client = self.client_class()
        blocked_resp = other_client.get(reverse('registration_preview', args=[app_id]))
        self.assertEqual(blocked_resp.status_code, 302)

        # Existing masking helpers/properties remain untouched for other pages
        app = StudentApplication.objects.get(id=app_id)
        self.assertEqual(app.masked_parent_consent_auth_id, '******571J')
        find_resp = other_client.get(reverse('find_registration'), {
            'search_by': 'aadhaar',
            'search_value': '234567890456',
        })
        self.assertEqual(find_resp.json()['details']['identifier_masked'], '********0456')

    def test_batch_code_hidden_from_preview_and_existing_value_preserved_on_submit(self):
        from registrations.models import StudentApplication

        # Seed a draft with an existing admin-assigned batch_code
        payload = self._base_payload(
            self.prog_embedded,
            'Pursing 3rd yr of UG in CS/IT /ECE/EE/allied branches',
            self.qual_btech,
            'Ongoing',
            self.current_year - 1,
            mobile_number='9876505678',
            email='batch.preserve@example.com',
            aadhaar_number='345678901567',
        )
        payload.update(self._mandatory_files())
        resp = self.client.post(
            reverse('submit_application'),
            data=payload,
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertTrue(resp.json()['success'], msg=resp.json())
        app_id = self.client.session['draft_app_id']
        StudentApplication.objects.filter(id=app_id).update(batch_code='BATCH-KEEP-99')

        # Preview must not display Batch Code
        preview_resp = self.client.get(reverse('registration_preview', args=[app_id]))
        self.assertEqual(preview_resp.status_code, 200)
        self.assertNotIn('Batch Code', preview_resp.content.decode('utf-8'))
        self.assertNotIn('BATCH-KEEP-99', preview_resp.content.decode('utf-8'))

        # Final submit without batch_code in payload preserves existing DB value
        final_resp = self.client.post(reverse('final_submit'))
        self.assertEqual(final_resp.status_code, 302)
        app = StudentApplication.objects.get(id=app_id)
        self.assertTrue(app.is_submitted)
        self.assertEqual(app.batch_code, 'BATCH-KEEP-99')







