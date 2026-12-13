"""Settings for the fuel route API.

This project does not need a database, login or admin, so the settings are small.
"""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "dev-only-change-me")
DEBUG = os.environ.get("DJANGO_DEBUG", "1") == "1"
ALLOWED_HOSTS = os.environ.get("DJANGO_ALLOWED_HOSTS", "*").split(",")

INSTALLED_APPS = [
    "django.contrib.staticfiles",
    "routing",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.middleware.common.CommonMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {"context_processors": ["django.template.context_processors.request"]},
    },
]

WSGI_APPLICATION = "config.wsgi.application"

# No models are used, but Django wants a DATABASES setting.
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "db.sqlite3",
    }
}

# Cache is used to keep the routing API response, so one route is fetched once.
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "fuelroute",
    }
}

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = False
USE_TZ = True
STATIC_URL = "static/"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# ---------------------------------------------------------------------------
# Fuel route settings
# ---------------------------------------------------------------------------
FUEL_ROUTE = {
    # Free routing API. No key needed. Called once per new route.
    "OSRM_URL": os.environ.get("OSRM_URL", "https://router.project-osrm.org"),
    "OSRM_TIMEOUT_SECONDS": 25,
    # Vehicle from the assignment.
    "MAX_RANGE_MILES": 500.0,
    "MILES_PER_GALLON": 10.0,
    # Stations within this distance of the route are candidates. A wider search finds
    # cheaper stations just off the highway; the KD-tree lookup stays fast either way.
    "MAX_OFF_ROUTE_MILES": 10.0,
    # Cache time for a fetched route (seconds).
    "ROUTE_CACHE_SECONDS": 60 * 60 * 24,
    # Where the geocoded stations file is written and read.
    "STATIONS_FILE": BASE_DIR / "data" / "stations.csv",
}
