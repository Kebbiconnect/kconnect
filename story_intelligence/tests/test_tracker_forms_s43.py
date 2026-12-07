"""§43 — Tracker form fixes (promise side): the create form carries
exactly the nine fields the owner listed plus the tracker image
(the owner's own 24 Nov 2026 promise-photo feature — not a framework
field), the desk edit form is trimmed, no framework help text or
instruction paragraphs appear on any tracker page, and tracker
entry lives on the Director of Media dashboard — not on the
Editorial Assistant page.
"""
from django.test import TestCase
from django.urls import reverse

from editorial.tests.helpers import general_member, media_director
from story_intelligence.forms import PromiseCreateForm, PromiseForm
from story_intelligence.models import Institution, Promise
from telegram_integration.models import TelegramMembership

# §43: the nine owner-listed fields, plus 'image' — the tracker
# photo from the owner's 24 Nov 2026 instruction, kept on purpose.
CREATE_FIELDS = ['title', 'description', 'announced_by',
                 'official_position', 'institution', 'announced_on',
                 'sector', 'lga', 'source_url', 'image']

EDIT_FIELDS = ['institution', 'title', 'description', 'announced_by',
               'official_position', 'announced_on', 'sector', 'lga',
               'deadline', 'source_name', 'source_url', 'source_type',
               'source_title', 'source_publisher', 'source_pub_date',
               'supporting_sources', 'verification_note',
               'outstanding_issues', 'public_display', 'last_reviewed',
               'image']

BANNED_TEXT = ('Part II', 'Part IV', 'Part VII', 'Part VIII',
               'Never guess', 'never estimate', 'Never invent',
               'Part II A', 'Part II B', 'Part II C', 'Part II D',
               'Part II E', 'Part VI §', 'Part IX', 'Part X:')


def make_institution(name='Kebbi State Ministry of Works'):
    return Institution.objects.get_or_create(
        name=name, defaults={'kind': 'MINISTRY'})[0]


class PromiseCreateFormShapeTests(TestCase):
    def setUp(self):
        self.editor = media_director('s43_editor')
        self.institution = make_institution()
        self.client.force_login(self.editor)

    def test_create_form_carries_exactly_the_nine_fields(self):
        self.assertEqual(list(PromiseCreateForm().fields), CREATE_FIELDS)
        response = self.client.get(reverse('story_intelligence:promise_create'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(list(response.context['form'].fields), CREATE_FIELDS)

    def test_create_form_has_no_help_text(self):
        for form in (PromiseCreateForm(), PromiseForm()):
            for name, field in form.fields.items():
                self.assertEqual(field.help_text, '', name)

    def test_create_page_shows_no_framework_text(self):
        response = self.client.get(reverse('story_intelligence:promise_create'))
        for banned in BANNED_TEXT:
            self.assertNotContains(response, banned)

    def test_minimal_create_lands_announced_and_pending_review(self):
        response = self.client.post(
            reverse('story_intelligence:promise_create'), {
                'title': 'Rebuild the Argungu township road',
                'description': 'The government promised to rebuild the road.',
                'announced_by': 'The Governor',
                'official_position': 'Governor',
                'institution': self.institution.pk,
                'announced_on': '2026-09-15',
                'source_url': 'https://example.org/argungu-road',
            })
        self.assertEqual(response.status_code, 302)
        promise = Promise.objects.get(title='Rebuild the Argungu township road')
        self.assertEqual(promise.status, 'ANNOUNCED')
        self.assertEqual(promise.public_display, 'PENDING_REVIEW')


class PromiseDeskPageTextTests(TestCase):
    def setUp(self):
        self.editor = media_director('s43_desk')
        self.institution = make_institution()
        self.promise = Promise.objects.create(
            institution=self.institution, title='Desk promise',
            description='x', announced_on='2026-09-15',
            created_by=self.editor)
        self.client.force_login(self.editor)

    def test_edit_form_is_the_trimmed_set(self):
        response = self.client.get(reverse(
            'story_intelligence:promise_detail_desk',
            args=[self.promise.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(list(response.context['form'].fields), EDIT_FIELDS)

    def test_desk_detail_shows_no_framework_or_instruction_text(self):
        response = self.client.get(reverse(
            'story_intelligence:promise_detail_desk',
            args=[self.promise.pk]))
        for banned in BANNED_TEXT:
            self.assertNotContains(response, banned)
        self.assertNotContains(response, 'is refused unless verification evidence')
        self.assertNotContains(response, 'Status is not edited here')
        self.assertNotContains(response, 'does not by itself mean this promise')
        self.assertNotContains(response, 'Only a claim with status')

    def test_promise_desk_shows_no_instruction_text(self):
        response = self.client.get(reverse('story_intelligence:promise_desk'))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'Never invent')
        self.assertNotContains(
            response, 'Contact notes and internal notes are never shown')


class TrackerEntryPointTests(TestCase):
    def setUp(self):
        self.director = media_director('s43_director')
        TelegramMembership.objects.create(
            user=self.director, telegram_user_id=430001,
            is_verified=True, telegram_status='member')

    def test_media_director_dashboard_links_tracker_entry(self):
        self.client.force_login(self.director)
        response = self.client.get(reverse('staff:media_director_dashboard'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Trackers')
        self.assertContains(response, reverse('story_intelligence:promise_create'))
        self.assertContains(response, reverse('story_intelligence:promise_desk'))
        self.assertContains(response, reverse('intelligence:project_new'))
        self.assertContains(response, reverse('intelligence:projects'))

    def test_editorial_assistant_no_longer_links_tracker_entry(self):
        self.client.force_login(self.director)
        response = self.client.get(reverse('editorial:index'))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, reverse('story_intelligence:promise_create'))
        self.assertNotContains(response, reverse('intelligence:project_new'))
        self.assertNotContains(response, 'Record a promise')
        self.assertNotContains(response, 'Register a project')

    def test_ordinary_member_dashboard_has_no_tracker_section(self):
        member = general_member('s43_member')
        self.client.force_login(member)
        response = self.client.get(reverse('editorial:index'))
        self.assertNotContains(response, 'Record a promise')
