#!/usr/bin/env pythonbutton_color
# -*- coding: utf-8 -*-

"""  

Handle Airfoil UI operations like Open and Select

"""

import os
import fnmatch        
import re
from pathlib                    import Path
from html                       import escape

from typing                     import override, Callable    

from PyQt6.QtCore               import QMargins, QTimer
from PyQt6.QtWidgets            import QHBoxLayout
from PyQt6.QtWidgets            import QFileDialog, QWidget, QMenu, QToolButton

from ..base.widgets             import * 
from ..base.panels              import MessageBox
from ..base.app_utils           import Recent_Files

from ..model.airfoil            import Airfoil, Airfoil_Bezier, Airfoil_BSpline, Airfoil_CST
from ..model.airfoil            import GEO_BASIC
from ..model.airfoil_examples   import Example


import logging
logger = logging.getLogger(__name__)
# logger.setLevel(logging.WARNING)

MODE_BUTTON_WIDTH = 100
MODE_SECONDARY_BUTTON_WIDTH = 80

# ------ colors of modes ----------------------------------


class mode_color:
    """ colors as kwargs for the different modes """

    MODIFY        = {'color': 'deeppink',          'alpha' : 0.2 }
    OPTIMIZE      = {'color': 'mediumspringgreen', 'alpha' : 0.2 }   


# ----- common methods -----------


def create_airfoil_from_path (parent, pathFilename : str | None,
                              workingDir : str | None = None, 
                              example_if_none=False, 
                              message_delayed=False) -> Airfoil:
    """
    Create and return a new airfoil based on pathFilename.
        Return None if the Airfoil couldn't be loaded 
        or 'Example' airfoil if example_if_none == True  
    """

    airfoil_loaded = False
    airfoil        = None
    msg            = None

    if pathFilename:
        try: 
            airfoil = Airfoil.onFileType(pathFilename, workingDir=workingDir, geometry=GEO_BASIC)
            airfoil.load()
            airfoil_loaded = airfoil.isLoaded
            if not airfoil_loaded:
                msg = f"Airfoil <b>{os.path.basename(pathFilename)}</b> couldn't be loaded."
        except Exception as e:
            msg = f"Airfoil <b>{os.path.basename(pathFilename)}</b> couldn't be loaded: <br>{str(e)}"

    if not airfoil_loaded:

        airfoil = Example() if example_if_none else None

        if pathFilename: 
            
            logger.error (msg)
            using_example = "<br>Using example airfoil." if example_if_none else ""

            if message_delayed:
                QTimer.singleShot (100, lambda: MessageBox.error   (parent,'Load Airfoil', f"{msg}{using_example}", min_height= 60))
            else:
                MessageBox.error   (parent,'Load Airfoil', f"{msg}{using_example}", min_height= 60)

    return airfoil  



def get_airfoil_fileNames_sameDir (airfoil_or_dir : Airfoil | str | None) -> list[str]: 
    """ 
    Returns list of airfoil file names in the same directory as airfoil
        airfoil can be either an Airfoil or a subdirectory
    Returns all .dat, .bez, .bsp, .cst and .hicks files 
    """

    if airfoil_or_dir is None: return []

    if isinstance(airfoil_or_dir, Airfoil):
        airfoil : Airfoil = airfoil_or_dir
        if airfoil.pathFileName_abs is not None: 
            airfoil_dir = os.path.dirname(airfoil.pathFileName_abs) 
        else:
            airfoil_dir = None 
    else: 
        airfoil_dir = airfoil_or_dir

    if not airfoil_dir: airfoil_dir = '.'

    if os.path.isdir (airfoil_dir):
        dat_files = fnmatch.filter(os.listdir(airfoil_dir), '*.dat')
        bez_files = fnmatch.filter(os.listdir(airfoil_dir), '*.bez')
        bsp_files = fnmatch.filter(os.listdir(airfoil_dir), '*.bsp')
        cst_files = fnmatch.filter(os.listdir(airfoil_dir), '*.cst')
        hh_files  = fnmatch.filter(os.listdir(airfoil_dir), '*.hicks')
        airfoil_files = dat_files + bez_files + bsp_files + cst_files + hh_files
        return sorted (airfoil_files, key=_natural_sort_key)
    else:
        return []


