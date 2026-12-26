#!/usr/bin/env python
# -*- coding: utf-8 -*-

"""  

The "Artists" to plot a airfoil object on a pg.PlotItem 

"""
import html 
from typing                     import NamedTuple, Callable

from ..base.math_util           import derivative1
from ..base.artist              import *
from ..base.cst                 import CST
from ..base.spline              import Bezier, HicksHenne, BSpline

from ..model.airfoil            import (Airfoil, Airfoil_Bezier, Airfoil_BSpline, Airfoil_CST, 
                                        usedAs, Geometry, Flap_Setter)
from ..model.geometry           import Line, Paneling
from ..model.geometry_curve     import Geometry_Curve
from ..model.geometry_bezier    import Geometry_Bezier,  Side_Airfoil_Bezier
from ..model.geometry_bspline   import Geometry_BSpline, Side_Airfoil_BSpline
from ..model.geometry_hicks_henne import Side_Airfoil_HicksHenne
from ..model.geometry_cst       import Geometry_CST, Side_Airfoil_CST
from ..model.polar_set          import * 

from PyQt6.QtGui                import QColor, QBrush, QPen, QTransform, QPainterPath, QCursor, QFont
from PyQt6.QtCore               import pyqtSignal, QObject, QTimer
from PyQt6.QtWidgets            import QToolTip


import logging
logger = logging.getLogger(__name__)
# logger.setLevel(logging.DEBUG)


# -------- additional symbols to plot ------------------------

def _symbol_transition_right ():
    """ Symbol transition - create double wave"""

    path = QPainterPath()
    # coords = [(-0.125, 0.125), (0, 0), (0.125, 0.125),
    #             (0.05, 0.125), (0.05, 0.5), (-0.05, 0.5), (-0.05, 0.125)]
    coords = [
            (0,0),
            (0,0.125),
            (-0.04, 0.125),
            (-0.04, -0.125),
            (0, -0.125),
            (0,0),
            (0.05, 0.075),
            (0.15, -0.075),
            (0.25, 0.075),
            (0.35, -0.075),
            (0.4, 0)]
    path.moveTo(*coords[0])
    for x,y in coords[1:]:
        path.lineTo(x, y)

   # Scale by 4
    transform = QTransform()
    transform.scale(4, 4)
    transform.translate(0.03,0)
    return transform.map(path)

SYMBOL_TRANSITION_RIGHT  = _symbol_transition_right()       



# -------- helper functions ------------------------

def _color_airfoil (airfoils : list[Airfoil] | Airfoil | None = None, airfoil: Airfoil = None) -> QColor:
    """ returns QColor for airfoil depending on its type """

    # Allow shorthand call style: _color_airfoil(airfoil)
    if isinstance(airfoils, Airfoil) and airfoil is None:
        airfoil = airfoils
        airfoils = None

    if airfoils is None:
        airfoils = []

    if airfoil is None or not isinstance(airfoil, Airfoil):
        return QColor('gray')

    alpha = 1.0
    airfoil_type = airfoil.usedAs

    if airfoil_type == usedAs.DESIGN:
        color = 'deeppink'
    elif airfoil_type == usedAs.NORMAL:
        color = 'springgreen'  
    elif airfoil_type == usedAs.FINAL:
        # color = QColor('turquoise').lighter (120)
        color = 'springgreen'  
    elif airfoil_type == usedAs.SEED:
        color = 'dodgerblue'
    elif airfoil_type == usedAs.REF: 
        i, n = airfoil.usedAs_i_Ref (airfoils)  
        color = color_in_series ('lightskyblue', i, n, delta_hue=0.4)                      
    elif airfoil_type == usedAs.TARGET:
        color = 'cornflowerblue'
    elif airfoil_type == usedAs.SECOND:
        color = 'cornflowerblue'
    else:
        color = 'gray'
    qcolor =  QColor (color) 

    if alpha != 1.0:
        qcolor.setAlphaF (alpha) 
    return qcolor


def _label_airfoil (airfoils : list[Airfoil], airfoil: Airfoil) -> str:
    """ nice label including usedAs for airfoil"""

    if airfoil.usedAs == usedAs.REF:
        i, n = airfoil.usedAs_i_Ref (airfoils)  
        use = f"Ref {i+1}: "
    elif airfoil.usedAs in [usedAs.DESIGN, usedAs.NORMAL] or airfoil.usedAs is None: # no prefix 
        use = ""
    else: 
        use = f"{airfoil.usedAs}: " 

    label = f"{use}{airfoil.name_to_show}"
    return label 



class Movable_Highpoint (Movable_Point):
    """ 
    Represents the highpoint of an airfoil Line object,
    which can be moved to change the highpoint 
    """

    def __init__ (self, 
                  geo : Geometry, 
                  line : Line, 
                  line_plot_item : pg.PlotDataItem, *args, 
                  movable : bool = False,
                  color : QColor|str, 
                  **kwargs):

        # Bezier and BSpline is changed via control points 
        if geo.isCurve:
            movable = False 

        # symmetrical? - only thickness allowed 
        elif geo.isSymmetrical: 
            if line.type in ( Line.Type.CAMBER, Line.Type.UPPER, Line.Type.LOWER):
                movable = False 

        self.name = 'max '+ line.name
        self._geo = geo
        self._line_type = line.type
        self._line_plot_item = line_plot_item

        super().__init__(line.highpoint.xy, 
                         color = color, 
                         movable = movable, 
                         show_label_static = movable,
                         **kwargs)


    def label_static (self, *_):

        if self._line_type == Line.Type.CAMBER and self._geo.isSymmetrical: 
            return  "No camber - symmetrical" 
        else:  
            return super().label_static()

    def label_moving (self, *_):

        if self._line_type == Line.Type.CAMBER and self._geo.isSymmetrical: 
            return  "No camber - symmetrical" 
        else:  
            return f"{self.y:.2%} @ {self.x:.2%}"


    @override
    def _moving (self, _):
        """ slot - point is moved by mouse """
        # overlaoded to update airfoil geo 
        # update highpoint coordinates
        self._geo.set_highpoint_of (self._line_type, (self.x, self.y), moving=True)

        # update self xy if we run against limits 
        line = self._geo.get_line(self._line_type)
        self.setPos(line.highpoint.xy)

        # update line plot item 
        if self._line_plot_item is not None:
            self._line_plot_item.setData (line.x, line.y)

        # signal moving
        super()._moving()


    def _finished (self, _):
        """ slot - point is move finished """
        # overlaoded to update airfoil geo 
        self._geo.set_highpoint_of (self._line_type, (self.x, self.y), moving=False)

        # update parent plot item 
        self._changed()




class Movable_TE_Point (Movable_Point):
    """ 
    Represents TE gap via a draggable point at TE.
    Geometry mutation is handled by the owning artist callback.
    """

    name = "TE gap"

    def __init__ (self, 
                  te_gap : float,
                  show_label_static_with_value = False, 
                  movable = False, 
                  **kwargs):
        self._show_label_static_with_value = show_label_static_with_value

        xy = 1.0, te_gap / 2.0
        jpoint = JPoint (xy, y_limits=(0.0, Geometry.TE_GAP_MAX / 2.0))

        super().__init__(jpoint, movable=movable, show_label_static=movable, **kwargs)


    @property
    def te_gap_by_point (self) -> float:
        """ returns the TE gap as set by the point position """
        return self.y * 2.0


    @override
    def label_static (self, *_):
        """label static"""
        if self._show_label_static_with_value:
            return f"{self.name}  {self.te_gap_by_point:.2%}"
        else: 
            return super().label_static() 


    @override
    def label_hover (self, *_):
        """label when hovered"""
        return f"{self.name}  {self.te_gap_by_point:.2%}"


    @override
    def label_moving (self, *_):
        """label when moving"""
        return f"{self.name}  {self.te_gap_by_point:.2%}"

    @override
    def _label_opts (self, moving=False, hover=False) -> dict:
        """ returns the label options as dict """

        # overloaded to align right 
        if moving or hover:
            labelOpts = {'color': QColor(Artist.COLOR_NORMAL),
                        'anchor': (1,1),
                        'offset': (10, 10)}
        else: 
            labelOpts = {'color': QColor(Artist.COLOR_LEGEND),
                        'anchor': (1,1),
                        'offset': (10, 10)}
        return labelOpts




class Movable_LE_Radius (Movable_Point):
    """ 
    Represents the LE radius . 
        - when moved the LE, callback will be called 
        - radius can be retrieved by le_radius_by_point property
    """
    name =  "LE radius"

    def __init__ (self, 
                  radius : float, 
                  show_label_static_with_value = False, 
                  movable = False, 
                  **kwargs):

        self._show_label_static_with_value = show_label_static_with_value

        xy = 2 * radius , 0
        jpoint = JPoint(xy, y_limits=(0,0))

        super().__init__(jpoint, movable=movable, show_label_static = movable, **kwargs)
  

    @property
    def le_radius_by_point (self) -> float:
        """ returns the LE radius as set by the point position """
        return np.hypot (self.x, self.y) / 2


    @override
    def label_static (self, *_):
        """label static"""
        if self._show_label_static_with_value:
            return self.label_moving()
        else: 
            return super().label_static() 

    @override
    def label_moving (self, *_):
        """label when moving"""
        curv = 1/self.le_radius_by_point if self.le_radius_by_point != 0 else 0
        return f"LE radius {self.le_radius_by_point:.2%} \nLE curvature {curv:.0f}"



class Movable_Side_Bezier (Movable_Curve):
    """
    pg.PlotCurveItem/UIGraphicsItem which represents 
    an airfoil Side_Bezier. 
    The Bezier curve which can be changed by the controllpoints
    
    Points are implemented with Moveable_Points
    A Moveable_Point can also be fixed ( movable=False).
    See pg.TargetItem for all arguments 

    Callback 'on_changed' will return the (new) list of 'points'

    """
    def __init__ (self, 
                  airfoil : Airfoil_Bezier,
                  side : Side_Airfoil_Bezier,
                  **kwargs):

        self._airfoil = airfoil
        self._side = side 
        jpoints = side.cPoints_as_jpoints

        if side.isUpper:
            label_anchor = (0,1) 
        else: 
            label_anchor = (0,0)

        super().__init__(jpoints, label_anchor=label_anchor, **kwargs)

    @override
    @property
    def curve (self) -> Bezier:
        """ the curve self is working with """
        # here - take Bezier of the 'side' 
        return self._side.bezier

    @property
    def u (self) -> list:
        """ the Bezier parameter  """
        # here - take from the 'side' property which delegates to paneling
        return self._side.u


    @override
    def _update_curve (self):
        """ update curve from movable points"""
        # here - take side to intersect setting if needed
        self._airfoil.geo.set_cPoints_from_jpoints_for(self._side.type, self.jpoints, moving=True)


    def refresh (self):
        """ refresh control points from side control points """

        # when matching, thread could have changed ncp - race condition ...
        if len (self._movable_points) != len(self._side.cPoints):
            return

        # update all my movable points at once 
        movable_point : Movable_Curve_Point
        for i, point_xy in enumerate(self._side.cPoints):
            movable_point = self._movable_points[i]
            movable_point.setPos_silent (point_xy)              # silent - no change signal 

        # update polyline         
        self.setData(*self.points_xy())                         

        # update curve item 
        self._update_curve_item()


    def _add_point (self, pos_x, pos_y):
        """ add controlpoint to Bezier curve - called by mouse ctrl_click on Bezier line """ 

        if self._side.ncp >= self._side.NCP_BOUNDS[1]: 
            return
       
        self.curve.elevate_degree()

        self._finished_point()
 

    def _delete_point (self, aPoint : Movable_Point):
        """ slot - point is should be deleted """
        # overloaded - don't delete point 1 
        if aPoint.id == 1: return
        super()._delete_point (aPoint)    

        self._side.set_cPoints_from_jpoints (self.jpoints)

        # _finished will do the rest - and init complete refresh
        self._finished_point()


    def _finished_point (self, aPoint = None):
        """ slot - point move is finished """

        # overloaded - update airfoil geometry 
        self._airfoil.geo.finished_change_of (self._side)      

        super()._finished_point(aPoint)




