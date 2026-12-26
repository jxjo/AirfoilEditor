"""
Tests of polars with an optimized flap in a Polar_Set - helper polars for the sample flap angles,
generation and the finished optimized polar. NeuralFoil is replaced by a stub with a known optimum.
"""

from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pytest

from airfoileditor.model.geometry   import Flap_Definition
from airfoileditor.model.nf_driver  import Neuralfoil_Evaluator
from airfoileditor.model.polar_dto  import Polar_Data_Row, Polar_Data_Set
from airfoileditor.model.polar_set  import Polar_Definition, Polar_Set, Polar_Task, Polar_Task_Flap_Optimized, var


# Stub polars with a known optimum. A flap angle f shifts the lift curve and the drag bucket
#   cl = 0.1 * alpha + 0.2 + 0.04 * f  (up to stall at alpha = 10),  cd = 0.006 + 0.02 * (cl - 0.2 - 0.04 * f)**2
# so at a given cl the best flap angle is f* = (cl - 0.2) / 0.04

def _stub_data_set (meta, model_size) -> Polar_Data_Set:
    flap_angle = meta.flap_angle or 0.0
    rows = []
    for alpha in np.arange (-4.0, 14.01, 0.2):
        if alpha <= 10.0:
            cl = 0.1 * alpha + 0.2 + 0.04 * flap_angle
        else:
            cl = 0.1 * 10.0 + 0.2 + 0.04 * flap_angle - 0.1 * (alpha - 10.0)
        cd = 0.006 + 0.02 * (cl - 0.2 - 0.04 * flap_angle) ** 2
        rows.append (Polar_Data_Row (float (alpha), float (cl), float (cd), 0.5 * cd, -0.05, 1.0, 1.0))
    return Polar_Data_Set (meta=replace (meta, source="neuralfoil", nf_model_size=model_size), rows=rows)


@pytest.fixture
def evaluated_flap_angles (monkeypatch) -> list:
    """ NeuralFoil stub - the list collects the flap angle of every evaluated polar """

    evaluated = []

    def get_polar_data_sets (cls, airfoil_as_cst, metas, model_size, min_confidence=0.5):
        evaluated.extend (meta.flap_angle for meta in metas)
        return [_stub_data_set (meta, model_size) for meta in metas]

    monkeypatch.setattr (Neuralfoil_Evaluator, "ready", True)
    monkeypatch.setattr (Neuralfoil_Evaluator, "available_model_sizes", staticmethod (lambda: ["xlarge"]))
    monkeypatch.setattr (Neuralfoil_Evaluator, "get_polar_data_sets", classmethod (get_polar_data_sets))
    return evaluated


def _optimized_polar_def (x_flap=0.6) -> Polar_Definition:
    polar_def = Polar_Definition ({"nf_model_size": "xlarge"})
    flap_def  = Flap_Definition ()
    flap_def.set_optimized (True)
    flap_def.set_x_flap (x_flap)
    polar_def.set_flap_def (flap_def)
    return polar_def


def _polar_set (evaluated_flap_angles, polar_defs=None) -> Polar_Set:
    return Polar_Set (None, polar_defs if polar_defs is not None else _optimized_polar_def ())


