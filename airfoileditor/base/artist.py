#!/usr/bin/env python
# -*- coding: utf-8 -*-

"""  

An Artist is responsible for plotting one or more PlotDataItem (pg)
of a given PlotItem 

An Artist is alawys subclassed from Artist_Abstract and enriched with
data aware, semantic functions to plot the data it is intended to do

All PlotItem, ViewBox settings are made 'outside' of an Artist

see: https://pyqtgraph.readthedocs.io/en/latest/getting_started/plotting.html

"""

from typing             import override, Callable
from contextlib         import contextmanager

import numpy as np

from PyQt6.QtCore       import Qt, QTimer, QObject, QPoint, QSize, pyqtSignal
from PyQt6.QtGui        import QColor, QPen, QPainterPath
from PyQt6.QtWidgets    import QGraphicsLinearLayout, QGraphicsPathItem, QSizePolicy

import pyqtgraph as pg
from pyqtgraph.graphicsItems.ScatterPlotItem    import Symbols
from pyqtgraph.graphicsItems.GraphicsObject     import GraphicsObject
from pyqtgraph.GraphicsScene.mouseEvents        import MouseClickEvent, MouseDragEvent

from .common_utils      import *
from .math_util         import JPoint 
from .spline            import Bezier, BSpline
from .widgets           import Icon

import logging
logger = logging.getLogger(__name__)
# logger.setLevel(logging.DEBUG)


COLOR_EDITABLE      = QColor('orange')                          # Movable Point 
COLOR_HOVER         = QColor('deepskyblue')

COLOR_GOOD          = QColor("lime").darker (120)
COLOR_OK            = QColor("lightgray")
COLOR_ERROR         = QColor('red').darker(100)
COLOR_WARNING       = QColor('gold').darker(120)


# -------- common methodes ------------------------

def random_colors (nColors, h_start=0) -> list[QColor]:
    """ 
    returns a list of random QColors which fit together 
    Args:
        h_start: optional Hue start value: 0=red, 2/6=green, 4/6=blue
    """

    # https://martin.ankerl.com/2009/12/09/how-to-create-random-colors-programmatically/
    golden_ratio = 0.618033988749895
    colors = []

    for i in range (nColors):
        h = h_start + golden_ratio * (i+1)/(nColors+1) 
        h = h % 1.0
        colors.append(QColor.fromHsvF (h, 0.5, 0.95, 1.0) ) #0.5
    return colors


def color_in_series (color : QColor | str, i, n, delta_hue=0.1):
    """ 
    returns the i-th of n colors in a color hsv starting with color upto color + delta_hue
    """

    # sanity 
    if n < 2:
        n = 2
        i = 0  

    if isinstance (color, str): 
        color = QColor (color) 

    start_hue, sat, value, alpha = color.getHsvF ()
    hue = start_hue + i * delta_hue / (n-1) 
    hue = hue % 1.0

    return QColor.fromHsvF (hue, sat, value, alpha)


# -------- pg defaults ------------------------


pg.setConfigOptions(antialias=False)
pg.setConfigOptions(mouseRateLimit=20)
pg.setConfigOption('background', 'k')    # black background - consistent across all systems



# ---------------------------------------------------------------------------


