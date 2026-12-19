from django.db.models.signals import m2m_changed, post_delete, post_save
from django.dispatch import receiver

from apps.accounts.models import Role, User

from .catalog_cache import invalidate_catalog
from .models import City, Facility, FacilityPhoto, FacilitySport, Sport


@receiver([post_save, post_delete], sender=City)
@receiver([post_save, post_delete], sender=Sport)
@receiver([post_save, post_delete], sender=Facility)
@receiver([post_save, post_delete], sender=FacilityPhoto)
@receiver([post_save, post_delete], sender=FacilitySport)
def catalog_record_changed(sender, using, raw=False, **kwargs):
    if not raw:
        invalidate_catalog(using)


@receiver(m2m_changed, sender=FacilitySport)
def facility_sport_changed(sender, action, using, **kwargs):
    if action == "post_add":
        # Adds through a many-to-many manager use bulk_create and skip post_save.
        invalidate_catalog(using)


@receiver(post_save, sender=User)
def owner_changed(sender, instance, update_fields, using, raw=False, **kwargs):
    if not raw and instance.role == Role.OWNER and (
        update_fields is None or {"role", "owner_status", "is_active"} & update_fields
    ):
        invalidate_catalog(using)
