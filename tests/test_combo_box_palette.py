import pytest
from PyQt6.QtGui import QColor, QPalette
from PyQt6.QtWidgets import QComboBox, QStyleFactory, QVBoxLayout, QWidget

from airfoileditor.base.widgets import ComboBox, ComboSpinBox, Field, Widget


@pytest.fixture
def combo_widgets(qapp, monkeypatch, combo_type, light_mode):
    monkeypatch.setattr(Widget, "light_mode", light_mode)
    role = QPalette.ColorRole
    group = QPalette.ColorGroup
    original = qapp.palette()
    palette = QPalette(original)
    palette.setColor(role.Window, QColor("#efefef" if light_mode else "#292929"))
    palette.setColor(role.Base, QColor("#ffffff" if light_mode else "#252525"))
    palette.setColor(role.Button, QColor("#e8e8e8" if light_mode else "#454545"))
    palette.setColor(group.Disabled, role.Base, QColor("#dedede" if light_mode else "#202020"))
    palette.setColor(group.Disabled, role.Button, QColor("#777777"))
    qapp.setPalette(palette)

    try:
        host = QWidget()
        layout = QVBoxLayout(host)
        field = Field(layout, get="Value")
        combo = combo_type(layout, get="Value", options=["Value"], set=lambda _: None)
        stock = QComboBox(host)
        yield field, combo, stock
    finally:
        qapp.setPalette(original)


@pytest.mark.parametrize("combo_type", [ComboBox, ComboSpinBox])
@pytest.mark.parametrize("light_mode", [True, False], ids=["light", "dark"])
def test_combo_background_matches_entry_field(combo_widgets):
    field, combo, stock = combo_widgets
    role = QPalette.ColorRole
    group = QPalette.ColorGroup

    for enabled_group in (group.Active, group.Inactive):
        assert combo.palette().color(enabled_group, role.Button) == field.palette().color(
            enabled_group, role.Base)
        assert combo.palette().color(enabled_group, role.Base).name() == stock.palette().color(
            enabled_group, role.Base).name()

    combo.setDisabled(True)
    assert combo.palette().color(group.Disabled, role.Button) == stock.palette().color(
        group.Disabled, role.Button)


@pytest.mark.parametrize("combo_type", [ComboBox, ComboSpinBox])
@pytest.mark.parametrize("light_mode", [False], ids=["dark"])
def test_dark_fusion_keeps_native_button_rendering_with_lighter_palette(combo_widgets):
    field, combo, _ = combo_widgets
    fusion = QStyleFactory.create("Fusion")
    assert fusion is not None
    field.setStyle(fusion)
    combo.setStyle(fusion)
    assert "paintEvent" not in type(combo).__dict__
    assert "paintEvent" not in type(combo).__mro__[1].__dict__

    def center_column(widget):
        widget.resize(180, field.height())
        image = widget.grab().toImage()
        return [image.pixelColor(image.width() // 2, y).name() for y in range(image.height())]

    combo_column = center_column(combo)
    field_column = center_column(field)
    shared_height = min(len(combo_column), len(field_column))
    assert any(combo_column[row] != field_column[row] for row in range(2, shared_height - 2))
