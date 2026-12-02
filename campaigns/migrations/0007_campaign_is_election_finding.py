from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('campaigns', '0006_campaign_story_id')]
    operations = [
        migrations.AddField(
            model_name='campaign',
            name='is_election_finding',
            field=models.BooleanField(
                default=False,
                help_text='Editor-set label: this published article is an election observation finding. Only labelled articles appear as findings on the Election Observation page.'),
        ),
    ]
