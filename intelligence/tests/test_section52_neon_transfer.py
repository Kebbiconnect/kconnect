"""§52 Neon transfer fixes: intelligence cycle lightening.

Idle cycles must not build the geo term index; dedupe candidates load
light fields; clustering still produces the same clusters.
"""
from unittest import mock

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from editorial.models import Source
from intelligence import relevance
from intelligence.connectors import _fingerprint
from intelligence.models import RawPublication
from leadership.models import LGA

from .helpers import seed_directory


def make_source():
    return Source.objects.create(
        name='Feed Source', kind='NEWS',
        url='https://feeds.example.com/feed.xml', feed=True, enabled=True,
        connector_kind='RSS', max_items=5)


def make_item(source, title, text='', summary=''):
    count = RawPublication.objects.count() + 1
    url = f'https://example.com/s52-{count}'
    return RawPublication.objects.create(
        source=source, canonical_url=url, original_url=url, title=title,
        summary=summary, text=text, discovered_at=timezone.now(),
        fetch_status='CONTENT',
        content_fingerprint=_fingerprint(title, text or summary))


class IdleCycleTests(TestCase):
    def test_process_pending_idle_builds_no_term_index(self):
        with mock.patch(
                'intelligence.relevance.matching.build_term_index') as build:
            stats = relevance.process_pending()
        build.assert_not_called()
        self.assertEqual(stats['processed'], 0)


class LightDedupeTests(TestCase):
    def setUp(self):
        seed_directory()
        self.source = make_source()

    def test_find_duplicate_light_and_still_links(self):
        first = make_item(
            self.source, 'Flood waters rise in Jega town',
            text='Flood waters rose across Jega on Monday. ' * 20)
        second = make_item(
            self.source, 'Flood waters rise in Jega town today',
            text='Flood waters rose across Jega on Monday. ' * 20)
        with CaptureQueriesContext(connection) as captured:
            canonical = relevance.find_duplicate(second)
        self.assertIsNotNone(canonical)
        self.assertEqual(canonical.pk, first.pk)
        # The 300-candidate scan itself selects no body columns; body
        # text may be fetched only for a title-similar candidate.
        scan_sql = [q['sql'] for q in captured.captured_queries
                    if 'LIMIT 300' in q['sql'].upper()]
        self.assertTrue(scan_sql)
        for sql in scan_sql:
            self.assertNotIn('raw_metadata', sql)
            self.assertNotIn('"text"', sql)
            self.assertNotIn('"summary"', sql)

    def test_clustering_still_clusters_same_event(self):
        jega = LGA.objects.get(name='Jega')
        self.assertIsNotNone(jega)
        one = make_item(
            self.source, 'Governor flags off road repairs in Jega',
            text='The governor flagged off road repairs in Jega town.')
        two = make_item(
            self.source, 'Road repairs flagged off in Jega by governor',
            text='Road repairs were flagged off in Jega by the governor.')
        relevance.process_publication(one)
        relevance.process_publication(two)
        one.refresh_from_db()
        two.refresh_from_db()
        self.assertIsNotNone(one.cluster_id)
        self.assertEqual(one.cluster_id, two.cluster_id)