class Movable_Side_BSpline (Movable_Curve):
    """
    pg.PlotCurveItem/UIGraphicsItem which represents 
    an airfoil Side_BSpline. 
    The BSpline curve which can be changed by the control points
    
    Points are implemented with Moveable_Points
    A Moveable_Point can also be fixed ( movable=False).
    See pg.TargetItem for all arguments 

    Callback 'on_changed' will return the (new) list of 'points'

    """
    def __init__ (self, 
                  airfoil : Airfoil_BSpline,
                  side : Side_Airfoil_BSpline,
                  **kwargs):

        self._airfoil = airfoil
        self._side = side 
        jpoints = side.cPoints_as_jpoints

        if side.isUpper:
            label_anchor = (0,1) 
        else: 
            label_anchor = (0,0)

        super().__init__(jpoints, label_anchor=label_anchor, **kwargs)

        # make the helper curve_item clickable to add control points by ctrl_click on line
        if self.movable and self._curve_item is not None:
            self._curve_item.setClickable (True)     # to add control points by ctrl_click on line
            self._curve_item.sigClicked.connect (self._on_curve_clicked)

    @override
    @property
    def curve (self) -> BSpline:
        """ the BSpline  self is working with """
        # here - take BSpline of the 'side' 
        return self._side.bspline

    @property
    def u (self) -> list:
        """ the BSpline parameter  """
        # here - take from the 'side' property which delegates to paneling
        return self._side.u


    @override
    def _update_curve (self):
        """ update curve from movable points"""
        # here - take side to intersect setting if needed
        self._airfoil.geo.set_cPoints_from_jpoints_for(self._side.type, self.jpoints, moving=True)


    def refresh (self):
        """ refresh control points from side control points """

        # when matching, thread could have changed ncp - race condition ...
        if len (self._movable_points) != len(self._side.cPoints):
            return

        # update all my movable points at once 
        movable_point : Movable_Curve_Point
        for i, point_xy in enumerate(self._side.cPoints):
            movable_point = self._movable_points[i]
            movable_point.setPos_silent (point_xy)              # silent - no change signal 

        # update polyline         
        self.setData(*self.points_xy())                         

        # update curve item 
        self._update_curve_item()


    @override
    def _add_point (self, pos_x, pos_y):
        """ add controlpoint to BSpline curve - called by mouse ctrl_click on BSpline line """ 

        if self._side.ncp >= self._side.NCP_BOUNDS[1]: 
            return
        
        self.curve.insert_knot (pos_x)

        # _finished will do the rest - and init complete refresh
        super()._finished_point()
 

    @override
    def _delete_point (self, aPoint : Movable_Point):
        """ slot - point is should be deleted """

        ncp = self.curve.ncp 
        icp = aPoint.id

        # only control points > 1 and < ncp-2 can be deleted - to avoid problems with LE and TE control points
        if icp <= 1 or icp >= ncp-1:
            return

        self.curve.remove_cpoint (icp)

        # _finished will do the rest - and init complete refresh
        super()._finished_point()


    def _on_curve_clicked (self, curve_item, event : MouseClickEvent):
        """ slot - curve is clicked - check if ctrl_click to add point """
        if curve_item == self._curve_item and event.modifiers() & Qt.KeyboardModifier.ControlModifier:

            x = round (event.pos().x(), 10)
            self.curve.insert_knot (x)

            # _finished will do the rest - and init complete refresh
            self._finished_point()


    def _finished_point (self, aPoint = None):
        """ slot - point move is finished """

        # overloaded - update airfoil geometry 
        self._airfoil.geo.finished_change_of (self._side)      

        super()._finished_point(aPoint)



class Movable_CST_LE_Weight (Movable_Point):
    """ 
    Represents the LE weight of a CST curve.
    """
    name =  "LEW"

    def __init__ (self, 
                  geo : Geometry_CST, 
                  show_label_static_with_value = False, 
                  movable = False, 
                  color : QColor|str = 'r',
                  **kwargs):

        if not geo.isCST:
            raise ValueError ("Movable_CST_LE_Weight can only be used with Geometry_CST")

        self._show_label_static_with_value = show_label_static_with_value
        self._geo = geo

        xy = self._le_point_xy()

        super().__init__(xy, movable=movable, color=color, symbol='d', **kwargs)

        # create a helper line from LE to the LE point - to show the LE weight
        # parented to self so it is moved/deleted together with the point. As a child
        # item its coordinates are relative to self's own position (xy), so the LE
        # end (absolute 0,0) has to be given as -xy, and the point end as (0,0).
        if movable:
            penColor = COLOR_EDITABLE
        else:
            penColor = QColor (color).darker (150)
        pen = pg.mkPen (penColor, width=1, style=Qt.PenStyle.DotLine)

        self._helper_line = pg.PlotDataItem(pen=pen)
        self._helper_line.setParentItem(self)
        self._update_helper_line (xy)

    def _le_point_xy (self): 

        # scale down 
        y = self._geo.le_weight * 0.5
        return -0.1, y


    def _update_helper_line (self, xy):
        """ update helper line data from LE (0,0) to the (parent-relative) point xy """
        self._helper_line.setData ([-xy[0], 0], [-xy[1], 0])


    def _moving (self, _):
        """ slot - when point is moved"""

        # update LE weight - scale up 
        new_weight = self.y * 2
        self._geo.set_le_weight (new_weight, moving=True)

        # update self xy if we run against limits 
        xy = self._le_point_xy()
        self.setPos(xy)
        self._update_helper_line (xy)

        # signal moving
        super()._moving()


    def _finished (self, _):
        """ slot - point moving is finished"""

        # final geometry update
        new_weight = self.y * 2
        self._geo.set_le_weight (new_weight, moving=False)
        self._changed()


    @override
    def label_static (self, *_):
        """label static"""
        if self._show_label_static_with_value:
            return f"{self.name}  {self.y:.3f}"
        else: 
            return super().label_static() 


    @override
    def label_hover (self, *_):
        """label when hovered"""
        return f"LE weight  {self.y:.3f}"


    @override
    def label_moving (self, *_):
        """label when moving"""
        return f"LE weight  {self.y:.3f} "




class Movable_CST_TE_Thickness (Movable_Point):
    """ 
    Represents the TE thickness of a CST curve.
    """
    name =  "TE"

    def __init__ (self, 
                  geo : Geometry_CST, 
                  show_label_static_with_value = False, 
                  movable = False, 
                  color : QColor|str = 'r',
                  **kwargs):

        if not geo.isCST:
            raise ValueError ("Can only be used with Geometry_CST")

        self._show_label_static_with_value = show_label_static_with_value
        self._geo = geo

        xy = self._te_point_xy()

        super().__init__(xy, movable=movable, color=color, symbol='d', **kwargs)


    def _te_point_xy (self): 
        return 1.0, self._geo.te_gap / 2


    def _moving (self, _):
        """ slot - when point is moved"""

        # update geometry
        self._geo.set_te_gap(self.y * 2, moving=True)

        # update self xy if we run against limits 
        xy = self._te_point_xy()
        self.setPos(xy)

        # signal moving
        super()._moving()


    def _finished (self, _):
        """ slot - point moving is finished"""

        # final TE thickness
        new_te_gap = self.y * 2
        self._geo.set_te_gap(new_te_gap, moving=False)
        self._changed()


    @override
    def label_static (self, *_):
        """label static"""
        if self._show_label_static_with_value:
            return f"{self.name}  {self.y*2:.3f}"
        else: 
            return super().label_static() 


    @override
    def label_hover (self, *_):
        """label when hovered"""
        return f"TE thickness  {self.y*2:.3f}"


    @override
    def label_moving (self, *_):
        """label when moving"""
        return f"TE thickness  {self.y*2:.3f} "




class Movable_Side_CST (Movable_Curve):
    """
    pg.PlotCurveItem/UIGraphicsItem which represents 
    an airfoil Side_CST. 
    The CST curve which can be changed by the control points
    
    Points are implemented with Moveable_Points
    A Moveable_Point can also be fixed ( movable=False).
    See pg.TargetItem for all arguments 

    Callback 'on_changed' will return the (new) list of 'points'

    """
    def __init__ (self, 
                  airfoil : Airfoil_CST,
                  side : Side_Airfoil_CST,
                  **kwargs):

        self._airfoil = airfoil
        self._side = side 

        jpoints      = side.cPoints_as_jpoints
        label_anchor = (0,1) if side.isUpper else (0,0)

        super().__init__(jpoints, label_anchor=label_anchor, symbol="d", **kwargs)

        # make self (polyline) clickable to add control points 
        if self.movable and self._curve_item is not None:
            self.setClickable (True)     
            self.sigClicked.connect (self._on_self_clicked)


    @override
    @property
    def curve (self) -> CST:
        """ the CST  self is working with """
        # here - take BSpline of the 'side' 
        return self._side.curve
    
    @property
    def u (self) -> list:
        """ the CST parameter  """
        # here - take from the 'side' property which delegates to paneling
        return self._side.u


    @override
    def _update_curve (self):
        """ update curve from movable points"""
        # here - take side to intersect setting if needed
        self._airfoil.geo.set_cPoints_from_jpoints_for(self._side.type, self.jpoints, moving=True)


    def refresh (self):
        """ refresh control points from side control points """

        # update polyline         
        self.setData(*self.points_xy())                         

        # update curve item 
        self._update_curve_item()


    @override
    def _delete_point (self, aPoint : Movable_Point):
        """ slot - point is should be deleted """

        if self.curve.ncp  <= 4: return

        super()._delete_point (aPoint)    

        self._side.set_cPoints_from_jpoints (self.jpoints)

        super()._finished_point()


    def _on_self_clicked (self, item, event : MouseClickEvent):
        """ slot - self (polyline) is clicked - check if ctrl_click to add point """
        if item == self and event.modifiers() & Qt.KeyboardModifier.ControlModifier:

            self.curve.elevate_weights()

            self._finished_point()


    @override
    def _finished_point (self, aPoint = None):
        """ slot - point move is finished """

        self._airfoil.geo.finished_change_of (self._side)      
        super()._finished_point(aPoint)



