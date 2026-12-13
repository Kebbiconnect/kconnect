# §60 (owner correction, 13 Dec 2026): featured_image max_length
# 100 -> 500. Long story titles slugified past the old limit;
# Cloudinary uploaded the image and returned a public_id longer
# than the column, so the database save failed after upload
# (image_attach_failed, orphan duplicates on retry). Widening the
# column is additive and reversible.
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('campaigns', '0013_sports_category_tag_s58'),
    ]

    operations = [
        migrations.AlterField(
            model_name='campaign',
            name='featured_image',
            field=models.ImageField(
                blank=True, max_length=500, null=True,
                upload_to='campaigns/'),
        ),
    ]