class Movable_Point (pg.TargetItem):
    """
    Abstract pg.TargetItem/UIGraphicsItem which represents a single, moveable point.
    
    A Moveable_Point reacts on mouse move (drag) and finished to perform 
    modifications of an model object.

    A Moveable_Point can also be fixed ( movable=False).

    See pg.TargetItem for all arguments 

    """

    name = 'Point'                                  # name of self - shown in 'label'

    sigShiftClick = pyqtSignal(object)             # signal when point is shift clicked

    def __init__ (self, 
                  xy_or_point : tuple | JPoint, 
                  parent = None,                    # to attach self to parent (polyline)
                  name : str = None, 
                  id = None, 
                  symbol = '+',
                  size = None,
                  movable : bool = False,
                  movable_color = None,
                  show_label_static : bool = True, 
                  label_anchor = (0,1),
                  color = "red", 
                  brush=None,
                  on_changed = None,                # callback when finished moving with new coordinates
                  on_move = None,                   # callback when moving with new coordinates
                  **kwargs):

        # use JPoint to check xy limits 

        if isinstance (xy_or_point, JPoint):
            self._jpoint = xy_or_point
        else: 
            self._jpoint = JPoint (xy_or_point)

        movable = movable and (not self._jpoint.fixed)

        if self._jpoint.name is not None:
            self.name = self._jpoint.name                               # jpooint has precedence 
        elif name is not None:
            self.name = name                                            # take argument
        else:
            pass                                                        # take class name 

        self._id = id
        self._callback_changed = on_changed if (callable(on_changed) and movable) else None 
        self._callback_move    = on_move if (callable(on_move) and movable) else None
        self._callback_suspend_count = 0

        self._show_label_static = show_label_static
        self._label_anchor = label_anchor


        self._symbol_moving  = 'crosshair' 
        self._symbol_hover   = 'crosshair' 
        self._symbol_movable = symbol 
        self._symbol_fixed   = symbol

        # set pen colors and brushes 

        if movable:
            symbol = self._symbol_movable
            size = size if size is not None else 10 

            color = color if color else COLOR_EDITABLE
            brush_color = QColor(color).darker (150)

            color = movable_color if movable_color is not None else COLOR_EDITABLE
            hoverBrush = COLOR_HOVER

            pen = pg.mkPen (color, width=1) 
            hoverPen = pg.mkPen (COLOR_HOVER, width=1)

            self._movingBrush =  QColor('black')
            self._movingBrush.setAlphaF (0.3) 

        else: 
            symbol = self._symbol_fixed
            size = size if size is not None else 8 

            penColor = QColor (color).darker (120)

            pen = pg.mkPen (penColor, width=1)

            if brush is not None: 
                brush_color = QColor(brush)
            else:
                brush_color = QColor(penColor)  

            hoverBrush = QColor(color)
            hoverPen   = pg.mkPen (color, width=1) 

        self._symbol_size = size 
        
        # init TargetItem  

        super().__init__(pos=self._jpoint.xy, pen= pen, brush = brush_color, 
                         hoverPen = hoverPen, hoverBrush = hoverBrush,
                         symbol=symbol, size=size, movable=movable,
                         label = self.label_static, 
                         labelOpts = self._label_opts(),
                         **kwargs)

        # attach to parent (polyline) 
        if parent is not None: 
            self.setParentItem (parent)

        # z value - points are above other things 
        self._zValue_passive = 10 if movable else 5
        self._zValue_active  = 100
        self.setZValue (self._zValue_passive)

        # default callback setup 
        self.sigPositionChanged.connect (self._moving)
        self.sigPositionChangeFinished.connect (self._finished)


    @property
    def name_for_legend (self) -> str:
        """ returns name of self """
        return self.name if not self.movable else f"{self.name} movable"


    @property
    def xy (self) -> tuple[float]: 
        """ returns x,y coordinates checked against limits"""
        # get coordinates of TargetItem 
        x = self.pos().x()
        y = self.pos().y()  

        # jpoint will take care of the x,y limits 
        self._jpoint.set_xy (x,y)
        xy = self._jpoint.xy

        # and reset maybe corrected x,y, 
        with self._suspend_callbacks():
            self.setPos (xy) 

        return xy

    @property
    def x (self) -> float: return self.xy[0]

    @property
    def y (self) -> float: return self.xy[1]


    @property
    def id (self): return self._id 


    @property
    def callbacks_suspended (self) -> bool:
        """True while point callbacks are temporarily suspended."""
        return self._callback_suspend_count > 0


    @contextmanager
    def _suspend_callbacks (self):
        """Temporarily suppress move callbacks to avoid re-entrant update loops."""
        self._callback_suspend_count += 1
        try:
            yield
        finally:
            self._callback_suspend_count -= 1


    def set_name (self, aName :str):
        """ set a(dynamic) name of self"""
        self.name = aName
        self._label.valueChanged()                  # force label callback


    def label_static (self, *_) -> str:
        """ the static label - can be overloaded """
        if self._show_label_static:
            return f"{self.name}" 
        else:
            return None

    def label_moving (self, *_):
        """ the label when moving - can be overloaded """
        return f"{self.name} {self.y:.4n}@{self.x:.4n}"


    def label_hover (self, *_):
        """ the label when hovered - can be overloaded """
        return self.label_moving (*_)


    def _label_opts (self, moving=False, hover=False) -> dict:
        """ returns the label options as dict """

        offset_x = int (self._symbol_size / 2)  + 2

        if moving or hover:
            # brush to get black background 
            brushColor = QColor('black')
            brushColor.setAlphaF (0.6)
            brush = pg.mkBrush (brushColor)

            labelOpts = {'color': QColor(Artist.COLOR_NORMAL),
                         'fill': brush,
                         'anchor': self._label_anchor,
                         'offset': (offset_x, 0)}
        else: 
            labelOpts = {'color': QColor(Artist.COLOR_LEGEND),
                         'anchor': self._label_anchor,
                         'offset': (offset_x, 0)}
        return labelOpts


    def _moving (self):
        """ default slot - point is moved by mouse """
        # to be overlaoded 

        if self.callbacks_suspended:
            return

        # callback to parent when moving
        if callable(self._callback_move):
            # let events finish before calling callback
            self._callback_move() 


    def _finished (self):
        """ default slot -  when point move is finished """
        # to be overlaoded 

    def _changed (self): 
        """ handle callback to parent when finished """
        if callable(self._callback_changed):
            # callback / emit signal delayed so we leave the scope of Graphics 
            timer = QTimer()                                
            timer.singleShot(10, self._callback_changed)     # delayed emit 


    # TargetItem overloaded ---------------------------

    @override
    def setPos (self,*args):
        # overridden as change detection of TargetItem is too sensible for numerical issues
        try:
            newPos = pg.Point(*args)
        except: 
            return                                  # ignore wrong args

        if (round(self._pos.x(), 6) !=  round(newPos.x(), 6) or
            round(self._pos.y(), 6) !=  round(newPos.y(), 6)): 
            # print ("not equal", self._pos, newPos, self._pos.x()+self._pos.y(), newPos.x()+newPos.y())
            super().setPos(*args)


    def setPos_silent (self, *args): 
        """ same as superclass targetItem.setPos but doesn't signal sigPositionChanged """

        with self._suspend_callbacks():
            # jpoint will take care of the x,y limits 
            self._jpoint.set_xy (*args)
            xy = self._jpoint.xy

            # used for high speed refresh 
            newPos = pg.Point(xy)
            if (round(self._pos.x(), 6) !=  round(newPos.x(), 6) or
                round(self._pos.y(), 6) !=  round(newPos.y(), 6)): 
                self._pos = newPos
                GraphicsObject.setPos(self, self._pos)            # call grand pa to avoid signal 


    @override
    def mouseClickEvent(self, ev : MouseClickEvent):
        """ pg overloaded - handle shift_click """
        if self.movable :
            if ev.modifiers() & Qt.KeyboardModifier.ShiftModifier: 
                ev.accept()
                self.sigShiftClick.emit(self) 
        return super().mouseClickEvent(ev)


    @override
    def mouseDragEvent(self, ev: MouseDragEvent):

        try:
            # it can happen that during move there is None in a position which leads to an exception
            super().mouseDragEvent (ev) 
        except:
            # avoid further processing 
            ev.accept()
            return

        if ev.isStart() and self.moving:
            self.setLabel (self.label_moving, self._label_opts(moving=True))
            self.setMovingBrush ()
            self.setPath (self._symbol_moving)
            self.setZValue (self._zValue_active)             # above all

        if ev.isFinish() and not self.moving:
            self.setLabel (self.label_static, self._label_opts(moving=False))
            self.setPath (self._symbol_movable)
            self.setZValue (self._zValue_passive)     


    @override
    def setPath (self, path_or_string):
        """ set the symbol path of self - overridden to set the symbol by string """

        if isinstance (path_or_string, str):
            # path_or_string is a symbol name
            if path_or_string in Symbols:
                path = Symbols[path_or_string]
            else:
                raise ValueError(f"Unknown symbol {path_or_string} for Movable_Point")
        else:
            # path_or_string is a Path or QPainterPath
            path = path_or_string

        super().setPath(path)


    @override
    def hoverEvent(self, ev):
        # overridden to allow mouse hover also for points which are not movable
        if (not ev.isExit()) and ev.acceptDrags(Qt.MouseButton.LeftButton):
            self.setMouseHover(True)
        else:
            self.setMouseHover(False)

 

    @override
    def setMouseHover (self, hover: bool):
        # overridden from TargetItem to get hover event for new label 

        if not self.mouseHovering is hover:
            if hover:
                self.setLabel (self.label_hover, self._label_opts(hover=hover))
                self.setZValue (self._zValue_active)              # above all
            else: 
                self.setLabel (self.label_static, self._label_opts(hover=hover))        
                self.setZValue (self._zValue_passive)             # quite above
                
        super().setMouseHover(hover)


    @override
    def setMovingBrush(self):
        """Set the brush that fills the symbol when moving.
        """
        if self.moving:
            self.currentBrush = self._movingBrush
            self.update()



