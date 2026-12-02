"""§32 D-04: public introductions are the exact reader-facing texts
from the review, and planning/internal language no longer appears in
public templates."""
from pathlib import Path

from django.conf import settings
from django.test import TestCase
from django.urls import reverse

OPPORTUNITIES_INTRO = (
    "Find scholarships, jobs, grants and training. "
    "Check each deadline and apply through the official source.")
COMMUNITY_INTRO = "See KPN community initiatives and report a need in your area."
CIVIC_INTRO = "Learn how public decisions are made and raise a community concern."
REPORT_CONCERN_TEXT = (
    "Raise a need or concern. The KPN team reviews reports; "
    "nothing is published automatically.")
SIGNAL_INTRO = (
    "Analysis of developments, risks and opportunities "
    "that may affect Kebbi State.")
IMPACT_INTRO = "Stories about how development and public decisions affect people."
ARCHIVE_INTRO = "Search KPN's published records."
CONDUCT_INTRO = (
    "Standards for KPN members, volunteers and leaders, "
    "and how disciplinary matters are handled.")

FLAGGED_PLANNING_PHRASES = [
    "should explain",
    "should demonstrate",
    "KPN should help",
    "Communities should be able to raise",
    "To publish forward-looking analysis",
    "To preserve KPN's published records",
    "To document the human experiences behind",
    "To explain the standards of conduct expected",
    "To show what KPN has actually achieved",
    "To provide reliable, timely and clearly classified",
    "To help young people and communities discover legitimate",
    "To show what KPN is doing in communities",
    "documentary desk publishes",
    "Protect vulnerable people and do not publish sensitive personal information",
]

PUBLIC_TEMPLATE_DIRS = [
    'core/templates',
    'campaigns/templates',
    'story_intelligence/templates',
]


class D04IntroductionTests(TestCase):
    def test_opportunities_intro(self):
        response = self.client.get(reverse('core:opportunities'))
        self.assertContains(response, OPPORTUNITIES_INTRO)

    def test_community_intro_and_report_concern_card(self):
        response = self.client.get(reverse('core:community'))
        self.assertContains(response, COMMUNITY_INTRO)
        self.assertContains(response, REPORT_CONCERN_TEXT)

    def test_civic_intro_and_report_concern_card(self):
        response = self.client.get(reverse('core:civic'))
        self.assertContains(response, CIVIC_INTRO)
        self.assertContains(response, REPORT_CONCERN_TEXT)

    def test_future_signal_intro(self):
        response = self.client.get(reverse('signals:list'))
        self.assertContains(response, SIGNAL_INTRO)

    def test_human_impact_intro_consent_kept_staff_instruction_gone(self):
        response = self.client.get(reverse('impact_files:list'))
        self.assertContains(response, IMPACT_INTRO)
        # The accurate consent statement stays.
        self.assertContains(
            response,
            "published only when a consent record is on file for it")
        # The instruction addressed to staff is removed.
        self.assertNotContains(
            response,
            "Protect vulnerable people and do not publish sensitive "
            "personal information")

    def test_story_archive_intro(self):
        response = self.client.get(reverse('archive:home'))
        self.assertContains(response, ARCHIVE_INTRO)

    def test_code_of_conduct_intro(self):
        response = self.client.get(reverse('core:code_of_conduct'))
        self.assertContains(response, CONDUCT_INTRO)


class PlanningLanguageSweepTests(TestCase):
    def test_flagged_planning_phrases_absent_from_public_templates(self):
        base = Path(settings.BASE_DIR)
        offenders = []
        for rel in PUBLIC_TEMPLATE_DIRS:
            for template in (base / rel).rglob('*.html'):
                text = template.read_text()
                for phrase in FLAGGED_PLANNING_PHRASES:
                    if phrase in text:
                        offenders.append(f'{template.relative_to(base)}: {phrase}')
        self.assertEqual(offenders, [])
