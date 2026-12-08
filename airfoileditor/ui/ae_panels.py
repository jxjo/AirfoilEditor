#!/usr/bin/env python
# -*- coding: utf-8 -*-

"""  

UI panels 

"""

import logging
import numpy as np

from PyQt6.QtWidgets            import QMenu, QToolButton
from PyQt6.QtGui                import QDesktopServices, QCursor
from PyQt6.QtCore               import QUrl

from ..base.widgets             import * 
from ..base.panels              import Edit_Panel

from ..model.airfoil            import Airfoil
from ..model.geometry           import Geometry, Curvature_Abstract, Line 
from ..model.geometry_curve     import Geometry_Curve, Side_Airfoil_Curve, Deviation_Line, LE_Mode
from ..model.geometry_bezier    import Side_Airfoil_Bezier
from ..model.geometry_bspline   import Side_Airfoil_BSpline
from ..model.geometry_cst       import Side_Airfoil_CST, Geometry_CST
from ..model.case               import Case_Abstract, Case_Direct_Design, Case_Match_Target, Match_Targets
from ..model.xo2_driver         import Xoptfoil2
from ..resources                import DEV_MODE

from .ae_widgets                import * 
from .ae_dialogs                import (LE_Radius_Dialog, TE_Gap_Dialog, Matcher_Run_Info,
                                        Blend_Airfoil_Dialog, Flap_Airfoil_Dialog, Repanel_Airfoil_Dialog,
                                        Match_Pso_Options_Dialog, CST_Fit_Dialog)
from ..app_model                import App_Model
from ..match_runner             import Match_Result


logger = logging.getLogger(__name__)
# logger.setLevel(logging.WARNING)


class Panel_Airfoil_Abstract (Edit_Panel):
    """ 
    Abstract superclass for Edit/View-Panels of AirfoilEditor
        - has semantics of App
        - connect / handle signals 
    """

    sig_toggle_panel_size = pyqtSignal()                # wants to toggle panel size

    MAIN_MARGINS        = (10, 5,20, 5)
    MAIN_MARGINS_MINI   = ( 0, 5,10, 5)
    MAIN_MARGINS_FILE   = (10, 5,10, 5)

    _main_margins = MAIN_MARGINS

    @property
    def app_model (self) -> App_Model:
        return self.dataObject

    @property
    def airfoil (self) -> Airfoil: 
        return self.app_model.airfoil

    @property
    def geo (self) -> Geometry:
        return self.airfoil.geo

    @property    
    def case (self) -> Case_Abstract:
        return self.app_model.case


    @property
    def is_mode_modify (self) -> bool:
        """ panel in mode_modify or disabled ? """ 
        return self.app_model.is_mode_modify 

    @property
    def is_mode_match (self) -> bool:
        """ panel in mode_match or disabled ? """ 
        return self.app_model.is_mode_as_bezier or self.app_model.is_mode_as_bspline or self.app_model.is_mode_as_cst

    @property
    def is_mode_optimize (self) -> bool:
        """ panel in mode_optimize or disabled ? """
        return self.app_model.is_mode_optimize


    @override
    @property
    def _isDisabled (self) -> bool:
        """ overloaded: only enabled in edit mode of App """
        return not self.is_mode_modify or (self.geo.isFlapped if self.geo else False)
    
    @override
    def _set_panel_layout (self ):
        """ Set layout of self._panel """
        # overridden to connect to widgets changed signal

        super()._set_panel_layout ()
        for w in self.widgets:
            w.sig_changed.connect (self._on_widget_changed)
        for w in self.header_widgets:
            w.sig_changed.connect (self._on_widget_changed)


    def _on_widget_changed (self, widget):
        """ user changed data in widget"""
        logger.debug (f"{self} {widget} widget changed slot")
        self.app_model.notify_geo_changed ()


# --------------------------------------------------------------------------


class Panel_File_View (Panel_Airfoil_Abstract):
    """ File panel with open / save / ... """

    name = 'View Mode'

    sig_modify = pyqtSignal()                           # wants to modify the airfoil
    sig_optimize = pyqtSignal()                         # wants to enter optimize mode
    sig_exit = pyqtSignal()                             # wants to exit the application
    sig_new_as_bezier = pyqtSignal()                    # wants to create new Bezier based airfoil
    sig_new_as_bspline = pyqtSignal()                   # wants to create new B-Spline based airfoil
    sig_new_as_cst = pyqtSignal()                       # wants to create new CST based airfoil
    sig_save_as = pyqtSignal()                          # wants to save current airfoil as new file
    sig_export_dxf = pyqtSignal()                       # wants to export current airfoil as dxf
    sig_rename = pyqtSignal()                           # wants to rename current airfoil
    sig_delete = pyqtSignal()                           # wants to delete current airfoil
    sig_delete_temp_files = pyqtSignal()                # wants to delete all temp files
    sig_load_airfoil_settings = pyqtSignal()            # load airfoil settings if there are any

    _main_margins = Panel_Airfoil_Abstract.MAIN_MARGINS_FILE
    
    @override
    @property
    def _isDisabled (self) -> bool:
        """ override: enabled (as parent data panel is disabled)"""
        return False
    

    def _on_widget_changed (self, *_ ):
        """ user changed data in widget"""
        # overloaded - do not react on self widget changes 
        pass


    @override
    def _add_to_header_layout(self, l_head: QHBoxLayout):
        """ add Widgets to header layout"""
        l_head.addStretch(1)
        ToolButton   (l_head, icon=Icon.EXPAND, set=self.sig_toggle_panel_size.emit,
                      toolTip='Minimize lower panel -<br>Alternatively, you can double click on the lower panels')


    def _init_layout (self): 

        l = QGridLayout()
        r,c = 0, 0 
        w =Airfoil_Select_Open_Widget (l,r,c, colSpan=4, signal=False,
                                    openBelow=True,
                                    recent_files=self.app_model.recent_files,
                                    textOpen="&Open", widthOpen=MODE_BUTTON_WIDTH,
                                    get=lambda: self.airfoil, 
                                    set=     lambda airfoil: self.app_model.open_airfoil(airfoil),
                                    set_open=lambda airfoil: self.app_model.open_airfoil(airfoil, load_settings=True))

        r += 1
        Button (l,r,c, text="&Modify", width=MODE_BUTTON_WIDTH,
                set=self.sig_modify.emit, toolTip="Modify geometry, Normalize, Repanel, Set Flap",
                button_style=button_style.PRIMARY)
        MenuButton (l,r,c+2, text="More...", width=MODE_SECONDARY_BUTTON_WIDTH, align=Qt.AlignmentFlag.AlignRight,
                menu=self._more_menu(), 
                toolTip="Choose further actions for this airfoil")
        r += 1
        l.setRowStretch (r,2)
        r += 1
        Button (l,r,c, text="&Exit", width=MODE_BUTTON_WIDTH, set=self.sig_exit.emit)
        l.setColumnStretch (3,2)
        l.setColumnMinimumWidth (1,10)

        return l 
 

    def _more_menu (self) -> QMenu:
        """ create and return sub menu for 'more' actions"""

        menu = QMenu ()

        menu.addAction (MenuAction ("As Bezier based", self, set=self.sig_new_as_bezier, 
                                     # disable=lambda: self.airfoil.isBezierBased,
                                     toolTip="Create new Bezier based airfoil of current airfoil"))
        menu.addAction (MenuAction ("As B-Spline based", self, set=self.sig_new_as_bspline, 
                                     # disable=lambda: self.airfoil.isBSplineBased,
                                     toolTip="Create new B-Spline based airfoil of current airfoil"))
        menu.addAction (MenuAction ("As CST based", self, set=self.sig_new_as_cst, 
                                     # disable=lambda: self.airfoil.isCSTBased,
                                     toolTip="Create new CST based airfoil of current airfoil"))
        menu.addSeparator ()
        menu.addAction (MenuAction ("Optimize...", self, set=self.sig_optimize.emit,
                                     disable=lambda: not Xoptfoil2.ready,
                                     toolTip=self._tooltip_optimize))
        menu.addSeparator ()
        menu.addAction (MenuAction ("Save as...", self, set=self.sig_save_as.emit,
                                     toolTip="Create a copy of the current airfoil with new name and filename"))
        menu.addAction (MenuAction ("Export DXF...", self, set=self.sig_export_dxf.emit,
                         toolTip="Export the current airfoil to a DXF file"))
        menu.addAction (MenuAction ("Rename...", self, set=self.sig_rename.emit,
                                     toolTip="Rename name and/or filename of current airfoil"))
        menu.addAction (MenuAction ("Delete", self, set=self.sig_delete.emit,
                                     toolTip="Delete current airfoil including all temporary files created by the AirfoilEditor"))
        menu.addAction (MenuAction ("Delete temp files", self, set=self.sig_delete_temp_files.emit,
                                     toolTip="Delete all temporary files created by the AirfoilEditor just to have a clean directory again"))
        menu.addSeparator ()

        help_menu = menu.addMenu ("Help on Github")
        help_menu.addAction (MenuAction ("Readme", self, set=self._open_AE_url,
                                          toolTip="Open the Github README file of the AirfoilEditor in a browser"))
        help_menu.addAction (MenuAction ("About Version 5.0", self, set=self._open_about_url,
                                          toolTip="Open the Github page with the details of version 5.0 of the AirfoilEditor"))
        help_menu.addAction (MenuAction ("Releases", self, set=self._open_releases_url,
                                          toolTip="Open the Github page with the actual release of the AirfoilEditor"))
        help_menu.setToolTipsVisible(True)

        menu.setToolTipsVisible(True)

        return menu


    def _open_about_url (self):
        """ open Github page about version 5.0 in Browser"""

        link = "https://github.com/jxjo/AirfoilEditor/blob/main/doc/ABOUT_5.0.md"
        QDesktopServices.openUrl(QUrl(link))


    def _open_releases_url (self):
        """ open Github versions in Browser"""

        link = "https://github.com/jxjo/AirfoilEditor/releases"
        QDesktopServices.openUrl(QUrl(link))


    def _open_AE_url (self):
        """ open Github AirfoilEditor repo in Browser"""

        link = "https://github.com/jxjo/AirfoilEditor"
        QDesktopServices.openUrl(QUrl(link))


    def _tooltip_optimize (self) -> str:
        """ dynamic tooltip to handle xo2 not ready"""

        if Xoptfoil2.ready:
            return f"Optimize an airfoil with {Xoptfoil2.NAME}"
        else: 
            return f"Optimization not possible <br><br><b>{Xoptfoil2.NAME} not ready</b><br><br>{Xoptfoil2.ready_msg}"