# -------- concrete sub classes ------------------------


class Airfoil_Artist (Artist):
    """Plot the airfoils contour  """


    def __init__ (self, *args, 
                  show_points = False,
                  show_data = False,
                  value_colors_fn = None,
                  **kwargs):

        self._show_points = show_points is True         # show coordinate points
        self._show_data   = show_data is True           # show data table instead of legend
        self._value_colors_fn = value_colors_fn         # fn(airfoil) -> (thickness_color, camber_color)
        self._show_airfoils_refs_scaled = True          # show reference airfoils scaled 

        super().__init__ (*args, **kwargs)


    @property
    def show_legend (self) -> bool:
        """ legend is replaced by data table if show_data"""
        return super().show_legend and not self.show_data


    @property
    def show_data (self) -> bool:
        """ show airfoil data in a table instead of the legend"""
        return self._show_data

    def set_show_data (self, aBool : bool):
        """ user switch to show data table"""
        self._show_data = aBool is True
        self.refresh()


    @property
    def show_points (self): return self._show_points
    def set_show_points (self, aBool, refresh=True):
        """ user switch to show point (marker )
        """
        self._show_points = aBool is True 
        if refresh:
            self.refresh()


    @property
    def show_airfoils_refs_scaled (self) -> bool:
        """ True if ref airfoils will be scaled """
        return self._show_airfoils_refs_scaled 
    
    def set_show_airfoils_refs_scaled (self, aBool):
        self._show_airfoils_refs_scaled = aBool
        self.refresh()


    def set_current (self, aLineLabel):
        # tries to set a highlighted airfoil to section with name ''aLineLabel' 
        if (not aLineLabel is None and aLineLabel != self._curLineLabel):    # only when changed do something
            self._curLineLabel = aLineLabel
            if self.show:                       # view is switched on by user? 
                self.plot ()


    def _plot (self): 

        airfoils  : list [Airfoil] = self.data_list
    
        color_palette = random_colors (len(airfoils))

        # are there many airfoils - one of them is DESIGN? 

        there_is_design     = any(a.usedAsDesign for a in airfoils) 
        colors : list[QColor | None] = []

        for iair, airfoil in enumerate (airfoils):
            if not airfoil.isLoaded:
                colors.append (None)
            else:

                # no legend if it is only one airfoil 
                if len(airfoils) == 1:
                    label = None                                    # suppress legend 
                else: 
                    label = _label_airfoil (airfoils, airfoil)

                # set color, width, ZValue, symbol style depending on airfoil usage and no of airfoils  

                color = _color_airfoil (airfoils, airfoil)
                if color is None: color = color_palette [iair]
                colors.append (color)

                # default 
                width   = 1
                style   = Qt.PenStyle.SolidLine
                zValue  = 1
                antialias = False

                if airfoil.usedAs == usedAs.FINAL:
                    width = 2
                    antialias = True
                    zValue = 5                                      # final top most 
                elif airfoil.usedAsDesign:
                    if airfoil.geo.is_moving:
                        style   = Qt.PenStyle.DotLine
                        width = 1.5
                    else:
                        width = 2
                    antialias = True
                    zValue = 3
                elif airfoil.usedAs == usedAs.NORMAL and not there_is_design:
                    width = 2
                    antialias = True

                pen = pg.mkPen(color, width=width, style=style)
                # if there is only one airfoil, fill the airfoil contour with a soft color tone  
                brush = pg.mkBrush (color.darker (600)) if len(airfoils) == 1 else None

                # x,y Coordinates of the airfoil contour - airfoil.xy or airfoil.geo.xy (temp)
                if airfoil.usedAsDesign and airfoil.geo.is_moving:
                    x,y = airfoil.geo.x, airfoil.geo.y
                else:
                    x,y = airfoil.x, airfoil.y

                # optional symbol for points
                sPen, sBrush, sSize = pg.mkPen(color, width=1), 'black', 7
                if self.show_points:
                    s = 'o'
                else:
                    s = None

                # apply optional scale value for reference airfoils 
                if self.show_airfoils_refs_scaled and airfoil.usedAs == usedAs.REF:
                    x,y = x * airfoil.scale_factor, y * airfoil.scale_factor

                # plot contour and fill airfoil if it's only one 

                self._plot_dataItem (x, y, name=label, pen = pen, symbol=s, symbolSize=sSize, symbolPen=sPen,
                                     symbolBrush=sBrush, fillLevel=0.0, fillBrush=brush, antialias = antialias,
                                     zValue=zValue)

                # optional plot of real LE defined by spline 
                if self.show_points and airfoil.geo.isSplined:
                    textColor = None
                    if airfoil.isNormalized:
                        brushcolor = COLOR_GOOD
                        text = None
                    else: 
                        brushcolor = COLOR_WARNING
                        text="LE spline"

                    self._plot_point (airfoil.geo.le_real, color=brushcolor, brush=brushcolor,
                                      text=text, textColor=textColor, anchor=(1.1,0.5) )

                # plot note if reflexed or rearloaded
                if len(airfoils) == 1: 
                    self._plot_reflexed_rearloaded (airfoil, color)

        self._update_data_table (airfoils, colors)


    def _update_data_table (self, airfoils : list[Airfoil], colors : list[QColor | None]):
        """ show or clear the airfoil data table in the shared legend"""

        table_html = self._data_table_html (airfoils, colors) if self.show_data else None
        if table_html is not None:
            legend = self._ensure_legend()
            if not isinstance (legend, Legend_With_Header):
                raise TypeError ("Airfoil data tables require a Legend_With_Header")
            legend.set_header_html (table_html, color=QColor(self.COLOR_NORMAL),
                                   size=f"{self.SIZE_NORMAL}pt")
            legend.adjust_row_heights ()
        elif isinstance (self._pi.legend, Legend_With_Header):
            self._pi.legend.set_header_html (None)


    def _data_table_html (self, airfoils : list[Airfoil], colors : list[QColor | None]) -> str | None:
        """ return an HTML table with geometry data of airfoils"""

        cell_style = "padding-right: 10px; padding-top: 3px; padding-bottom: 3px"

        def cell (text: str, column: int, color: str | None = None, align="right", colspan=1) -> str:
            style = cell_style
            if column in (3, 5):
                style += "; padding-left: 10px"                     # separate value groups
            if color is not None:
                style += f"; color: {color}"
            span = f" colspan='{colspan}'" if colspan > 1 else ""
            return f"<td{span} align='{align}' style='{style}'>{html.escape(text)}</td>"

        def color_name (color) -> str | None:
            return color.name(QColor.NameFormat.HexArgb) if isinstance (color, QColor) else color

        show_name = len(airfoils) > 1                               # like legend - no name if only one airfoil

        rows = []
        for airfoil, color in zip (airfoils, colors):
            if color is None or not airfoil.geo.max_thick:          # not loaded or no geometry (strak)
                continue

            thick_color, camb_color = self._value_colors_fn (airfoil) if self._value_colors_fn else (None, None)

            geo = airfoil.geo
            name  = cell (_label_airfoil (airfoils, airfoil), 0, color.name(), align="left") if show_name else ""
            cells = (name
                     + cell (f"{geo.max_thick:.2%}",            1, color_name (thick_color))
                     + cell (f"{geo.max_thick_x:.1%}",          2)
                     + cell (f"{geo.max_camb:.2%}",             3, color_name (camb_color))
                     + cell (f"{geo.max_camb_x:.1%}",           4)
                     + cell (f"{geo.curvature.at_le:.0f}",      5)
                     + cell (f"{geo.curvature.max_te:.0f}",     6))
            rows.append (f"<tr>{cells}</tr>")

        if not rows:
            return None

        group_headers = []
        if show_name:
            group_headers.append (cell ("", 0, self.COLOR_LEGEND, align="left"))
        group_headers.extend ((
            cell ("Thickness", 1, self.COLOR_LEGEND, align="center", colspan=2),
            cell ("Camber", 3, self.COLOR_LEGEND, align="center", colspan=2),
            cell ("Curvature", 5, self.COLOR_LEGEND, align="center", colspan=2),
        ))

        headers = ("", "Max", "x/c", "Max", "x/c", "LE", "TE")
        header_cells = "".join (cell (header, i, self.COLOR_LEGEND, align="center")
                                for i, header in enumerate (headers)
                                if show_name or i > 0)
        header_rows = "<tr>" + "".join (group_headers) + "</tr><tr>" + header_cells + "</tr>"
        return '<table cellspacing="0" cellpadding="0">' + header_rows + "".join (rows) + "</table>"

    def _plot_reflexed_rearloaded (self, airfoil : Airfoil, color : QColor): 
        """ plot note if reflexed or rearloaded"""

        textColor = color.darker (130)  
        
        if airfoil.isReflexed: 
            x = 0.8
            y = airfoil.geo.upper.yFn (x) 
            self._plot_point ((x,y), size=0, text="Reflexed", anchor=(0.5,2.0), textColor=textColor) 

        if airfoil.isRearLoaded: 
            x = 0.8
            y = airfoil.geo.lower.yFn (x) 
            self._plot_point ((x,y), size=0, text="Rearloaded", anchor=(0.5,-1.0), textColor=textColor)