class Movable_Curve_Point (Movable_Point):
    """ 
    Represents one control point of a Bezier or B-Spline curve 
    which can be moved by mouse and shows the coordinates as label when moving.,
    """

    @override
    def label_moving (self,*_):
        """ label precision depending on value """

        if self.x >= 1000:
            precision_x = 0
        elif self.x >= 100:
            precision_x = 1
        elif self.x >=10:
            precision_x = 2
        else:
            precision_x = 3

        if self.y >= 1000:
            precision_y = 0
        elif self.y >= 100:
            precision_y = 1
        elif self.y >=10:
            precision_y = 2
        else:
            precision_y = 3

        return f"x {self.x:.{precision_x}f}\ny {self.y:.{precision_y}f}"



class Movable_Curve (pg.PlotCurveItem):
    """
    pg.PlotCurveItem/UIGraphicsItem which represents 
    a Bezier or B-Spline curve which can be changed by the control points
    
    Points are implemented with Movable_Points
    A Movable_Point can also be fixed ( movable=False).
    See pg.TargetItem for all arguments 

    Callback 'on_changed' will return the (new) list of 'points'

    """
    def __init__ (self, 
                  jpoints : list[JPoint], 
                  id = None, 
                  color = None, 
                  movable = False,
                  label_anchor = (0,1),
                  show_static = False,                              # plot curve also when not in move 
                  show_on_move = True,                              # plot curve on moving
                  show_label = True,                                # show label P0, P1, ... for control points
                  movable_point_class = Movable_Curve_Point,        # to choose an individual Movable_Point
                  on_changed = None,                                # callback when finished moving a point with new list of points
                  on_move = None,                                   # callback when moving a point
                  symbol = 's',                                     # symbol of control points
                  **kwargs):

        self._callback_changed = on_changed if (callable(on_changed) and movable) else None
        self._callback_move    = on_move if (callable(on_move) and movable) else None
        self._id = id 
        self.movable = movable 
        self._show_on_move = show_on_move
 
        # init polyline of control points as PlotCurveItem (self)
          
        if movable:
            penColor = COLOR_EDITABLE
            clickable = True                            # allow ctrl_click to add points
        else:
            penColor = QColor (color).darker (150)
            clickable = False
        pen = pg.mkPen (penColor, width=1, style=Qt.PenStyle.DotLine)

        x = [jp.x for jp in jpoints]
        y = [jp.y for jp in jpoints]

        super().__init__(x, y, pen=pen, clickable=clickable, symbol=None, **kwargs)

        if movable:
            self.setZValue (10)                         # movable dotted line above other objects 
        else: 
            self.setZValue (5)

        # init control points as Movable_Points 

        self._movable_points : list[Movable_Curve_Point] = []

        for i, jpoint in enumerate (jpoints):

            if show_label:
                name = f"P{i}" if jpoint.name is None else jpoint.name
            else:
                name = ""
            
            p = movable_point_class (jpoint, parent=self, name=name, id = i, movable=movable, 
                                     color=color, symbol=symbol, 
                                     show_label_static=show_label, label_anchor=label_anchor,  
                                     **kwargs) 
            
            p.sigPositionChanged.connect        (self._moving_point)
            p.sigPositionChangeFinished.connect (self._finished_point)
            p.sigShiftClick.connect             (self._delete_point)
            self._movable_points.append(p)

        # init temp PlotCurve to represent curve during move 

        self._curve = None                              # a helper bezier or b-spline to show during move 
        self._u = None                                  # u distribution of helper curve 
        self._curve_item = None                         # plotItem of curve 

        if (movable and show_on_move) or show_static: 

            pen = pg.mkPen (QColor (color), width=1, style=Qt.PenStyle.DashLine)
            self._curve_item = pg.PlotCurveItem ([0],[0], pen=pen)
            self._curve_item.setParentItem (self)

            self._update_curve_item ()

            if not show_static:
                self._curve_item.hide()

    @property
    def id (self):
        """ returns id of self """
        return self._id 


    @property
    def curve (self) -> Bezier | BSpline:
        """ the Bezier self is working with - displayed on move  """
        # can be overloaded 
        # here - we use a helper bezier to show during move  
        if self._curve is None: 
            self._curve = Bezier (*self.points_xy())
        return self._curve

    @property
    def u (self) -> list:
        """ the curve paramter  """
        # can be overloaded 
        if self._u is None: 
            self._u = np.linspace (0.0, 1.0, 50)                # only 50 points for speed
        return self._u


    def points_xy (self) -> tuple[list, list]:
        """returns coordinates of self_movable_points as x, y lists """
        x, y = [], []
        for p in self._movable_points:
            x.append(p.x)
            y.append(p.y)
        return x, y

    @property
    def jpoints (self) -> list[JPoint]:
        """returns the list of jpoints of self_movable_points """

        return [p._jpoint for p in self._movable_points ]


    @override
    def mouseClickEvent(self, ev : MouseClickEvent):
        """ pg override - handle ctrl_click """
        if self.clickable and ev.modifiers() & Qt.KeyboardModifier.ControlModifier:

            if self.mouseShape().contains(ev.pos()):        # mouse pos close to line?

                x = round (ev.pos().x(),6)
                y = round (ev.pos().y(),6)
                added = self._add_point (x,y)               # try to add point, overriden in subclass

                if added: 
                    ev.accept()
                else: 
                    ev.ignore()
        return super().mouseClickEvent(ev)


    def _moving_point (self, aPoint : Movable_Point):
        """ slot - point is moved by mouse """

        self.setData(*self.points_xy())                     # update self (polyline) 

        self._update_curve()                                    

        if self._curve_item and self._show_on_move: 
            self._update_curve_item ()
            self._curve_item.show()

        # callback to parent when moving
        if callable(self._callback_move):
            # let events finish before calling callback
            QTimer.singleShot(0, lambda: self._callback_move()) 


    def _add_point (self, x: float, y: float) -> bool:
        """ 
        handle add point - will be called when ctrl_click on curve
        
        Returns: 
            inserted: True if point was added 
        """

        # to be overridden
        logger.debug (f"Curve ctrl_click at x={x} y={y} - not implemented")
        return False


    def _delete_point (self, aPoint : Movable_Point):
        """ slot - point should be deleted """

        # a minimum of 2 control points 
        if len(self._movable_points) <= 2: return

        # remove from list
        i = aPoint.id
        del self._movable_points[i]                         # update self point list 
        px, py = self.points_xy()
        self.setData(px, py)                                # update self (polyline) 

        self._update_curve_item ()                          # refresh curve plot item

        self._finished_point (aPoint)
        if aPoint.scene():                                  # sometimes scene get lost ... (?) 
            aPoint.scene().removeItem(aPoint)               # final delete from scene 


    def _update_curve (self):
        """ update curve from movable points"""

        # can be overloaded 
        self.curve.set_cpoints(*self.points_xy())      


    def _update_curve_item (self):
        """ update curve item from curve - called on move """

        if self._curve_item: 
            x,y = self.curve.eval(self.u)                  # update of curve
            self._curve_item.setData (x, y)
            self._curve_item.show()


    def _finished_point (self, aPoint=None):
        """ slot - point move is finished """
        
        if callable(self._callback_changed):
            # let events finish before calling callback 
            QTimer.singleShot(0, lambda: self._callback_changed())



