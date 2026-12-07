"""§43 — Tracker form fixes (project side): the register form carries
exactly seven fields, the desk edit form is trimmed, no framework
help text or instruction paragraphs appear on any tracker page, and
the Editorial Assistant page no longer links tracker entry.
"""
from django.test import TestCase
from django.urls import reverse

from editorial.tests.helpers import media_director
from intelligence import projects as project_service
from intelligence.forms import ProjectCreateForm, ProjectForm
from leadership.models import LGA
from story_intelligence.models import Institution

from .helpers import seed_directory

CREATE_FIELDS = ['title', 'summary', 'category', 'institution', 'lga',
                 'source_url', 'expected_completion_date']

EDIT_FIELDS = ['title', 'summary', 'description', 'category',
               'institution', 'lga', 'source_url',
               'expected_completion_date', 'outstanding_components',
               'verification_method', 'verification_limitations',
               'last_verification_date', 'public_display']

BANNED_TEXT = ('Part IV', 'Part V', 'Part VII', 'Part VIII',
               'Never guess', 'never estimate', 'Do not invent',
               'Part IV A', 'Part IV B', 'Part IV C', 'Part IV D',
               'Part IV E', 'Part IV F', 'Part IX', 'Part X:')


class ProjectCreateFormShapeTests(TestCase):
    def setUp(self):
        seed_directory()
        self.director = media_director('s43p_director')
        self.jega = LGA.objects.get(name='Jega')
        self.institution = Institution.objects.create(
            name='Kebbi State Ministry of Works', kind='MINISTRY')
        self.client.force_login(self.director)

    def test_create_form_carries_exactly_the_seven_fields(self):
        self.assertEqual(list(ProjectCreateForm().fields), CREATE_FIELDS)
        response = self.client.get(reverse('intelligence:project_new'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(list(response.context['form'].fields), CREATE_FIELDS)

    def test_create_form_has_no_help_text(self):
        for form in (ProjectCreateForm(), ProjectForm()):
            for name, field in form.fields.items():
                self.assertEqual(field.help_text, '', name)

    def test_register_page_shows_no_framework_text(self):
        response = self.client.get(reverse('intelligence:project_new'))
        for banned in BANNED_TEXT:
            self.assertNotContains(response, banned)

    def test_minimal_register_lands_announced_and_pending_review(self):
        response = self.client.post(reverse('intelligence:project_new'), {
            'title': 'Reconstruction of Jega Township Roads',
            'summary': 'Rebuild the township roads of Jega.',
            'category': 'ROAD',
            'institution': self.institution.pk,
            'lga': self.jega.pk,
            'source_url': 'https://example.org/jega-roads',
            'expected_completion_date': '2027-06-30',
        })
        self.assertEqual(response.status_code, 302)
        from intelligence.models import Project
        project = Project.objects.get(
            title='Reconstruction of Jega Township Roads')
        self.assertEqual(project.status, 'ANNOUNCED')
        self.assertEqual(project.public_display, 'PENDING_REVIEW')


class ProjectDeskPageTextTests(TestCase):
    def setUp(self):
        seed_directory()
        self.director = media_director('s43p_desk')
        self.jega = LGA.objects.get(name='Jega')
        self.institution = Institution.objects.create(
            name='Kebbi State Ministry of Works', kind='MINISTRY')
        self.project = project_service.create_project(
            self.director, title='Desk project', lga=self.jega,
            institution=self.institution)
        self.client.force_login(self.director)

    def test_edit_form_is_the_trimmed_set(self):
        response = self.client.get(reverse(
            'intelligence:project_edit', args=[self.project.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(list(response.context['form'].fields), EDIT_FIELDS)

    def test_edit_page_shows_no_framework_text(self):
        response = self.client.get(reverse(
            'intelligence:project_edit', args=[self.project.pk]))
        for banned in BANNED_TEXT:
            self.assertNotContains(response, banned)

    def test_register_list_shows_no_instruction_text(self):
        response = self.client.get(reverse('intelligence:projects'))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'Documented facts only')

    def test_project_desk_shows_no_instruction_text(self):
        response = self.client.get(reverse(
            'intelligence:project_detail', args=[self.project.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(
            response, 'never changes that promise’s status')
        self.assertNotContains(
            response, 'require a field inspection or official record')

    def test_editorial_assistant_no_longer_links_tracker_entry(self):
        response = self.client.get(reverse('editorial:index'))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, reverse('intelligence:project_new'))
        self.assertNotContains(response, 'Register a project')
