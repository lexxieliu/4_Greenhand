import json
import uuid
from datetime import date
from io import BytesIO
import urllib.error
import urllib.parse
import urllib.request

from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.db import transaction
from PIL import Image, ImageOps

GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"
GEOCODING_TIMEOUT = 5


class GeocodingError(Exception):
    """The place lookup service could not be reached or returned something unusable."""


def search_places(query, count=5):
    """Look up cities by name with Open-Meteo geocoding (PRD 6.1, no API key).

    Returns [{"city", "region", "country_code", "latitude", "longitude", "timezone", "label"}].
    Coordinates are rounded to 2 decimals (~1 km): city precision is enough and stays private.
    """
    url = f"{GEOCODING_URL}?{urllib.parse.urlencode({'name': query, 'count': count, 'language': 'en', 'format': 'json'})}"
    try:
        with urllib.request.urlopen(url, timeout=GEOCODING_TIMEOUT) as response:
            payload = json.load(response)
    except (urllib.error.URLError, TimeoutError, ValueError) as exc:
        raise GeocodingError(str(exc)) from exc

    places = []
    for item in payload.get("results") or []:
        try:
            place = {
                "city": item["name"],
                "region": item.get("admin1", ""),
                "country_code": item.get("country_code", ""),
                "latitude": round(item["latitude"], 2),
                "longitude": round(item["longitude"], 2),
                "timezone": item.get("timezone", ""),
            }
        except (KeyError, TypeError):
            continue
        place["label"] = ", ".join(part for part in (place["city"], place["region"], item.get("country", "")) if part)
        places.append(place)
    return places


CLIMATE_URL = "https://archive-api.open-meteo.com/v1/archive"
CLIMATE_YEARS = 10
CLIMATE_TIMEOUT = 10


def zone_from_low_f(low_f):
    """USDA zone for an average yearly minimum in °F: 1a starts at -60 °F, every 5 °F is half a zone."""
    half = min(max(int((low_f + 60) // 5), 0), 25)          # clamp to 1a..13b
    return f"{half // 2 + 1}{'ab'[half % 2]}"


def lookup_hardiness_zone(latitude, longitude):
    """Estimate the USDA hardiness zone from the last 10 full years of daily lows (Open-Meteo historical
    weather, no API key). The zone is the average of each year's coldest night. Gridded data smooths extremes,
    so it can be about half a zone off. Returns "" if the service is unreachable."""
    last_year = date.today().year - 1
    query = urllib.parse.urlencode({
        "latitude": latitude, "longitude": longitude, "daily": "temperature_2m_min", "timezone": "auto",
        "start_date": f"{last_year - CLIMATE_YEARS + 1}-01-01", "end_date": f"{last_year}-12-31",
    })
    try:
        with urllib.request.urlopen(f"{CLIMATE_URL}?{query}", timeout=CLIMATE_TIMEOUT) as response:
            daily = json.load(response)["daily"]
        lows = {}
        for day, low in zip(daily["time"], daily["temperature_2m_min"]):
            if low is not None:
                year = day[:4]
                lows[year] = min(low, lows.get(year, low))
    except (urllib.error.URLError, TimeoutError, ValueError, KeyError, TypeError):
        return ""
    if not lows:
        return ""
    low_c = sum(lows.values()) / len(lows)
    return zone_from_low_f(low_c * 9 / 5 + 32)


AVATAR_MAX_BYTES = 10 * 1024 * 1024  # PRD 6.6: image uploads max 10 MB
AVATAR_FORMATS = {"JPEG", "PNG", "WEBP"}
AVATAR_SIZE = 512


def clean_avatar(upload):
    """Validate an uploaded avatar and return a re-encoded JPEG with all metadata removed.

    Re-encoding drops EXIF (including GPS, PRD 2.2 privacy), and the image is shrunk to 512 px.
    Raises ValueError with a user-facing message.
    """
    if upload.size > AVATAR_MAX_BYTES:
        raise ValueError("That image is over 10 MB. Choose a smaller one.")
    try:
        image = Image.open(upload)
        if image.format not in AVATAR_FORMATS:
            raise ValueError("Upload a JPEG, PNG, or WebP image.")
        image = ImageOps.exif_transpose(image).convert("RGB")
    except (OSError, Image.DecompressionBombError) as exc:
        raise ValueError("We couldn't read that image. Try a different file.") from exc
    image.thumbnail((AVATAR_SIZE, AVATAR_SIZE))
    buffer = BytesIO()
    image.save(buffer, "JPEG", quality=85)
    return ContentFile(buffer.getvalue(), name=f"{uuid.uuid4().hex}.jpg")


def delete_account(user):
    """Erase the user, everything they own (database rows cascade) and their uploaded photos (PRD privacy).
    Anonymous analytics events stay, with the user link cleared. Files go only once the delete committed."""
    from community.models import PostImage
    from garden.models import Harvest, Problem, TimelineEntry
    from tutor.models import Diagnosis

    from .models import Profile

    files = [Profile.objects.filter(user=user).values_list("avatar", flat=True)]
    files += [TimelineEntry.objects.filter(user_plant__user=user).values_list("photo", flat=True),
              Problem.objects.filter(user_plant__user=user).values_list("photo", flat=True),
              Harvest.objects.filter(user_plant__user=user).values_list("photo", flat=True),
              Diagnosis.objects.filter(user=user).values_list("image", flat=True),
              PostImage.objects.filter(post__author=user).values_list("image", flat=True)]
    names = [name for rows in files for name in rows if name]
    with transaction.atomic():
        user.delete()
        transaction.on_commit(lambda: [default_storage.delete(name) for name in names])
