import pytest
from PyQt6.QtWidgets import QGridLayout, QLabel, QVBoxLayout

from airfoileditor.base.panels import Edit_Panel
from airfoileditor.base.widgets import CheckBox, Label


@pytest.mark.parametrize("initial_state", [True, False])
def test_switchable_edit_panel_checkbox_controls_linked_diagram(qapp, initial_state):
    content = QLabel("Panel content")
    layout = QVBoxLayout()
    layout.addWidget(content)
    diagram_state = {"visible": initial_state}
    panel = Edit_Panel(title="Test panel", layout=layout, switchable=True,
                       switched_on=initial_state,
                       on_switched=lambda switched_on: diagram_state.__setitem__("visible", switched_on))

    checkbox = next(widget for widget in panel.header_widgets if isinstance(widget, CheckBox))
    assert panel._head.layout().itemAt(0).widget() is checkbox
    assert checkbox.text() == "Test panel"
    assert checkbox.isChecked() is initial_state
    assert panel._panel.isHidden() is not initial_state
    if initial_state:
        assert panel.maximumHeight() > 35
    else:
        assert panel.maximumHeight() == 35

    checkbox.click()

    switched_state = not initial_state
    assert panel.switched_on is switched_state
    assert panel._panel.isHidden() is not switched_state
    assert checkbox.isChecked() is switched_state
    assert diagram_state["visible"] is switched_state

    panel.set_switched_on(initial_state)
    assert checkbox.isChecked() is initial_state
    assert diagram_state["visible"] is initial_state


def test_switchable_edit_panel_checkbox_tracks_callable_state(qapp):
    state = {"open": True}
    layout = QVBoxLayout()
    layout.addWidget(QLabel("Panel content"))
    panel = Edit_Panel(title="Test panel", layout=layout, switchable=True,
                       switched_on=lambda: state["open"],
                       on_switched=lambda switched_on: state.__setitem__("open", switched_on))

    checkbox = next(widget for widget in panel.header_widgets if isinstance(widget, CheckBox))
    checkbox.click()

    assert panel.switched_on is False
    assert checkbox.isChecked() is False
    assert state["open"] is False


def test_nested_auto_height_panels_recalculate_parent_height(qapp):
    state = {"expanded": True}
    child_layout = QGridLayout()
    CheckBox(child_layout, 0, 0, text="Enabled")
    Label(child_layout, 1, 0, get="Details", hide=lambda: not state["expanded"])
    child = Edit_Panel(layout=child_layout, has_head=False, auto_height=True,
                       main_margins=(0, 0, 0, 0), panel_margins=(0, 0, 0, 0))

    parent_layout = QGridLayout()
    parent_layout.addWidget(child, 0, 0)
    parent = Edit_Panel(layout=parent_layout, has_head=False, auto_height=True,
                        main_margins=(0, 0, 0, 0), panel_margins=(0, 0, 0, 0))
    parent.show()
    qapp.processEvents()
    parent.refresh()

    expanded_height = parent._panel.minimumHeight()
    state["expanded"] = False
    child.refresh()

    assert expanded_height > 0
    assert parent._panel.minimumHeight() < expanded_height

    state["expanded"] = True
    child.refresh()

    assert parent._panel.minimumHeight() == expanded_height
