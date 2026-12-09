import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / 'linux'))
from location_bridge import validate_location


class LocationValidation(unittest.TestCase):
    def test_valid_coordinates_preserve_zero(self):
        self.assertEqual(validate_location({'latitude': 0, 'longitude': 0, 'accuracy': 25000}),
                         {'latitude': 0, 'longitude': 0, 'accuracy': 25000})

    def test_invalid_coordinates_are_rejected(self):
        for key, value in [('latitude', 91), ('longitude', -181), ('accuracy', -1),
                           ('latitude', float('nan')), ('longitude', float('inf')),
                           ('latitude', True), ('latitude', '41.88')]:
            location = {'latitude': 41.88, 'longitude': -87.63, 'accuracy': 25000}
            location[key] = value
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                validate_location(location)


if __name__ == '__main__':
    unittest.main()
