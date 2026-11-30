"""Plant catalog tests. Run with: python manage.py test --settings=greenhand.settings.test"""
from datetime import date, timedelta
from io import StringIO
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from garden.models import UserPlant
from greenhand.clock import today
from greenhand.users import DEMO_USERNAME
from userprofile.models import GrowingLocation

from . import selectors, services
from .models import Plant, PlantProblemSummary


class CatalogTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_plants", stdout=StringIO())


class SeedTests(CatalogTestCase):
    def test_seeds_fifty_plants_once(self):
        call_command("seed_plants", stdout=StringIO())             # running again updates, never duplicates
        self.assertEqual(Plant.objects.count(), 50)
        basil = Plant.objects.get(slug="basil")
        self.assertEqual((basil.harvest_mode, basil.planting_months["5b"]), ("continuous", [5, 6, 7]))
        self.assertEqual(basil.problem_summaries.count(), 3)
        self.assertEqual(PlantProblemSummary.objects.filter(plant=basil).count(), 3)


@patch("plants.services.today", return_value=date(2026, 10, 13))
class SuitabilityTests(CatalogTestCase):
    """Pinned to Oct 13 in zone 5b, because suitability depends on the month."""

    def suit(self, slug):
        return services.suitability(selectors.plant_dict(Plant.objects.get(slug=slug)))["level"]

    def test_badges(self, _today):
        self.assertEqual(self.suit("lettuce"), "great")          # sown in October in zone 5b
        self.assertEqual(self.suit("microgreens"), "great")      # indoors all year
        self.assertEqual(self.suit("basil"), "care")             # out of season, but can grow indoors
        self.assertEqual(self.suit("cherry-tomato"), "no")       # out of season and not indoor-friendly


class ZoneTests(CatalogTestCase):
    def test_other_zones_shift_planting_months(self):
        basil, garlic = Plant.objects.get(slug="basil"), Plant.objects.get(slug="garlic")
        self.assertEqual(selectors.planting_months(basil, "5b"), ([5, 6, 7], False))
        self.assertEqual(selectors.planting_months(basil, "6a"), ([5, 6, 7], True))      # half a zone: no shift
        self.assertEqual(selectors.planting_months(basil, "9b"), ([3, 4, 5], True))      # 4 zones warmer: spring 2 months earlier
        self.assertEqual(selectors.planting_months(basil, "3b"), ([6, 7, 8], True))      # 2 zones colder: a month later
        self.assertEqual(selectors.planting_months(garlic, "9b")[0], [1, 12])             # Oct-Nov fall planting moves later

    def test_user_zone_comes_from_their_location(self):
        user = User.objects.create_user("grower")
        self.assertEqual(selectors.user_zone(user), "5b")                                 # no location yet
        GrowingLocation.objects.create(user=user, city="Austin", latitude="30.27", longitude="-97.74", hardiness_zone="9a")
        self.assertEqual(selectors.user_zone(user), "9a")
        dict_ = selectors.plant_dict(Plant.objects.get(slug="basil"), "9a")
        self.assertEqual((dict_["zone"], dict_["zone_estimated"], dict_["planting_months"]), ("9a", True, [3, 4, 5]))


class FilterTests(CatalogTestCase):
    def slugs(self, **params):
        return {p["slug"] for p in services.filter_catalog(params, {})}

    def test_filters(self):
        self.assertTrue(self.slugs(category="herb") >= {"basil", "mint", "thyme"})
        self.assertNotIn("cherry-tomato", self.slugs(category="herb"))
        self.assertTrue(all(p["difficulty"] == "hard" for p in services.filter_catalog({"difficulty": "hard"}, {})))
        self.assertEqual(self.slugs(q="ocimum"), {"basil"})
        self.assertNotIn("zucchini", self.slugs(indoor="1"))
        self.assertIn("garlic", self.slugs(season="fall"))
        self.assertTrue(all(p["suitability"]["level"] == "great" for p in services.filter_catalog({"suitable": "1"}, {})))

    def test_unpublished_plants_are_hidden(self):
        Plant.objects.filter(slug="basil").update(is_published=False)
        self.assertNotIn("basil", self.slugs())
        self.client.force_login(User.objects.create_user("browser", "browser@example.com", "pass12345"))
        self.assertEqual(self.client.get(reverse("plants:detail", args=["basil"])).status_code, 404)


class PageTests(CatalogTestCase):
    def setUp(self):
        self.client.force_login(User.objects.create_user("browser", "browser@example.com", "pass12345"))

    def sign_in(self):
        user = User.objects.create_user(username=DEMO_USERNAME, password="pass12345")
        self.client.force_login(user)
        return user

    def test_list_and_detail_render(self):
        self.assertContains(self.client.get(reverse("plants:list"), {"category": "fruit"}), "Blueberries")
        detail = self.client.get(reverse("plants:detail", args=["raspberries"]))   # no germination data
        self.assertContains(detail, "Raspberries")
        self.assertContains(detail, "Japanese beetles")

    def test_start_growing_saves_the_plant_with_a_schedule(self):
        self.sign_in()
        response = self.client.post(reverse("plants:start", args=["kale"]), {
            "planted_on": today().isoformat(), "start_method": "seed", "setting": "outdoor", "nickname": "Winter kale",
        })
        user_plant = UserPlant.objects.get(user__username=DEMO_USERNAME, nickname="Winter kale")
        self.assertRedirects(response, f"{reverse('garden:my_garden')}#plant={user_plant.pk}", fetch_redirect_response=False)
        self.assertEqual(user_plant.reminders.count(), 2)

    def test_start_growing_rejects_bad_dates(self):
        self.sign_in()
        too_far = (today() + timedelta(days=400)).isoformat()
        response = self.client.post(reverse("plants:start", args=["kale"]), {"planted_on": too_far, "start_method": "seed",
                                                                              "setting": "outdoor"}, follow=True)
        self.assertContains(response, "next 12 months")
        self.assertFalse(UserPlant.objects.exists())
        self.assertEqual(self.client.post(reverse("plants:start", args=["no-such-plant"]), {}).status_code, 404)

    def test_in_garden_shows_on_the_plant_page(self):
        UserPlant.objects.create(user=self.sign_in(), plant=Plant.objects.get(slug="mint"), nickname="Tea mint",
                                 planted_on=today(), watering_interval_days=3, status="growing")
        self.assertContains(self.client.get(reverse("plants:detail", args=["mint"])), "Tea mint")

    def test_start_growing_needs_sign_in(self):
        self.client.logout()
        response = self.client.post(reverse("plants:start", args=["kale"]), {
            "planted_on": today().isoformat(), "start_method": "seed", "setting": "outdoor"})
        self.assertEqual(response.status_code, 302)
        self.assertFalse(UserPlant.objects.exists())