class Text_Button (pg.LabelItem):
    """
    Text Button within a PlotItem 
    
    It's a LabelItem reacting on mouse click and supports hovering.
    The position is defined relative within a PlotItem

    Emit clicked signal or use on_clicked callback on click with scene position

    See pg.LabelItem for all arguments 

    """

    name = 'Button'                                         # name of self - shown in 'label'

    clicked = pyqtSignal(object)                            # signal when button is clicked with scene position 

    def __init__ (self, 
                  text : str,                               # button text
                  parent = None,                            # to attach self to parent (PlotItem)
                  color : str = 'lightgray',                # text color
                  size : str = "10pt",                      # text size in pt
                  parentPos : tuple = (0.0, 0.0),           # relative position within parent PlotItem
                  itemPos : tuple = (0.0, 0.1),             # relative position of anchor with self
                  offset : tuple = (10,10),                 # pixel offset
                  zValue : int = 10,                        # z value of self
                  frame_color : str = '#505050',          # frame color
                  frame_radius : int = 3,                   # frame corner radius
                  frame_pad : int = 4,                      # frame padding
                  brush_color :str="#212121",             # background color static
                  brush_color_hover :str="#484747",       # background color hover
                  on_clicked : Callable = None,             # callback on click with scene position
                  **kwargs):

        self._on_clicked  = on_clicked if callable(on_clicked) else None
        self._brush_color_hover = brush_color_hover
        self._brush_color  = brush_color
        self._frame_color  = frame_color
        self._frame_radius = frame_radius
        self._frame_pad    = frame_pad
        self._button_frame = None

        super().__init__(text, color=color, size=size,**kwargs)

        # set self (LabelItem) - attach to parent PlotItem

        if parent is not None:
            self.setParentItem (parent)
            self.anchor (itemPos=itemPos, parentPos=parentPos, offset=offset)
            self.setZValue (zValue)

        if brush_color_hover:
            self.setAcceptHoverEvents(True)
        if self._on_clicked: 
            self.setAcceptedMouseButtons(Qt.MouseButton.LeftButton)

        # frame around text with background (hover) color
        self._create_frame_around_text ()


    def _create_frame_around_text (self):
        """ create frame around text with background (hover) color """

        rect = self.boundingRect()
        height_correction = int(rect.height() / 8 )           # to better fit text vertically
        rect.adjust(0,height_correction+1,0,-height_correction)

        rect.adjust(-self._frame_pad, -self._frame_pad, self._frame_pad, self._frame_pad)

        # create rounded rectangle path for text background
        path = QPainterPath()
        path.addRoundedRect(rect, self._frame_radius, self._frame_radius)
        # Create frame around text - QGraphicsRectItem based on rect
        frame = QGraphicsPathItem(path, parent=self)
        pen = QPen(QColor(self._frame_color))
        pen.setWidthF (1)
        frame.setPen(pen)
        frame.setBrush(QColor(self._brush_color))
        frame.setZValue(-1)                          # as frame is child, zValue is relative behind text

        self._button_frame = frame


    def set_text(self, text, **args):
        """ set new text of button with frame update """
        # buggy! frame size is not always adjusted correctly  
        
        super().setText(text, **args)

        if self._button_frame is not None:
            self.scene().removeItem(self._button_frame)

        # Force the internal QGraphicsTextItem to update its layout
        self.item.adjustSize()

        self._create_frame_around_text ()


    def mousePressEvent(self, event):
        """ handle click event to call on_clicked callback """
        if event.button() == Qt.MouseButton.LeftButton:
            pos : QPoint = event.screenPos()
            if self._on_clicked:
                # leave click event scope before calling callback 
                QTimer.singleShot (10, lambda: self._discard_scene_press() or self._on_clicked(pos))
            else:
                QTimer.singleShot (10, lambda: self._discard_scene_press() or self.clicked.emit(pos))
        super().mousePressEvent(event)


    def _discard_scene_press (self):
        """
        Remove the pending press of self from the pyqtgraph scene.

        A popup menu opened on click consumes the mouse release, so the scene keeps
        the stale press. The next drag in the diagram then starts from the button
        position, and the view jumps.
        """
        scene = self.scene()
        if isinstance (scene, pg.GraphicsScene):
            scene.clickEvents = [e for e in scene.clickEvents 
                                 if e.button() != Qt.MouseButton.LeftButton]

    @override
    def hideEvent(self, event):
        """ handle hide event to reset background color """
        if self._button_frame is not None:
            self._button_frame.setBrush(QColor(self._brush_color))
        return super().hideEvent(event)
    

    def hoverEnterEvent(self, event):
        """ handle hover enter event to change background color """
        if self._button_frame:
            self._button_frame.setBrush(QColor(self._brush_color_hover))
        return super().hoverEnterEvent(event)


    def hoverLeaveEvent(self, event):
        """ handle hover leave event to change background color """
        if self._button_frame is not None:
            self._button_frame.setBrush(QColor(self._brush_color))
        return super().hoverLeaveEvent(event)


