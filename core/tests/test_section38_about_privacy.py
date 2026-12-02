"""§38 (2 Dec 2026): the About page (and the content/about API the app
reads) aligned with the Organisational Profile 2026, and the Privacy
Policy's stale leadership-contact sentence corrected.

Pillars: the profile's "What we do" five — Media & information,
Community development, Youth empowerment, Opportunities, Civic
engagement — with the profile's own descriptions. Owner ruling
(2 Dec 2026): Youth empowerment is the pillar; Advocacy must not
appear as a pillar (the profile's quick-reference page lists it
instead of Youth empowerment — that listing is NOT used).

Privacy: §36 superseded the §34 "Call KPN" button — public pages show
no member contact details; a call icon appears only to signed-in
members on a leader's profile and is never shown as a number.
"""
from django.test import TestCase
from django.urls import reverse

VISION = ('To build a digitally empowered generation of young people '
          'leading positive change for a better, united and progressive '
          'Kebbi State.')
MISSION = ('To build a strong, connected social media and community '
           'network across Kebbi State, where information, ideas, '
           'opportunities and the voices of citizens can be shared and '
           'heard, and to unite young people through media, advocacy, '
           'education, welfare, community development and civic '
           'engagement.')

PILLARS = [
    ('Media &amp; information',
     'Verified grassroots reporting, community alerts and development '
     'news from across Kebbi State, with a commitment to responsible, '
     'fact-checked public information.'),
    ('Community development',
     'Welfare programmes, charity drives and direct community support '
     'for vulnerable people, building local resilience.'),
    ('Youth empowerment',
     'Mentorship, leadership development and digital, financial and '
     'community-service skills training that equip young people to '
     'lead positive change across Kebbi State.'),
    ('Opportunities',
     'A hub that identifies and shares legitimate jobs, scholarships, '
     'grants, training and empowerment programmes for young people.'),
    ('Civic engagement',
     'Voter education, good-governance awareness and constructive '
     'engagement that promote transparency and accountability at '
     'local, zonal and state levels.'),
]


class AboutProfileAlignmentTests(TestCase):
    def setUp(self):
        self.response = self.client.get(reverse('core:about'))
        self.html = self.response.content.decode('utf-8')

    def test_page_loads(self):
        self.assertEqual(self.response.status_code, 200)

    def test_vision_and_mission_match_the_profile(self):
        self.assertIn(VISION, self.html)
        self.assertIn(MISSION, self.html)

    def test_purpose_stated_in_the_profile_words(self):
        self.assertIn('Civic awareness among youth is KPN', self.html)
        self.assertIn('core purpose', self.html)

    def test_five_pillars_with_profile_descriptions(self):
        for heading, description in PILLARS:
            self.assertIn(heading, self.html)
            self.assertIn(description, self.html)

    def test_advocacy_is_not_a_pillar(self):
        self.assertNotIn('KPN ADVOCACY', self.html)
        self.assertNotIn('KPN MEDIA', self.html)
        self.assertNotIn('KPN CIVIC', self.html)
        self.assertNotIn('KPN COMMUNITY', self.html)
        self.assertNotIn('KPN OPPORTUNITIES', self.html)
        self.assertNotIn('Championing policy changes', self.html)

    def test_old_vision_and_mission_gone(self):
        self.assertNotIn('progressive, transparent, and united Kebbi '
                         'State where every citizen', self.html)
        self.assertNotIn('connected civic network', self.html)


class AboutApiAlignmentTests(TestCase):
    """The app renders vision/mission/pillars from content/about/ —
    it must carry the same profile statements."""

    def test_content_about_matches_the_profile(self):
        response = self.client.get(reverse('content-about'))
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data['vision'], VISION)
        self.assertEqual(data['mission'], MISSION)
        self.assertEqual(data['pillars'], [
            'Media & information', 'Community development',
            'Youth empowerment', 'Opportunities', 'Civic engagement'])
        self.assertNotIn('Advocacy', data['pillars'])


class PrivacyContactSentenceTests(TestCase):
    def test_privacy_page_describes_the_real_contact_behaviour(self):
        response = self.client.get(reverse('core:privacy_policy'))
        self.assertEqual(response.status_code, 200)
        html = response.content.decode('utf-8')
        # The §34 wording is gone.
        self.assertNotIn("dials KPN's official number", html)
        self.assertNotIn('public contact button', html)
        # The §36 behaviour is what the page now describes.
        self.assertIn('call icon', html)
        self.assertIn('never displayed as text', html)
        self.assertIn('not signed in see no contact action', html)