def _natural_sort_key (file_name: str) -> list[str | int]:
    """Sort filename digit groups numerically, as in Windows Explorer."""
    return [int(part) if part.isdigit() else part.casefold()
            for part in re.split (r'(\d+)', file_name)]


def get_next_airfoil_in_dir (anAirfoil : Airfoil, example_if_none=False) -> Airfoil: 
    """ 
    Returns next airfoil following anAirfoil in the same directory 
        - or the last airfoil in the directory if anAirfoil was already the last one
        - Example.dat if there are no more airfoil files in the directory 
    """

    airfoil_files = get_airfoil_fileNames_sameDir (anAirfoil)
    next_airfoil  = None 

    # get index 
    try: 
        iair = airfoil_files.index(anAirfoil.fileName)
    except: 
        iair = None

    # get next 
    if iair is not None and len(airfoil_files) > 1: 
        if iair == (len (airfoil_files) - 1):
            next_file = airfoil_files [iair - 1] 
        else:
            next_file = airfoil_files [iair + 1]
    elif iair is not None and len(airfoil_files) == 1: 
        next_file = None
    elif iair is None and len(airfoil_files) > 1:               # find next which is greater than current
        next_file = None
        for air_file in airfoil_files:
            if air_file.lower() > anAirfoil.fileName.lower():
                next_file = air_file
                break
        if next_file is None:   
            next_file = airfoil_files [-1]                      # take last if none greater found
    else: 
        next_file = airfoil_files [0] if airfoil_files else None 

    if next_file: 
        try: 
            next_airfoil = Airfoil.onFileType(next_file, workingDir = anAirfoil.pathName_abs, geometry=GEO_BASIC)
            next_airfoil.load()
        except:
            next_airfoil = None 

    if next_airfoil is None and example_if_none:
        next_airfoil = Example()
 
    return next_airfoil




# ----- widgets -----------


