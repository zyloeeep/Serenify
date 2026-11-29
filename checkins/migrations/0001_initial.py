import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='Question',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('text', models.CharField(max_length=300, unique=True)),
                ('description', models.CharField(blank=True, max_length=300)),
                ('options', models.JSONField(default=list)),
                ('is_active', models.BooleanField(default=True)),
                ('follow_up_text', models.CharField(blank=True, max_length=300)),
                ('follow_up_description', models.CharField(blank=True, max_length=300)),
                ('follow_up_options', models.JSONField(blank=True, default=list)),
                ('follow_up_trigger_answers', models.JSONField(blank=True, default=list)),
            ],
            options={
                'ordering': ['id'],
            },
        ),
        migrations.CreateModel(
            name='CheckIn',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('completed_at', models.DateTimeField(blank=True, null=True)),
                ('user', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='check_ins', to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'ordering': ['-created_at'],
                'permissions': [('view_all_checkins', "Can view all students' check-in records")],
                'constraints': [models.UniqueConstraint(condition=models.Q(('completed_at__isnull', True)), fields=('user',), name='unique_active_checkin_per_user')],
            },
        ),
        migrations.CreateModel(
            name='CheckInQuestion',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('position', models.PositiveSmallIntegerField()),
                ('question_text', models.CharField(max_length=300)),
                ('follow_up_text', models.CharField(blank=True, max_length=300)),
                ('answer', models.CharField(blank=True, max_length=300)),
                ('follow_up_answer', models.CharField(blank=True, max_length=300)),
                ('checkin', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='items', to='checkins.checkin')),
                ('question', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='check_in_items', to='checkins.question')),
            ],
            options={
                'ordering': ['position'],
                'constraints': [models.UniqueConstraint(fields=('checkin', 'question'), name='unique_question_per_checkin'), models.UniqueConstraint(fields=('checkin', 'position'), name='unique_position_per_checkin')],
            },
        ),
    ]
