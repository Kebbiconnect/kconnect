"""§35 (owner, 2 Dec 2026): the privacy policy is published on the
website (A-03) — page, footer link, and links from the registration
and login pages. Content comes only from the §32 code-verified
data-collection list and the KPN Constitution; no invented contacts,
officers or addresses may appear."""
from django.test import TestCase
from django.urls import reverse


class PrivacyPolicyPageTests(TestCase):
    def test_page_is_public_and_dated(self):
        response = self.client.get(reverse('core:privacy_policy'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Privacy Policy')
        self.assertContains(response, 'Last updated: 13 December 2026')

    def test_page_gives_the_official_contact_route(self):
        response = self.client.get(reverse('core:privacy_policy'))
        self.assertContains(response, 'href="tel:+2348037851112"')
        self.assertContains(response, '+234 803 785 1112')
        self.assertContains(response, reverse('core:contact'))

    def test_page_describes_only_verified_collection(self):
        response = self.client.get(reverse('core:privacy_policy'))
        self.assertContains(response, 'national ID number (NIN)')
        self.assertContains(response, 'Corporate Affairs Commission')
        self.assertContains(response, '10 June 2025')

    def test_no_invented_privacy_contacts_or_officers(self):
        response = self.client.get(reverse('core:privacy_policy'))
        self.assertNotContains(response, 'Data Protection Officer')
        self.assertNotContains(response, 'privacy@')
        self.assertNotContains(response, 'DPO')


class PrivacyPolicyPlacementTests(TestCase):
    def test_footer_link_renders_on_a_public_page(self):
        response = self.client.get(reverse('core:leadership'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, reverse('core:privacy_policy'))
        self.assertContains(response, 'Privacy Policy')

    def test_registration_page_links_the_policy(self):
        response = self.client.get(reverse('staff:register'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, reverse('core:privacy_policy'))

    def test_login_page_links_the_policy(self):
        response = self.client.get(reverse('staff:login'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, reverse('core:privacy_policy'))
