import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ('checkins', '0002_seed_questions'),
    ]

    operations = [
        migrations.AddField(
            model_name='checkin',
            name='review_status',
            field=models.CharField(choices=[('pending', 'Pending review'), ('approved', 'Appointment allowed'), ('declined', 'Appointment not needed')], default='pending', max_length=10),
        ),
        migrations.AddField(
            model_name='checkin',
            name='reviewed_by',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='reviewed_checkins', to=settings.AUTH_USER_MODEL),
        ),
        migrations.AddField(
            model_name='checkin',
            name='reviewed_at',
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='checkin',
            name='access_until',
            field=models.DateTimeField(blank=True, null=True),
        ),
    ]