class Test_Ensure_Flap_Angles:

    def test_creates_inactive_helpers_in_order_with_same_hinge (self, evaluated_flap_angles):
        polar_set = _polar_set (evaluated_flap_angles)
        optimized = polar_set.polars[0]

        helpers = polar_set.ensure_flap_angles (optimized, [-4.0, -2.0, 0.0, 2.0, 4.0])

        assert len (polar_set.polars) == 6
        assert not any (helper.active for helper in helpers)
        assert len ({helper.name for helper in helpers}) == 5
        assert all (not helper.is_flap_optimized for helper in helpers)
        assert [helper.flap_def.flap_angle for helper in helpers if helper.flap_def] == [-4.0, -2.0, 2.0, 4.0]
        assert all (helper.flap_def.x_flap == 0.6 for helper in helpers if helper.flap_def)
        assert helpers[2].flap_def is None                              # 0.0 is no flap


    def test_is_idempotent (self, evaluated_flap_angles):
        polar_set = _polar_set (evaluated_flap_angles)
        optimized = polar_set.polars[0]

        first  = polar_set.ensure_flap_angles (optimized, [-2.0, 0.0, 2.0])
        second = polar_set.ensure_flap_angles (optimized, [-2.0, 0.0, 2.0])

        assert first == second
        assert len (polar_set.polars) == 4


    def test_normal_unflapped_polar_of_the_user_is_reused_for_zero_angle (self, evaluated_flap_angles):
        user_polar_def = Polar_Definition ({"nf_model_size": "xlarge"})
        polar_set      = _polar_set (evaluated_flap_angles, [_optimized_polar_def (), user_polar_def])
        optimized, user_polar = polar_set.polars

        helpers = polar_set.ensure_flap_angles (optimized, [-2.0, 0.0, 2.0])

        assert helpers[1] is user_polar
        assert user_polar.active
        assert len (polar_set.polars) == 4


    def test_template_needs_flap_definition (self, evaluated_flap_angles):
        polar_set = _polar_set (evaluated_flap_angles)

        with pytest.raises (ValueError):
            polar_set.ensure_flap_angles (Polar_Definition (), [0.0])


class Test_Polar_Task_Flap_Optimized:

    def test_factory_returns_flap_task_for_optimized_polar (self, evaluated_flap_angles):
        polar_set = _polar_set (evaluated_flap_angles)

        assert isinstance (Polar_Task.create (polar_set.polars[0]), Polar_Task_Flap_Optimized)


    def test_optimized_polar_is_never_bundled (self, evaluated_flap_angles):
        user_polar_def = Polar_Definition ({"nf_model_size": "xlarge"})
        polar_set      = _polar_set (evaluated_flap_angles, [_optimized_polar_def (), user_polar_def])
        optimized, user_polar = polar_set.polars

        assert not Polar_Task.create (user_polar).add_polar (optimized)
        assert not Polar_Task.create (optimized).add_polar (user_polar)


    def test_load_polar_does_not_try_a_file (self, evaluated_flap_angles):
        polar_set = _polar_set (evaluated_flap_angles)
        optimized = polar_set.polars[0]

        optimized.load_polar ()

        assert not optimized.isLoaded


class Test_Flap_Angle_Info:

    def test_point_has_best_flap_angle (self, evaluated_flap_angles):
        polar_set = _polar_set (evaluated_flap_angles)
        polar_set.load_or_generate_polars ()
        optimized = polar_set.polars[0]

        point = optimized.min_cd

        assert point.flap_angle == pytest.approx (np.interp (point.cl, optimized.cl, optimized._ofVar (var.FLAP_ANGLE)))
        assert point.get_value (var.FLAP_ANGLE) == point.flap_angle
        assert polar_set.polars[1].min_cd.flap_angle is None                 # a helper has no flap angle values


    def test_info_shows_flap_angle_only_for_optimized_polar (self, evaluated_flap_angles):
        polar_set = _polar_set (evaluated_flap_angles)
        polar_set.load_or_generate_polars ()
        polar_set._airfoil = SimpleNamespace (fileName="test.dat")          # only the tooltip needs it

        assert "flap at cd_min" in polar_set.polars[0].info_as_html
        assert "flap at" not in polar_set.polars[1].info_as_html


