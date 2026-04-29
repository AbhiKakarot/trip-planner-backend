# api/services/geocoding.py
import requests
import logging

logger = logging.getLogger(__name__)

NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"

def geocode_location(location_name):
    """
    Convert a location string (e.g., "Chicago, IL") to lat/lng using Nominatim.
    Returns (lat, lng, display_name) or raises ValueError if not found.
    """
    params = {
        'q': location_name,
        'format': 'json',
        'limit': 1,
        'addressdetails': 0,
    }
    headers = {
        'User-Agent': 'HOS-Trip-Planner/1.0 (educational project)',
    }

    try:
        resp = requests.get(NOMINATIM_URL, params=params, headers=headers, timeout=10)
        resp.raise_for_status()
        data = resp.json()

        if not data:
            raise ValueError(f"Location not found: '{location_name}'")

        lat = float(data[0]['lat'])
        lng = float(data[0]['lon'])
        name = data[0].get('display_name', location_name)

        logger.info(f"Geocoded '{location_name}' → ({lat}, {lng})")
        return lat, lng, name

    except requests.RequestException as e:
        logger.error(f"Nominatim request failed for '{location_name}': {e}")
        raise ValueError(f"Geocoding service unavailable. Please try again later.")