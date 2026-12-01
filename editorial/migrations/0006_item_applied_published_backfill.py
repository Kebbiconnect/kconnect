# §31 (owner, 1 Dec 2026): editorial item states must reflect reality.
#
# The brain holds standing permission to auto-publish, so a brain item
# whose content is live counts as REVIEWED. publish_brain_item and the
# desk handoff now land such items in the terminal APPLIED state
# (relabelled "Reviewed & applied / published"); HANDED_OFF keeps its
# narrower meaning — handed to the existing workflow but not live yet
# (e.g. a news article left PENDING in the newsroom).
#
# This migration backfills history: any NEWS / OPPORTUNITY / SIGNAL /
# VOICE / IMPACT item still sitting in WAITING, REVIEW or HANDED_OFF
# that is linked to a live published object moves to APPLIED, so the
# desk counts correct themselves on deploy. Items with no live link
# (undrafted discoveries, drafts awaiting a decision, failed
# publishes) are untouched — they are genuinely still waiting.

from django.db import migrations, models


def backfill_published_items(apps, schema_editor):
    Item = apps.get_model('editorial', 'Item')
    Campaign = apps.get_model('campaigns', 'Campaign')
    CommunityVoicePost = apps.get_model('core', 'CommunityVoicePost')

    candidates = Item.objects.filter(
        kind__in=('NEWS', 'OPPORTUNITY', 'SIGNAL', 'VOICE', 'IMPACT'),
        state__in=('WAITING', 'REVIEW', 'HANDED_OFF'))

    published_article_ids = set(
        Campaign.objects.filter(status='PUBLISHED').values_list('pk', flat=True))
    published_voice_urls = set(
        CommunityVoicePost.objects.filter(status='PUBLISHED')
        .exclude(source_url='').values_list('source_url', flat=True))

    to_apply = []
    for item in candidates.iterator():
        live = False
        if item.article_id is not None and item.article_id in published_article_ids:
            live = True
        elif item.opportunity_id is not None:
            # An Opportunity record exists only because a publish or
            # handoff created it live (OPEN); even a since-CLOSED one
            # was published.
            live = True
        elif item.kind == 'VOICE':
            # VOICE items carry no FK to their post; the source URL is
            # the link the publish path itself dedupes on.
            url = item.source_url or (item.original or {}).get('source_url', '')
            live = bool(url) and url in published_voice_urls
        if live:
            to_apply.append(item.pk)
    if to_apply:
        Item.objects.filter(pk__in=to_apply).update(state='APPLIED')


class Migration(migrations.Migration):

    dependencies = [
        ('editorial', '0005_alter_item_kind'),
        ('campaigns', '0006_campaign_story_id'),
        ('core', '0016_communityvoicepost'),
    ]

    operations = [
        migrations.AlterField(
            model_name='item',
            name='state',
            field=models.CharField(choices=[('WAITING', 'Waiting for processing'), ('REVIEW', 'Needs human review'), ('HANDED_OFF', 'Handed to existing workflow'), ('APPLIED', 'Reviewed & applied / published'), ('DISMISSED', 'Dismissed')], default='WAITING', max_length=24),
        ),
        migrations.RunPython(backfill_published_items, migrations.RunPython.noop),
    ]
