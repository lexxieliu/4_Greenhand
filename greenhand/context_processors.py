"""Context shared by every template (header, sidebar, notifications, weather chip)."""
from django.conf import settings
from notifications.services import panel
from weather.services import weather_for

from . import clock
from . import mock_data as data


def _real_user(request):
    """Header/sidebar identity for a signed-in user (the rest of the shell still runs on mock data)."""
    from plants.selectors import user_zone
    from userprofile.models import GrowingLocation, Profile
    user = request.user
    profile = Profile.objects.filter(user=user).first()
    location = GrowingLocation.objects.filter(user=user).first()
    name = (profile and profile.display_name) or user.username
    gh_user = {
        "display_name": name,
        "username": user.username,
        "initial": name[:1].upper(),
        "avatar_url": profile.avatar.url if profile and profile.avatar else "",
        "experience_level": profile.get_experience_level_display() if profile else "",
        "space_type": (profile.get_space_type_display() if profile else "") or "Space not set",
        "sunlight_level": (profile.get_sunlight_level_display() if profile else "") or "Sun not set",
    }
    gh_location = None
    if location:
        label = ", ".join(part for part in (location.city, location.region) if part)
        gh_location = {**data.LOCATION, "city": location.city, "region": location.region, "label": label,
                       "hardiness_zone": user_zone(user)}
    return gh_user, gh_location


def app_shell(request):
    match = getattr(request, "resolver_match", None)
    notifications, unread = panel(request.user) if request.user.is_authenticated else ([], 0)
    usage = data.TUTOR_USAGE
    gh_user, gh_location = _real_user(request) if request.user.is_authenticated else (None, None)
    weather = weather_for(request.user) if hasattr(request, "user") else None
    return {
        "gh_today": clock.today(),
        "gh_user": gh_user or data.USER,
        "gh_location": gh_location or data.LOCATION,
        "gh_weather_now": weather["current"] if weather else None,
        "gh_notifications": notifications,
        "gh_unread": unread,
        "gh_google_enabled": bool(settings.GOOGLE_CLIENT_ID and settings.GOOGLE_CLIENT_SECRET),
        "gh_tutor": {**usage, "pct": round(usage["used"] / usage["limit"] * 100)},
        # e.g. "garden:dashboard" — used to mark the current nav item
        "nav": f"{match.namespace}:{match.url_name}" if match else "",
    }