class Panel_File_View_Small (Panel_File_View):
    """ View File panel in small version """

    def _init_layout (self): 

        l = QGridLayout()
        r,c = 0, 0 
        Airfoil_Select_Open_Widget (l,r,c, colSpan=5, signal=False, 
                                    recent_files=self.app_model.recent_files,
                                    textOpen="&Open", widthOpen=MODE_BUTTON_WIDTH,
                                    get=lambda: self.airfoil, 
                                    set=     lambda airfoil: self.app_model.open_airfoil(airfoil),
                                    set_open=lambda airfoil: self.app_model.open_airfoil(airfoil, load_settings=True))
        r += 1
        Button      (l,r,c, text="&Exit", width=MODE_BUTTON_WIDTH, set=self.sig_exit.emit)
        MenuButton  (l,r,c+2, text="More...", width=MODE_SECONDARY_BUTTON_WIDTH, align=Qt.AlignmentFlag.AlignRight,
                        menu=self._more_menu(), 
                        toolTip="Choose further actions for this airfoil")
        ToolButton  (l,r,c+4, icon=Icon.COLLAPSE, set=self.sig_toggle_panel_size.emit,
                        toolTip='Maximize lower panel -<br>Alternatively, you can double click on the lower panels')

        l.setColumnMinimumWidth (1,10)
        l.setColumnStretch (3,3)
        return l 
 

    def _more_menu (self) -> QMenu:
        """ create and return sub menu for 'more' actions"""

        menu = super()._more_menu ()
        menu.insertAction (menu.actions()[0], MenuAction ("&Modify", self, set=self.sig_modify.emit,   
                                    toolTip="Modify geometry, Normalize, Repanel, Set Flap"))
        return menu



class Panel_File_Modify (Panel_Airfoil_Abstract):
    """ File panel with open / save / ... """

    name = 'Modify'

    sig_finish   = pyqtSignal()                                 # wants to finish modify mode - ok / cancel
    sig_cancel   = pyqtSignal()                                 # wants to cancel modify mode

    _main_margins = Panel_Airfoil_Abstract.MAIN_MARGINS_FILE


    @override
    def title_text (self) -> str: 
        """ returns text of title - default self.name"""

        if self.is_mode_modify:
            if self.airfoil.geo.isCurve:
                return self.name + " " + self.airfoil.geo.CURVE_NAME
            else:
                return self.name 
        elif self.is_mode_match and self.airfoil.geo.isCurve:
            return "As " + self.airfoil.geo.CURVE_NAME 
        else:
            return self.name

    @override
    def _add_to_header_layout(self, l_head: QHBoxLayout):
        """ add Widgets to header layout"""
        l_head.addStretch(1)
        ToolButton   (l_head, icon=Icon.EXPAND, set=self.sig_toggle_panel_size.emit,
                      toolTip='Minimize lower panel -<br>Alternatively, you can double click on the lower panels')


    @property
    def _isDisabled (self) -> bool:
        """ override: always enabled """
        return False
    
    @property
    def case (self) -> Case_Direct_Design:
        return super().case


    def _init_layout (self): 

        self.set_background_color (**mode_color.MODIFY)

        l = QGridLayout()
        r,c = 0, 0 
        Field (l,r,c, colSpan=5,  get=lambda: self.case.airfoil_seed.fileName,
                        toolTip="File name of seed airfoil for design airfoils")
        r += 1
        ComboSpinBox (l,r,c, colSpan=3, width=146, get=self.airfoil_fileName, 
                        set=self.set_airfoil_by_fileName,
                        options=self.airfoil_fileNames, signal=False,
                        toolTip="Select current design airfoil to modify")
        ToolButton   (l,r,c+3, icon=Icon.DELETE, set=self.app_model.remove_current_design,
                        hide=lambda: self.case.get_iDesign (self.airfoil) == 0,  # hide Design 0 
                        toolTip="Remove current design airfoil")
        r += 1
        l.setRowStretch (r,2)
        r += 1
        Button (l,r,c,  text="&Finish ...", width=MODE_BUTTON_WIDTH, set=self.sig_finish.emit,
                        toolTip="Save current airfoil, optionally modify name and leave edit mode")
        r += 1
        Button (l,r,c,  text="&Cancel",  width=MODE_BUTTON_WIDTH,
                        set=self.sig_cancel.emit,
                        toolTip="Cancel modifications of airfoil and leave edit mode")
        l.setColumnMinimumWidth (1,10)
        l.setColumnStretch (4,2)

        return l


    def airfoil_fileName(self) -> list[str]:
        """ fileName of current airfoil without extension"""
        return os.path.splitext(self.airfoil.fileName)[0]


    def airfoil_fileNames(self) -> list[str]:
        """ list of design airfoil fileNames without extension"""

        fileNames = []
        if self.case:
            for airfoil in self.case.airfoil_designs:
                fileNames.append (os.path.splitext(airfoil.fileName)[0])
        return fileNames


    def set_airfoil_by_fileName (self, fileName : str):
        """ set new current design airfoil by fileName"""

        airfoil = self.case.get_design_by_name (fileName)
        self.app_model.set_airfoil (airfoil)




class Panel_File_Modify_Small (Panel_File_Modify):
    """ Modify File panel in small version """

    def _init_layout (self): 

        self.set_background_color (**mode_color.MODIFY)

        l = QGridLayout()
        r,c = 0, 0 
        ComboSpinBox (l,r,c, colSpan=3, width=136, get=self.airfoil_fileName, 
                        set=self.set_airfoil_by_fileName,
                        options=self.airfoil_fileNames, signal=False,
                        toolTip="Select current design airfoil to modify")
        ToolButton   (l,r,c+3, icon=Icon.DELETE, set=self.app_model.remove_current_design,
                        hide=lambda: self.case.get_iDesign (self.airfoil) == 0,
                        toolTip="Remove current design airfoil")  
        ToolButton  (l,r,c+4, icon=Icon.COLLAPSE, set=self.sig_toggle_panel_size.emit,
                        toolTip='Maximize lower panel -<br>Alternatively, you can double click on the lower panels')
        r += 1
        Button (l,r,c,  text="&Finish ...", width=MODE_BUTTON_WIDTH, set=self.sig_finish.emit,
                        toolTip="Save current airfoil, optionally modify name and leave edit mode")
        Button (l,r,c+2,text="&Cancel",  width=MODE_SECONDARY_BUTTON_WIDTH, colSpan=3,
                        set=self.sig_cancel.emit,
                        toolTip="Cancel modifications of airfoil and leave edit mode")
        l.setColumnMinimumWidth (1,10)
        l.setColumnStretch (3,2)
        return l



