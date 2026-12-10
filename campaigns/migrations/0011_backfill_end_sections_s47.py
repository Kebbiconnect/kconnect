# §47 — Backfill the article end sections (owner, 9 Dec 2026).
#
# Old news articles were written with four headed paragraphs at the
# end of the body ("What happened", "Where and when", "Why it
# matters", "Verification status"). They now live in dedicated fields
# (migration 0010). This migration runs the tolerant parser in
# campaigns/end_sections.py over every Campaign: where a clearly
# delimited trailing block of at least two of the sections (in
# canonical order) is found AND the plain-text body and the Editor.js
# blocks agree on the section texts, the texts move into the fields
# and the block is stripped from both body stores. Anything uncertain
# is left byte-untouched — no article loses text.
#
# Read-only validation against production (public newsroom API,
# 9 Dec 2026): of 159 published articles, NONE carried the block yet
# (full 0, partial 0, none 159) — the sections were only just
# starting to be written into bodies. The parser still runs at deploy
# time, so any article published with the block before this deploy is
# caught.
#
# Reverse: the sections are re-appended to both body stores in the
# parser's canonical rendering (bold heading + text) and the fields
# are cleared. All section text is preserved in both directions;
# only heading punctuation/marks may be normalised on a round trip.

from django.db import migrations

from campaigns.end_sections import extract_end_sections, restore_end_sections


def forwards(apps, schema_editor):
    Campaign = apps.get_model('campaigns', 'Campaign')
    for article in Campaign.objects.all().iterator():
        if extract_end_sections(article):
            article.save(update_fields=[
                'what_happened', 'where_and_when', 'why_it_matters',
                'verification_note', 'content', 'content_json'])


def backwards(apps, schema_editor):
    Campaign = apps.get_model('campaigns', 'Campaign')
    for article in Campaign.objects.all().iterator():
        if restore_end_sections(article):
            article.save(update_fields=[
                'what_happened', 'where_and_when', 'why_it_matters',
                'verification_note', 'content', 'content_json'])


class Migration(migrations.Migration):

    dependencies = [
        ('campaigns', '0010_campaign_end_sections_s47'),
    ]

    operations = [
        migrations.RunPython(forwards, backwards),
    ]