class Icon_Button (pg.GraphicsWidgetAnchor, pg.ButtonItem):

    """
    Tool Button within a PlotItem 
    
    It's a ButtonItem anchored within a PlotItem

    Emit clicked signal or use on_clicked callback on click with scene position

    See pg.ButtonItem for all arguments 

    """

    name = 'Icon_Button'                                    # name of self - shown in 'label'

    clicked = pyqtSignal(object)                            # signal when button is clicked with self as argument

    def __init__ (self, 
                  icon_name : str,                          # button Icon name
                  parent = None,                            # to attach self to parent (PlotItem)
                  width : int = 26,                         # button width in pixel
                  parentPos : tuple = (1.0, 0.0),           # relative position within parent PlotItem
                  itemPos : tuple = (1.0, 0.0),             # relative position of anchor with self
                  offset : tuple = (-10,10),                # pixel offset
                  zValue : int = 10,                        # z value of self
                  on_clicked : Callable = None,             # callback on click with scene position
                  **kwargs):

        self.icon_name = icon_name

        icon   = Icon (icon_name,light_mode = False)
        pixmap = icon.pixmap(QSize(52,52))

        pg.ButtonItem.__init__(self, pixmap=pixmap, width=width, parentItem=parent, **kwargs)
        pg.GraphicsWidgetAnchor.__init__(self)

        self._on_clicked = on_clicked if callable(on_clicked) else None

        # set self (ButtonItem) - attach to parent PlotItem

        if parent is not None:
            self.anchor (itemPos=itemPos, parentPos=parentPos, offset=offset)
            self.setZValue (zValue)


    @override
    def mouseClickEvent(self, ev):

        # bug? mouseClickEvent of ButtonItem is not called to first click, when Menu Action is selected
        #  - so we ignore mouseClickEvent and use mousePressEvent instead
        pass


    @override
    def mousePressEvent(self, event):
        """ handle click event to call on_clicked callback """
        if event.button() == Qt.MouseButton.LeftButton:
            if self._on_clicked:
                # leave click event scope before calling callback 
                QTimer.singleShot (10, lambda: self._on_clicked(self))
            else:
                QTimer.singleShot (10, lambda: self.clicked.emit(self))
            event.accept()
        super().mousePressEvent(event)

# ---------------------------------------------------------------------------
# ---------------------------------------------------------------------------


