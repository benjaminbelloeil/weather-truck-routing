import numpy as np
from django.test import SimpleTestCase

from planner.domain.risk import Conditions, Risk, classify, risk_scores, wind_risk


def level(wind=0.0, rain=0.0, snow=0.0, load=0):
    return classify(Conditions(wind, rain, snow), load).level


class ThresholdTests(SimpleTestCase):
    """Each row of the brief's risk table, on both sides of every edge."""

    def check(self, condition, expected):
        for value, risk in expected:
            with self.subTest(**{condition: value}):
                self.assertIs(level(**{condition: value}), risk)

    def test_wind(self):
        self.check(
            "wind",
            [
                (0, Risk.LOW),
                (24.9, Risk.LOW),
                (25, Risk.MODERATE),
                (34.9, Risk.MODERATE),
                (35, Risk.HIGH),
                (44.9, Risk.HIGH),
                (45, Risk.SEVERE),
                (54.9, Risk.SEVERE),
                (55, Risk.NO_TRAVEL),
            ],
        )

    def test_rain(self):
        self.check(
            "rain",
            [
                (0.09, Risk.LOW),
                (0.10, Risk.MODERATE),
                (0.25, Risk.HIGH),
                (0.50, Risk.SEVERE),
                (1.00, Risk.SEVERE),  # No Travel is strictly above 1.00
                (1.01, Risk.NO_TRAVEL),
            ],
        )

    def test_snow(self):
        self.check(
            "snow",
            [
                (0.49, Risk.LOW),
                (0.5, Risk.MODERATE),
                (1.0, Risk.HIGH),
                (2.0, Risk.SEVERE),
                (3.0, Risk.SEVERE),  # No Travel is strictly above 3.0
                (3.01, Risk.NO_TRAVEL),
            ],
        )


class LoadRuleTests(SimpleTestCase):
    def test_no_travel_wind_applies_to_any_load(self):
        self.assertIs(wind_risk(55, 0), Risk.NO_TRAVEL)

    def test_severe_wind_is_no_travel_above_30000_lbs(self):
        self.assertIs(wind_risk(45, 30_000), Risk.SEVERE)
        self.assertIs(wind_risk(45, 30_001), Risk.NO_TRAVEL)

    def test_high_wind_is_severe_above_40000_lbs(self):
        self.assertIs(wind_risk(35, 40_000), Risk.HIGH)
        self.assertIs(wind_risk(35, 40_001), Risk.SEVERE)

    def test_load_does_not_change_moderate_wind_or_precipitation(self):
        self.assertIs(wind_risk(34, 80_000), Risk.MODERATE)
        self.assertIs(level(rain=0.6, load=80_000), Risk.SEVERE)


class AssessmentTests(SimpleTestCase):
    def test_overall_level_is_the_worst_condition(self):
        result = classify(Conditions(wind_mph=30, rain_in_hr=0.3, snow_in_hr=0), 0)
        self.assertIs(result.level, Risk.HIGH)
        self.assertEqual(result.drivers, ["rain"])

    def test_low_has_no_drivers(self):
        self.assertEqual(classify(Conditions(5, 0, 0), 0).drivers, [])


class ScoreTests(SimpleTestCase):
    def test_heatmap_scores_agree_with_the_checkpoint_levels(self):
        wind = np.arange(0, 70, 0.37)
        rain = np.arange(0, 1.4, 0.0073)
        snow = np.arange(0, 4, 0.023)
        for load in (0, 30_000, 30_001, 40_000, 40_001):
            scores = risk_scores(wind, rain, snow, load)
            for name, values in (("wind", wind), ("rain", rain), ("snow", snow)):
                expected = [level(**{name: v}, load=load) for v in values]
                actual = np.minimum(np.floor(scores[name] + 1e-9), 4).astype(int).tolist()
                self.assertEqual(actual, expected, f"{name} at {load} lbs")
