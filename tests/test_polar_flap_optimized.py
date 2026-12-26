import unittest
from types import SimpleNamespace

import numpy as np

from airfoileditor.model.polar_set import Polar, Polar_Flap_Optimized, _compute_pre_stall_branch, var


# Synthetic sample polars with a known bucket bottom. A flap angle f shifts the lift curve and the drag bucket
#   cl(alpha, f) = 0.1 * alpha + 0.2 + 0.04 * f          up to stall at alpha = 10
#   cd           = 0.006 + 0.02 * (cl - cl_opt(f))**2    with cl_opt(f) = 0.2 + 0.04 * f
# so the lowest cd of every sample is 0.006 at alpha = 0 and cl = cl_opt(f).

ANGLES      = [-10.0, -5.0, 0.0, 5.0, 10.0]
CL_OPT_BASE = 0.2
CL_OPT_SLOPE = 0.04



class TestPolarFlapOptimized(unittest.TestCase):

    def setUp(self):
        self.polars = [self.make_polar(angle) for angle in ANGLES]
        self.optimized = Polar_Flap_Optimized(self.polars, ANGLES)


    @staticmethod
    def make_polar(flap_angle, with_cp_min=True):
        alpha = np.round(np.linspace(-4, 14, 181), 10)
        cl_stall = .1 * 10 + CL_OPT_BASE + CL_OPT_SLOPE * flap_angle
        cl = np.where(alpha <= 10, .1 * alpha + CL_OPT_BASE + CL_OPT_SLOPE * flap_angle,
                      cl_stall - .1 * (alpha - 10))
        cd = .006 + .02 * (cl - CL_OPT_BASE - CL_OPT_SLOPE * flap_angle) ** 2

        polar = SimpleNamespace(isLoaded=True, error_occurred=False, alpha=alpha, cl=cl, cd=cd)
        polar._values = {var.ALPHA: alpha, var.CL: cl, var.CD: cd, var.CDP: .5 * cd,
                         var.CM: -.05 + .002 * alpha + .001 * flap_angle,
                         var.XTRT: np.full_like(alpha, .5), var.XTRB: np.full_like(alpha, .5)}
        if with_cp_min:
            polar._values[var.CP_MIN] = -cl
        polar._ofVar = lambda polar_var: Polar._ofVar(polar, polar_var)
        polar._pre_stall_branch = _compute_pre_stall_branch(polar)
        return polar


    def test_has_the_lowest_cd_point_of_every_sample(self):
        optimized = self.optimized

        for angle in ANGLES:
            with self.subTest(angle=angle):
                point = (optimized.flap_angle == angle) & np.isclose(optimized.cd, .006, atol=1e-12)

                self.assertEqual(point.sum(), 1)
                np.testing.assert_allclose(optimized.cl[point], CL_OPT_BASE + CL_OPT_SLOPE * angle, atol=1e-9)
                np.testing.assert_allclose(optimized.alpha[point], 0.0, atol=1e-9)


    def test_polar_goes_on_with_the_polars_of_the_extreme_angles(self):
        """Below the first and above the last point - up to cl_min and cl_max of those polars."""
        optimized = self.optimized
        cl_first  = CL_OPT_BASE + CL_OPT_SLOPE * ANGLES[0]
        cl_last   = CL_OPT_BASE + CL_OPT_SLOPE * ANGLES[-1]

        for angle, tail in ((ANGLES[0], optimized.cl < cl_first - 1e-9), (ANGLES[-1], optimized.cl > cl_last + 1e-9)):
            with self.subTest(angle=angle):
                cl_opt = CL_OPT_BASE + CL_OPT_SLOPE * angle

                self.assertTrue(tail.sum() > 10)
                np.testing.assert_array_equal(optimized.flap_angle[tail], angle)
                np.testing.assert_allclose(optimized.cd[tail], .006 + .02 * (optimized.cl[tail] - cl_opt) ** 2)

        self.assertAlmostEqual(optimized.cl[0], -.6)                        # cl_min of the first polar
        self.assertAlmostEqual(optimized.cl[-1], 1.6)                       # cl_max of the last polar


    def test_all_variables_belong_to_the_same_point(self):
        optimized = self.optimized

        np.testing.assert_allclose(optimized.cm, -.05 + .002 * optimized.alpha + .001 * optimized.flap_angle, atol=1e-12)
        np.testing.assert_allclose(optimized.cdp, .5 * optimized.cd)
        np.testing.assert_allclose(optimized.cp_min, -optimized.cl)


    def test_points_follow_the_cl_whatever_the_order_of_the_samples(self):
        order    = (3, 0, 4, 2, 1)
        shuffled = Polar_Flap_Optimized([self.polars[i] for i in order], [ANGLES[i] for i in order])

        self.assertTrue(np.all(np.diff(shuffled.cl) > 0))
        np.testing.assert_allclose(shuffled.cl, self.optimized.cl)
        np.testing.assert_array_equal(shuffled.flap_angle, self.optimized.flap_angle)


    def test_nothing_behind_cl_max_is_taken(self):
        """A low cd behind cl_max (deep stall) is no bottom of the bucket and no point of the polar."""
        polar = self.make_polar(0.0)
        polar.cd = polar.cd.copy()
        polar.cd[-1] = 1e-4                                                 # far behind cl_max
        polar._values[var.CD] = polar.cd

        optimized = Polar_Flap_Optimized([polar], [0.0])

        self.assertAlmostEqual(optimized.cd.min(), .006)
        self.assertAlmostEqual(optimized.cl.max(), 1.2)                     # cl_max at alpha = 10


    def test_sample_order_does_not_matter(self):
        shuffled = Polar_Flap_Optimized(self.polars[::-1], ANGLES[::-1])

        np.testing.assert_array_equal(shuffled.sample_angles, ANGLES)
        np.testing.assert_allclose(shuffled.cl, self.optimized.cl)
        np.testing.assert_allclose(shuffled.flap_angle, self.optimized.flap_angle)


    def test_single_polar_gives_its_own_pre_stall_branch(self):
        polar     = self.polars[2]
        optimized = Polar_Flap_Optimized([polar], [0.0])
        pre_stall = slice(0, np.argmax(polar.cl) + 1)

        np.testing.assert_array_equal(optimized.flap_angle, 0.0)
        np.testing.assert_allclose(optimized.cl, polar.cl[pre_stall])
        np.testing.assert_allclose(optimized.cd, polar.cd[pre_stall])


    def test_variable_missing_in_samples_is_nan(self):
        polars    = [self.make_polar(angle, with_cp_min=False) for angle in ANGLES]
        optimized = Polar_Flap_Optimized(polars, ANGLES)

        self.assertTrue(np.all(np.isnan(optimized.cp_min)))
        self.assertTrue(np.all(np.isfinite(optimized.cd)))


    def test_read_interface_like_polar(self):
        optimized = self.optimized
        self.assertTrue(optimized.isLoaded)
        self.assertFalse(optimized.error_occurred)

        x, y = optimized.ofVars((var.CL, var.FLAP_ANGLE))
        np.testing.assert_array_equal(x, optimized.cl)
        np.testing.assert_array_equal(y, optimized.flap_angle)
        np.testing.assert_allclose(optimized._ofVar(var.GLIDE), optimized.cl / optimized.cd)
        self.assertEqual(len(optimized._ofVar(var.RE_CALC)), 0)


    def test_invalid_input_is_rejected(self):
        with self.assertRaises(ValueError):
            Polar_Flap_Optimized([], [])
        with self.assertRaises(ValueError):
            Polar_Flap_Optimized(self.polars, ANGLES[:-1])
        with self.assertRaises(ValueError):
            Polar_Flap_Optimized(self.polars[:2], [5.0, 5.0])

        self.polars[1].isLoaded = False
        with self.assertRaises(ValueError):
            Polar_Flap_Optimized(self.polars, ANGLES)

        self.polars[1].isLoaded = True
        self.polars[1].error_occurred = True
        with self.assertRaises(ValueError):
            Polar_Flap_Optimized(self.polars, ANGLES)


    def test_flap_angle_is_not_offered_as_diagram_variable(self):
        self.assertNotIn(var.FLAP_ANGLE, var.list_small())
        self.assertNotIn("flap_angle", var.values())


if __name__ == "__main__":
    unittest.main()
