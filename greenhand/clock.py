"""The app's notion of "today".

Every app reads the date from here instead of calling timezone.localdate() directly, so tests and demo
data have one place to pin it. Weather is live (weather/services.py), so this is the real date.
"""
from django.utils import timezone


def today():
    return timezone.localdate()


def now():
    """The current time. Kept so callers that stamp events (resolved, first harvest …) need no change."""
    return timezone.now()