class Panel_Geometry (Panel_Airfoil_Abstract):
    """ Main geometry data of airfoil"""

    name = 'Geometry'

    def __init__ (self, *args, **kwargs):

        self._issues = None

        super().__init__(*args, **kwargs)


    @override
    def _add_to_header_layout(self, l_head: QHBoxLayout):
        """ add Widgets to header layout"""

        # blend with airfoil - currently Bezier is not supported
        Button (l_head, text="&Blend", width=75,
                set=self.do_blend_with, 
                hide=lambda: not self.is_mode_modify or self.airfoil.isBezierBased,
                toolTip="Blend original airfoil with another airfoil")

    @override
    def refresh (self, *args, **kwargs):
        """ refresh panel - update widgets"""
        self._issues = None
        super().refresh(*args, **kwargs)


    @property
    def issues (self) -> list[str]:
        """ list of issues of current geometry"""
        if self._issues is None:
            self._issues = self.geo.assess_quality()
        return self._issues
    
    @property
    def is_quality_good (self) -> bool:
        """ True if geometry has no issues"""
        return not self.issues
    

    def _init_layout (self): 

        l = QGridLayout()
        r,c = 0, 0 
        FieldF (l,r,c, lab="Thickness", width=75, unit="%", step=0.1,
                obj=lambda: self.geo, prop=Geometry.max_thick,
                disable=lambda: self.geo.isCurve)
        r += 1
        FieldF (l,r,c, lab="Camber", width=75, unit="%", step=0.1,
                obj=lambda: self.geo, prop=Geometry.max_camb,
                disable=lambda: self.geo.isCurve or self.geo.isSymmetrical)
        r += 1
        FieldF (l,r,c, lab="LE radius", width=75, unit="%", step=0.02,
                obj=lambda: self.geo, prop=Geometry.le_radius, disable=True)
        ToolButton  (l,r,c+2, icon=Icon.EDIT, set=self.do_le_radius, 
                hide=lambda: not self.is_mode_modify or self.geo.isCurve,
                toolTip="Set leading edge radius with a flexible blending range")
        r += 1
        FieldF (l,r,c, lab="TE gap", width=75, unit="%", step=0.1,
                obj=lambda: self.geo, prop=Geometry.te_gap, disable=True)
        ToolButton  (l,r,c+2, icon=Icon.EDIT, set=self.do_te_gap,
                hide=lambda: not self.is_mode_modify , # or self.geo.isCurve,
                toolTip="Set trailing edge gap with a flexible blending range")

        r,c = 0,4 
        FieldF (l,r,c, lab="at", width=75, unit="%", step=0.2,
                obj=lambda: self.geo, prop=Geometry.max_thick_x,
                disable=lambda: self.geo.isCurve)
        r += 1
        FieldF (l,r,c, lab="at", width=75, unit="%", step=0.2,
                obj=lambda: self.geo, prop=Geometry.max_camb_x,
                disable=lambda: self.geo.isCurve or self.geo.isSymmetrical)
        r += 1
        FieldF (l,r,c, lab="LE curv", width=75, dec=0, disable=True,
                obj=lambda: self.geo.curvature, prop=Curvature_Abstract.at_le)
        r += 1
        FieldF (l,r,c, lab="TE curv", width=75, dec=0, disable=True,
                obj=lambda: self.geo.curvature, prop=Curvature_Abstract.max_te,
                style=lambda: style.NORMAL if self.geo.curvature.max_te <2 else style.WARNING)

        # show warnings if geometry has issues

        r += 1
        SpaceR (l,r, height=1)
        r += 1

        row_widget = QWidget()
        row_l = QHBoxLayout()
        row_l.setContentsMargins(0, 0, 0, 0)
        row_l.setSpacing(4)

        Label  (row_l, icon=Icon.WARNING, width=20,
            hide=lambda: self.is_quality_good)
        Label  (row_l, get=self._messageText, style=style.COMMENT)

        ToolButton  (row_l, width=50,
            text = lambda: f"{len(self.issues)-1} More",
            set = self._show_issues_popup,
            hide=lambda: self.is_quality_good or len(self.issues) == 1,
            always_enabled=True,
            toolTip=lambda: '\n'.join(self.issues))

        row_l.addStretch(1)
        row_widget.setLayout(row_l)
        l.addWidget(row_widget, r, 0, 1, 7)

        l.setColumnMinimumWidth (0,80)
        l.setColumnMinimumWidth (2,30)
        l.setColumnMinimumWidth (4,60)
        l.setColumnStretch (6,2)

        return l 


    def _messageText (self): 
        """ text to show at bottom of panel"""

        if self.is_quality_good:
            text = f"Geometry {self.geo.description}"
        else: 
            text = self.issues[0]
        return text 


    def _show_issues_popup (self):
        """Show all current quality issues in a compact popup menu."""

        if self.is_quality_good:
            return

        menu = QMenu(self)
        for issue in self.issues:
            action = menu.addAction(issue)
            action.setEnabled(False)

        menu.exec(QCursor.pos())


    def do_blend_with (self): 
        """ blend with another airfoil - open blend airfoil dialog """ 

        dialog = Blend_Airfoil_Dialog (self, self.app_model, parentPos=(0.75, 0.2), dialogPos=(0,1),
                                close_on_click_outside=False,
                                lock_widget_while_open=self.parent_container)
        dialog.show()     


    def do_le_radius (self): 
        """ set LE radius - run set LE radius dialog""" 

        if self.airfoil.isBezierBased: return                   # not for Bezier airfoils

        dialog = LE_Radius_Dialog (self, self.app_model, parentPos=(0.5, 0.6), dialogPos=(0,1),
                                   close_on_click_outside=False,
                                   lock_widget_while_open=self.parent_container)
        dialog.connect_live_signal(self.app_model.sig_geo_changing, dialog.on_geo_changing)
        dialog.show()     


    def do_te_gap (self): 
        """ set TE gap - run set TE gap dialog""" 

        dialog = TE_Gap_Dialog (self, self.app_model, parentPos=(0.5, 0.6), dialogPos=(0,1),
                                close_on_click_outside=False,
                                lock_widget_while_open=self.parent_container)
        dialog.connect_live_signal(self.app_model.sig_geo_changing, dialog.on_geo_changing)
        dialog.show()     



class Panel_Geometry_Small (Panel_Geometry):
    """ Main geometry data of airfoil - small version"""

    _main_margins = Panel_Airfoil_Abstract.MAIN_MARGINS_MINI

    def _init_layout (self): 

        l = QGridLayout()
        r,c = 0, 0 
        FieldF (l,r,c, lab="Thickness", width=75, unit="%", step=0.1,
                obj=lambda: self.geo, prop=Geometry.max_thick,
                disable=lambda: self.airfoil.isBezierBased)
        r += 1
        FieldF (l,r,c, lab="Camber", width=75, unit="%", step=0.1,
                obj=lambda: self.geo, prop=Geometry.max_camb,
                disable=lambda: self.airfoil.isBezierBased or self.airfoil.isSymmetrical)
        l.setColumnMinimumWidth (c,70)
        l.setColumnMinimumWidth (c+2,10)
        r,c = 0, 3 
        FieldF (l,r,c, lab="at", width=75, unit="%", step=0.2,
                obj=lambda: self.geo, prop=Geometry.max_thick_x,
                disable=lambda: self.airfoil.isBezierBased)
        r += 1
        FieldF (l,r,c, lab="at", width=75, unit="%", step=0.2,
                obj=lambda: self.geo, prop=Geometry.max_camb_x,
                disable=lambda: self.airfoil.isBezierBased or self.airfoil.isSymmetrical)
        l.setColumnMinimumWidth (c,20)
        c += 2
        l.setColumnMinimumWidth (c,15)
        c += 1
        r = 0
        FieldF (l,r,c, lab="LE radius", width=60, unit="%", step=0.02,
                obj=lambda: self.geo, prop=Geometry.le_radius, disable=True)
        ToolButton  (l,r,c+2, icon=Icon.EDIT, set=self.do_le_radius, 
                hide=lambda: not self.is_mode_modify or self.geo.isCurve,
                toolTip="Set leading edge radius with a flexible blending range")
        r += 1
        FieldF (l,r,c, lab="TE gap", width=60, unit="%", step=0.1,
                obj=lambda: self.geo, prop=Geometry.te_gap, disable=True)
        ToolButton  (l,r,c+2, icon=Icon.EDIT, set=self.do_te_gap,
                hide=lambda: not self.is_mode_modify or self.geo.isCurve,
                toolTip="Set trailing edge gap with a flexible blending range")
        l.setColumnMinimumWidth (c,70)
        l.setColumnStretch (c+3,2)
        return l 



class Panel_Panels (Panel_Airfoil_Abstract):
    """ Paneling information """

    name = 'Panels'

    def _add_to_header_layout(self, l_head: QHBoxLayout):
        """ add Widgets to header layout"""

        # repanel airfoil - currently Bezier is not supported
        Button (l_head, text="&Repanel", width=75,
                set=self.do_repanel, 
                hide=lambda: not self.is_mode_modify,
                disable=lambda: self.geo.isBasic or self.geo.isHicksHenne,
                toolTip="Repanel airfoil with a new number of panels" ) 


    def _init_layout (self):

        l = QGridLayout()
        r,c = 0, 0 
        FieldI (l,r,c, lab="No of panels", disable=True, width=60, style=self._style_panel,
                get=lambda: self.geo.nPanels, )
        r += 1
        FieldF (l,r,c, lab="Angle at LE", width=60, dec=1, unit="°", style=self._style_angle,
                get=lambda: self.geo.panelAngle_le)
        SpaceC (l,c+2, width=10, stretch=0)
        Label  (l,r,c+3,width=70, get=lambda: f"at index {self.geo.iLe}", style=style.COMMENT)
        r += 1
        FieldF (l,r,c, lab="Angle min", width=60, dec=1, unit="°",
                get=lambda: self.geo.panelAngle_min[0])
        Label  (l,r,c+3, get=lambda: f"at index {self.geo.panelAngle_min[1]}", style=style.COMMENT)
        r += 1
        SpaceR (l,r,height=5)

        l.setColumnMinimumWidth (0,80)
        l.setColumnStretch (c+4,1)    
        return l
 

    def do_repanel (self): 
        """ repanel airfoil - open repanel dialog""" 

        dialog = Repanel_Airfoil_Dialog (self, self.app_model,  parentPos=(0.75, 0.3), dialogPos=(0,1),
                                close_on_click_outside=False,
                                lock_widget_while_open=self.parent_container)
        dialog.show()     


    def _style_panel (self):
        """ returns style.WARNING if panels not in range"""
        if self.geo.nPanels < 120 or self.geo.nPanels > 260: 
            return style.WARNING
        else: 
            return style.NORMAL


    def _style_angle (self):
        """ returns style.WARNING if panel angle too blunt"""
        if self.geo.panelAngle_le > Geometry.LE_PANEL_ANGLE_TOO_BLUNT: 
            return style.WARNING
        elif self.geo.panelAngle_le < Geometry.PANEL_ANGLE_TOO_SHARP: 
            return style.WARNING
        else: 
            return style.NORMAL



