from django.core.management.base import BaseCommand

from userprofile.models import GrowingLocation
from userprofile.services import lookup_hardiness_zone


class Command(BaseCommand):
    help = "Derive the hardiness zone for growing locations that do not have one yet (e.g. saved before zones existed)."

    def handle(self, *args, **options):
        missing = GrowingLocation.objects.filter(hardiness_zone="")
        filled = 0
        for location in missing:
            zone = lookup_hardiness_zone(location.latitude, location.longitude)
            if zone:
                location.hardiness_zone = zone
                location.save(update_fields=["hardiness_zone"])
                filled += 1
                self.stdout.write(f"{location}: zone {zone}")
        self.stdout.write(self.style.SUCCESS(f"Filled {filled} of {missing.count() + filled} locations."))
