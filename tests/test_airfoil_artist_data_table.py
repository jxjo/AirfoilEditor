import pyqtgraph as pg
import pytest
from PyQt6.QtGui import QColor

from airfoileditor.base.artist import Legend_With_Header
from airfoileditor.model.airfoil_examples import Root_Example, Tip_Example
from airfoileditor.ui.ae_artists import Airfoil_Artist


@pytest.fixture
def plot_widget(qapp):
    widget = pg.PlotWidget()
    yield widget
    widget.close()


def test_data_table_creates_legend_with_value_colors(plot_widget):
    plot = plot_widget.getPlotItem()
    airfoil = Root_Example()
    thickness_color = QColor("red")
    camber_color = QColor("blue")
    artist = Airfoil_Artist(plot, getter=lambda: [airfoil], show_legend=False, show_data=True,
                            value_colors_fn=lambda _: (thickness_color, camber_color))

    artist.plot()

    legend = plot.legend
    assert isinstance(legend, Legend_With_Header)
    assert legend._header_html is not None
    assert f"{airfoil.geo.max_thick:.2%}" in legend._header_html
    assert thickness_color.name(QColor.NameFormat.HexArgb) in legend._header_html
    assert camber_color.name(QColor.NameFormat.HexArgb) in legend._header_html


def test_data_table_toggling_preserves_shared_legend_entries(plot_widget):
    plot = plot_widget.getPlotItem()
    airfoils = [Root_Example(), Tip_Example()]
    artist = Airfoil_Artist(plot, getter=lambda: airfoils, show_legend=True, show_data=True)
    legend = Legend_With_Header.for_plot_item(plot)
    legend.add_entry(pg.PlotDataItem([0, 1], [0, 1]), "Overlay")

    artist.plot()

    assert plot.legend is legend
    assert legend.has_entry("Overlay")
    assert legend._header_html is not None
    assert all(airfoil.name_to_show in legend._header_html for airfoil in airfoils)
    assert not any(legend.has_entry(airfoil.name_to_show) for airfoil in airfoils)

    artist.set_show_data(False)

    assert legend._header_html is None
    assert legend.has_entry("Overlay")
    assert all(legend.has_entry(airfoil.name_to_show) for airfoil in airfoils)

    artist.set_show_data(True)

    assert plot.legend is legend
    assert legend._header_html is not None
    assert legend.has_entry("Overlay")
    assert not any(legend.has_entry(airfoil.name_to_show) for airfoil in airfoils)

    airfoils.clear()
    artist.plot()

    assert legend._header_html is None
    assert legend.has_entry("Overlay")


@pytest.mark.parametrize("show_data", [False, True])
def test_empty_airfoils_do_not_create_a_legend(plot_widget, show_data):
    plot = plot_widget.getPlotItem()
    artist = Airfoil_Artist(plot, getter=lambda: [], show_legend=False, show_data=show_data)

    artist.plot()

    assert plot.legend is None


def test_legend_preserves_explicit_z_value(plot_widget):
    plot = plot_widget.getPlotItem()
    legend = Legend_With_Header.for_plot_item(plot)

    legend.setZValue(5)
    legend.setParentItem(plot.getViewBox())

    assert legend.zValue() == 5


def test_legend_accepts_initial_z_value(plot_widget):
    plot = plot_widget.getPlotItem()
    legend = Legend_With_Header(z_value=5)

    legend.setParentItem(plot.getViewBox())

    assert legend.zValue() == 5


def test_legend_resets_explicit_z_value(plot_widget):
    plot = plot_widget.getPlotItem()
    legend = Legend_With_Header.for_plot_item(plot)
    legend.setZValue(5)

    legend.setZValue(None)

    assert legend._z_value is None
    assert legend.zValue() == plot.getViewBox().childGroup.zValue()