class Paneling_Artist (Artist):
    """Helper Artist during paneling of the design airfoil."""

    def __init__ (self, *args, **kwargs):

        super().__init__ (*args, **kwargs)


    @property
    def design_airfoil (self) -> Airfoil:
        return self.data_object

    @property
    def geo (self) -> Geometry:
        return self.design_airfoil.geo if self.design_airfoil else None


    def _plot (self): 
    
        if not self.geo: return

        color = _color_airfoil (self.design_airfoil)
        pen   = pg.mkPen(color, width=1.0, style=Qt.PenStyle.DotLine)

        # symbol for points
        sPen, sBrush, sSize = pg.mkPen(color, width=1), 'black', 7
        s = 'o'

        self._plot_dataItem (self.geo.x, self.geo.y, pen = pen, zValue=5,
                             symbol=s, symbolSize=sSize, symbolPen=sPen, symbolBrush=sBrush,)


        self._plot_le_angle_lines (self.design_airfoil, color)

        # print info about the paneling
        y = self.geo.upper.max_xy[1] + 0.05 

        text = f"{self.geo.nPanels} panels"
        self._plot_point ((0.4, y), size=0, text=text, anchor=(0.5, 0.0), zValue=5)
        text = f"LE bunch {self.geo.paneling.le_bunch}"
        self._plot_point ((0.0, y), size=0, text=text, anchor=(0.0, 0.0), zValue=5)
        text = f"TE bunch {self.geo.paneling.te_bunch}"
        self._plot_point ((1.0, y), size=0, text=text, anchor=(1.0, 0.0), zValue=5)



    def _plot_le_angle_lines (self, airfoil : Airfoil, color : QColor): 
        """ plot helper lines showing le panel angle"""

        iLe = airfoil.geo.iLe

        xLe, yLe = airfoil.geo.x[iLe], airfoil.geo.y[iLe]

        # upper line
        x2, y2   = airfoil.geo.x[iLe-1], airfoil.geo.y[iLe-1]
        yEnd   = 0.06
        xEnd   = interpolate (yLe, y2, xLe, x2, yEnd)
        self._plot_dataItem ([xLe, xEnd], [yLe, yEnd], pen=pg.mkPen(self.COLOR_LEGEND, width=0.75), antialias=True)

        # lower line
        x2, y2   = airfoil.geo.x[iLe+1], airfoil.geo.y[iLe+1]
        yEnd   = -0.06
        xEnd   = interpolate (yLe, y2, xLe, x2, yEnd)
        self._plot_dataItem ([xLe, xEnd], [yLe, yEnd], pen=pg.mkPen(self.COLOR_LEGEND, width=0.75), antialias=True)

        # text LE angle
        angle = airfoil.geo.panelAngle_le
        text  = f"LE angle {angle:.1f}°"
        if angle >  Geometry.LE_PANEL_ANGLE_TOO_BLUNT:
            text += " (too blunt)"
        elif angle < Geometry.PANEL_ANGLE_TOO_SHARP:    
            text += " (too sharp)"
        self._plot_point ((xEnd,yEnd), size=0, text=text, anchor=(-0.05, 1))  



class Flap_Artist (Artist):
    """Plot Flap data during flap setting  """

    @property
    def design_airfoil (self) -> Airfoil:
        return self.data_object 

    def _plot (self): 
    
        flap_setter = self.design_airfoil.flap_setter if self.design_airfoil else None
        if flap_setter is None: return 

        geo_flapped = self.design_airfoil.geo
        color = _color_airfoil (self.design_airfoil)

        # plot flap angle label

        x,y,_,_ = geo_flapped.te
        self._plot_point ((x,y), size=0,text=f"{flap_setter.flap_angle:.1f}°", anchor=(-0.1, 0.5), zValue=10)

        # plot hinge point at the initial, unflapped airfoil

        hinge_point = flap_setter.hinge_point
        text = f"Hinge @ {hinge_point[0]:.1%}"
        if flap_setter.y_flap > 0.0:
            if flap_setter.y_flap_spec == 'y/t':
                text += f", {flap_setter.y_flap:.0%}"
            else:
                text += f", {hinge_point[1]:.3f}"

        self._plot_point (hinge_point, color=color, size=10,text=text )



class TE_Gap_Artist (Artist):
    """Plot airfoil based on current TE gap"""

    def __init__ (self, *args, **kwargs):

        self._point_item : Movable_TE_Point   = None
        self._airfoil_item : pg.PlotDataItem  = None
        self._range_item : pg.LinearRegionItem = None

        super().__init__ (*args, **kwargs)


    @property
    def design_airfoil (self) -> Airfoil:
        return self.data_object

    @property
    def geo (self) -> Geometry:
        """ the geometry of the design airfoil """
        return self.design_airfoil.geo if self.design_airfoil else None


    def _plot (self): 
    
        if not self.design_airfoil: return

        movable_range = not self.geo.isCST

        color = _color_airfoil (self.design_airfoil)
        pen   = pg.mkPen(color, width=1.0, style=Qt.PenStyle.DotLine)

        pt = Movable_TE_Point (self.geo.te_gap, show_label_static_with_value=True,
                               movable=True, color=color,
                               on_move=self._on_te_gap_moving)
        self._add (pt) 
        self._point_item = pt

        # plot blending range

        pen = pg.mkPen(Artist.COLOR_HINT, width=1)
        lr  = pg.LinearRegionItem (values=[1.0-self.geo.te_gap_xBlend, 1.0], pen=pen, movable=False, span=(0.2, 0.8))

        lr.lines[0].setMovable(movable_range)
        lr.lines[0].setPen (pg.mkPen(COLOR_EDITABLE, width=1))
        lr.lines[0].setHoverPen (pg.mkPen(COLOR_HOVER, width=1))
        lr.lines[1].setMovable(False)
        lr.sigRegionChanged.connect (self._on_xBlend_moving)

        pg.InfLineLabel(lr.lines[0], "Blend from LE {value:.0%}", position=0.95,
                        color=Artist.COLOR_LEGEND)

        self._add(lr)
        self._range_item = lr

        msg = "Move TE marker to change TE gap"
        if movable_range:
            msg += ", or move the left line of the blending range to change"
        self.set_help_message (msg)


    def _on_te_gap_moving (self):
        """slot - TE-gap point changed by user; update geometry centrally."""

        if self.geo is None:
            return

        new_te_gap = self._point_item.te_gap_by_point

        if new_te_gap == self.geo.te_gap:
            return

        self.geo.set_te_gap (new_te_gap, moving=True)

        # snap point to actual model value without triggering move callbacks again
        self._point_item.setPos_silent (1.0, self.geo.te_gap / 2.0)

        self._airfoil_item.setData (self.geo.x, self.geo.y)

        self.sig_moving.emit()


    def _on_xBlend_moving (self, lr : pg.LinearRegionItem):
        """ slot - blend range is changed by user """

        if self.geo is None:
            return

        xStart, xEnd = lr.getRegion()
        if xEnd != 1.0:
            lr.setRegion ((xStart, 1.0))

        xBlend = 1.0 - xStart
        self.geo.set_te_gap (self._point_item.te_gap_by_point, xBlend=xBlend, moving=True)

        # in case clipping changed blend value, sync region to model
        xStart_model = 1.0 - self.geo.te_gap_xBlend
        if xStart != xStart_model:
            lr.setRegion ((xStart_model, 1.0))

        self._airfoil_item.setData (self.geo.x, self.geo.y)

        self.sig_moving.emit()




class LE_Radius_Artist (Artist):
    """
    Helper artist for plotting and editing the LE radius of the design airfoil
    
    Changes in geometry will be only with "moving=True" - no final change! 
    """

    def __init__ (self, *args, **kwargs):

        self._point_item  : Movable_LE_Radius   = None
        self._circle_item : pg.ScatterPlotItem  = None
        self._range_item : pg.LinearRegionItem  = None

        super().__init__ (*args, **kwargs)


    @property
    def design_airfoil (self) -> Airfoil:
        return self.data_object

    @property
    def geo (self) -> Geometry:
        """ the geometry of the design airfoil """
        return self.design_airfoil.geo if self.design_airfoil else None


    def _plot (self): 
    
        if not self.design_airfoil: return

        movable = not self.geo.isCurve

        # plot actual contour of the design airfoil - dotted line

        color = _color_airfoil (self.design_airfoil)
        pen   = pg.mkPen(color, width=1.0, style=Qt.PenStyle.DotLine)
            
        # plot le circle and moving point to change the le radius

        radius = self.design_airfoil.geo.le_radius
        self._circle_item = self._plot_circle (radius, 0, color=color, size=2*radius, 
                                        style=Qt.PenStyle.DotLine)
        
        p = Movable_LE_Radius (radius, color=color, show_label_static_with_value=True, 
                               movable=movable,
                               on_move=self._on_radius_moving)
        self._add(p)
        self._point_item = p

        # plot blending range

        pen = pg.mkPen(Artist.COLOR_HINT, width=1)
        lr  = pg.LinearRegionItem (values=[0, self.geo.le_radius_xBlend], pen=pen, movable=False, span=(0.15, 0.85))
        lr.lines[0].setMovable(False)
        lr.lines[1].setMovable(movable)
        lr.lines[1].setPen (pg.mkPen(COLOR_EDITABLE, width=1))
        lr.lines[1].setHoverPen (pg.mkPen(COLOR_HOVER, width=1))
        lr.sigRegionChanged.connect (self._on_xBlend_moving)

        pg.InfLineLabel(lr.lines[1], "Blending Range {value:.0%}", position=0.95,
                                color=Artist.COLOR_LEGEND) 
        self._add(lr)

        # show mouse helper message
        if movable:
            msg = "Move LE marker to change LE radius, move right line of blending range to change"
            self.set_help_message (msg)



    def _on_xBlend_moving (self, lr : pg.LinearRegionItem):
        """ slot - blend range is changed by user """

        radius = self._point_item.le_radius_by_point
        x0, xBlend = lr.getRegion()

        self.geo.set_le_radius (radius, xBlend=xBlend, moving=True)

        self.sig_moving.emit()                                      # update all other artists


    def _on_radius_moving (self):
        """slot - LE-radius point changed by user; update geometry centrally."""

        if self.geo is None:
            return

        new_radius = self._point_item.le_radius_by_point
        self.geo.set_le_radius (new_radius, moving=True)

        # snap point to actual model value without triggering move callbacks again
        self._point_item.setPos_silent (2 * self.geo.le_radius, 0.0)

        self._circle_item.setData ([self.geo.le_radius], [0])       # update le circle
        self._circle_item.setSize (2*self.geo.le_radius)            # update le circle size

        self.sig_moving.emit()                                      # update all other artists




class Bezier_Artist (Artist):
    """Plot and edit airfoils Bezier control points """


    def _plot (self): 

        airfoils  : list [Airfoil] = self.data_list

        # is there on airfoil with editable bezier curve?
        one_airfoil_movable = any(airfoil.isBezierBased and airfoil.isEdited for airfoil in airfoils)

        for airfoil in airfoils:
            if airfoil.isBezierBased and airfoil.isLoaded:

                color = _color_airfoil (airfoils, airfoil)
                movable = airfoil.isEdited and self.show_mouse_helper

                side : Side_Airfoil_Bezier
                for side in [airfoil.geo.lower, airfoil.geo.upper]:     # paint upper on top 

                    # Show labels only for the movable airfoil when there's one editable, otherwise show all
                    show_label = movable or not one_airfoil_movable

                    p = Movable_Side_Bezier (airfoil, side, color=color, 
                                             movable=movable,
                                             show_label=show_label,
                                             show_on_move=False,        # is done in Airfoil_Artist
                                             on_changed=self.sig_changed.emit,
                                             on_move=self.sig_moving.emit)
                    self._add(p)


        # show mouse helper message
        if one_airfoil_movable:
            msg = "Bezier: shift-click on control point to remove,  ctrl-click somewhere on control polygon to elevate degree"
            self.set_help_message (msg)




