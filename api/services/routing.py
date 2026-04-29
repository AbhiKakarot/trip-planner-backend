# api/services/routing.py
import requests
import logging
from math import ceil

logger = logging.getLogger(__name__)

OSRM_URL = "https://router.project-osrm.org/route/v1/driving"

def meters_to_miles(meters):
    return meters * 0.000621371

def seconds_to_hours(seconds):
    return seconds / 3600.0

def get_route_segments(locations):
    """
    Takes a list of (lat, lng, name) tuples and returns route segments.
    Each segment: {
        'from': name,
        'to': name,
        'from_coords': (lat, lng),
        'to_coords': (lat, lng),
        'distance_miles': float,
        'driving_hours': float,
        'geometry': list of [lng, lat] pairs or None
    }
    """
    # Build OSRM coordinates string: lng,lat;lng,lat;...
    coords_str = ";".join([f"{lng},{lat}" for lat, lng, _ in locations])

    params = {
        'overview': 'full',
        'geometries': 'geojson',
        'steps': 'false',
    }

    try:
        resp = requests.get(f"{OSRM_URL}/{coords_str}", params=params, timeout=30)
        resp.raise_for_status()
        data = resp.json()

        if data['code'] != 'Ok':
            raise ValueError(f"OSRM routing failed: {data.get('message', 'Unknown error')}")

        route = data['routes'][0]
        legs = route['legs']
        geometry = route['geometry']['coordinates']

        segments = []
        cumulative_distance = 0

        for i, leg in enumerate(legs):
            dist_miles = meters_to_miles(leg['distance'])
            drive_hours = seconds_to_hours(leg['duration'])
            cumulative_distance += dist_miles

            segments.append({
                'from': locations[i][2],
                'to': locations[i+1][2],
                'from_coords': (locations[i][0], locations[i][1]),
                'to_coords': (locations[i+1][0], locations[i+1][1]),
                'distance_miles': round(dist_miles, 1),
                'driving_hours': round(drive_hours, 2),
                'cumulative_distance_miles': round(cumulative_distance, 1),
            })

        logger.info(f"Routing: {len(segments)} segments, total {cumulative_distance:.1f} miles")
        return segments, geometry

    except requests.RequestException as e:
        logger.error(f"OSRM request failed: {e}")
        raise ValueError("Routing service unavailable. Please try again later.")