class Legend_With_Header (pg.GraphicsWidgetAnchor, pg.GraphicsWidget):
    """
    Anchored container holding an optional HTML header and a standard LegendItem.

    Also manages entries shared by several artists: no duplicates, removal
    without leaving empty rows, and a fixed row height.
    """

    HEADER_GAP = 2
    PADDING = 5
    BACKGROUND_ALPHA = 200
    ROW_HEIGHT = 30
    SUPPORTED_ITEMS = (pg.PlotDataItem, pg.ScatterPlotItem, pg.PlotCurveItem)


    @classmethod
    def for_plot_item (cls, plot_item: pg.PlotItem, offset=(30, 30), **kwargs) -> "Legend_With_Header":
        """ return the plot item's shared header-capable legend, creating it if needed"""

        legend = plot_item.legend
        if legend is None:
            legend = cls (offset=offset, **kwargs)
            legend.setParentItem (plot_item.getViewBox())
            plot_item.legend = legend
        elif not isinstance (legend, cls):
            raise TypeError (f"Expected {cls.__name__}, got {type(legend).__name__}")

        return legend


    def __init__ (self, *args, z_value : float | None = None, **kwargs):
        pg.GraphicsWidget.__init__ (self)
        pg.GraphicsWidgetAnchor.__init__ (self)

        self._z_value = z_value
        self._legend = pg.LegendItem (*args, **kwargs)
        self.offset = self._legend.opts["offset"]
        self.frame = self._legend.frame
        if self._legend.opts["brush"].style() == Qt.BrushStyle.NoBrush:
            self._legend.setBrush (pg.mkBrush(0, 0, 0, self.BACKGROUND_ALPHA))
        self._legend.frame = False
        self._legend.opts["offset"] = None
        self._legend.offset = None
        self._size = self._legend.size
        self.size = self._size
        self._legend.setSizePolicy (QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

        self.setFlag (self.GraphicsItemFlag.ItemIgnoresTransformations)

        self._layout = QGraphicsLinearLayout (Qt.Orientation.Vertical)
        self._layout.setContentsMargins (self.PADDING, self.PADDING, self.PADDING, self.PADDING)
        self._layout.setSpacing (0)
        self.setLayout (self._layout)
        self._layout.addItem (self._legend)
        self._layout.setAlignment (self._legend, Qt.AlignmentFlag.AlignRight)

        self._header_html = None
        self._header_color = None
        self._header_size = None
        self._header_item = None


    def set_header_html (self, header_html : str | None, color=None, size="10pt"):
        """ add or replace a full-width HTML block above legend entries"""

        header_html = header_html or None
        if (header_html == self._header_html
                and color == self._header_color
                and size == self._header_size):
            return

        self._remove_header_item ()
        self._header_item = None
        self._header_html = header_html
        self._header_color = color
        self._header_size = size

        if header_html is not None:
            header_color = color if color is not None else self.opts["labelTextColor"]
            self._header_item = pg.LabelItem (header_html, color=header_color, size=size)
            self._header_item.setParentItem (self)
            self._layout.insertItem (0, self._header_item)
            self._layout.setAlignment (self._header_item, Qt.AlignmentFlag.AlignLeft)

        self._layout.setSpacing (self.HEADER_GAP if self._header_item is not None else 0)
        self.updateSize()


    def setParentItem (self, parent):
        """ anchor the legend behind the ViewBox's plot items"""

        result = pg.GraphicsWidget.setParentItem (self, parent)
        if isinstance (parent, pg.ViewBox):
            # Plot items live in a sibling group, so their own z-values cannot order them against us.
            z_value = parent.childGroup.zValue() if self._z_value is None else self._z_value
            pg.GraphicsWidget.setZValue (self, z_value)
            if self._z_value is None:
                self.stackBefore (parent.childGroup)
        if self.offset is not None:
            offset = pg.Point (self.offset)
            anchor = (1 if offset[0] <= 0 else 0, 1 if offset[1] <= 0 else 0)
            self.anchor (itemPos=anchor, parentPos=anchor, offset=offset)
        return result


    def setZValue (self, z_value: float | None):
        """Set the container Z-order; None restores automatic stacking behind plot items."""

        self._z_value = z_value
        if z_value is None:
            parent = self.parentItem()
            if isinstance (parent, pg.ViewBox):
                super().setZValue (parent.childGroup.zValue())
                self.stackBefore (parent.childGroup)
        else:
            super().setZValue (z_value)


    def setOffset (self, offset):
        """ set the offset position relative to the parent"""

        self.offset = offset
        if offset is not None and self.parentItem() is not None:
            offset = pg.Point (offset)
            anchor = (1 if offset[0] <= 0 else 0, 1 if offset[1] <= 0 else 0)
            self.anchor (itemPos=anchor, parentPos=anchor, offset=offset)


    @property
    def items (self):
        """ the entries held by the standard LegendItem"""

        return self._legend.items


    @property
    def opts (self):
        """ options retained by the standard LegendItem"""

        return self._legend.opts


    def setLabelTextColor (self, *args, **kwargs):
        """ set the text color for regular legend entries"""

        self._legend.setLabelTextColor (*args, **kwargs)


    def labelTextColor (self):
        """ return the text color for regular legend entries"""

        return self._legend.labelTextColor()


    def setLabelTextSize (self, size):
        """ set the text size for regular legend entries"""

        self._legend.setLabelTextSize (size)
        self.updateSize()


    def labelTextSize (self):
        """ return the text size for regular legend entries"""

        return self._legend.labelTextSize()


    def setPen (self, *args, **kwargs):
        """ set the border pen"""

        self._legend.setPen (*args, **kwargs)
        self.update()


    def pen (self):
        """ return the border pen"""

        return self._legend.pen()


    def setBrush (self, *args, **kwargs):
        """ set the background brush"""

        self._legend.setBrush (*args, **kwargs)
        self.update()


    def brush (self):
        """ return the background brush"""

        return self._legend.brush()


    def addItem (self, item, name):
        """ add an item to the regular legend"""

        self._legend.addItem (item, name)
        self.updateSize()


    def removeItem (self, item):
        """ remove an item from the regular legend"""

        self._legend.removeItem (item)
        self.updateSize()


    def has_entry (self, name : str) -> bool:
        """ True if an entry with 'name' is already in legend"""

        return any (label.text == name for _, label in self._legend.items)


    def add_entry (self, plot_item, name : str) -> bool:
        """ add 'plot_item' as entry 'name' - returns False if 'name' already exists
            (no resize - call adjust_row_heights when done)"""

        if not isinstance (plot_item, self.SUPPORTED_ITEMS):
            raise ValueError (f"{type(plot_item)} not supported for legend")

        if self.has_entry (name):
            return False

        self._legend.addItem (plot_item, name)
        plot_item.opts['name'] = name
        return True


    def remove_entries (self, names : list[str]):
        """ remove entries having 'names' and rebuild legend without empty rows
            (no resize - call adjust_row_heights when done)"""

        if not names:
            return

        for name in names:
            self._legend.removeItem (name)

        self.rebuild_layout ()


    def rebuild_layout (self):
        """ re-add all entries to layout to avoid empty rows after removal"""

        for sample, label in self._legend.items:
            self._legend.layout.removeItem (sample)                 # just remove from layout (not from scene)
            self._legend.layout.removeItem (label)
        for sample, label in self._legend.items:
            self._legend._addItemToLayout (sample, label)


    def adjust_row_heights (self, item_height : int = None):
        """ set fixed height of all rows - as it tends to change in LegendItem"""

        item_height = item_height if item_height is not None else self.ROW_HEIGHT
        for row in range (self._legend.layout.rowCount()):
            self._legend.layout.setRowFixedHeight (row, item_height)

        self._legend.updateSize()
        self.updateSize()


    def updateSize (self):
        """ resize the container to fit the header and regular entries"""

        self._legend.updateSize()
        if self._size is not None:
            width, height = self._size
        else:
            legend_rect = self._legend.geometry()
            width = legend_rect.width() + 2 * self.PADDING
            height = legend_rect.height() + 2 * self.PADDING
            if self._header_item is not None:
                header_size = self._header_item.effectiveSizeHint(Qt.SizeHint.PreferredSize)
                width = max (width, header_size.width() + 2 * self.PADDING)
                height += header_size.height() + self.HEADER_GAP

        self.setGeometry (0, 0, width, height)
        self._layout.invalidate()                       # LegendItem.updateSize moved it to (0,0) - re-layout now, not next frame
        self._layout.activate()


    def set_vertical_spacing (self, spacing : float):
        """ set spacing between rows of the contained LegendItem"""

        self._legend.layout.setVerticalSpacing (spacing)
        self._legend.updateSize()
        self.updateSize()


    def paint (self, painter, *args):
        """ draw the shared legend frame and background"""

        if self.frame:
            painter.setPen (self._legend.opts["pen"])
            painter.setBrush (self._legend.opts["brush"])
            painter.drawRect (self.boundingRect())


    def _remove_header_item (self):
        """ remove the header item and its background from the container"""

        if self._header_item is None:
            return

        self._layout.removeItem (self._header_item)
        scene = self._header_item.scene()
        self._header_item.setParentItem (None)
        self._header_item.close()
        if scene:
            scene.removeItem (self._header_item)
        self._header_item = None


class Artist(QObject):
    """
        Abstract class:
        
        An Artist is responsible for plotting one or more PlotDataItem (pg)
        within a given ViewBox 

        An Artist is alawys subclassed from Artist_Abstract and enriched with
        data aware, semantic functionsto plot the data it is intended to do

        All ViewBox settings are made 'outside' of an Artist

        On init the artist doesn't plot data. It has to be 'plot' or 'refresh' 

    """

    name = "Abstract Artist" 

    SIZE_HEADER         = 13                            # size in pt 
    SIZE_HEADER_SMALL   = 11                            
    SIZE_NORMAL         = 10 
    SIZE_SMALL          = 8

    COLOR_HEADER        = "whitesmoke"
    COLOR_NORMAL        = "silver"
    COLOR_LEGEND        = "darkgray"
    COLOR_HELP          = QColor ("#1B73CB")          # darker dodgerblue
    COLOR_HINT          = "dimgray"         

    show_mouse_helper_default   = True                  # global setting to show mouse helper points

    sig_help_message     = pyqtSignal (object, str)     # new user help message of self 

    sig_moving           = pyqtSignal ()                # Moving_Point or Curve is moving 
    sig_changed          = pyqtSignal ()                # moving finished - data changed


    def __init__ (self, pi: pg.PlotItem , 
                  getter = None,       
                  show = True,
                  show_mouse_helper = None,
                  show_legend = False):
        """
 
        Args:
            pi: PlotItem where PlotDataItems will be added 
            getter: getter for data_objects (either bound method or objects)  
            show: True: self is active and will be shown on next refresh
            show_points: show data points as markers  
        """

        super().__init__()

        self._pi = pi                       # (parent) plotItem
        self._getter = getter               # bounded method to the model e.g. Wing 

        self._show = show is True           # should self be plotted? 
        self._show_legend = show_legend is True 
        self._show_mouse_helper = show_mouse_helper 

        self._plots = []                    # plots (PlotDataItem) made up to now 

        self._t_fn  = None                  # coordinate transformation function accepting x,y
        self._tr_fn = None                  # reverse transformation function accepting xt,yt

        # ! do not 'plot' on init 


    @override
    def __repr__(self) -> str:
        # get a nice print string 
        return f"<{type(self).__name__}>"


    # ------- public ----------------------

    @property
    def data_object (self): 
        # to be ooverloaded - or implemented with semantic name 
        try:
            if callable(self._getter):
                return self._getter()
            else: 
                return self._getter
        except:
            return None


    @property
    def data_list (self): 
        # to be overloaded - or implemented with semantic name        
        if isinstance (self.data_object, list):
            return self.data_object
        else: 
            return [self.data_object]   


    @property
    def show (self):
        """ is self active """ 
        return self._show

    def set_show (self, aBool, refresh=True):
        """
        switch to enable/disable self
            - refresh=True: will immediatly refresh (if PlotItem is visible) 
        """
        self._show = aBool is True 

        if self.show: 
            if refresh:
                self.plot()                                 

        else:
            self._remove_legend_items ()
            self._remove_plots ()
            self._adjust_legend_item_height ()

            self.set_help_message (None)                        # remove user help message


    @property
    def show_legend (self): return self._show_legend
    def set_show_legend (self, aBool):
        """ user switch to show legend for plots
        """
        self._show_legend = aBool is True 

        if self.show_legend:
            self.plot()
        else: 
            self._remove_legend_items ()
            self._adjust_legend_item_height ()

    @property
    def show_mouse_helper (self):
        """ show mouse helpers of self"""
        if self._show_mouse_helper is None:
            return Artist.show_mouse_helper_default
        else: 
            return self._show_mouse_helper


    def set_show_mouse_helper (self, aBool : bool):
        """ on/off for mouse helper of self - for global setting use class variable"""
        self._show_mouse_helper = aBool == True


    @property
    def t_fn (self):
        """ current active transformation function to transform x,y in view coordinates"""
        if self._t_fn is None: 
            return lambda x,y : (x,y)                   # dummy 1:1 tra<nsformation
        else: 
            return self._t_fn
    
    def set_t_fn (self, transform_fn):
        """ set transformation function to transform x,y in view coordinates"""
        if transform_fn is not None:
            if callable (transform_fn):
                self._t_fn = transform_fn
            else:
                raise ValueError ("transformation function is not callable")
        else:
            self._t_fn = None 


    @property
    def tr_fn (self):
        """ current active reverse transformation function to transform x,y from view coordinates"""
        if self._tr_fn is None: 
            return lambda x,y : (x,y)                   # dummy 1:1 transformation
        else: 
            return self._tr_fn
    
    def set_tr_fn (self, transform_fn):
        """ set reverse transformation function to transform x,y from view coordinates"""
        if transform_fn is not None:
            if callable (transform_fn):
                self._tr_fn = transform_fn
            else:
                raise ValueError ("transformation function is not callable")
        else:
            self._tr_fn = None 


    def set_help_message (self, aMessage : str):
        """ set user help message - signal it parent"""
        self.sig_help_message.emit (self, aMessage)


    def plot (self):
        """
        (re)plot - existing plots will be deleted - only if PlotItem of self is visible
        """
        if self.show and self._pi.isVisible():

            self._remove_legend_items ()
            self._remove_plots ()

            if self.show_legend:
                self._ensure_legend()

            if self.data_object is not None:

                self._plot()                        # plot data list 

                if self._plots:
                    logger.debug  (f"{self} of {self._pi} - plot {len(self._plots)} items")

            # single legend resize after all entries were removed / added
            self._adjust_legend_item_height ()


    def refresh(self):
        """
        refresh current plots - only if PlotItem of self is visible 
        """

        if self.show:

            # pi is either a Diagram_Item with isVisible_effective or a PlotItem with isVisible
            is_visible = getattr(self._pi, "isVisible_effective", self._pi.isVisible)
            if is_visible():
                self.plot()


    # --------------  private -------------

    def _ensure_legend (self) -> Legend_With_Header:
        """ return the shared legend, creating it if needed"""

        legend = Legend_With_Header.for_plot_item (self._pi, offset=(-10,10), verSpacing=0)
        legend.setLabelTextColor (self.COLOR_LEGEND)
        return legend

    def _plot (self):
        """ main method to plot the items"""
        # do plot - overwritten in sublass
        pass


    def _plot_dataItem (self, x, y,  
                        name=None, 
                        zValue=1,
                        **kwargs) -> pg.PlotDataItem:
        """ plot DataItem and add it to self._plots etc """

        # (optional) transformation of coordinate 
        xt, yt = self.t_fn (x,y)

        p = pg.PlotDataItem  (xt, yt, **kwargs)

        p.setZValue (zValue)

        self._add (p, name=name)

        return p 

    def _plot_circle (self, 
                    *args,                                              # optional: tuple or x,y
                     symbol='o', color=None, style=Qt.PenStyle.SolidLine, 
                     size : float = None,                               # size of circle 
                     zValue=3,
                     brush=None,                                        # defaults to transparent black
                     name: str | None = None,                           # to show in legend 
                     ) -> pg.ScatterPlotItem:

        if isinstance (args[0], tuple):
            x = args[0][0] 
            y = args[0][1] 
        else: 
            x = args[0]
            y = args[1] 

        # (optional) transformation of coordinate 
        xt, yt = self.t_fn (x,y)

        # pen style and brush
        color = QColor(color) if color else QColor(self.COLOR_NORMAL)
        pen = pg.mkPen (color, style=style)   

        if brush is None: 
            brush = QColor ("black")
            brush.setAlphaF (0.3)

        p = pg.ScatterPlotItem  ([xt], [yt], symbol=symbol, size=size, pxMode=False, 
                                 pen=pen, brush=brush, name=name)
        p.setZValue(zValue)                                 # move to foreground 

        return self._add(p, name=name) 


    def _plot_point (self,*args, 
                  text : str = None, textColor = None, textFill  = None, textOffset = (0,0), anchor = (0,1),
                  symbol = 'o', color  = "red", brush  = None, size = 7, style=Qt.PenStyle.SolidLine,
                  zValue=3, 
                  angle=0, ensureInBounds=False,
                  name=None,
                  html = None,                                      # alternate html for textitem 
                  **kwargs) -> pg.TargetItem:
        """Plot a point with an optional label that follows it in the ViewBox.

        Coordinates are transformed with the artist's ``t_fn`` before plotting.
        The point symbol and label remain screen-sized while the ViewBox is
        zoomed. If ``html`` is supplied, it replaces the plain-text label.

        Args:
            *args: Point coordinates as ``(x, y)``, separate ``x`` and ``y``
                values, or a :class:`JPoint`.
            text: Optional plain-text label. Ignored as visible content when
                ``html`` is supplied.
            textColor: Label text color. Defaults to the artist's normal color.
            textFill: Optional brush used to fill the label background.
            textOffset: Label offset from the point in pixels.
            anchor: Normalized label anchor within its bounds.
            symbol: Point symbol name accepted by pyqtgraph's ``TargetItem``.
            color: Point outline color; also supplies the default point brush.
            brush: Optional point fill brush. Defaults to ``color``.
            size: Point symbol size in pixels.
            style: Qt pen style used to draw the point outline.
            zValue: Graphics stacking order for the point.
            angle: Label rotation angle in degrees.
            ensureInBounds: If true, include the label bounds in ViewBox
                autorange calculations.
            name: Optional name used for a legend entry when a legend is shown.
            html: Optional rich-text HTML content for the label. Takes
                precedence over ``text``.
            **kwargs: Additional keyword arguments passed to
                :class:`pyqtgraph.TargetItem`.

        Returns:
            The created :class:`pyqtgraph.TargetItem`.

        Raises:
            ValueError: If the positional arguments cannot be interpreted as
                point coordinates.
        """

        # support x,y or (x,y) or  JPoint 

        if len(args) == 1:
            if isinstance (args[0], JPoint):
                xy = args[0].xy
            else: 
                xy = args[0]
        elif len(args) == 2:
            xy = (args[0], args[1])
        else: 
            raise ValueError ("Arguments couldn't be interpreted as x,y")

        # (optional) transformation of coordinate 
        xy = self.t_fn (*xy)
        
        # symbol pen colors and brushes 

        pen   = pg.mkPen (color, width=1, style=style)
        brush = brush if brush is not None else QColor(color) 

        # text (label) options 

        color = QColor(textColor) if textColor else QColor(self.COLOR_NORMAL)
        labelOpts = {'anchor': anchor, 'color': color, 'fill': textFill, 'offset': textOffset, 
                    'angle': angle, 'ensureInBounds': ensureInBounds}

        if html is not None and not text:
            text = "dummy"                              # create a dummy label to be replaced by HTML content

        # create TargetItem  

        p = pg.TargetItem (pos=xy, pen= pen, brush = brush, 
                            symbol=symbol, size=size, movable=False,
                            label = text, labelOpts = labelOpts, **kwargs)

        if html is not None:
            p.label().setHtml(html)

        p.setZValue (zValue)

        self._add (p, name=name)

        return p 
    

    def _plot_text (self, text : str, color=None, fontSize=None, 
                          parentPos = (0.5,0.5),    # pos within PlotItem 
                          itemPos = (0,1),          # box anchor of TextItem 
                          offset = (0,0)            # offet in px 
                          ):
        """ plot text label at fixed position using LabelItem """

        if not text: return 

        fontSize = fontSize if fontSize is not None else self.SIZE_NORMAL
        color = color if color is not None else self.COLOR_NORMAL

        label = pg.LabelItem(text, color=QColor(color), size=f"{fontSize}pt")    

        # addItem to PlotItem doesn't work (would be added to viewbox and scaled)     
        label.setParentItem(self._pi)
        label.anchor(itemPos=itemPos, parentPos=parentPos, offset=offset)
        label.setZValue(5)

        # manuel add to self items 
        self._plots.append(label)


    def _remove_plots (self):
        """ remove self plots from GraphicsView """

        p : pg.PlotDataItem
        for p in self._plots:

            if isinstance (p, pg.LabelItem):
                # in case of LabelItem, p is added directly to the scene via setParentItem
                self._pi.scene().removeItem (p)
            else: 
                # normal case - p is an item of PlotItem 
                self._pi.removeItem (p)

        self._plots = []


    def _remove_plot (self, p):
        """ remove a single plots from GraphicsView """

        if p in self._plots:

            if isinstance (p, pg.LabelItem):
                # in case of LabelItem, p is added directly to the scene via setParentItem
                self._pi.scene().removeItem (p)
            else: 
                # normal case - p is an item of PlotItem 
                self._pi.removeItem (p)

            self._plots.remove (p)


    def _add_legend_item (self, plot_item, name : str = None):
        """ add legend item having 'name'"""

        legend : Legend_With_Header = self._pi.legend

        if legend is not None and self.show_legend and name:

            if isinstance (plot_item,  pg.TargetItem):

                if legend.has_entry (name):
                    return

                # create a dummy PlotItem as TargetItem won't appear in legend 
                size_legend = 10    
                pen    = plot_item.pen
                symbol = plot_item._path 
                brush  = plot_item.brush
                p = pg.ScatterPlotItem ([], [], pen= pen, brush=brush, symbol=symbol, size=size_legend, pxMode=True)
                self._add (p, name=name) 

            else: 

                legend.add_entry (plot_item, name)


    def _remove_legend_items (self):
        """ removes legend items of self """

        legend : Legend_With_Header = self._pi.legend

        if legend is not None:
            # e.g. TargetItems do not have name()
            names = [p.name() for p in self._plots if callable (getattr (p, "name", None))]
            legend.remove_entries ([name for name in names if name])


    def _adjust_legend_item_height (self):
        """ set height of all single legend items"""

        if self._pi.legend is not None:
            self._pi.legend.adjust_row_heights ()


    def _refresh_plots (self):
        """ set new x,y data into plots"""
        # can be overridden for high speed refresh 
        self.plot()             # default - normal plot 


    def _add(self, plot_item: pg.PlotDataItem, name = None):
        """ 
        Add new plot item to self plots
            name: ... of item in legend  
        """

        self._pi.addItem (plot_item)
        self._plots.append(plot_item)

        # add to legend having name 
        self._add_legend_item (plot_item, name)
 
        return plot_item 