class Panel_Panels_Small (Panel_Panels):
    """ Paneling information - small version"""

    _main_margins = Panel_Airfoil_Abstract.MAIN_MARGINS_MINI

    def _init_layout (self):

        l = QGridLayout()
        r,c = 0, 0 
        FieldI (l,r,c, lab="No of panels", disable=True, width=60, style=self._style_panel,
                get=lambda: self.geo.nPanels, )
        ToolButton (l,r,c+2, icon=Icon.EDIT,
                set=self.do_repanel, hide=lambda: not self.is_mode_modify,
                disable=lambda: self.geo.isBasic or self.geo.isHicksHenne,
                toolTip="Repanel airfoil with a new number of panels" ) 
        r += 1
        l.setRowStretch (r,2)
        l.setColumnMinimumWidth (0,80)
        return l
 


class Panel_Flap (Panel_Airfoil_Abstract):
    """ Flap information and set flap"""

    name = 'Flap'
    _width  = (160,250)

    @override
    @property
    def shouldBe_visible (self) -> bool:
        """ overloaded: only visible if geo is Bezier """
        isProbablyFlapped = self.airfoil.geo.isProbablyFlapped if self.airfoil else False
        return (self.is_mode_modify or isProbablyFlapped) and not self.geo.isCurve and not self.geo.isHicksHenne


    def _add_to_header_layout(self, l_head: QHBoxLayout):
        """ add Widgets to header layout"""

        Button (l_head, text="Set F&lap", width=75,
                set=self.do_flap, hide=lambda: not self.is_mode_modify,
                disable=self._set_flap_disabled,
                toolTip="Set flap at airfoil" ) 


    def _set_flap_disabled (self) -> bool:
        """ True if set flap is not possible"""

        if self.geo.isCurve or self.geo.isHicksHenne: 
            return True
        elif self.is_mode_modify:
            return not self.airfoil.flap_setter                       # no flapper, no set flap 
        else:
            return True


    def _init_layout (self):

        geo             = self.airfoil.geo

        l = QGridLayout()
        r,c = 0, 0 

        if self.is_mode_modify:

            flap_setter     = self.airfoil.flap_setter
            airfoil_flapped = flap_setter.flap_angle != 0.0 if flap_setter else None

            if airfoil_flapped:
                FieldF (l,r,c, lab="Hinge x", width=60, get=lambda: flap_setter.x_flap, dec=1, unit="%")
                r += 1
                FieldF (l,r,c, lab="Flap Angle", width=60, dec=1, unit='°', get=lambda: flap_setter.flap_angle)
                r +=1
                SpaceR (l,r, stretch=2)
                r += 1
                lab =Label  (l,r,c, width=None, height=(40,None), colSpan=3, style=style.COMMENT, wordWrap=True,
                        get="As the original geometry is available, another flap setting can be applied.")
                lab.setAlignment (ALIGN_BOTTOM)
                l.setRowStretch (r,1)
                l.setColumnMinimumWidth (0,80)
                l.setColumnStretch (2,3)

            elif flap_setter:

                SpaceR (l,r, stretch=2)
                r += 1
                lab =Label  (l,r,c, width=None,  colSpan=3, style=style.COMMENT, wordWrap=True,
                             get="No flap set")
                l.setColumnStretch (2,3)

            elif self.airfoil.isFlapped:
                FieldF (l,r,c, lab="Hinge x", width=60, get=lambda: geo.curvature.flap_kink_at, dec=1, unit="%")
                r += 1
                FieldF (l,r,c, lab="Flap Angle", width=60, dec=1, unit='°', get=lambda: geo.flap_angle_estimated)
                r +=1
                SpaceR (l,r, stretch=2)
                r += 1
                Label  (l,r,c, width=None, colSpan=3, style=style.WARNING,
                             styleRole=QPalette.ColorRole.Window, 
                             get="The airfoil is already flapped.")
                r += 1
                lab =Label  (l,r,c, width=None, height=(40,None), colSpan=3, style=style.COMMENT, wordWrap=True, 
                             get="Choose a Design, which is not flapped to set a flap.")
                lab.setAlignment (ALIGN_BOTTOM)
                l.setRowStretch (r,1)
                l.setColumnMinimumWidth (0,80)
                l.setColumnStretch (2,3)

        else: 
            # mode not modify - info about a flap which is (could be) set
            
            if geo.isFlapped:

                FieldF (l,r,c, lab="Hinge x", width=60, get=lambda: geo.curvature.flap_kink_at, dec=1, unit="%")
                r += 1
                FieldF (l,r,c, lab="Flap Angle", width=60, dec=1, unit='°', get=lambda: geo.flap_angle_estimated)
                r +=1
                SpaceR (l,r, stretch=2)
                r += 1
                lab =Label  (l,r,c, width=None, colSpan=3, style=style.COMMENT, wordWrap=True, 
                             get="The airfoil has a set flap.")
                l.setColumnMinimumWidth (0,80)
                l.setColumnStretch (2,3)
                                
            elif geo.isProbablyFlapped:

                SpaceR (l,r, stretch=2)
                Label  (l,r,c, width=160, height=(None,None), colSpan=3, style=style.COMMENT, wordWrap=True, 
                             get="The airfoil is probably flapped, but a kink in the contour couldn't be detected on both sides.")
                r += 1
                l.setRowStretch (r,1)

        return l


    def do_flap (self): 
        """ set flaps - run set flap dialog""" 

        dialog = Flap_Airfoil_Dialog (self, self.app_model, parentPos=(0.9, 0.5), dialogPos=(1,1),
                                close_on_click_outside=False,
                                lock_widget_while_open=self.parent_container)
        dialog.show()     


    @override
    def refresh(self, reinit_layout=False):

        # force new layout to show different flap states 
        return super().refresh(reinit_layout=True)


class Panel_Flap_Small (Panel_Flap):
    """ Flap information and set flap"""

    _width  = None
    _main_margins = Panel_Airfoil_Abstract.MAIN_MARGINS_MINI

    def _init_layout (self):

        geo             = self.airfoil.geo

        l = QGridLayout()
        r,c = 0, 0 

        if self.is_mode_modify:

            flap_setter     = self.airfoil.flap_setter
            airfoil_flapped = flap_setter.flap_angle != 0.0 if flap_setter else None

            if airfoil_flapped:
                FieldF (l,r,c, lab="Flap Angle", width=60, dec=1, unit='°', get=lambda: flap_setter.flap_angle)

            elif flap_setter:
                Label  (l,r,c, width=None,  colSpan=3, style=style.COMMENT, wordWrap=True,
                             get="No flap set")

            elif self.airfoil.isFlapped:
                FieldF (l,r,c, lab="Flap Angle", width=60, dec=1, unit='°', get=lambda: geo.flap_angle_estimated)
                r += 1
                Label  (l,r,c, width=None, colSpan=3, style=style.WARNING,
                             styleRole=QPalette.ColorRole.Window, 
                             get="The airfoil is already flapped.")
 
            ToolButton (l,0,c+2, icon=Icon.EDIT,
                    set=self.do_flap, hide=lambda: not self.is_mode_modify,
                    disable=self._set_flap_disabled,
                    toolTip="Set flap at airfoil" ) 
            l.setRowStretch (r+1,1)
            l.setColumnMinimumWidth (0,80)

        else: 
            # mode not modify - info about a flap which is (could be) set
            
            if geo.isFlapped:

                FieldF (l,r,c, lab="Flap Angle", width=60, dec=1, unit='°', get=lambda: geo.flap_angle_estimated)
                r += 1
                FieldF (l,r,c, lab="Hinge x", width=60, get=lambda: geo.curvature.flap_kink_at, dec=1, unit="%")
                l.setColumnMinimumWidth (0,80)
                                
            elif geo.isProbablyFlapped:

                Label  (l,r,c, width=None, colSpan=2, style=style.COMMENT, 
                             get="The airfoil is probably flapped")
                l.setRowStretch (1,1)

        return l



