"""Read queries for the plant catalog.

catalog() returns plain dicts in the shape the templates, the My Garden script, the tutor and the
community feed already use (the former mock_data.CATALOG), built from the Plant table.
"""
from userprofile.models import GrowingLocation

from .models import Plant

BASE_ZONE = "5b"          # the zone plants.json planting_months are written for

# Card icon and gradient by category (display only, so not stored per plant)
STYLE = {
    "herb": ("i-leaf", "from-lime-200 to-emerald-300 text-forest"),
    "leafy_green": ("i-leaf", "from-emerald-100 to-green-300 text-forest"),
    "vegetable": ("i-sprout", "from-lime-100 to-emerald-200 text-forest"),
    "fruit": ("i-apple", "from-orange-200 to-red-300 text-red-800"),
    "root": ("i-sprout", "from-orange-100 to-amber-300 text-orange-800"),
    "legume": ("i-seed", "from-lime-100 to-green-300 text-forest"),
}


def user_zone(user):
    """The user's hardiness zone, saved with their growing location; BASE_ZONE when it is not known."""
    location = GrowingLocation.objects.filter(user=user).first() if user and user.is_authenticated else None
    return (location and location.hardiness_zone) or BASE_ZONE


def _zone_index(zone):
    """'1a' -> 0, '5b' -> 9, '13b' -> 25 (half-zone steps)."""
    return (int(zone[:-1]) - 1) * 2 + (zone[-1] == "b")


def planting_months(plant, zone):
    """Planting months for a zone. Without data for that zone, shift the BASE_ZONE months: frost dates move
    about 2 weeks per zone, so 2 zones warmer ≈ spring planting a month earlier and fall planting a month later
    (colder zones the other way). Returns (months, estimated)."""
    if zone in plant.planting_months:
        return plant.planting_months[zone], False
    base = plant.planting_months.get(BASE_ZONE, [])
    shift = round((_zone_index(zone) - _zone_index(BASE_ZONE)) / 4)
    if not shift:
        return base, zone != BASE_ZONE
    shifted = {(m - 1 - shift) % 12 + 1 if m <= 7 else (m - 1 + shift) % 12 + 1 for m in base}   # Jan-Jul = spring
    return sorted(shifted), True


def _float(value):
    return float(value) if value is not None else None


def plant_dict(plant, zone=BASE_ZONE):
    icon, grad = STYLE[plant.category]
    months, estimated = planting_months(plant, zone)
    return {
        "id": plant.plant_id,
        "published": plant.is_published,
        "slug": plant.slug,
        "common_name": plant.common_name,
        "scientific_name": plant.scientific_name,
        "category": plant.category,
        "difficulty": plant.difficulty,
        "description": plant.description,
        "sunlight_requirement": plant.sunlight_requirement,
        "watering_interval_days": plant.watering_interval_days,
        "min_temp_c": _float(plant.min_temp_c),
        "max_temp_c": _float(plant.max_temp_c),
        "frost_tolerant": plant.frost_tolerant,
        "frost_threshold_c": _float(plant.frost_threshold_c),
        "days_to_germination": [plant.days_to_germination_min, plant.days_to_germination_max],
        "days_to_harvest": [plant.days_to_harvest_min, plant.days_to_harvest_max],
        "spacing_cm": plant.spacing_cm,
        "container_friendly": plant.container_friendly,
        "indoor_friendly": plant.indoor_friendly,
        "harvest_mode": plant.harvest_mode,
        "planting_months": months,
        "zone": zone,
        "zone_estimated": estimated,
        "care": plant.care_tips,
        "problems": [
            {"name": p.problem_name, "symptoms": p.symptoms, "solution": p.solution, "source_count": p.source_count}
            for p in plant.problem_summaries.all()
        ],
        "icon": icon,
        "grad": grad,
    }


def published_plants():
    return Plant.objects.filter(is_published=True).prefetch_related("problem_summaries")


def catalog(zone=BASE_ZONE):
    return [plant_dict(p, zone) for p in published_plants()]


def catalog_by_slug(zone=BASE_ZONE):
    """Every plant by slug, unpublished ones included, so plants already in a garden always resolve."""
    return {p.slug: plant_dict(p, zone) for p in Plant.objects.prefetch_related("problem_summaries")}


def get_plant(slug):
    """The published Plant with this slug, or None."""
    return published_plants().filter(slug=slug).first()
