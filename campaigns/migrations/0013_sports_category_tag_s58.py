# §58 (owner decision, 13 Dec 2026): SPORTS news category + the
# site's first tag support. Sports stories publish into the Newsroom
# with the Sports category AND the "Sports" tag; there is NO public
# /sports/ page. The tag is seeded here and auto-applied on save
# (Campaign.save) so the two can never drift apart. No historical
# story is retagged by this migration.
from django.db import migrations, models


def seed_sports_tag(apps, schema_editor):
    Tag = apps.get_model('campaigns', 'Tag')
    Tag.objects.get_or_create(slug='sports', defaults={'name': 'Sports'})


class Migration(migrations.Migration):

    dependencies = [
        ('campaigns', '0012_video_url_s57'),
    ]

    operations = [
        migrations.CreateModel(
            name='Tag',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('name', models.CharField(max_length=60, unique=True)),
                ('slug', models.SlugField(max_length=70, unique=True)),
            ],
            options={'ordering': ['name']},
        ),
        migrations.AlterField(
            model_name='campaign',
            name='category',
            field=models.CharField(choices=[('COMMUNITY', 'Community'), ('EDUCATION', 'Education'), ('AGRICULTURE', 'Agriculture'), ('HEALTH', 'Health'), ('SECURITY', 'Security'), ('INFRASTRUCTURE', 'Infrastructure'), ('MARKETS', 'Markets & Business'), ('YOUTH', 'Youth'), ('WOMEN', 'Women'), ('ENVIRONMENT', 'Environment'), ('HUMAN_INTEREST', 'Human Interest'), ('CULTURE', 'Culture'), ('TRADITIONAL', 'Traditional Institutions'), ('GOVERNANCE', 'Government & Governance'), ('POLITICS', 'Politics'), ('SPORTS', 'Sports'), ('EMERGENCY', 'Emergency'), ('CIVIC', 'Civic'), ('GENERAL', 'General')], default='GENERAL', max_length=20),
        ),
        migrations.AddField(
            model_name='campaign',
            name='tags',
            field=models.ManyToManyField(blank=True, related_name='articles', to='campaigns.tag'),
        ),
        migrations.RunPython(seed_sports_tag, migrations.RunPython.noop),
    ]
