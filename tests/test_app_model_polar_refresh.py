from dataclasses import replace

import pytest

from airfoileditor.app_model import App_Model
from airfoileditor.base.app_utils import Settings
from airfoileditor.model.airfoil import usedAs
from airfoileditor.model.airfoil_examples import Example, Root_Example
from airfoileditor.model.nf_driver import Neuralfoil_Evaluator
from airfoileditor.model.polar_dto import Polar_Data_Row, Polar_Data_Set
from airfoileditor.model.polar_set import Polar, Polar_Definition, Polar_Set, Polar_Task, polarType
from airfoileditor.model.xo2_driver import Worker


@pytest.fixture
def model(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(Settings, "_pathFileName", str(tmp_path / "settings.json"))
    model = App_Model(workingDir_default=str(tmp_path), start_watchdog=False)
    monkeypatch.setattr(Worker, "ready", True)
    monkeypatch.setattr(Neuralfoil_Evaluator, "ready", True)
    monkeypatch.setattr(Neuralfoil_Evaluator, "available_model_sizes",
                        staticmethod(lambda: ["xlarge", "large"]))
    model._airfoil = Example()
    return model


@pytest.fixture
def evaluated_polars(monkeypatch):
    calls = []

    def data_set(meta, source):
        calls.append((meta.polar_type, meta.re))
        return Polar_Data_Set(
            meta=replace(meta, source=source),
            rows=[Polar_Data_Row(0.0, 0.1, 0.01, None, 0.0, 1.0, 1.0)])

    def single(cls, airfoil_as_cst, meta, **kwargs):
        return data_set(meta, "neuralfoil")

    def batch(cls, airfoil_as_cst, metas, **kwargs):
        return [data_set(meta, "neuralfoil") for meta in metas]

    def load(cls, path, meta):
        return data_set(meta, "xfoil")

    monkeypatch.setattr(Polar, "airfoil_as_CST", property(lambda self: None))
    monkeypatch.setattr(Neuralfoil_Evaluator, "get_polar_data_set", classmethod(single))
    monkeypatch.setattr(Neuralfoil_Evaluator, "get_polar_data_sets", classmethod(batch))
    monkeypatch.setattr(Worker, "load_polar_data_set", classmethod(load))
    return calls


def definition(polar_type, re, backend="neuralfoil"):
    return Polar_Definition({
        "type": str(polar_type),
        "re": re,
        "nf_model_size": "xlarge" if backend == "neuralfoil" else None,
    })


@pytest.mark.parametrize("backend", ["neuralfoil", "xfoil"])
def test_editing_t1_does_not_reload_unchanged_t2(model, evaluated_polars, backend):
    t2 = definition(polarType.T2, 100_000, backend)
    t1 = definition(polarType.T1, 200_000, backend)
    model._polar_definitions = [t2, t1]
    model.sig_polar_set_changed.connect(lambda: Polar_Set.load_or_generate(model.airfoils))
    model.notify_polar_definitions_changed()

    original_set = model.airfoil.polarSet
    original_t2, original_t1 = original_set.polars
    assert evaluated_polars == [("T2", 100_000), ("T1", 200_000)]
    assert all(polar.isLoaded and not polar.error_occurred for polar in original_set.polars)
    evaluated_polars.clear()

    t1.set_re(250_000)
    model.notify_polar_definitions_changed()

    current_set = model.airfoil.polarSet
    assert evaluated_polars == [("T1", 250_000)]
    assert current_set.polars[0] is original_t2
    assert original_t2.polar_set is current_set
    assert original_t2 not in original_set.polars
    assert current_set.polars[1] is not original_t1
    assert all(polar.isLoaded and not polar.error_occurred for polar in current_set.polars)

    evaluated_polars.clear()
    model.notify_polar_definitions_changed()
    assert model.airfoil.polarSet is current_set
    assert evaluated_polars == []


@pytest.mark.parametrize("setting", ["ncrit", "model_size"])
def test_other_settings_invalidate_only_the_edited_polar(model, evaluated_polars, setting):
    t2 = definition(polarType.T2, 100_000)
    t1 = definition(polarType.T1, 200_000)
    model._polar_definitions = [t2, t1]
    model.sig_polar_set_changed.connect(lambda: Polar_Set.load_or_generate(model.airfoils))
    model.notify_polar_definitions_changed()
    original_t2, original_t1 = model.airfoil.polarSet.polars
    evaluated_polars.clear()

    if setting == "ncrit":
        t1.set_ncrit(9.0)
    else:
        t1.set_nf_model_size("large")
    model.notify_polar_definitions_changed()

    assert evaluated_polars == [("T1", 200_000)]
    assert model.airfoil.polarSet.polars[0] is original_t2
    assert model.airfoil.polarSet.polars[1] is not original_t1


def test_deactivating_and_removing_definitions_preserves_remaining_polars(model, evaluated_polars):
    t2 = definition(polarType.T2, 100_000)
    t1 = definition(polarType.T1, 200_000)
    model._polar_definitions = [t2, t1]
    model.sig_polar_set_changed.connect(lambda: Polar_Set.load_or_generate(model.airfoils))
    model.notify_polar_definitions_changed()
    original_t2 = model.airfoil.polarSet.polars[0]
    evaluated_polars.clear()

    t1.set_active(False)
    model.notify_polar_definitions_changed()

    assert model.airfoil.polarSet.polars == [original_t2]
    assert evaluated_polars == []

    t1.set_active(True)
    model.notify_polar_definitions_changed()

    assert evaluated_polars == [("T1", 200_000)]
    assert model.airfoil.polarSet.polars[0] is original_t2
    evaluated_polars.clear()

    model._polar_definitions.remove(t1)
    model.notify_polar_definitions_changed()

    assert model.airfoil.polarSet.polars == [original_t2]
    assert evaluated_polars == []


def test_reordering_definitions_preserves_data_and_the_requested_order(model, evaluated_polars):
    model._polar_definitions = [definition(polarType.T2, 100_000), definition(polarType.T1, 200_000)]
    model.sig_polar_set_changed.connect(lambda: Polar_Set.load_or_generate(model.airfoils))
    model.notify_polar_definitions_changed()
    original_polars = model.airfoil.polarSet.polars[:]
    evaluated_polars.clear()

    model._polar_definitions.reverse()
    model.notify_polar_definitions_changed()

    current_set = model.airfoil.polarSet
    assert current_set.polars == original_polars[::-1]
    assert evaluated_polars == []

    model.notify_polar_definitions_changed()
    assert model.airfoil.polarSet is current_set


def test_reference_scale_change_invalidates_scaled_polars_only(model, evaluated_polars):
    reference = Root_Example()
    reference.set_usedAs(usedAs.REF)
    model._airfoils_ref = [reference]
    model._polar_definitions = [definition(polarType.T2, 100_000), definition(polarType.T1, 200_000)]
    model.sig_polar_set_changed.connect(lambda: Polar_Set.load_or_generate(model.airfoils))
    model.notify_polar_definitions_changed()
    main_set = model.airfoil.polarSet
    reference_polars = reference.polarSet.polars[:]
    evaluated_polars.clear()

    reference.set_scale_factor(0.5)
    model.notify_airfoils_scale_changed()
    Polar_Set.load_or_generate(model.airfoils)

    assert model.airfoil.polarSet is main_set
    assert reference.polarSet.re_scale == 0.5
    assert all(polar not in reference_polars for polar in reference.polarSet.polars)
    assert evaluated_polars == [("T2", 50_000), ("T1", 100_000)]


def test_inactive_mandatory_polar_is_retained_while_optional_inactive_polar_is_excluded(model):
    mandatory = definition(polarType.T2, 100_000)
    mandatory.set_active(False)
    mandatory.set_is_mandatory(True)
    edited = definition(polarType.T1, 200_000)
    optional = definition(polarType.T1, 300_000)
    optional.set_active(False)
    definitions = [mandatory, edited, optional]
    model._refresh_polar_set(model.airfoil, definitions)
    original_mandatory = model.airfoil.polarSet.polars[0]

    edited.set_re(250_000)
    model._refresh_polar_set(model.airfoil, definitions)

    assert model.airfoil.polarSet.polars[0] is original_mandatory
    assert not original_mandatory.active
    assert [polar.re for polar in model.airfoil.polarSet.polars] == [100_000, 250_000]


def test_geometry_reset_still_requires_evaluating_all_polars(model, evaluated_polars):
    t2 = definition(polarType.T2, 100_000)
    t1 = definition(polarType.T1, 200_000)
    model._polar_definitions = [t2, t1]
    model.sig_polar_set_changed.connect(lambda: Polar_Set.load_or_generate(model.airfoils))
    model.notify_polar_definitions_changed()
    model.airfoil.polarSet.reset_polars()
    evaluated_polars.clear()

    t1.set_re(250_000)
    model.notify_polar_definitions_changed()

    assert evaluated_polars == [("T2", 100_000), ("T1", 250_000)]


def test_refresh_preserves_polar_identity_in_existing_xfoil_tasks(model, monkeypatch):
    monkeypatch.setattr(Polar_Task, "instances", [])
    t2 = definition(polarType.T2, 100_000, "xfoil")
    t1 = definition(polarType.T1, 200_000, "xfoil")
    model._polar_definitions = [t2, t1]
    model.notify_polar_definitions_changed()
    original_t2 = model.airfoil.polarSet.polars[0]
    task = Polar_Task.create(original_t2)

    t1.set_re(250_000)
    model.notify_polar_definitions_changed()

    assert model.airfoil.polarSet.polars[0] is original_t2
    assert original_t2.polar_set is model.airfoil.polarSet
    assert Polar_Task.get_polars_of_tasks() == [original_t2]
    task.finalize()


def test_reuse_distinguishes_vlm_and_normal_polars(model):
    normal = definition(polarType.T1, 100_000)
    normal.set_xtript(Polar_Definition.XTRIP_VLM)
    normal.set_xtripb(Polar_Definition.XTRIP_VLM)
    vlm = normal.as_copy()
    vlm.set_is_VLM_polar(True)
    original = Polar_Set(model.airfoil, [normal, vlm])
    original_normal, original_vlm = original.polars
    replacement = Polar_Set(model.airfoil, [vlm, normal])

    replacement.reuse_polars_from(original)

    assert replacement.polars == [original_vlm, original_normal]
    assert all(polar.polar_set is replacement for polar in replacement.polars)
    assert original.polars == []


def test_reuse_rejects_a_different_airfoil(model):
    polar_def = definition(polarType.T1, 100_000)
    original = Polar_Set(model.airfoil, polar_def)
    replacement = Polar_Set(Root_Example(), polar_def)

    with pytest.raises(ValueError, match="different airfoil"):
        replacement.reuse_polars_from(original)