class BSpline_Artist (Artist):
    """Plot and edit airfoils BSpline control points """


    def _plot (self): 

        airfoils  : list [Airfoil] = self.data_list

        # is there on airfoil with editable bspline curve?
        one_airfoil_movable = any(airfoil.isBSplineBased and airfoil.isEdited for airfoil in airfoils)

        for airfoil in airfoils:
            if airfoil.isBSplineBased and airfoil.isLoaded:

                color = _color_airfoil (airfoils, airfoil)
                movable = airfoil.isEdited and self.show_mouse_helper

                # Show labels only for the movable airfoil when there's one editable, otherwise show all
                show_label = movable or not one_airfoil_movable

                side : Side_Airfoil_BSpline
                for side in [airfoil.geo.lower, airfoil.geo.upper]:     # paint upper on top 

                    p = Movable_Side_BSpline (airfoil, side, color=color, movable=movable,
                                              show_static=movable,      # make helper curve visible to ctrl-click
                                              show_on_move=False,       # is done in Airfoil_Artist
                                              show_label=show_label,
                                              on_changed=self.sig_changed.emit,
                                              on_move=self.sig_moving.emit)
                    self._add(p)

                    # plot knot points as small vertical lines
                    zValue = 3 if airfoil.usedAsDesign else 1

                    self._plot_knots (side, color, zValue)


        # show mouse helper message
        if one_airfoil_movable:
            msg = "BSpline: shift-click on control point to remove,  ctrl-click on curve to add a knot"
            self.set_help_message (msg)


    def _plot_knots (self, side : Side_Airfoil_BSpline, color : QColor, zValue=1):
        """ plot knot points of a BSpline as small perpendicular lines """

        pen    = pg.mkPen(color.darker(130), width=1.5, style=Qt.PenStyle.SolidLine)
        length = 0.015

        u_knots = side.bspline.knots (only_inner=True)

        if len(u_knots) == 0:
            return

        # Evaluate knot positions and tangents in one vectorized pass
        x, y   = side.bspline.eval(u_knots,        update_cache=False) # leave current cache as is - we are in a thread
        dx, dy = side.bspline.eval(u_knots, der=1, update_cache=False)

        tangent_length = np.sqrt(dx**2 + dy**2)
        valid = tangent_length > 1e-10
        if not np.any(valid):
            return

        x = x[valid]
        y = y[valid]
        dx = dx[valid]
        dy = dy[valid]
        tangent_length = tangent_length[valid]

        dx_unit = dx / tangent_length
        dy_unit = dy / tangent_length

        # Perpendicular direction (rotate tangent by 90 degrees)
        perp_dx = -dy_unit
        perp_dy = dx_unit

        half_length = length / 2
        x_start = x - perp_dx * half_length
        y_start = y - perp_dy * half_length
        x_end   = x + perp_dx * half_length
        y_end   = y + perp_dy * half_length

        # Interleave start/end points for a single connect='pairs' plot call
        x_pairs = np.empty(len(x) * 2)
        y_pairs = np.empty(len(y) * 2)
        x_pairs[0::2] = x_start
        x_pairs[1::2] = x_end
        y_pairs[0::2] = y_start
        y_pairs[1::2] = y_end

        self._plot_dataItem(x_pairs, y_pairs, pen=pen,
                            antialias=True, zValue=zValue, connect='pairs')


class CST_Artist (Artist):
    """Plot and edit airfoils CST control points """


    def _plot (self): 

        airfoils  : list [Airfoil] = self.data_list

        # is there on airfoil with editable bspline curve?
        one_airfoil_movable = any(airfoil.isCSTBased and airfoil.isEdited for airfoil in airfoils)

        for airfoil in airfoils:
            if airfoil.isCSTBased and airfoil.isLoaded:

                color = _color_airfoil (airfoils, airfoil)
                movable = airfoil.isEdited and self.show_mouse_helper

                # Show labels only for the movable airfoil when there's one editable, otherwise show all
                show_label = movable or not one_airfoil_movable

                pl = Movable_Side_CST (airfoil, airfoil.geo.lower, color=color, movable=movable,
                                        show_static=movable,      # make helper curve visible to ctrl-click
                                        show_on_move=False,       # is done in Airfoil_Artist
                                        show_label=show_label,
                                        on_changed=self.sig_changed.emit,
                                        on_move=self.sig_moving.emit)
                self._add(pl, name="CST weights scaled by 0.5")

                pu = Movable_Side_CST (airfoil, airfoil.geo.upper, color=color, movable=movable,
                                        show_static=movable,      # make helper curve visible to ctrl-click
                                        show_on_move=False,       # is done in Airfoil_Artist
                                        show_label=show_label,
                                        on_changed=self.sig_changed.emit,
                                        on_move=self.sig_moving.emit)
                self._add(pu)

                # plot leading edge weight point

                p = Movable_CST_LE_Weight (airfoil.geo, 
                                        color=color, movable=movable,
                                        show_label_static=show_label,
                                        on_changed=self.sig_changed.emit,
                                        on_move=self.sig_moving.emit)
                self._add(p)

                # plot te thickness point
                p = Movable_CST_TE_Thickness (airfoil.geo,
                                        color=color, movable=movable,
                                        show_label_static=show_label,
                                        on_changed=self.sig_changed.emit,
                                        on_move=self.sig_moving.emit)
                self._add(p)

        # show mouse helper message
        if one_airfoil_movable:
            msg = "CST: shift-click on weight point to remove,  ctrl-click on weights line to add a weight"
            self.set_help_message (msg)




class Deviation_Line_Artist (Artist):
    """Plot deviation of curves to its target_line """


    def _plot (self): 

        airfoils  : list [Airfoil] = self.data_list

        # get geo of design airfoil - if it is Bezier or BSpline based

        geo : Geometry_Curve = None
        for airfoil in airfoils:
            if airfoil.usedAsDesign and airfoil.geo.isCurve:
                geo = airfoil.geo 

        if geo is None: return 

        # plot difference as thick lines at deviation check coordinates 

        label = "Deviation x 10"
        color = COLOR_WARNING  
        color.setAlphaF (0.8)

        for side in [geo.upper, geo.lower]:     

            dev_line   = geo.upper.target_deviation if side.isUpper else geo.lower.target_deviation 

            # get deviation from Matcher 

            x = dev_line.x
            y = dev_line.y
            devi = dev_line.dy

            # build array of coordinate pairs for fast plot -> connect='pairs'

            x_dbl = np.zeros ((len(x)-2)*2)
            y_dbl = np.zeros ((len(x)-2)*2)

            j = 0 
            for i in range (1, len(x)-1):
                if abs(devi[i]) > 1e-6:                     # avoid pyqtgraph artefacts
                    x_dbl[j] = x[i]
                    y_dbl[j] = y[i]
                    j += 1
                    x_dbl[j] = x[i]
                    y_dbl[j] = y[i] - (devi[i] * 10) 
                    j += 1

            x_dbl = x_dbl [:j]
            y_dbl = y_dbl [:j]

            if len(x_dbl):
                self._plot_dataItem  (x_dbl, y_dbl, pen=pg.mkPen(color, width=3), name=label, 
                                        antialias=False, zValue=1, connect='pairs')    

            # plot max deviation points
            i_max = np.argmax (np.abs(dev_line.dy))
            x_max = dev_line.x[i_max]
            y_max = dev_line.y[i_max]
            dev_max = abs(dev_line.dy[i_max])

            anchor = (0.5,2.0) if side.isUpper else (0.5,-1.2)
            text   = f"Δ  {dev_max:.3%}"

            self._plot_point ((x_max, y_max), color=color, size=0, text=text, anchor=anchor, zValue=1,
                          textColor=COLOR_WARNING)



class Hicks_Henne_Artist (Artist):
    """Plot and edit airfoils Hicks Henne functions of airfoils  """


    def _plot (self): 

        airfoils  : list [Airfoil] = self.data_list

        y_factor = 20 

        for airfoil in airfoils:
            if airfoil.isHicksHenneBased and airfoil.isLoaded:

                color_airfoil = _color_airfoil (airfoils, airfoil)

                side : Side_Airfoil_HicksHenne
                for side in [airfoil.geo.upper, airfoil.geo.lower]:     # paint upper on top 

                    hh : HicksHenne
                    for ih, hh in enumerate(side.hhs):

                        color = color_in_series (color_airfoil,ih, len(side.hhs), delta_hue=0.2)    
                        style = Qt.PenStyle.DashDotDotLine if side.isUpper else Qt.PenStyle.DashLine
                        pen   = pg.mkPen(color, width=0.7, style=style)

                        if ih == 0:
                            label = f"Hicks Henne upper x {y_factor}" if side.isUpper else f"Hicks Henne lower x {y_factor}"
                        else: 
                            label = None 

                        # plot hh function 
                        x = side.x 
                        y = hh.eval (x) * y_factor # + delta_y

                        self._plot_dataItem  (x, y,pen = pen, antialias = False, zValue=4, name=label)

                        # plot maximum marker 

                        x = hh.location
                        y = hh.strength  * y_factor   

                        text = f"HH{ih+1}"
                        anchor = (-0.05,1.05) if side.isUpper else (-0.05,-0.05)

                        self._plot_point ((x, y), symbol = '+', color=color, text=text, textColor=color, anchor=anchor,
                                          zValue=4)

 