class Panel_LE_TE  (Panel_Airfoil_Abstract):
    """ info about LE and TE coordinates"""

    name = 'LE, TE'

    _width  = None

    @override
    @property
    def shouldBe_visible (self) -> bool:
        """ overloaded: only visible if geo is not Bezier """
        return not self.geo.isCurve 


    def _add_to_header_layout(self, l_head: QHBoxLayout):
        """ add Widgets to header layout"""

        Button (l_head, text="&Normalize", width=75,
                set=self.do_normalize, 
                hide=lambda: not self.is_mode_modify,
                toolTip="Normalize airfoil to get leading edge at 0,0 and trailing edge at x=1.0")


    def _init_layout (self): 

        l = QGridLayout()     
        r,c = 0, 0 
        FieldF (l,r,c, lab="LE x", get=lambda: self.geo.le[0], width=70, dec=7, style=lambda: self._style (self.geo.le[0], 0.0),
                hide=lambda: self.is_mode_modify)
        r += 1
        FieldF (l,r,c, lab="LE spline x", get=lambda: self.geo.le_real[0], width=70, dec=7, style=self._style_le_real,
                hide=lambda: not self.is_mode_modify)
        r += 1
        FieldF (l,r,c, lab="TE upper x", get=lambda: self.geo.te[0], width=70, dec=7, style=lambda: self._style (self.geo.te[0], 1.0))
        r += 1
        FieldF (l,r,c, lab="TE lower x", get=lambda: self.geo.te[2], width=70, dec=7, style=lambda: self._style (self.geo.te[2], 1.0))
        l.setColumnMinimumWidth (0,85)
        l.setColumnMinimumWidth (2,10)
        l.setColumnMinimumWidth (3,35)
        l.setColumnStretch (2,1)
        r,c = 0, 3 
        FieldF (l,r,c,lab="y",get=lambda: self.geo.le[1], width=70, dec=7, style=lambda: self._style (self.geo.le[1], 0.0),
                hide=lambda: self.is_mode_modify)
        r += 1
        FieldF (l,r,c,lab="y", get=lambda: self.geo.le_real[1], width=70, dec=7, style=self._style_le_real,
                hide=lambda: not self.is_mode_modify)
        r += 1
        FieldF (l,r,c,lab="y",get=lambda: self.geo.te[1], width=70, dec=7, style=lambda: self._style (self.geo.te[1], -self.geo.te[3]))
        r += 1
        FieldF (l,r,c,lab="y",get=lambda: self.geo.te[3], width=70, dec=7, style=lambda: self._style (self.geo.te[3], -self.geo.te[1]))
        r += 1

        c = 0
        FieldF (l,r,c, lab="TE angle upper", get=lambda: self.geo.upper.te_angle, width=70, dec=2, unit='°')
        FieldF (l,r,c+3,lab="lower", get=lambda: self.geo.lower.te_angle, width=70, dec=2, unit='°')

        r += 1
        SpaceR (l,r, height=5)
        r += 1
        Label  (l,r,0,colSpan=5, get=self._messageText, style=style.COMMENT, height=(None,None))
        return l


    def _style_le_real (self):
        """ returns style.WARNING if LE spline isn't close to LE"""
        if self.geo.isLe_closeTo_le_real: 
            return style.NORMAL
        else: 
            return style.WARNING


    def _style (self, val, target_val):
        """ returns style.WARNING if val isn't target_val"""
        if val != target_val and not self.airfoil.isFlapped: 
            return style.WARNING
        else: 
            return style.NORMAL


    def _messageText (self): 

        text = ""

        if self.geo.isSymmetrical: 
            text = "Airfoil is symmetrical"
        elif self.geo.isNormalized: 
            text = "Airfoil is normalized"

        return text


    def do_normalize (self):
        """ normalize airfoil to LE at 0,0 and TE at x=1.0"""

        self.airfoil.normalize()
        self.app_model.notify_geo_changed()



class Panel_LE_TE_Small  (Panel_LE_TE):
    """ info about LE and TE coordinates - small version"""

    _main_margins = Panel_Airfoil_Abstract.MAIN_MARGINS_MINI

    def _init_layout (self): 

        l = QGridLayout()     
        r,c = 0, 0 
        FieldF (l,r,c, lab="LE x,y", get=lambda: self.geo.le[0], width=75, dec=7, style=lambda: self._style (self.geo.le[0], 0.0))
        r += 1
        FieldF (l,r,c, lab="TE xm,ym",  width=75, dec=7, 
                get=lambda: (self.geo.te[0] + self.geo.te[2]) / 2, style=lambda: self._style (self.geo.te[0], 1.0))
        l.setColumnMinimumWidth (0,70)
        l.setColumnMinimumWidth (2,10)
        r,c = 0, 3 
        FieldF (l,r,c+1,get=lambda: self.geo.le[1], width=75, dec=7, style=lambda: self._style (self.geo.le[1], 0.0))
        r += 1
        FieldF (l,r,c+1,get=lambda: (self.geo.te[1] + self.geo.te[3])/2, width=75, dec=7, style=lambda: self._style (self.geo.te[1], -self.geo.te[3]))

        r,c = 0, 5 
        ToolButton (l,r,c+1, icon=Icon.EDIT,
                set=self.do_normalize, 
                hide=lambda: not self.is_mode_modify,
                toolTip="Normalize airfoil to get leading edge at 0,0 and trailing edge at x=1.0")
        return l



class Panel_Curve (Panel_Airfoil_Abstract):
    """ Info about Bezier/B-Spline # control points upper and lower  """

    name = 'Curve'

    @override
    def title_text(self):
        return self.geo.CURVE_NAME

    @override
    @property
    def shouldBe_visible (self) -> bool:
        """ overloaded: only visible if geo is Curve """
        return self.geo.isCurve

    @override
    @property
    def _isDisabled (self) -> bool:
        return True                             # always disabled - no change of ctrl points
    
    @override
    @property
    def geo (self) -> Geometry_Curve:
        return super().geo

    @property
    def upper (self) -> Side_Airfoil_Curve:
        return self.geo.upper

    @property
    def lower (self) -> Side_Airfoil_Curve:
        return self.geo.lower


    def _init_layout (self):

        l = QGridLayout()
        r,c = 0, 0 
        FieldI (l,r,c, lab=lambda: "# Weights upper" if self.geo.isCST else "# Ctrl Points upper",
                get=lambda: self.upper.ncp,  width=40)
        r += 1
        FieldI (l,r,c, lab=lambda: "# Weights lower" if self.geo.isCST else "# Ctrl Points lower",
                get=lambda: self.lower.ncp,  width=40)
        r += 1
        FieldF (l,r,c,   lab="LE weight",  get=lambda: self.geo.le_weight,  dec=2,width=50,
                hide=lambda: not self.geo.isCST)
        r += 1
        FieldF (l,r,c,   lab="TE thickness",  get=lambda: self.geo.te_gap,  dec=4, width=50,
                hide=lambda: not self.geo.isCST)
        l.setColumnMinimumWidth (0,110)

        r += 1
        l.setRowStretch (r,2)
        r += 1 
        Label  (l,r,0,colSpan=5, get=self._hint, style=style.HINT, height=(None,None), 
                width=(150, 150), wordWrap=True, hide=lambda: not self.is_mode_modify)
        return l


    def _hint (self) -> str:
        return f"You may change number of control points in diagram."


class Panel_Curve_Small (Panel_Curve):
    """ Info about Bezier/B-Spline # control points upper and lower - small version """

    _main_margins = Panel_Airfoil_Abstract.MAIN_MARGINS_MINI

    def _init_layout (self):

        l = QGridLayout()
        r,c = 0, 0 
        FieldI (l,r,c,   lab=lambda: f"{self.geo.CURVE_NAME} Upper", 
                get=lambda: self.upper.ncp,  width=40)
        r += 1
        FieldI (l,r,c,   lab=lambda: f"{self.geo.CURVE_NAME} Lower",  
                get=lambda: self.lower.ncp,  width=40)
        l.setColumnMinimumWidth (0,80)
        return l
    


