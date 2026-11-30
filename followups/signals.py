from django.db.models.signals import post_save
from django.dispatch import receiver

from appointments.models import Appointment

from .services import release_cancelled_appointment


@receiver(post_save, sender=Appointment)
def appointment_saved(sender, instance, **kwargs):
    # A student (or any staff member) cancelled an appointment that belongs to a
    # follow-up: put the follow-up back to Pending instead of leaving it stale.
    if instance.status == Appointment.Status.CANCELLED:
        release_cancelled_appointment(instance)