class Curvature_Artist (Artist):
    """
    Plot curvature (top or bottom) of an airfoil
    """
    name = 'Curvature' 

    def __init__ (self, *args, show_derivative=False, **kwargs):

        self._show_upper = True                     # show upper side 
        self._show_lower = True                     # show lower side 
        self._show_derivative = show_derivative     # show derivative of curvature 
 
        super().__init__ (*args, **kwargs)

    @property
    def show_upper(self): return self._show_upper
    def set_show_upper (self, aBool): 
        self._show_upper = aBool
        self.plot() 

    @property
    def show_lower(self): return self._show_lower
    def set_show_lower (self, aBool): 
        self._show_lower = aBool 
        self.plot()

    @property
    def show_derivative(self): return self._show_derivative
    def set_show_derivative (self, aBool): 
        self._show_derivative = aBool 
        self.plot()


    def _plot (self): 

        airfoils  : list [Airfoil] = self.data_list
    
        for airfoil in airfoils:

            color = _color_airfoil (airfoils, airfoil)

            sides = []
            if self.show_upper: sides.append (airfoil.geo.curvature.upper)
            if self.show_lower: sides.append (airfoil.geo.curvature.lower)

            side : Line
            for side in sides:
                x = side.x
                y = side.y      
                if side.type == Line.Type.UPPER:
                    pen = pg.mkPen(color, width=1, style=Qt.PenStyle.SolidLine)
                else: 
                    pen = pg.mkPen(color, width=1, style=Qt.PenStyle.DashLine)

                label   = f"{side.name} - {_label_airfoil (airfoils, airfoil)}"
                zValue = 3 if airfoil.usedAsDesign else 1

                self._plot_dataItem (x, y, name=label, pen=pen, zValue=zValue)

                # plot derivative1 of curvature 
                
                if self.show_derivative:
                    pen = QPen (pen)
                    pen.setColor (color.darker(160))
                    name = f"{side.name} - Derivative"
                    deriv = -derivative1(x,y)
                    self._plot_dataItem (x, deriv, name=name, pen=pen)

                # plot max points at le and te and reversals

                self._plot_le_te_max_point (side, color, airfoil.usedAsDesign)
                self._plot_reversals       (side, color, airfoil.usedAsDesign)

            # dev plot d4 lines
            if self.show_derivative:
                if self.show_upper: 
                    self._plot_d2_curvature (airfoil.geo.curvature.upper, color, airfoil.usedAsDesign)
                if self.show_lower: 
                    self._plot_d2_curvature (airfoil.geo.curvature.lower, color, airfoil.usedAsDesign)

    
    def _plot_le_te_max_point (self, aSide : Line, color, usedAsDesign : bool ):
        """ plot the max values at LE and te"""

        color   = QColor (color).darker (130)
        zValue  = 5 if usedAsDesign else 3

        # le 
        anchor = (0,1) if aSide.isUpper else (0,0)
        text   = f"{aSide.name} {aSide.max_xy[1]:.0f}"

        self._plot_point (aSide.max_xy, color=color, text=text, anchor=anchor, zValue=zValue,
                          textColor=color)

        # te 
        anchor = (-0.1,1) if aSide.isUpper else (-0.1,0)
        text   = f"{aSide.name} {aSide.te[1]:.1f}"

        self._plot_point (aSide.te, color=color, text=text, anchor=anchor, zValue=zValue,
                          textColor=color)


    def _plot_reversals (self, side : Line, color, usedAsDesign : bool):
        """ annotate reversals of curvature """

        color   = QColor (color).darker (130)
        zValue  = 5 if usedAsDesign else 3

        for reversal_x in side.reversals(): 
            anchor = (0.5,1.2) if side.isUpper else (0.5,-0.2)
            self._plot_point (reversal_x, 0.0, color=color, size=2, text="R", anchor=anchor,
                                zValue=zValue, textColor=color)


    def _plot_d2_curvature (self, side : Line, color : QColor, usedAsDesign : bool):
        """ plot d2 curvature for a side of the airfoil """

        x = side.x
        y = side.y

        d2 = derivative1(x, derivative1(x,y)) / 10.0

        style = Qt.PenStyle.DashDotLine if side.isUpper else Qt.PenStyle.DashDotDotLine

        pen = pg.mkPen(color.darker(160), width=1, style=style)
        name = f"{side.name} - 2nd Derivative / 10"
        self._plot_dataItem (x, d2, name=name, pen=pen, zValue=4 if usedAsDesign else 2)



class Curvature_Comb_Artist (Artist):
    """
    Plot curvature comb of an airfoil

    A curvature comb displays lines perpendicular to the airfoil surface 
        with lengths proportional to the local curvature value. 
    """
    name = 'Curvature' 


    def _plot (self): 

        airfoils  : list [Airfoil] = self.data_list

        for airfoil in airfoils:

            color = _color_airfoil (airfoils, airfoil)

            # plot outline of comb

            x, y, xe, ye, vals = airfoil.geo.curvature.as_curvature_comb ()

            pen = pg.mkPen(color, width=1, style=Qt.PenStyle.DotLine)

            label   = f"Curvature Comb"
            zValue = 3 if airfoil.usedAsDesign else 1

            self._plot_dataItem (xe, ye, name=label, pen=pen, zValue=zValue)

            # plot comb lines - interleave base and end points for connect='pairs'
            pen = pg.mkPen(color.darker(150), width=1, style=Qt.PenStyle.SolidLine)
            
            # Create arrays: [x[0], xe[0], x[1], xe[1], ...]
            x_pairs = np.empty(len(x) * 2)
            y_pairs = np.empty(len(y) * 2)
            x_pairs[0::2] = x
            x_pairs[1::2] = xe
            y_pairs[0::2] = y
            y_pairs[1::2] = ye
            
            self._plot_dataItem (x_pairs, y_pairs, pen=pen, connect='pairs', zValue=zValue-1)

            # plot max points at le and te 

            self._plot_le_te_max_point (vals, xe, ye, color, zValue=zValue+1)

            # plot flap kink detected

            if airfoil.geo.curvature.has_flap_kink:
                xu, xl = airfoil.geo.curvature.flap_kink_xu_xl
                ki = np.argmin(np.abs(x - xu))
                kx = xe[ki]
                ky = ye[ki]
                self._plot_point ((kx, ky), color=color, size=0, text="Flap Kink", anchor=(0.5,1.5),
                                  zValue=zValue+2, textColor=color.darker(130))



    def _plot_le_te_max_point (self, values : np.ndarray, xe : np.ndarray, ye : np.ndarray, 
                               color : QColor, zValue : int):
        """ plot the max value at LE"""

        # le 
        imax   = np.argmax (values)
        max_xy = (xe[imax], ye[imax])
        text   = f"{values[imax]:.0f}"
        color  = QColor (color).darker (130)
        textFill=QColor("black")
        textFill.setAlphaF(0.7)

        self._plot_point (max_xy, color=color, text=text, anchor=(-0.2,0.5), zValue=zValue,
                          textColor=color, textFill=textFill)

        # te upper
        max_xy = (xe[0], ye[0])
        text   = f"Upper {values[0]:.1f}"
        self._plot_point (max_xy, color=color, text=text, anchor=(-0.1,0.9), zValue=zValue,
                          textColor=color, textFill=textFill)
        # te lower
        max_xy = (xe[-1], ye[-1])   
        text   = f"Lower {values[-1]:.1f}"
        self._plot_point (max_xy, color=color, text=text, anchor=(-0.1,0.1), zValue=zValue,
                          textColor=color, textFill=textFill)




class Airfoil_Line_Artist (Artist, QObject):
    """
    Plot thickness, camber line of an airfoil, print max values 
    """

    def _plot (self): 

        airfoils  : list [Airfoil] = self.data_list

        for iair, airfoil in enumerate (airfoils):

            color = _color_airfoil (airfoils, airfoil)
            color.setAlphaF (0.8)

            # plot all 'lines' of airfoil 

            for line in airfoil.geo.lines_dict.values():

                if line._type == Line.Type.CAMBER:
                    style = Qt.PenStyle.DashDotLine
                elif line._type == Line.Type.THICKNESS:
                    style = Qt.PenStyle.DashDotDotLine
                else:
                    style = None

                if airfoil.usedAsDesign:
                    zValue = 6                                  # plot design on top 
                else:
                    zValue = 4 

                # plot - not upper and lower

                if style is not None:
                    if iair == 0:                               # line legend only for the first airfoil 
                        name = line.name
                    else: 
                        name = None 
                    pen = pg.mkPen(color, width=1, style=style)
                    p = self._plot_dataItem (line.x, line.y, pen = pen, name = name, zValue=zValue)
                else: 
                    p = None

                # plot its highpoint 

                ph = Movable_Highpoint (airfoil.geo, line, p, 
                                            movable=airfoil.isEdited, color=color,
                                            on_changed=self.sig_changed.emit,
                                            on_move=self.sig_moving.emit)
                ph.setZValue(zValue+1)
                self._add (ph) 


        # show mouse helper message
        if any(airfoil.isEdited for airfoil in airfoils):
            msg = "Move markers to modify geometry"
            self.set_help_message (msg)