class Panel_Match_Result (Panel_Airfoil_Abstract):
    """ Match fit info like RMS deviation, curvature at LE and TE, etc"""

    name = 'Match Results'
    _small = False

    def __init__(self, *args, **kwargs):
        self._result_upper: Match_Result | None = None
        self._result_lower: Match_Result | None = None
        super().__init__(*args, **kwargs)


    @override
    def title_text (self) -> str: 
        """ returns text of title - default self.name"""
        return "Fit Results" if self.is_CST_fit else self.name


    @property
    def result_upper(self) -> Match_Result:
        """Match_Result: from last optimizer run if available, else rebuilt from current geo."""
        stored = self.case.match_result_upper
        if stored is not None:
            return stored
        if self._result_upper is None:
            self._result_upper = Match_Result(self.geo.upper, self.case.targets_upper,
                                              curv=self.geo.curvature.upper.y)
        return self._result_upper

    @property
    def result_lower(self) -> Match_Result:
        """Match_Result: from last optimizer run if available, else rebuilt from current geo."""
        stored = self.case.match_result_lower
        if stored is not None:
            return stored
        if self._result_lower is None:
            self._result_lower = Match_Result(self.geo.lower, self.case.targets_lower,
                                              curv=self.geo.curvature.lower.y)
        return self._result_lower

    @property
    def case (self) -> Case_Match_Target:
        return self.app_model.case

    @property
    def is_CST_fit (self) -> bool:
        """True if the current match result is a CST fit, else False."""
        return self.geo.isCST


    def _init_layout (self):

        l = QGridLayout()
        r,c = 0, 0 
        Label  (l,r+1,c,   get="Upper Side")
        Label  (l,r+2,c,   get="Lower Side")
        l.setColumnMinimumWidth (c,80)

        c = 1
        Label  (l,r,c, colSpan=3, get="# Ctrl P")
        FieldI (l,r+1,c, width=40, get=lambda: self.result_upper.ncp,
                style=lambda: self.result_upper.style_ncp)
        FieldI (l,r+2,c, width=40, get=lambda: self.result_lower.ncp,
                style=lambda: self.result_lower.style_ncp)
        l.setColumnMinimumWidth (c+1,20)

        c += 2
        Label  (l,r,c, get="Δ RMS", width=70, colSpan=2)
        FieldF (l,r+1,c, width=60, dec=4, unit="%", get=lambda: self.result_upper.rms,
                style=lambda: self.result_upper.style_deviation)
        FieldF (l,r+2,c, width=60, dec=4, unit="%", get=lambda: self.result_lower.rms,
                style=lambda: self.result_lower.style_deviation)
        l.setColumnMinimumWidth (c+1,20)

        c += 2
        Label  (l,r,c, get="Δ Max", width=50)
        FieldF (l,r+1,c, width=50, dec=3, unit="%", get=lambda: self.result_upper.max_dy,
                style=lambda: self.result_upper.style_max_dy)
        FieldF (l,r+2,c, width=50, dec=3, unit="%", get=lambda: self.result_lower.max_dy,
                style=lambda: self.result_lower.style_max_dy)
        c += 1
        Label  (l,r,c, get="at", width=40)
        FieldF (l,r+1,c, width=40, dec=0, unit="%", get=lambda: self.result_upper.max_dy_position)
        FieldF (l,r+2,c, width=40, dec=0, unit="%", get=lambda: self.result_lower.max_dy_position)
        l.setColumnMinimumWidth (c+1,20)

        c += 2
        Label  (l,r,c, colSpan=2, get="LE curv")
        FieldF (l,r+1,c, get=lambda: self.result_upper.le_curvature, width=40, dec=0,
                style=lambda: self.result_upper.style_curv_le)
        FieldF (l,r+2,c, get=lambda: self.result_lower.le_curvature, width=40, dec=0,
                style=lambda: self.result_lower.style_curv_le)
        l.setColumnMinimumWidth (c+1,10)

        c += 2
        Label  (l,r,c, colSpan=2, get="Revers")
        FieldF (l,r+1,c, get=lambda: self.result_upper.nreversals, width=30, dec=0,
                style=lambda: self.result_upper.style_nreversals)
        FieldF (l,r+2,c, get=lambda: self.result_lower.nreversals, width=30, dec=0,
                style=lambda: self.result_lower.style_nreversals)
        l.setColumnMinimumWidth (c+1,10)

        c += 2
        Label  (l,r,c, colSpan=2, get="TE curv")
        FieldF (l,r+1,c, get=lambda: self.result_upper.te_curvature, width=40, dec=1,
                style=lambda: self.result_upper.style_curv_te)
        FieldF (l,r+2,c, get=lambda: self.result_lower.te_curvature, width=40, dec=1,
                style=lambda: self.result_lower.style_curv_te)
        l.setColumnMinimumWidth (c+1,10)

        c += 2
        Label  (l,r,c, colSpan=2, get="Bumps")
        FieldF (l,r+1,c, get=lambda: self.result_upper.bumps, width=40, dec=2,
                style=lambda: self.result_upper.style_bumps)
        FieldF (l,r+2,c, get=lambda: self.result_lower.bumps, width=40, dec=2,
                style=lambda: self.result_lower.style_bumps)
        l.setColumnMinimumWidth (c+1,20)

        r,c = 3,0 
        l.setRowStretch (r,1)
        r += 1
        Label  (l,r,0, colSpan=12, style=style.COMMENT, height=16,
                get=lambda: self.result_upper.name + ": " + self._remark(self.result_upper))
        r += 1
        Label  (l,r,0, colSpan=12, style=style.COMMENT, height=16,
                get=lambda: self.result_lower.name + ": " + self._remark(self.result_lower))
        return l


    def _remark (self, result : Match_Result) -> str: 

        match = "Match" if not self.is_CST_fit else "Fit"

        if result.is_perfect():
            text = f"{match} is perfect"
            if not result.is_ncp_good():
                text += " but more control points were needed."
            else:
                text += "!"
        elif result.is_good_enough():
            text = f"{match} is good and curvature is smooth."
        else:
            text = f"{match} is not too good."
            if not self.is_CST_fit:
                text += " Maybe tweak LE or TE curvature or Reversals"
        return text



    @override
    def refresh(self, reinit_layout=False):
        """Override to clear cached results on refresh."""
        self._result_upper = None
        self._result_lower = None
        return super().refresh(reinit_layout)





class Panel_Match_Result_Small (Panel_Match_Result):
    """ Match fit info like RMS deviation, curvature at LE and TE, etc - small version"""

    _main_margins = Panel_Airfoil_Abstract.MAIN_MARGINS_MINI

    def _init_layout (self):

        l = QGridLayout()
        r = 0

        Label  (l, r, 0, get="Result Upper Side", width=100)
        FieldI (l, r, 1, width=40, get=lambda: self.result_upper.ncp,
                style=lambda: self.result_upper.style_ncp)
        FieldF (l, r, 3, width=60, dec=4, unit="%", get=lambda: self.result_upper.rms,
                style=lambda: self.result_upper.style_deviation)
        Label  (l, r, 5, style=style.COMMENT, get=lambda: self._remark(self.result_upper))

        r += 1
        Label  (l, r, 0, get="Result Lower Side", width=100)
        FieldI (l, r, 1, width=40, get=lambda: self.result_lower.ncp,
                style=lambda: self.result_lower.style_ncp)
        FieldF (l, r, 3, width=60, dec=4, unit="%", get=lambda: self.result_lower.rms,
                style=lambda: self.result_lower.style_deviation)
        Label  (l, r, 5, style=style.COMMENT, get=lambda: self._remark(self.result_lower))

        l.setColumnMinimumWidth (2, 20)
        l.setColumnMinimumWidth (4, 20)
        l.setColumnStretch (5, 1)
        return l