class Test_Load_Or_Generate:

    def test_optimized_polar_is_finished_from_its_helpers (self, evaluated_flap_angles):
        polar_set = _polar_set (evaluated_flap_angles)
        optimized = polar_set.polars[0]

        polar_set.load_or_generate_polars ()

        assert optimized.isLoaded and not optimized.error_occurred
        assert sorted (angle or 0.0 for angle in evaluated_flap_angles) == list (Flap_Definition.OPTIMIZE_ANGLES)
        assert all (polar.isLoaded for polar in polar_set.polars)

        flap_angle = optimized._ofVar (var.FLAP_ANGLE)
        assert np.interp (0.2,  optimized.cl, flap_angle) == pytest.approx (0.0, abs=0.1)
        assert np.interp (0.28, optimized.cl, flap_angle) == pytest.approx (2.0, abs=0.1)
        assert optimized.min_cd.cd == pytest.approx (0.006, abs=1e-4)             # usable like any other polar


    def test_optimized_polar_is_never_evaluated_itself (self, evaluated_flap_angles):
        polar_set = _polar_set (evaluated_flap_angles)

        with pytest.raises (ValueError):
            polar_set.polars[0].as_meta ()

        polar_set.load_or_generate_polars ()

        assert len (evaluated_flap_angles) == len (Flap_Definition.OPTIMIZE_ANGLES)       # helpers only


    def test_helpers_are_only_generated_when_normal_polars_are_requested (self, evaluated_flap_angles):
        polar_set = _polar_set (evaluated_flap_angles)

        polar_set.load_or_generate_polars (normal=False, VLM=True)

        assert evaluated_flap_angles == []
        assert not polar_set.polars[0].isLoaded
        assert len (polar_set.polars) == 1                               # no helpers created


    def test_only_polars_includes_the_helpers_of_the_optimized_polar (self, evaluated_flap_angles):
        user_polar_def = Polar_Definition ({"nf_model_size": "xlarge", "re": 200000})
        polar_set      = _polar_set (evaluated_flap_angles, [_optimized_polar_def (), user_polar_def])
        optimized, user_polar = polar_set.polars

        polar_set.load_or_generate_polars (only_polars=[optimized])

        assert optimized.isLoaded
        assert not user_polar.isLoaded


    def test_failed_helper_gives_optimized_polar_an_error (self, monkeypatch, evaluated_flap_angles):
        def failing (cls, airfoil_as_cst, metas, model_size, min_confidence=0.5):
            raise RuntimeError ("stub failed")
        monkeypatch.setattr (Neuralfoil_Evaluator, "get_polar_data_sets", classmethod (failing))
        polar_set = _polar_set (evaluated_flap_angles)

        polar_set.load_or_generate_polars ()

        optimized = polar_set.polars[0]
        assert optimized.isLoaded and optimized.error_occurred
        assert "stub failed" in optimized.error_reason


    def test_load_or_generate_of_airfoils_finishes_optimized_polars (self, evaluated_flap_angles):
        polar_set = _polar_set (evaluated_flap_angles)
        airfoil   = SimpleNamespace (polarSet=polar_set)

        Polar_Set.load_or_generate ([airfoil])

        assert polar_set.polars[0].isLoaded
        assert not polar_set.polars[0].error_occurred


    def test_optimized_polar_is_kept_when_definitions_are_updated (self, evaluated_flap_angles):
        polar_def = _optimized_polar_def ()
        polar_set = _polar_set (evaluated_flap_angles, polar_def)
        optimized = polar_set.polars[0]
        polar_set.load_or_generate_polars ()
        n_polars  = len (polar_set.polars)

        polar_set.update_polar_defs ([polar_def])

        assert polar_set.polars[0] is optimized
        assert optimized.isLoaded
        assert len (polar_set.polars) == n_polars                        # helpers are not removed


    def test_reset_unloads_optimized_polar_and_it_is_finished_again (self, evaluated_flap_angles):
        polar_set = _polar_set (evaluated_flap_angles)
        optimized = polar_set.polars[0]
        polar_set.load_or_generate_polars ()

        polar_set.reset_polars ()
        assert not optimized.isLoaded

        polar_set.load_or_generate_polars ()
        assert optimized.isLoaded and not optimized.error_occurred


    def test_reset_clears_cached_lift_branch_of_helpers (self, evaluated_flap_angles):
        polar_set = _polar_set (evaluated_flap_angles)
        polar_set.load_or_generate_polars ()
        assert all (p._pre_stall_branch_cache is not None for p in polar_set.polars[1:])

        polar_set.reset_polars ()

        assert all (p._pre_stall_branch_cache is None for p in polar_set.polars)