class Airfoil_Select_Open_Widget (Widget, QWidget):
    """ 
    Compound widget to either select or open new airfoil 
        - ComboBox (optional with spin) with files in same directory
        - optional Open button beside or below the combo box
        - openBelow keeps the text button visible, with or without files
        - optional Delete button to delete current   

    When user successfully selected an airfoil file, 'set' is called with 
    the new <Airfoil> as argument 

    When user deleted, 'set' is called with None 
    """

    _width  = (120, None)

    def __init__(self, *args,
                 get = None,                                # get current / initial airfoil 
                 set : callable= None,                      # callback: will set new airfoil
                 set_open : Callable | None = None,         # alternate callback when opened via button 
                 addEmpty = False,                          # add empty entry to file list 
                 withOpen = True,                           # include open button 
                 openBelow = False,                         # show text Open button below the combo box
                 textOpen = "Open",                         # text for Open button 
                 widthOpen = 100,                           # width of open text button 
                 initialDir : Airfoil | str | None = None,  # either an airfoil or a pathString 
                 dialog_parent : QWidget | None = None,     # alternate, explicit parent for QFileDialog if self is transient
                 recent_files : Recent_Files | None = None, # optional history shown in a split Open menu - recording is up to the callbacks
                 **kwargs):
        if openBelow:
            self._height = (None, None)
        super().__init__(*args, get=get, set=set, **kwargs)

        self._set_open      = set_open if callable(set_open) else None
        self._recent_files  = recent_files
        self._open_below    = openBelow
        self._dialog_parent = dialog_parent

        self._combo_widget  = None 
        self._button_widget = None 
        self._icon_widget   = None 
        self._recent_menu : QMenu | None = None

        self._no_files_here = None
        self._addEmpty      = addEmpty is True 

        if isinstance (initialDir, Airfoil):
            airfoil : Airfoil = initialDir
            self._initial_dir = airfoil.pathName_abs
        else:
            self._initial_dir = initialDir

        # get initial properties  (cur airfoil) 
        self._get_properties ()

        # build local layout with the guest widgets

        l = QVBoxLayout(self) if openBelow else QHBoxLayout(self)
        l.setContentsMargins (QMargins(0, 0, 0, 0))
        self._combo_widget = ComboBox      (l, get=self.airfoil_fileName, 
                                            set=self.set_airfoil_by_fileName, 
                                            options=self.airfoil_fileNames_sameDir,
                                            hide=self.no_files_here, 
                                            toolTip=None,               # is set separately 
                                            signal=False)
        if withOpen:

            # either text button if nothing is there
            self._button_widget = (Button if recent_files is None else ToolButton) (
                                                l, text=textOpen, set=self._open_airfoil,
                                                signal=False, width = widthOpen,
                                                align=Qt.AlignmentFlag.AlignLeft if openBelow else None,
                                                hide=lambda: not self._open_below and not self.no_files_here() )
            # ... or icon button together with combo box 
            if not openBelow:
                self._icon_widget = ToolButton (l, icon=Icon.OPEN, set=self._open_airfoil, signal=False,
                                                hide=self.no_files_here,
                                                toolTip="Select an airfoil in a different directory")
            if recent_files is not None:
                if isinstance(self._button_widget, ToolButton):
                    self._button_widget.setAutoRaise(False)
                    self._set_recent_menu(self._button_widget)
                if self._icon_widget is not None:
                    self._icon_widget.setFixedWidth(38)
                    self._set_recent_menu(self._icon_widget)
            if not openBelow:
                l.insertStretch (-1)

        l.setContentsMargins (QMargins(0, 0, 0, 0))

        if openBelow:
            l.setSpacing(4)
        elif self.no_files_here():                              # show only open button
            l.setSpacing (0)
        else:                                                   # combobox with open 
            l.setSpacing (1)
            l.setStretch (0,2)
            l.setStretch (2,0)

        self.setLayout (l)

        # normal widget handling 

        self._layout_add ()                                     # put into layout - so it gets parent early

        self._get_properties ()
        self._set_Qwidget_static ()
        self._set_Qwidget ()
        self._set_comboBox_tooltip ()


    def _set_recent_menu(self, button: ToolButton):
        """Attach the shared recent-files menu as a split-button menu."""

        if self._recent_menu is None:
            self._recent_menu = QMenu(self)
            self._recent_menu.setToolTipsVisible(True)
            self._recent_menu.aboutToShow.connect(self._fill_recent_menu)

        button.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        button.setMenu(self._recent_menu)
        button.setToolTip("Open an airfoil; use the arrow for recent airfoils")


    @override
    def refresh (self, disable=None):

        self._no_files_here = None                              # reset cached value 
        super().refresh(disable) 

        if self._combo_widget is not None:
            self._combo_widget.refresh (disable) 
            self._set_comboBox_tooltip ()
        if self._button_widget is not None:
            self._button_widget.refresh (disable) 
        if self._icon_widget is not None:
            self._icon_widget.refresh (disable) 

        l = self.layout()
        if self._open_below:
            l.setSpacing(4)
        elif self.no_files_here():                              # show only open button
            l.setSpacing (0)
            l.setStretch (0,0)
            l.setStretch (2,2)
        else:                                                   # combobox with open 
            l.setSpacing (1)
            l.setStretch (0,2)
            l.setStretch (2,0)


    def _open_airfoil (self):
        """ open a new airfoil and load it"""

        directory  = None
        extensions = f"*{Airfoil.Extension} *{Airfoil_Bezier.Extension} *{Airfoil_BSpline.Extension} *{Airfoil_CST.Extension}"
        filters    = f"Airfoil files ({extensions});;All files (*.*)"

        if isinstance (self.airfoil, Airfoil):
            directory = self.airfoil.pathName_abs
        if directory is None:
            directory = self._initial_dir
        if directory is None:
            directory = Airfoil_Select_Open_Widget._last_dir
        
        # Validate directory, ensure caption - QFileDialog tends to crash with native WIndows Dialog
        if not (directory and Path(directory).is_dir()):
            directory = ""

        # get parent for dialog
        if self._dialog_parent is None:
            parent = self
        else:
            parent = self._dialog_parent            # QFileDialog parent if self is transient (would crash)

        newPathFilename, _ = QFileDialog.getOpenFileName(parent, filter=filters, 
                                                         directory=directory,
                                                         caption="Select Airfoil File to Open")

        if newPathFilename:                         # user pressed open
            self._load_open_airfoil(newPathFilename)

            # set last dir for next time
            Airfoil_Select_Open_Widget._last_dir = str(Path(newPathFilename).parent)


    def _load_open_airfoil(self, filename: str | Path):
        """ load airfoil from filename and hand it to the 'set_open' or 'set' callback """

        airfoil = create_airfoil_from_path(self._dialog_parent or self, str(filename))
        if airfoil is not None:
            if self._set_open is not None:
                self._set_open(airfoil)
            else:
                self.set_airfoil(airfoil)


    def _fill_recent_menu(self):

        self._recent_menu.clear()
        paths = self._recent_files.paths
        if self.airfoil is not None and not self.airfoil.isExample:
            current_path = Path(self.airfoil.pathFileName_abs).resolve()
            paths = [path for path in paths if path != current_path]
        if not paths:
            self._recent_menu.addAction("No other recent airfoils").setEnabled(False)
            return
        for path in paths:
            label = path.name.replace("&", "&&")
            action = self._recent_menu.addAction(label)
            action.setToolTip(str(path))
            action.triggered.connect(lambda _checked=False, path=path: self._open_recent(path))


    def _open_recent(self, path: Path):

        if not path.is_file():
            logger.warning("Recent airfoil no longer exists: %s", path)
            self._recent_files.remove(path)
            MessageBox.error(self._dialog_parent or self, "Open Recent Airfoil",
                             f"File not found:<br>{escape(str(path))}<br><br>"
                             "The entry has been removed from recent files.")
            return
        self._load_open_airfoil(path)
        Airfoil_Select_Open_Widget._last_dir = str(path.parent)


    def no_files_here (self) -> bool:
        """ True if no files to select in combo """

        no = False

        if self._no_files_here is None: 
            n = len (self.airfoil_fileNames_sameDir())

            if n == 0:
                no = True
            elif n== 1:
                # there can be a blank or example entry as the first item 
                fileName_first = self.airfoil_fileNames_sameDir()[0]
                if fileName_first.lower().startswith("example"):
                    no = True
                else:
                    no =  fileName_first == ""
            self._no_files_here = no 
        return self._no_files_here


    @property
    def airfoil (self) -> Airfoil:
        return self._val
    def set_airfoil (self, anAirfoil : Airfoil):

        self._no_files_here = None                              # reset cached value 
        if isinstance(anAirfoil, Airfoil):                      # new initial for searches
            self._initial_dir = anAirfoil.pathFileName_abs

        self._set_value (anAirfoil)

        # refresh the sub widgets -> hide / show 
        w : Widget
        for w in self.findChildren (Widget):
            w.refresh()

        self._set_comboBox_tooltip()


    def airfoil_fileName (self) -> str | None:
        return self.airfoil.fileName if self.airfoil is not None else None


    def set_airfoil_by_fileName (self, newFileName): 
        """ set new current airfoil bei filename""" 

        # Empty selected - set airfoil to None
        if not newFileName:
            self.set_airfoil (None)
            return 

        # is fileName in directory ?

        fileNames = get_airfoil_fileNames_sameDir (self.airfoil if self.airfoil else self._initial_dir)

        if newFileName in fileNames: 

            # create and set new airfoil

            workingDir = self.airfoil.pathName_abs if self.airfoil else self._initial_dir

            new_airfoil = create_airfoil_from_path (self, newFileName, workingDir=workingDir)
 
            if new_airfoil:
                self.set_airfoil (new_airfoil)
        

    def airfoil_fileNames_sameDir (self): 
        """ list of airfoil filenames in the same dir as current airfoil"""


        fileNames = get_airfoil_fileNames_sameDir (self.airfoil if self.airfoil else self._initial_dir)

        if self._addEmpty: 
            fileNames.insert (0,"")  
        return fileNames


    def _set_comboBox_tooltip (self):
        """ set tooltip for comboBox - normally pathFileName of airfoil"""

        if self._combo_widget:

            toolTip = self.airfoil.info_as_html if self.airfoil else self._toolTip 

            self._combo_widget.setToolTip (toolTip)  