class Panel_Match_Curve (Panel_Airfoil_Abstract):
    """ Match Curve functions  """

    name = 'Match Targets'

    _small = False

    @override
    def title_text(self):
        if self.geo.isCurve:
            return self.geo.CURVE_NAME + " " + self.name 
        else:
             return super().title_text()

    @override
    @property
    def _isDisabled (self) -> bool:
        return not self.is_mode_match
    
    @override
    def _on_widget_changed (self, widget):
        """ user changed data in widget"""

        # reset results and refresh match result panel
        self.app_model.notify_match_target_changed()


    @property
    def case (self) -> Case_Match_Target:
        return self.app_model.case

    @property
    def geo (self) -> Geometry_Curve:
        return super().geo
    
    @property
    def upper (self) -> Side_Airfoil_Bezier | Side_Airfoil_BSpline:
        return self.geo.upper

    @property
    def lower (self) -> Side_Airfoil_Bezier | Side_Airfoil_BSpline:
        return self.geo.lower
    
    @property
    def target_airfoil (self) -> Airfoil:
        return self.app_model.airfoil_target
    
    @property
    def targets_upper (self) -> Match_Targets:
        return self.case.targets_upper
    
    @property
    def targets_lower (self) -> Match_Targets:
        return self.case.targets_lower

    @property
    def target_curv_le (self) -> float:
        return self.target_airfoil.geo.curvature.at_le


    @override
    def _add_to_header_layout(self, l_head: QHBoxLayout):
        """ add Widgets to header layout"""

        l_head.addStretch(1)

        _tip = "Select optimizer used for matching on both upper and lower sides."
        # Label  (l_head, get="Optimizer", hide=self._small)
        ComboBox (l_head, colSpan=3, width=70,
                get=lambda: self.optimizer, set=self.set_optimizer,
                options=["Simplex", "PSO"],
                hide=lambda: self._small,  toolTip=_tip)
        ToolButton (l_head, icon=Icon.SETTINGS,
                set=self._edit_pso_options,
                hide=lambda: self._small or self.optimizer != "PSO",
                toolTip="Edit PSO options for development tuning")


    def _init_layout (self):

        l = QGridLayout()

        r,c = 0, 0 
        Label  (l,r+1,c,   get="Upper Side")
        Label  (l,r+2,c,   get="Lower Side")
        l.setColumnMinimumWidth (c,80)

        c += 1
        Label  (l,r,c, colSpan=3, get="# Ctrl Points", hide=self._small)
        c +=1
        _tip = "Auto will find the optimal minimum number of control points for a good match"
        CheckBox (l,r+1,c, text="Auto", get=lambda: self.targets_upper.ncp_auto,
                set=lambda b: self.set_ncp_auto(self.upper, self.targets_upper, b),
                toolTip=_tip)
        CheckBox (l,r+2,c, text="Auto", get=lambda: self.targets_lower.ncp_auto,
                set=lambda b: self.set_ncp_auto(self.lower, self.targets_lower, b),
                toolTip=_tip)
        c += 1
        _tip = "Number of control points, the matching curve will have.\n"+ \
               "A higher number may allow a better fit, but could cause undesired bumps. "
        FieldI (l,r+1,c, width=40, step=1, lim =lambda: self.upper.NCP_BOUNDS,
                get=lambda: self.targets_upper.ncp, 
                set=lambda n: self.set_ncp(self.upper, self.targets_upper, n),
                hide=lambda: self.targets_upper.ncp_auto,
                toolTip=_tip)
        FieldI (l,r+2,c, width=40, step=1, lim =lambda: self.lower.NCP_BOUNDS,
                get=lambda: self.targets_lower.ncp, 
                set=lambda n: self.set_ncp(self.lower, self.targets_lower, n),
                hide=lambda: self.targets_lower.ncp_auto,
                toolTip=_tip)
        l.setColumnMinimumWidth (c+1,10)

        c += 2
        _tip = "Curvature at leading edge which is essential for a good fit.\n" + \
               "Have a look at the curvature comb of the airfoil at leading edge,\n" + \
               "if the match doesn't find a good result."
        Label  (l,r,c, colSpan=3, get="LE curv", hide=self._small)
        FieldF (l,r+1,c, rowSpan=2, width=45, dec=0, step=1, lim =(50,800),
                get=lambda: self.le_curv, set=self.set_le_curv, toolTip=_tip)
        l.setColumnMinimumWidth (c+1,10)

        c += 2
        Label  (l,r,c, colSpan=3, get="Revers", hide=self._small)
        _tip = "Maximum number of curvature reversals allowed for the matched airfoil.\n" + \
               "A normal airfoil has 0 reversals.\n" + \
               "A reflexed airfoil has 1 reversal on the upper side,\n" + \
               "an airfoil with rear loading has 1 reversal on the lower side."
        FieldI (l,r+1,c, width=40, step=1, lim =(0,2),
                get=lambda: self.targets_upper.max_nreversals, 
                set=lambda n: self.targets_upper.set_max_nreversals(n), toolTip=_tip)
        FieldI (l,r+2,c, width=40, step=1, lim =(0,2),
                get=lambda: self.targets_lower.max_nreversals, 
                set=lambda n: self.targets_lower.set_max_nreversals(n), toolTip=_tip)
        l.setColumnMinimumWidth (c+1,10)

        c += 2
        _tip = "Maximum absolute curvature at TE allowed for the matched side.\n" + \
               "A higher value may allow a better fit, \nbut could cause an undesired artefact at TE."
        Label  (l,r,c, colSpan=3, get="TE curv", hide=self._small)
        FieldF (l,r+1,c, width=45, dec=1, step=0.1, lim =(-9,9),
                get=lambda: self.targets_upper.max_te_curvature, 
                set=lambda c: self.targets_upper.set_max_te_curvature(c), toolTip=_tip,
                style=lambda: style.HINT if self.targets_upper.max_te_is_proposed else style.NORMAL)
        FieldF (l,r+2,c, width=45, dec=1, step=0.1, lim =(-9,9),
                get=lambda: self.targets_lower.max_te_curvature, 
                set=lambda c: self.targets_lower.set_max_te_curvature(c), toolTip=_tip,
                style=lambda: style.HINT if self.targets_lower.max_te_is_proposed else style.NORMAL)
        l.setColumnMinimumWidth (c+1,20)

        if DEV_MODE:
            c += 2
            _tip = "Leading-edge weighting applied to the RMS deviation during matching.\n" + \
                   "A value of 1.0 applies the same weight at both ends."
            Label (l,r,c, colSpan=3, get="RMS front weight", hide=self._small)
            FieldF (l,r+1,c, width=45, dec=1, step=0.5, lim=(0.1,100.0),
                    get=lambda: self.targets_upper.rms_front_weight,
                    set=lambda w: self.targets_upper.set_rms_front_weight(w), toolTip=_tip)
            FieldF (l,r+2,c, width=45, dec=1, step=0.5, lim=(0.1,100.0),
                    get=lambda: self.targets_lower.rms_front_weight,
                    set=lambda w: self.targets_lower.set_rms_front_weight(w), toolTip=_tip)
            l.setColumnMinimumWidth (c+1,20)

        c += 2
        _tip = "Run the matching optimizer to find\nthe best fitting curve to the target side."
        Button (l,r+1,c  , text="Match", width=80, button_style = button_style.PRIMARY,
                        set=lambda: self._match (self.upper.type), toolTip=_tip)
        Button (l,r+2,c  , text="Match", width=80, button_style = button_style.PRIMARY,
                        set=lambda: self._match (self.lower.type), toolTip=_tip)

        r,c = 3,0 
        _tip = "When checked, the matched airfoil is not required to have its maximum \n" + \
               "curvature exactly at the LE — mirroring the target airfoil's behavior."
        CheckBox (l,r,c+5, text="Allow max curvature not at LE", height=16, colSpan=7,
                  get=lambda: self.le_curv_not_monoton, set=self.set_le_curv_not_monoton,
                  style=style.HINT,
                  toolTip=_tip, hide=lambda: self._small or self.target_airfoil.geo.curvature.max_is_at_le)
        r += 1
        l.setRowStretch (r,2)
        r += 1
        c = 0
        Label  (l,r,c, get=self._message_text, colSpan=14, height=(None, None), hide=self._small, style=style.COMMENT)
    
        return l


    def _match (self, side_type : Line.Type): 
        """ run match (dialog) """ 

        matcher = self.app_model.run_match (side_type)    # run match - will update airfoil and targets with results

        if matcher:
            diag = Matcher_Run_Info (self, matcher, parentPos=(0.7, 0.0), dialogPos=(0,1))
            diag.show()


    def set_ncp_auto (self, aSide : Side_Airfoil_Bezier | Side_Airfoil_BSpline, targets : Match_Targets, auto: bool):
        """ set ncp auto mode of a side and update targets with new auto mode"""
        targets.set_ncp_auto(auto)
        if not auto:
            # set ncp to current value of geo 
            targets.set_ncp (aSide.curve.ncp)

            # will create new design with new ncp and update airfoil 
            self.app_model.notify_match_target_changed (aSide)


    def set_ncp (self, aSide : Side_Airfoil_Bezier | Side_Airfoil_BSpline, targets : Match_Targets, ncp: int):
        """ set ncp of a side and update targets with new ncp"""                

        targets.set_ncp (ncp)

        # will create new design with new ncp and update airfoil 
        self.app_model.notify_match_target_changed (aSide)


    @property
    def le_curv (self) -> float:
        upper_curv =self.targets_upper.le_curvature
        return upper_curv


    def set_le_curv (self, le_curv: float):

        self.targets_upper.set_le_curvature (le_curv)
        self.targets_lower.set_le_curvature (le_curv)

    @property
    def le_curv_not_monoton (self) -> bool:
        """ returns True if curvature at LE is not monotonous (max not at LE)"""

        return not (self.targets_upper.le_monoton and self.targets_lower.le_monoton)

    def set_le_curv_not_monoton (self, monoton: bool):
        """ set curvature at LE to be not monotonous (max not at LE)"""

        self.targets_upper.set_le_monoton(not monoton)
        self.targets_lower.set_le_monoton(not monoton)


    @property
    def optimizer (self) -> str:
        """ shared optimizer shown in UI; uses upper-side value as source """
        return "PSO" if self.targets_upper.use_pso else "Simplex"


    def set_optimizer (self, optimizer: str):
        """ set optimizer for both sides """
        self.targets_upper.set_use_pso(optimizer == "PSO")
        self.targets_lower.set_use_pso(optimizer == "PSO")


    def _edit_pso_options (self):
        """Open modal dialog for PSO development options."""

        diag = Match_Pso_Options_Dialog(
            self,
            getter=lambda: self.targets_upper.pso_options,
            parentPos=(0.5, 0.2),
            dialogPos=(0.5, 1.1),
        )
        diag.exec()

        # Keep result panel state in sync after tuning settings.
        self.app_model.notify_match_target_changed()


    def _message_text (self):
        """ user info"""

        text = []
        if self.targets_upper.max_te_is_proposed or self.targets_lower.max_te_is_proposed:
            text.append("- TE curvature is proposed to limit undesired artefacts at TE.")  
        else:
            text.append (f"- Have a look at Curvature (comb) to tweak target values for best results.")

        text = '<br>'.join(text)
        return text



class Panel_Match_Curve_Small (Panel_Match_Curve):
    """ Match Bezier functions - small version """

    _main_margins = Panel_Airfoil_Abstract.MAIN_MARGINS_MINI
    _small = True