class Paneling_Du_Artist (Artist):
    """
    Artist to plot the normalised panel-spacing distribution (Δu × n per side)
    for the current paneling settings.  A value of 1.0 corresponds to a
    perfectly uniform distribution; values < 1 indicate denser panels.
    """

    name = "Panel Distribution"

    def _plot (self):

        paneling : Paneling = self.data_object
        if paneling is None: return

        n = max (paneling.nPanels // 2, 10)
        nPoints = n + 1
        # Use cosine distribution directly (no arc-length mapping needed for visualization)
        u  = paneling._cosine_distribution(nPoints, paneling.le_bunch, paneling.te_bunch)
        du = np.diff (u) * n                    # normalised: uniform → 1.0

        pen = pg.mkPen (QColor('dodgerblue'), width=1.0)
        self._plot_dataItem (u[:-1], du, pen=pen, antialias=True)

        # dashed reference line at 1.0 (uniform)
        pen_ref = pg.mkPen (QColor ("gray"), width=1, style=Qt.PenStyle.DashLine)
        self._plot_dataItem (np.array ([0.0, 1.0]), np.array ([1.0, 1.0]), pen=pen_ref)



class Polar_Artist (Artist):
    """Plot the polars of airfoils """


    def __init__ (self, axes, modelFn, 
                  xyVars = (var.CD, var.CL), 
                  **kwargs):
        super().__init__ (axes, modelFn, **kwargs)

        self._show_points = False                       # show point marker 
        self._show_bubbles = False                      # show bubble info
        self._show_VLM_also = False                     # show VLM polars also
        self._show_t2_grid = False                      # dev: show T2 Re grid polars
        self._t2_test_re = None                         # dev: Re to bracket-interpolate for T2 grid
        self._xyVars = xyVars                           # definition of x,y axis


    @property
    def show_points(self): return self._show_points
    def set_show_points (self, aBool): 
        self._show_points = aBool 
        self.refresh()


    @property
    def show_bubbles (self): return self._show_bubbles
    def set_show_bubbles (self, aBool): 
        self._show_bubbles = aBool 
        self.refresh()


    @property
    def show_t2_grid (self): return self._show_t2_grid
    def set_show_t2_grid (self, aBool):
        self._show_t2_grid = aBool
        self.refresh()


    @property
    def t2_test_re (self): return self._t2_test_re
    def set_t2_test_re (self, aVal):
        self._t2_test_re = aVal
        self.refresh()


    @property
    def show_VLM_also (self): return self._show_VLM_also
    def set_show_VLM_also (self, aBool): 
        self._show_VLM_also = aBool 
        self.refresh()


    @property
    def xyVars(self): return self._xyVars
    def set_xyVars (self, xyVars: Tuple[var, var], silent=False): 
        """ set new x, y variables for polar """
        self._xyVars = xyVars 
        if not silent:
            self.refresh()


    def _plot (self): 
        """ do plot of airfoil polars in the prepared axes  """

        airfoils  : list [Airfoil] = self.data_list

        if not airfoils : return 

        # cancel all polar generations which are not for this current set of airfoils 
        #   to avoid to many os worker threads 

        Polar_Task.terminate_instances_except_for (airfoils)

        # load or generate polars which are not loaded up to now

        Polar_Set.load_or_generate (airfoils, VLM=self.show_VLM_also)

        is_moving_design_mode = any (a.usedAsDesign and a.geo.is_moving for a in airfoils)

        # plot polars of airfoils

        nPolar_plotted    = 0 
        nPolar_generating = 0                       # is there a polar in calculation 
        also_neuralfoil   = False                   # is there a neuralfoil polar
        error_msg         = []  
        grid_airfoil      = None                    # dev: airfoil for T2 Re grid

        for airfoil in airfoils: 

            if airfoil.polarSet:
 
                color_airfoil = _color_airfoil (airfoils, airfoil)

                # filter only visible polars, sort by re descending, then has_xtrip=False first 
                polarSet : Polar_Set = airfoil.polarSet
                polars =  [p for p in polarSet.polars if p.active]
                polars = sorted(polars, key=lambda p: (-p.re, p.has_xtrip))

                for iPolar, polar in enumerate(polars): 

                    if polar.error_occurred:
                        # in error_msg could be e.g. '<' 
                        error_msg.append (f"'{airfoil.name_to_show} - {polar.name}': {html.escape(polar.error_reason)}")
                    elif not polar.isLoaded: 
                        nPolar_generating += 1
                    elif not all (values.size for values in polar.ofVars (self.xyVars)):
                        continue                                    # e.g. flap angle of a polar without optimized flap
                    else: 
                        nPolar_plotted    += 1
                        # generate increasing color hue value for the polars of an airfoil 
                        color = color_in_series (color_airfoil, iPolar, len(polars), delta_hue=0.1)

                        self._plot_polar (airfoils, airfoil, polar, color)

                        # plot bubble info if available
                        if self.show_bubbles:
                            self._plot_bubble_info (polar, color)

                        if polar.is_neuralfoil:
                            also_neuralfoil = True

                # dev diagnostic: T2 Re grid polars for first airfoil (see airfoileditor.resources.DEV_MODE)
                if self.show_t2_grid and grid_airfoil is None:
                    grid_airfoil = airfoil
                    self._plot_t2_grid (polarSet)

        logger.debug (f"{self} {nPolar_plotted} polars plotted, {nPolar_generating} generating ")
        
        # show error messages 

        if error_msg:
            text = '<br>'.join (error_msg)          
            self._plot_text (text, color=COLOR_ERROR, itemPos=(0.5,0.5))

        # show generating message 

        text = ""
        if nPolar_generating > 0: 
            if nPolar_generating == 1:
                text = f"Generating polar"
            else: 
                text = f"Generating {nPolar_generating} polars"

        elif is_moving_design_mode and not also_neuralfoil:
            text = f"No live polar: no NeuralFoil polar defined."

        if text:
            self._plot_text (text, color= self.COLOR_HINT, fontSize=self.SIZE_HEADER, 
                             parentPos=(0.5, 0.7), itemPos=(0.5, 1))

        # show help message 

        self.set_help_message ("Click on a polar to show its key values")


    def _plot_and_connect (self, polar: 'Polar', *args, **kwargs) -> pg.PlotDataItem:
        """ plot a data item and immediately wire it to the polar click tooltip """
        item = self._plot_dataItem (*args, **kwargs)
        item.curve.setClickable (True)          # setClickable is on the underlying PlotCurveItem
        item.sigClicked.connect (lambda _it, _ev, p=polar:
            QTimer.singleShot (0, lambda: QToolTip.showText (
                QCursor.pos(), p.info_as_html, msecShowTime=6000)))
        return item


    def _plot_t2_grid (self, polarSet: Polar_Set):
        """
        Dev diagnostic (see airfoileditor.resources.DEV_MODE): ensure and plot the fixed
        T2 Re grid polars (RE_GRID_T2) for polarSet's airfoil, faint and dotted so they
        don't compete visually with the regular polars.
        """

        template = next (iter (polarSet.polars_normal), None) or next (iter (polarSet.polars), None)
        if template is None:
            return

        grid_polars = polarSet.ensure_re_values (template, RE_GRID_T2)
        polarSet.load_or_generate_polars (normal=True, VLM=False, only_polars=grid_polars)

        loaded_grid = [p for p in grid_polars if p.isLoaded and not p.error_occurred]

        pen = pg.mkPen (QColor ('gray'), width=1, style=Qt.PenStyle.DotLine)

        for polar in sorted (loaded_grid, key=lambda p: p.re):
            x, y = polar.ofVars (self.xyVars)
            self._plot_and_connect (polar, x, y, name=f"Re grid {polar.re_asK:.0f}k",
                                    pen=pen, antialias=True, zValue=0)

        # dev: bracket-interpolate a manually entered test Re and highlight the result
        if self.t2_test_re is not None and len (loaded_grid) >= 2:
            try:
                interpolated = Polar_Interpolated.from_grid (loaded_grid, self.t2_test_re)
            except ValueError:
                return

            bracket_pen = pg.mkPen (QColor ('orange'), width=2, style=Qt.PenStyle.SolidLine)
            for polar in (interpolated.polar_left, interpolated.polar_right):
                x, y = polar.ofVars (self.xyVars)
                self._plot_dataItem (x, y, name=f"Re grid {polar.re_asK:.0f}k (bracket)",
                                     pen=bracket_pen, antialias=True, zValue=1)

            interp_color = QColor ('red') if interpolated.clamped else QColor ('yellow')
            interp_pen = pg.mkPen (interp_color, width=2, style=Qt.PenStyle.DashLine)
            x, y   = interpolated.ofVars (self.xyVars)
            re_asK = self.t2_test_re / 1000
            label = f"T2 interpolated @ Re {re_asK:.0f}k"
            if interpolated.clamped:
                label += " (clamped)"
            self._plot_dataItem (x, y, name=label, pen=interp_pen, antialias=True, zValue=2)


    def _plot_polar (self, airfoils: list[Airfoil], airfoil : Airfoil, polar: Polar, color : QColor): 
        """ plot a single polar"""

        there_is_design = any(a.usedAsDesign for a in airfoils) 

        # build nice label 

        label = f"{_label_airfoil (airfoils, airfoil)} - {polar.name}" 

        if not polar.isLoaded:
            label = label + ' generating'                       # async polar generation  

        # set linewidth 

        antialias = True
        style = Qt.PenStyle.SolidLine

        if self._show_points:
            linewidth=0.5
        elif airfoil.usedAs == usedAs.FINAL:  
            linewidth=1.5
        elif airfoil.usedAs == usedAs.DESIGN:  
            if airfoil.geo.is_moving:                          # design geo/polar is "on move" - show dashed line
                linewidth=1.5
                style = Qt.PenStyle.DotLine
            else:
                linewidth=1.5
        elif airfoil.usedAs == usedAs.NORMAL and not there_is_design:  
            linewidth=1.5
        else:
            linewidth=1.0

        # NORMAl and DESIGN polar above other polars 

        if airfoil.usedAs == usedAs.FINAL:
            zValue = 5
        elif airfoil.usedAs == usedAs.DESIGN:
            zValue = 3
        elif airfoil.usedAs == usedAs.NORMAL:
            zValue = 2
        else: 
            zValue = 1

        if polar.is_flap_optimized:
            self._plot_polar_flap_optimized (polar, label, color, zValue)
            return

        # finally plot 

        pen = pg.mkPen(color, width=linewidth, style=style)
        sPen, sBrush, sSize = pg.mkPen(color, width=1), 'black', 7
        s = 'o' if self.show_points else None 

        x,y = polar.ofVars (self.xyVars)

        # plot xtrip marker if available - split at forced transition
        
        plotted = False
        if polar.has_xtrip:
            upper_idx = None
            lower_idx = None
            
            # For XTR plots, determine which side is being plotted
            if var.XTRT in self.xyVars and polar.xtript is not None:
                upper_idx = polar.xtript_end_idx
            elif var.XTRB in self.xyVars and polar.xtripb is not None:
                lower_idx = polar.xtripb_start_idx
            # For normal plots, check both upper and lower
            else:
                if polar.xtript is not None:
                    upper_idx = polar.xtript_end_idx
                if polar.xtripb is not None:
                    lower_idx = polar.xtripb_start_idx
            
            # Split and plot based on which transitions are active
            if upper_idx is not None or lower_idx is not None:
                pen2 = pg.mkPen(color, width=linewidth, style=Qt.PenStyle.DashDotLine)
                
                if upper_idx is not None and lower_idx is not None:
                    # Both transitions: forced upper [0:upper_idx+1], natural [upper_idx:lower_idx+1], forced lower [lower_idx:]
                    # enusre upper is not greater than lower to avoid double plotting
                    upper_idx = min(upper_idx, lower_idx)
                    x_natural = x[upper_idx:lower_idx+1]
                    y_natural = y[upper_idx:lower_idx+1]
                    self._plot_and_connect (polar, x_natural, y_natural, name=label, pen = pen, 
                                    symbol=s, symbolSize=sSize, symbolPen=sPen, symbolBrush=sBrush,
                                    antialias = antialias, zValue=zValue)

                    x_forced_upper = x[:upper_idx+1]
                    y_forced_upper = y[:upper_idx+1]
                    self._plot_and_connect (polar, x_forced_upper, y_forced_upper, name='Forced transition region', pen = pen2,  
                                    symbol=s, symbolSize=sSize, symbolPen=sPen, symbolBrush=sBrush,
                                    antialias = antialias, zValue=zValue)

                    x_forced_lower = x[lower_idx:]
                    y_forced_lower = y[lower_idx:]
                    self._plot_and_connect (polar, x_forced_lower, y_forced_lower, name='Forced transition region', pen = pen2, 
                                    symbol=s, symbolSize=sSize, symbolPen=sPen, symbolBrush=sBrush,
                                    antialias = antialias, zValue=zValue)
                    
                elif lower_idx is not None:
                    # Only lower transition: natural [0:idx+1], forced [idx:]
                    x_natural = x[:lower_idx+1]
                    y_natural = y[:lower_idx+1]
                    self._plot_and_connect (polar, x_natural, y_natural, name=label, pen = pen, 
                                    symbol=s, symbolSize=sSize, symbolPen=sPen, symbolBrush=sBrush,
                                    antialias = antialias, zValue=zValue)
                    
                    x_forced = x[lower_idx:]
                    y_forced = y[lower_idx:]
                    self._plot_and_connect (polar, x_forced, y_forced, name='Forced transition region', pen = pen2, 
                                    symbol=s, symbolSize=sSize, symbolPen=sPen, symbolBrush=sBrush,
                                    antialias = antialias, zValue=zValue)
                else:
                    # Only upper transition: forced [0:idx+1], natural [idx:]
                    x_natural = x[upper_idx:]
                    y_natural = y[upper_idx:]
                    self._plot_and_connect (polar, x_natural, y_natural, name=label, pen = pen, 
                                    symbol=s, symbolSize=sSize, symbolPen=sPen, symbolBrush=sBrush,
                                    antialias = antialias, zValue=zValue)

                    x_forced = x[:upper_idx+1]
                    y_forced = y[:upper_idx+1]
                    self._plot_and_connect (polar, x_forced, y_forced, name='Forced transition region', pen = pen2, 
                                    symbol=s, symbolSize=sSize, symbolPen=sPen, symbolBrush=sBrush,
                                    antialias = antialias, zValue=zValue)
                plotted = True
        
        # Default plot for all other cases
        if not plotted:
            self._plot_and_connect (polar, x, y, name=label, pen = pen, 
                                    symbol=s, symbolSize=sSize, symbolPen=sPen, symbolBrush=sBrush,
                                    antialias = antialias, zValue=zValue)


    def _plot_polar_flap_optimized (self, polar: Polar, label: str, color : QColor, zValue : int):
        """ 
        plot a polar with optimized flap: a thin line through all points - but a symbol and the 
        flap angle only at the sample points. The points which continue the polar above and below are plain line.
        """

        x, y = polar.ofVars (self.xyVars)

        self._plot_and_connect (polar, x, y, name=label, pen=pg.mkPen (color, width=0.5), 
                                antialias=True, zValue=zValue)

        flap_angles = polar._ofVar (var.FLAP_ANGLE)
        text_color  = color.darker (150)

        for i in polar.flap_sample_indices:
            self._plot_point ((x[i], y[i]), color=color, brush=QColor ('black'), size=7, 
                              text=f"{flap_angles[i]:g}°", textColor=text_color, anchor=(1.3, 0.5), zValue=zValue)


    def _plot_bubble_info (self, polar: Polar, color : QColor):
        """ plot bubble info of polar """

        is_xtr_plot = var.XTRB in self.xyVars or var.XTRT in self.xyVars

        # bubble symbol style and color
        color_symbol =  QColor (color) 
        color_symbol.setAlphaF (0.7) 
        brush_color =  QColor ('black') 
        brush_color.setAlphaF (0.6) 
        brush = pg.mkBrush(brush_color)
        brush_red =  QColor ('red') 
        brush_red.setAlphaF (0.8) 
        brush_red = pg.mkBrush(brush_red)

        # bubble line in xtr style and color        
        color_line   =  QColor (color) 
        color_line.setAlphaF (0.4) 
        color_red   =  QColor ('orangered') 
        color_red.setAlphaF (0.5)
        pen     = pg.mkPen(color_line, width=3)  
        pen_red = pg.mkPen(color_red, width=3)

        name_red = 'bubble - turbulent separated'

        x,y = polar.ofVars (self.xyVars)

        if polar.has_bubble_top:
            name     = 'bubble upper side'
            for i, bubble in enumerate (polar.bubble_top):
                turbulent_separated = polar.is_bubble_top_turbulent_separated_at (i)
                n = name_red  if turbulent_separated else name
                if bubble:
                    if is_xtr_plot:
                        if var.XTRT in self.xyVars:
                            p = pen_red if turbulent_separated else pen
                            self._plot_bubble_in_xtr (bubble, x[i], y[i], n, p)
                    else:
                        b = brush_red if turbulent_separated else brush
                        self._plot_point ((x[i], y[i]), name=n, color=color_symbol, symbol='t1', size=9, brush=b)

        if polar.has_bubble_bot:
            # plot bubble on lower side
            name = 'bubble lower side'
            for i, bubble in enumerate (polar.bubble_bot):
                turbulent_separated = polar.is_bubble_bot_turbulent_separated_at (i)
                n = name_red  if turbulent_separated else name
                if bubble:
                    if is_xtr_plot:
                        if var.XTRB in self.xyVars:
                            p = pen_red if turbulent_separated else pen
                            self._plot_bubble_in_xtr (bubble,  x[i], y[i], n, p)
                    else:
                        b = brush_red if turbulent_separated else brush
                        self._plot_point ((x[i], y[i]), name=n, color=color_symbol, symbol='t', size=9, brush=b)


    def _plot_bubble_in_xtr (self, bubble :tuple, x, y, name, pen_line):
        """ plot bubble in xtr diagram as a line """

        if self.xyVars[0] == var.XTRT or self.xyVars[0] == var.XTRB:        # horizontal xtr plot
            x = list(bubble)
            y = [y,y]
        else:                                                               # vertical xtr plot
            x = [x,x]
            y = list(bubble)  
        self._plot_dataItem  (x, y, name=name, pen = pen_line, zValue=5)



class Polar_Delta (NamedTuple):
    """ delta of a polar to a reference polar - or a message why there is no delta """

    x           : np.ndarray = np.array([])         # base values 
    delta       : np.ndarray = np.array([])         # deviation to reference 
    is_relative : bool       = False                # delta is relative (percent) or absolute
    message     : str | None = None                 # reason why there is no delta data
    ref_name    : str | None = None                 # name of the reference airfoil



class _Region_Out_Of_Range (pg.LinearRegionItem):
    """ shaded region which doesn't take part in the auto range of the view box """

    def dataBounds (self, axis, frac=1.0, orthoRange=None):
        # a region extending 'to infinity' would be part of the auto range (button Fit) and zoom the view
        #   - and the linked polar diagram - out to its extent. The stock item returns its region here
        return None



class Polar_Delta_Artist (Artist):
    """
    Plot the delta between a polar and a reference polar.
    """

    # variables where a higher / lower value is better - all others are neutral
    VARS_POSITIVE_IS_BETTER = (var.CL, var.GLIDE, var.SINK, var.XTRT, var.XTRB, var.XTR)    # later transition is better
    VARS_NEGATIVE_IS_BETTER = (var.CD, var.CDP, var.CDF)
    COLOR_NEUTRAL           = QColor ("dodgerblue")

    OUT_OF_VIEW             = 1e6                   # 'infinite' extent of a shaded region 


    def __init__ (self, *args, 
                  delta_vars_fn : Callable = None, 
                  **kwargs):
        """
        Args:
            delta_vars_fn: bound method returning the tuple (base_var, value_var) 
            getter:        bound method returning the Polar_Delta to plot
        """

        self._delta_vars_fn = delta_vars_fn

        super().__init__(*args, **kwargs)


    @property
    def delta_vars (self) -> tuple[var, var] | None:
        return self._delta_vars_fn() if callable(self._delta_vars_fn) else None



    def _plot (self):

        delta_data : Polar_Delta = self.data_object

        if self.delta_vars is None:
            self._plot_message ("Delta plot requires cl or alpha as an axis")
            return

        if delta_data.message:
            self._plot_message (delta_data.message)
            return

        base_var, value_var = self.delta_vars
        x, delta, is_relative = delta_data.x, delta_data.delta, delta_data.is_relative

        valid = np.isfinite (x) & np.isfinite (delta)

        if not np.any (valid):
            self._plot_message ("No comparable delta samples")
            return

        self._plot_cut_regions (x, valid)

        x     = np.where (valid, x, np.nan)
        delta = np.where (valid, delta, np.nan)

        x, delta = self._insert_zero_crossings (x, delta)        # fill and line meet at the zero crossing
        valid    = np.isfinite (delta)                           # new length - mask must be recalculated

        # plot sections with good/bad deviations

        if value_var in self.VARS_POSITIVE_IS_BETTER:
            color_positive, color_negative = COLOR_GOOD, COLOR_ERROR
        elif value_var in self.VARS_NEGATIVE_IS_BETTER:
            color_positive, color_negative = COLOR_ERROR, COLOR_GOOD
        else:
            color_positive = color_negative = self.COLOR_NEUTRAL

        for values, color in ((np.maximum (delta, 0.0), color_positive),
                              (np.minimum (delta, 0.0), color_negative)):
            if not np.any (values[valid]): continue

            brush = QColor (color).darker (150)
            brush.setAlphaF (0.8)
            self._plot_dataItem (x, values, pen=None, fillLevel=0.0,
                                 fillBrush=pg.mkBrush (brush), connect="finite", zValue=1)

        pen = pg.mkPen (QColor(self.COLOR_NORMAL).darker(100), width=1.0)
        self._plot_dataItem (x, delta, connect="finite", antialias=False, zValue=2, pen=pen)

        # plot min/max values above/below the deviation high points

        i_max = np.nanargmax (delta)
        i_min = np.nanargmin (delta)
        x_min, x_max = x[i_min], x[i_max]
        y_min, y_max = delta[i_min], delta[i_max]
        delta_format = "+.1%" if is_relative else "+.3f"

        if y_max > 0.0:
            self._plot_point (x_max, y_max, color=color_positive, symbol='s', size=7, anchor=(0.4, 1.1), zValue=3,
                              text=f"{y_max:{delta_format}}", textColor=color_positive)

        if y_min < 0.0:
            self._plot_point (x_min, y_min, color=color_negative, symbol='s', size=7, anchor=(0.4, -0.1), zValue=3,
                              text=f"{y_min:{delta_format}}", textColor=color_negative)



    @staticmethod
    def _insert_zero_crossings (x : np.ndarray, delta : np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """ returns x, delta with an additional sample (delta = 0) where delta changes its sign between two samples """

        d0, d1 = delta[:-1], delta[1:]

        # NaN gaps never compare as True - so there is no crossing across a gap
        with np.errstate (invalid="ignore"):
            cross = np.flatnonzero (d0 * d1 < 0.0)

        if not cross.size:
            return x, delta

        x_zero = x[cross] + (x[cross + 1] - x[cross]) * d0[cross] / (d0[cross] - d1[cross])

        return np.insert (x, cross + 1, x_zero), np.insert (delta, cross + 1, 0.0)


    def _plot_message (self, text : str):
        """ plot a hint text in the middle of the diagram """
        self._plot_text (text, color=self.COLOR_HINT, fontSize=self.SIZE_NORMAL, itemPos=(0.5, 1))


    def _plot_cut_regions (self, x : np.ndarray, valid : np.ndarray):
        """ shade the regions beyond the range which is compared - with a line and a label """

        # get limits 

        if not np.any (valid): 
            return None, None

        lower, upper = x[valid].min (), x[valid].max ()
        x_all = x[np.isfinite (x)]

        lower = lower if x_all.min () < lower else None
        upper = upper if x_all.max () > upper else None


        brush = QColor ("gray")
        brush.setAlphaF (0.2)
        pen   = pg.mkPen (self.COLOR_HINT, width=1, style=Qt.PenStyle.DashLine)
        font  = QFont ()
        font.setPointSize (self.SIZE_SMALL)

        # the label is placed outside of the compared range - next to the line
        for limit, region, anchor in ((lower, (-self.OUT_OF_VIEW, lower), (1.1, 0.5)),
                                      (upper, (upper, self.OUT_OF_VIEW),  (-0.1, 0.5))):
            if limit is None: continue

            shade = _Region_Out_Of_Range (values=region, orientation="vertical", movable=False, 
                                          brush=brush, pen=pg.mkPen (None))
            shade.setZValue (0)
            self._add (shade)

            line = pg.InfiniteLine (pos=limit, angle=90, pen=pen, label="stall or N/A", 
                                    labelOpts={'position': 0.9, 'color': self.COLOR_HINT, 
                                               'anchors': [anchor, anchor]})
            line.label.setFont (font)
            line.setZValue (1)
            self._add (line)
