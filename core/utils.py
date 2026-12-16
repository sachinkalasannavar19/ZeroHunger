"""
core/utils.py
Shared helper functions for Surplus Food Connect.
Contains the Haversine formula to calculate straight-line distance between two map pins.
"""

import math


def haversine_distance_km(lat1, lng1, lat2, lng2):
    """
    Calculates the straight-line distance (in kilometres) between two GPS points
    on Earth using the Haversine formula.

    Example:
        >>> round(haversine_distance_km(12.9716, 77.5946, 12.2958, 76.6394), 1)
        127.9
    """
    # Step 1: Average radius of the Earth in kilometres.
    earth_radius_km = 6371.0

    # Step 2: Convert all latitude and longitude values from degrees to radians,
    # because Python's math.sin and math.cos functions expect radians.
    lat1_rad = math.radians(lat1)
    lng1_rad = math.radians(lng1)
    lat2_rad = math.radians(lat2)
    lng2_rad = math.radians(lng2)

    # Step 3: Find the difference in latitude and longitude (in radians).
    delta_lat = lat2_rad - lat1_rad
    delta_lng = lng2_rad - lng1_rad

    # Step 4: Apply the Haversine formula to find the square of half the chord length.
    a = (
        math.sin(delta_lat / 2) ** 2
        + math.cos(lat1_rad) * math.cos(lat2_rad) * (math.sin(delta_lng / 2) ** 2)
    )

    # Step 5: Compute the central angle (in radians) between the two points.
    central_angle = 2 * math.asin(math.sqrt(a))

    # Step 6: Multiply the central angle by Earth's radius to get distance in km.
    distance_km = earth_radius_km * central_angle
    return distance_km