class Panel_Fit_CST (Panel_Airfoil_Abstract):
    """ CST fit airfoil  """

    name = 'CST Fit'

    _small = False

    @override
    @property
    def _isDisabled (self) -> bool:
        return not self.is_mode_match
    
    @override
    def _on_widget_changed (self, widget):
        """ user changed data in widget"""

        # reset results and refresh match result panel
        # self.app_model.notify_match_target_changed()


    @property
    def case (self) -> Case_Match_Target:
        return self.app_model.case

    @property
    def geo (self) -> Geometry_Curve:
        return super().geo
    
    @property
    def upper (self) -> Side_Airfoil_Bezier | Side_Airfoil_BSpline:
        return self.geo.upper

    @property
    def lower (self) -> Side_Airfoil_Bezier | Side_Airfoil_BSpline:
        return self.geo.lower
    
    @property
    def target_airfoil (self) -> Airfoil:
        return self.app_model.airfoil_target
    
    @property
    def targets_upper (self) -> Match_Targets:
        return self.case.targets_upper
    
    @property
    def targets_lower (self) -> Match_Targets:
        return self.case.targets_lower


    def _init_layout (self):

        l = QGridLayout()

        r,c = 0, 0 
        Label  (l,r,c+1, colSpan=2, get="# Weights")
        _tip = "Number of weights, the matching curve will have.\n"+ \
               "A higher number may allow a better fit, but could cause undesired bumps. "
        r += 1
        FieldI (l,r,c, width=40, step=1, lim =lambda: self.upper.NCP_BOUNDS,
                lab = "Upper Side",
                get=lambda: self.ncp, set=self.set_ncp,
                toolTip=_tip)
        FieldI (l,r+1,c, width=40, step=1, lim =lambda: self.upper.NCP_BOUNDS,
                lab = "Lower Side",
                get=lambda: self.ncp, set=self.set_ncp,
                toolTip=_tip)
        Button (l,r,c+3, rowSpan=2, text="Tune Fit", width=70, button_style = button_style.PRIMARY,
                        set=self.open_cst_fit_dialog)

        r += 2
        l.setRowStretch (r,2)
        r += 1
        Label  (l,r,c, get=self._message_text, colSpan=14, height=(None, None), hide=self._small, style=style.COMMENT)

        l.setColumnMinimumWidth (0,80)
        l.setColumnMinimumWidth (2,10)
        return l

    @property
    def ncp (self) -> int:
        """ returns ncp of upper side (both sides have same ncp)"""
        return self.targets_upper.ncp

    def set_ncp (self, ncp: int):
        """ set ncp of a side and update targets with new ncp"""                

        self.targets_upper.set_ncp (ncp)
        self.targets_lower.set_ncp (ncp)

        # will create new design with new ncp and update airfoil 
        self.app_model.notify_match_target_changed (refit_for=self.geo)


    def open_cst_fit_dialog (self):
        """Open modal dialog for CST fit options."""

        diag = CST_Fit_Dialog(self, app_model=self.app_model,
                                parentPos=(0.9, 0.0),
                                dialogPos=(0.0, 1.0))

        diag.sig_changed.connect(lambda: self.app_model.notify_match_target_changed(refit_for=self.geo, moving=True))
        diag.sig_final_changed.connect(lambda: self.app_model.notify_match_target_changed(refit_for=self.geo))
        diag.show()


    def _message_text (self):
        """ user info"""

        smoothed          = Geometry_CST.lambda_to_smoothness(self.targets_upper.fit_smooth_lambda) > 0.0
        le_curv             = self.targets_upper.le_curvature
        use_le_curvature    = self.targets_upper.le_mode == LE_Mode.FIXED
        c2_continuity       = self.targets_upper.le_mode == LE_Mode.C2

        text = ""
        if smoothed:
            text += "Smoothed weights, "
        if use_le_curvature:
            text += f"\nLE curvature fixed to {le_curv:.0f} "
        elif c2_continuity:
            text += "\nLE curvature continuity enforced "
        else:
            text += "\nLE curvature free "
        return text



class Panel_Target_Curv (Panel_Airfoil_Abstract):
    """ Curvature values of target airfoil (Match)  """

    name = 'Curvature of Target Airfoil'

    @property
    def target_airfoil (self) -> Airfoil:
        return self.app_model.airfoil_target

    @property
    def shouldBe_visible(self):
        return self.target_airfoil is not None

    @property
    def curv_upper (self) -> Line:
        return self.target_airfoil.geo.curvature.upper

    @property
    def curv_lower (self) -> Line:
        return self.target_airfoil.geo.curvature.lower


    def _init_layout (self):

        self._target_curv_le = None 

        l = QGridLayout()

        r,c = 0, 0 
        Label  (l,r+1,c,   get="Upper Side")
        Label  (l,r+2,c,   get="Lower Side")
        l.setColumnMinimumWidth (c,80)

        c += 1
        Label  (l,r,c, colSpan=3, get="LE curv  Max")
        FieldF (l,r+1,c  , get=lambda: self.curv_upper.y[0],  width=40, dec=0,
                style=lambda: self._style_curv_le(self.curv_upper.y[0], self.curv_lower.y[0]))
        FieldF (l,r+2,c  , get=lambda: self.curv_lower.y[0],  width=40, dec=0,
                style=lambda: self._style_curv_le(self.curv_upper.y[0], self.curv_lower.y[0]))
        
        c += 1
        # Label  (l,r,c, colSpan=1, get="Max")
        FieldF (l,r+1,c  , get=lambda: self.curv_upper.max_xy[1],  width=40, dec=0,
                style=lambda:self._style_max_curv(self.curv_upper.max_xy[1]))
        FieldF (l,r+2,c  , get=lambda: self.curv_lower.max_xy[1],  width=40, dec=0,
                style=lambda: self._style_max_curv(self.curv_lower.max_xy[1]))
        l.setColumnMinimumWidth (c+1,20)

        c += 2
        Label  (l,r,c, colSpan=2, get="Revers")
        FieldF (l,r+1,c, get=lambda: self.curv_upper.nreversals(), width=30, dec=0,
                style=lambda: self._style_nreversals(self.curv_upper))
        FieldF (l,r+2,c, get=lambda: self.curv_lower.nreversals(), width=30, dec=0,
                style=lambda: self._style_nreversals(self.curv_lower))
        l.setColumnMinimumWidth (c+1,20)

        c += 2
        Label  (l,r,c, colSpan=2, get="TE curv")
        FieldF (l,r+1,c, get=lambda: self.curv_upper.y[-1], width=40, dec=1,
                style=lambda: self._style_curv_te(self.curv_upper.y[-1]))
        FieldF (l,r+2,c, get=lambda: self.curv_lower.y[-1], width=40, dec=1,
                style=lambda: self._style_curv_te(self.curv_lower.y[-1]))

        r,c = 3,0 
        l.setRowStretch (r,2)
        r += 1
        Label  (l,r,0, get=self._message, colSpan=7, height=(None, None), style=style.COMMENT)

        return l


    def _style_curv_le (self, curv_le_upper : float, curv_le_lower : float):
        """ returns style.WARNING if curvature at LE differs too much"""
        return style.WARNING if abs(curv_le_upper - curv_le_lower) > 0.5 else style.NORMAL

    def _style_max_curv (self, max_curv: float):
        """ returns style.WARNING if max_curv is not equal curv_le"""

        target_airfoil_curv_le = self.target_airfoil.geo.curvature.at_le

        return style.WARNING if not np.isclose(max_curv, target_airfoil_curv_le) else style.NORMAL

    def _style_nreversals (self, curv : Line):
        """ returns style.WARNING if nreversals > 1"""   

        reversals = curv.reversals()
        if len(reversals) == 0:
            return style.NORMAL
        else: 
            if reversals[-1] > 0.95:
                return style.WARNING
            elif len(reversals) > 1:
                return style.WARNING
            else:
                return style.NORMAL

    def _style_curv_te (self, curv_te: float):
        """ returns style.WARNING if curvature at TE is quite high"""
        return style.WARNING if abs(curv_te) > 5 else style.NORMAL


    def _message (self) -> str: 
        """ user warnings"""
        text = []

        target_airfoil_curv_le = self.target_airfoil.geo.curvature.at_le

        for curv in [self.curv_upper, self.curv_lower]:

            if not np.isclose(curv.max_xy[1], target_airfoil_curv_le):
                text.append(f"- {curv.name}: Max curvature is not at LE. ")

            nreversals = curv.nreversals()
            if nreversals > 1 and nreversals <= 3:
                text.append(f"- {curv.name}: Curvature has bumps.")
            elif nreversals > 3:
                text.append(f"- {curv.name}: Curvature has many bumps!")
            elif nreversals == 1 and curv.reversals()[-1] > 0.95:
                text.append(f"- {curv.name}: Reversal is very close to LE. Artefact?")

            if abs(curv.y[-1]) > 5:
                text.append(f"- {curv.name}: Curvature at TE is quite high.")     

        if len(text) < 2:
            t = f"Target repaneled to {self.target_airfoil.nPanels} panels"
            if "_norm" in self.target_airfoil.name:
                t += "and normalized"
            t += " for matching."
            text.insert(0, t)

        text = '<br>'.join(text[:3])
        return text 


class Panel_Fit_CST_Small (Panel_Fit_CST):
    """ CST fit airfoil  """

    _small = True
    _main_margins = Panel_Airfoil_Abstract.MAIN_MARGINS_MINI

    def _init_layout (self):

        l = QGridLayout()

        r,c = 0, 0 
        _tip = "Number of weights, the matching curve will have.\n"+ \
               "A higher number may allow a better fit, but could cause undesired bumps. "
        FieldI (l,r,c, width=40, step=1, lim =lambda: self.upper.NCP_BOUNDS,
                lab = "Weights Upper",
                get=lambda: self.ncp, set=self.set_ncp,
                toolTip=_tip)
        FieldI (l,r+1,c, width=40, step=1, lim =lambda: self.upper.NCP_BOUNDS,
                lab = "Weights Lower",
                get=lambda: self.ncp, set=self.set_ncp,
                toolTip=_tip)
        Button (l,r,c+3, rowSpan=2, text="Tune Fit", width=70, button_style = button_style.PRIMARY,
                        set=self.open_cst_fit_dialog)

        r += 2
        l.setRowStretch (r,2)

        l.setColumnMinimumWidth (0,80)
        l.setColumnMinimumWidth (2,10)
        return l
