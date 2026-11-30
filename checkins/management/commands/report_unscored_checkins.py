from collections import Counter

from django.core.management.base import BaseCommand

from checkins.models import CheckInQuestion


class Command(BaseCommand):
    help = (
        "List completed check-in answers that have no score (the question or "
        "answer is not in the approved scoring table). Prints no student data."
    )

    def handle(self, *args, **options):
        items = CheckInQuestion.objects.filter(
            checkin__completed_at__isnull=False, score__isnull=True
        )
        total = items.count()
        if not total:
            self.stdout.write(self.style.SUCCESS("Every completed answer has a score."))
            return

        counts = Counter(items.values_list("question_text", "answer"))
        affected = items.values("checkin_id").distinct().count()
        self.stdout.write(
            f"{total} answers in {affected} check-ins could not be scored "
            "(they are left unscored, never counted as 0):\n"
        )
        for (question, answer), n in counts.most_common():
            self.stdout.write(f"  {n:>4} x  {question!r}  ->  {answer!r}")