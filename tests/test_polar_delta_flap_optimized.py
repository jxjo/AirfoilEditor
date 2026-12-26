from types import SimpleNamespace

from airfoileditor.model.geometry  import Flap_Definition
from airfoileditor.model.polar_set import Polar_Definition, Polar_Set
from airfoileditor.ui.ae_diagrams  import Item_Polars_Delta


def _airfoil_with (polar_def) -> SimpleNamespace:
    return SimpleNamespace (polarSet=Polar_Set (None, polar_def), name_to_show="test")


def test_delta_refuses_polar_with_optimized_flap ():
    polar_def = Polar_Definition ()
    flap_def  = Flap_Definition ()
    flap_def.set_optimized (True)
    polar_def.set_flap_def (flap_def)
    delta     = SimpleNamespace (MSG_ONLY_ONE=Item_Polars_Delta.MSG_ONLY_ONE,
                                 MSG_FLAP_OPTIMIZED=Item_Polars_Delta.MSG_FLAP_OPTIMIZED)

    polar, message = Item_Polars_Delta._get_polar (delta, _airfoil_with (polar_def))

    assert polar is None
    assert message == Item_Polars_Delta.MSG_FLAP_OPTIMIZED
