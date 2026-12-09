"""Validate the approximate geographic coordinates of the configured exit."""
import math


def validate_location(value):
    if not isinstance(value, dict):
        raise ValueError('location_required')
    for key, minimum, maximum in (('latitude', -90, 90), ('longitude', -180, 180),
                                   ('accuracy', 0, 1000000)):
        number = value.get(key)
        if type(number) not in (int, float) or not math.isfinite(number) or not minimum <= number <= maximum:
            raise ValueError('invalid_location_' + key)
    return {key: value[key] for key in ('latitude', 'longitude', 'accuracy')}

