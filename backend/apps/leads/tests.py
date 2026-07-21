from django.test import TestCase

from apps.leads.geo import detect_country_language


class GeoTests(TestCase):
    def test_germany_maps_to_german(self):
        self.assertEqual(detect_country_language("Torstr. 1, 10119 Berlin, Germany"), ("DE", "de"))

    def test_poland_maps_to_polish(self):
        self.assertEqual(detect_country_language("ul. Długa 5, Poznań, Poland"), ("PL", "pl"))

    def test_localized_country_name(self):
        self.assertEqual(detect_country_language("Ringstraße 3, Wien, Österreich"), ("AT", "de"))

    def test_country_before_trailing_region(self):
        self.assertEqual(detect_country_language("X, Berlin, Germany, Europe")[1], "de")

    def test_unknown_country_defaults_to_english(self):
        self.assertEqual(detect_country_language("123 Main St, Springfield"), ("", "en"))

    def test_blank_address(self):
        self.assertEqual(detect_country_language(""), ("", "en"))
