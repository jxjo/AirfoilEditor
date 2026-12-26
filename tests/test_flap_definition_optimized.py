from airfoileditor.model.geometry  import Flap_Definition
from airfoileditor.model.polar_set import Polar, Polar_Definition


def _optimized_flap ():
    flap = Flap_Definition()
    flap.set_optimized (True)
    return flap


def _polar_def_with (flap):
    polar_def = Polar_Definition()
    polar_def.set_flap_def (flap)
    return polar_def



# --- Flap_Definition ---------------------------------------------------------------------

def test_flap_is_not_optimized_by_default_and_keeps_its_angle_in_dict():
    flap = Flap_Definition()
    flap.set_flap_angle (4.0)

    d = flap._as_dict()

    assert not flap.optimized
    assert d["flap_angle"] == 4.0
    assert "optimized" not in d


def test_optimized_flap_has_no_angle_in_dict_and_survives_round_trip():
    flap = _optimized_flap ()
    flap.set_flap_angle (5.0)

    d = flap._as_dict()
    restored = Flap_Definition (dataDict=d)

    assert "flap_angle" not in d
    assert restored.optimized


def test_saved_flap_without_optimized_key_is_not_optimized():
    flap = Flap_Definition (dataDict={"x_flap": 0.7, "flap_angle": 3.0})

    assert not flap.optimized
    assert flap.flap_angle == 3.0


def test_sample_angles_of_optimized_flap_are_denser_around_zero():
    angles = _optimized_flap().sample_angles()

    assert angles == [-6.0, -4.0, -2.0, -1.0, 0.0, 1.0, 2.0, 4.0, 6.0, 8.0, 10.0]
    assert angles == sorted (angles) and 0.0 in angles
    assert angles is not Flap_Definition.OPTIMIZE_ANGLES                    # a copy - the constant stays as it is


def test_sample_angles_of_fixed_flap_is_its_angle():
    flap = Flap_Definition()
    flap.set_flap_angle (-3.5)

    assert flap.sample_angles() == [-3.5]



# --- Polar_Definition --------------------------------------------------------------------

def test_is_flap_set_for_no_zero_fixed_and_optimized_flap():
    fixed = Flap_Definition()
    fixed.set_flap_angle (3.0)

    assert not Polar_Definition().is_flap_set
    assert not _polar_def_with (Flap_Definition()).is_flap_set
    assert _polar_def_with (fixed).is_flap_set
    assert _polar_def_with (_optimized_flap()).is_flap_set


def test_name_of_optimized_polar_differs_from_other_flaps():
    fixed = Flap_Definition()
    fixed.set_flap_angle (10.0)

    names = {_polar_def_with (flap).name for flap in (_optimized_flap (), fixed)}
    names.add (Polar_Definition().name)

    assert len (names) == 3
    assert "Fopt" in _polar_def_with (_optimized_flap ()).name


def test_optimized_polar_is_not_equal_to_unflapped_polar():
    assert not _polar_def_with (_optimized_flap()).is_equal_to (Polar_Definition())
    assert not Polar_Definition().is_equal_to (_polar_def_with (_optimized_flap()))


def test_optimized_polars_are_equal_regardless_of_leftover_angle():
    leftover = _optimized_flap ()
    leftover.set_flap_angle (5.0)

    assert _polar_def_with (_optimized_flap ()).is_equal_to (_polar_def_with (leftover))


def test_as_copy_keeps_optimized_flap():
    copied = _polar_def_with (_optimized_flap ()).as_copy()

    assert copied.flap_def.optimized


def test_polar_keeps_optimized_flap_but_drops_zero_angle_flap():
    polar_def = _polar_def_with (_optimized_flap ())
    optimized = Polar (None, polar_def)
    unflapped = Polar (None, _polar_def_with (Flap_Definition()))

    assert optimized.flap_def.optimized
    assert optimized.flap_def is not polar_def.flap_def                 # a copy
    assert unflapped.flap_def is None
