from django.db import migrations

from checkins import scoring


def backfill_scores(apps, schema_editor):
    """Score old check-ins ONLY where the question and answer match the approved
    table exactly. Anything else stays NULL (never guessed, never 0)."""
    Item = apps.get_model("checkins", "CheckInQuestion")
    updated = []
    for item in Item.objects.filter(checkin__completed_at__isnull=False).iterator():
        category = scoring.category_for(item.question_text)
        if category is None:
            continue
        item.category = category
        item.score = scoring.score_for(item.question_text, item.answer)
        updated.append(item)
    Item.objects.bulk_update(updated, ["category", "score"], batch_size=500)


class Migration(migrations.Migration):

    dependencies = [
        ("checkins", "0004_add_score_snapshot"),
    ]

    operations = [
        migrations.RunPython(backfill_scores, migrations.RunPython.noop),
    ]