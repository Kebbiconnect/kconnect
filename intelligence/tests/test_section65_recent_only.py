"""§65 owner emphasis (20 Dec 2026): the intelligence 30-minute cycle
duplicate-check corpus reads ONLY recent items (72h), never the whole
database. A duplicate inside the window is still caught; an identical
old item is not read and not linked.
"""
from datetime import timedelta

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from editorial.models import Source
from intelligence.models import RawPublication
from intelligence.relevance import DEDUPE_WINDOW_HOURS, find_duplicate


class RecentOnlyDedupeTests(TestCase):
    def setUp(self):
        self.source = Source.objects.create(
            name='S65 Source', url='https://example.com/feed')
        self.now = timezone.now()

    def _pub(self, slug, discovered_at, fingerprint='f' * 64):
        return RawPublication.objects.create(
            source=self.source,
            canonical_url=f'https://example.com/{slug}',
            original_url=f'https://example.com/{slug}',
            title='Dambe final held in Birnin Kebbi',
            summary='Same summary', text='Same text',
            discovered_at=discovered_at,
            content_fingerprint=fingerprint)

    def test_window_is_72_hours(self):
        self.assertEqual(DEDUPE_WINDOW_HOURS, 72)

    def test_duplicate_inside_window_caught(self):
        canonical = self._pub('first', self.now - timedelta(hours=10))
        dupe = self._pub('second', self.now - timedelta(hours=1))
        found = find_duplicate(dupe)
        self.assertIsNotNone(found)
        self.assertEqual(found.pk, canonical.pk)

    def test_identical_old_item_not_read_not_linked(self):
        self._pub('ancient', self.now - timedelta(days=10))
        dupe = self._pub('fresh', self.now - timedelta(hours=1))
        with CaptureQueriesContext(connection) as captured:
            found = find_duplicate(dupe)
        self.assertIsNone(found)
        # The corpus query itself carries the recent bound.
        sql = ' '.join(q['sql'] for q in captured.captured_queries)
        self.assertIn('discovered_at', sql)
