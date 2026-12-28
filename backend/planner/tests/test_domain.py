import numpy as np
from django.test import SimpleTestCase

from planner.domain.checkpoints import plan_checkpoints
from planner.domain.geo import Track, haversine_miles, nearest, overlap, simplify
from planner.domain.recommend import RouteScore, recommend
from planner.domain.risk import Risk


def straight_track(miles, seconds, lat=40.0):
    """A west-east track; the first half is driven twice as fast as the second."""
    n = 101
    lon = -100 + np.linspace(0, miles / (69 * np.cos(np.radians(lat))), n)
    time = np.interp(np.linspace(0, 1, n), [0, 0.5, 1], [0, seconds / 3, seconds])
    return Track(np.stack([np.full(n, lat), lon], axis=1), np.linspace(0, miles, n), time)


class GeoTests(SimpleTestCase):
    def test_known_distance(self):
        chicago, dallas = np.array([41.8781, -87.6298]), np.array([32.7767, -96.7970])
        self.assertAlmostEqual(float(haversine_miles(chicago, dallas)), 803, delta=3)

    def test_nearest_matches_haversine(self):
        points = np.array([[40.0, -100.0], [35.0, -90.0]])
        targets = np.array([[40.1, -100.1], [36.0, -90.0], [30.0, -80.0]])
        index, distance = nearest(points, targets)
        self.assertEqual(index.tolist(), [0, 1])
        np.testing.assert_allclose(distance, haversine_miles(points, targets[index]), atol=1e-3)

    def test_simplify_drops_collinear_points_and_keeps_corners(self):
        line = np.array([[40, -100], [40, -99.5], [40, -99], [40.5, -99]])
        self.assertEqual(simplify(line, 0.1).tolist(), [[40, -100], [40, -99], [40.5, -99]])

    def test_overlap(self):
        track = straight_track(100, 6000)
        self.assertEqual(overlap(track, track), 1)
        self.assertEqual(overlap(track, straight_track(100, 6000, lat=41)), 0)


class CheckpointTests(SimpleTestCase):
    def test_every_interval_plus_the_destination(self):
        plan = plan_checkpoints(straight_track(60, 3600), 25)
        self.assertEqual(plan.mile.tolist(), [0, 25, 50, 60])

    def test_eta_follows_the_speed_of_each_stretch(self):
        plan = plan_checkpoints(straight_track(100, 5400), 50)
        np.testing.assert_allclose(plan.seconds, [0, 1800, 5400])

    def test_covered_miles_add_up_to_the_route(self):
        for miles in (3, 60, 100, 101, 487.3):
            for interval in (10, 25, 50):
                plan = plan_checkpoints(straight_track(miles, 3600), interval)
                self.assertAlmostEqual(plan.covered_miles.sum(), miles)
                self.assertEqual(plan.mile[-1], miles)

    def test_no_near_duplicate_of_the_destination(self):
        self.assertEqual(plan_checkpoints(straight_track(101, 1), 25).mile.tolist()[-2:], [75, 101])


def score(severe=0, high=0, average=0.0, minutes=600, no_travel=0):
    return RouteScore(no_travel, severe, high, average, minutes)


class RecommendationTests(SimpleTestCase):
    def best(self, *scores):
        return recommend(list(scores), [s.no_travel_miles > 0 for s in scores]).best

    def test_criteria_apply_in_the_order_of_the_brief(self):
        self.assertEqual(self.best(score(severe=10), score(severe=5, high=99, minutes=999)), 1)
        self.assertEqual(self.best(score(high=10), score(high=5, average=3, minutes=999)), 1)
        self.assertEqual(self.best(score(average=0.5), score(average=0.2, minutes=999)), 1)
        self.assertEqual(self.best(score(minutes=600), score(minutes=590)), 1)

    def test_a_no_travel_route_loses_to_any_other(self):
        self.assertEqual(self.best(score(no_travel=1), score(severe=300, minutes=999)), 1)

    def test_a_no_travel_stretch_that_rounds_to_zero_miles_still_vetoes(self):
        self.assertEqual(recommend([score(), score(severe=300)], [True, False]).best, 1)

    def test_nothing_is_recommended_when_every_route_is_no_travel(self):
        result = recommend([score(no_travel=9), score(no_travel=2)], [True, True])
        self.assertIsNone(result.best)
        self.assertEqual(result.order, [1, 0])

    def test_reason_names_the_deciding_criterion(self):
        reason = recommend([score(high=10), score(high=30)], [False, False]).reason
        self.assertIn("fewest High miles: 10 vs 30", reason)

    def test_score_weights_risk_by_miles(self):
        result = RouteScore.of([Risk.LOW, Risk.SEVERE], [75, 25], 3600)
        self.assertEqual((result.severe_miles, result.average_risk, result.minutes), (25, 0.75, 60))
