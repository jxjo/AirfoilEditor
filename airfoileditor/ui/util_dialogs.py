#!/usr/bin/env python
# -*- coding: utf-8 -*-

"""  

Samller Utility dialogs not depending on app model   

"""

from pathlib                            import Path

from PyQt6.QtWidgets                    import QLayout
from PyQt6.QtWidgets                    import QFileDialog

from ..base.widgets                     import * 
from ..base.panels                      import Dialog_Modeless, Dialog_Modal, MessageBox
from ..base.common_utils                import validated_filename

from ..model.airfoil                    import Airfoil, Flap_Definition
from ..model.polar_set                  import *

import logging
logger = logging.getLogger(__name__)
# logger.setLevel(logging.DEBUG)


class Airfoil_Save_Dialog (Dialog_Modal):
    """ 
    Common airfoil save dialog - optionally
        - set new filename
        - set new airfoil name
        - select directory
        - remove temp files 

    Validates the filename before applying changes or saving, preserving the airfoil extension.

    When user successfully selected an airfoil file, 'set' is called with 
    the new <Airfoil> as argument 
    """

    _width  = (520, None)

    name = "Save Airfoil as..."

    def __init__ (self,*args, remove_designs=False, rename_mode=False, 
                  parentPos=(0.3,0.0), dialogPos=(0.0,1.5),**kwargs):

        self._rename_mode    = rename_mode
        self._remove_designs = remove_designs
        self._filename: str | None = None

        if rename_mode:
            self.name = "Rename Airfoil"

        super().__init__ (*args, parentPos=parentPos, dialogPos=dialogPos, **kwargs)


    @property
    def airfoil (self) -> Airfoil:
        return self.dataObject_copy

    @property 
    def remove_designs (self) -> bool:
        """ remove designs and dir upon finish"""
        return self._remove_designs
    
    def set_remove_designs (self, aBool : bool):
        self._remove_designs = aBool

    @property
    def filename (self) -> str:
        return self.airfoil.fileName if self._filename is None else self._filename

    def set_filename (self, filename: str):
        self._filename = filename

    def _use_filename (self):
        self.airfoil.set_name(Path(self.filename).stem)

    def _use_name (self):
        self.set_filename(self.airfoil.name + self.airfoil.fileName_ext)


    def _init_layout(self) -> QLayout:

        l = QGridLayout()
        r = 0 
        if self._rename_mode:
            text = "Rename airfoil and/or filename."
        else:
            text = "Save airfoil to a new file and/or directory."
        Label  (l,r,0, colSpan=4, get=text,
                       style=style.COMMENT )
        r += 1
        SpaceR (l, r, stretch=0) 
        r += 1
        Field  (l,r,0, lab="Name", obj= self.airfoil, prop=Airfoil.name, width=(150,None),
                       style=self._style_names, signal=True)
        Button (l,r,2, text="Use Filename", set=self._use_filename, width=90,
                       hide=self._names_are_equal, signal=True,
                       toolTip="Use filename as airfoil name")
        r += 1
        Label  (l,r,1, colSpan=4, get=self._messageText, style=style.COMMENT, height=20,
                       hide= lambda: not self._messageText())
        r += 1
        Field  (l,r,0, lab="Filename", get=lambda: self.filename, set=self.set_filename, width=(150,None),
                signal=True)
        Button (l,r,2, text="Use Name", set=self._use_name, width=90,
                       hide=self._names_are_equal, signal=True,
                       toolTip="Use airfoil name as filename")
        r += 1
        SpaceR (l, r, height=10, stretch=0) 
        r += 1
        Field  (l,r,0, lab="Directory", obj=self.airfoil, prop=Airfoil.pathName_abs, width=(150,None),
                       toolTip=lambda: f"{self.airfoil.pathName_abs}",
                       disable=True)
        ToolButton (l,r,2, icon=Icon.OPEN, set=self._open_dir, signal=True,
                    hide = self._rename_mode,
                    toolTip = 'Select directory of airfoil') 
        r += 1
        SpaceR (l, r, height=10, stretch=0) 
        r += 1
        CheckBox (l,r,0, text="Remove all designs and design directory", colSpan=4,
                        get=lambda: self.remove_designs, set=self.set_remove_designs)
        r += 1
        SpaceR (l, r, height=10, stretch=0) 

        l.setColumnStretch (1,5)
        l.setColumnMinimumWidth (0,80)
        l.setColumnMinimumWidth (2,35)

        return l


    def _on_widget_changed (self, *_):
        """ slot for change of widgets"""

        # delayed refresh as pressed button hides itself 
        timer = QTimer()                                
        timer.singleShot(20, self.refresh)     # delayed emit 


    def _names_are_equal (self) -> bool: 
        """ is airfoil name different from filename?"""
        fileName_without = Path(self.filename).stem
        return fileName_without == self.airfoil.name


    def _style_names (self):
        """ returns style.WARNING if names are different"""
        if not self._names_are_equal(): 
            return style.WARNING
        else: 
            return style.NORMAL


    def _messageText (self): 
        """ info / wanrning text"""
        if not self._names_are_equal():
             return "You may want to sync airfoil Name and Filename"


    def _open_dir (self):
        """ open directory and set to airfoil """

        select_dir = self.airfoil.pathName_abs     
        pathName_new = QFileDialog.getExistingDirectory(self, caption="Select directory",
                                                           directory=select_dir)
        if pathName_new:                         # user pressed open
            self.airfoil.set_pathName (pathName_new)



    def accept(self):
        """ Qt overloaded - ok - save airfoil"""

        # set original airfoil with data 
        airfoil : Airfoil = self.dataObject 
        airfoil_copy : Airfoil = self.dataObject_copy

        try:
            filename = validated_filename(self.filename, airfoil.fileName_ext)
        except ValueError as e:
            MessageBox.error(self, self.name, f"Invalid filename.\n\n{e}", min_height=80)
            return

        airfoil_copy.set_fileName(filename)
        airfoil.set_name (airfoil_copy.name)
        airfoil.set_pathFileName (airfoil_copy.pathFileName, noCheck=True)

        airfoil.save ()

        super().accept() 



class Polar_Definition_Dialog (Dialog_Modeless):
    """ Dialog to edit a single polar definition"""

    _width  = 500

    name = "Edit Polar Definition"

    def __init__ (self, *args, 
                  small_mode = False,                                       # with flap etc 
                  polar_type_fixed = False,                                 # change of polar type not allowed 
                  xfoil_fixed = False,                                      # change of xfoil driver not allowed
                  fixed_chord : float = None,                               # fixed chord length in mm
                  is_new : bool = False,                                    # new polar definition, ensure changed
                  allow_transition : bool = True,                           # allow transition definition
                  allow_flap_opt : bool = False,                            # allow flap optimization 
                  close_on_click_outside = True,
                  always_footer = True,
                  **kwargs): 

        self._small_mode        = small_mode
        self._polar_type_fixed  = polar_type_fixed
        self._xfoil_fixed       = xfoil_fixed
        self._fixed_chord       = fixed_chord
        self._allow_transition  = allow_transition
        self._allow_flap_opt    = allow_flap_opt

        # init layout etc 
        super().__init__ (*args, close_on_click_outside=close_on_click_outside, 
                          always_footer=always_footer,
                          **kwargs)

        self._changes = is_new                                              # ensure changed if new polar definition

        if fixed_chord:
            self.setWindowTitle (f"{self.name} at Chord {fixed_chord}mm")

        # strange: with max height, the dialog is getting to large...
        if self._small_mode:
            self.setMaximumHeight (self.sizeHint().height())

    @property
    def polar_def (self) -> Polar_Definition:
        return self._dataObject

    @property
    def flap_def (self) -> Flap_Definition:
        return self.polar_def.flap_def if self.polar_def else None


    @property
    def v (self) -> float:
        """ velocity in m/s if chord is given"""
        if self._fixed_chord and self.polar_def:
            return v_from_re(self.polar_def.re, self._fixed_chord/1000, round_dec=None)
        else:
            return None

    @property
    def drivers (self) -> list[str]:
        """ available polar drivers"""
        if self._xfoil_fixed:
            return [Polar_Definition.POLAR_XFOIL]
        return Polar_Definition.drivers()
    

    @property
    def driver (self) -> str:
        """ current polar driver"""
        if self.polar_def.is_xfoil or self._xfoil_fixed:
            return Polar_Definition.POLAR_XFOIL
        elif self.polar_def.is_neuralfoil:
            return Polar_Definition.POLAR_NEURALFOIL
        else:
            return None

    def set_driver (self, aDriver : str):
        """ set polar driver"""
        if aDriver == Polar_Definition.POLAR_XFOIL or self._xfoil_fixed:
            self.polar_def.set_is_xfoil (True)
            if self.flap_def:
                self.flap_def.set_optimized (False)                         # NeuralFoil only
        elif aDriver == Polar_Definition.POLAR_NEURALFOIL:
            self.polar_def.set_is_neuralfoil (True)
    

    def _init_layout(self) -> QLayout:

        l = QGridLayout()
        r,c = 0,0 

        Label  (l,r,c, get="Polar driver")
        tip = "Select the polar driver (Xfoil or NeuralFoil) for this polar." \
                    if not self._xfoil_fixed else "Only Xfoil supported."
        ComboBox (l,r,c+1,  width=90, options=self.drivers, colSpan=2, 
                        get=lambda: self.driver, set=self.set_driver, 
                        disable=self._xfoil_fixed or len(self.drivers) == 1,
                        toolTip=tip)
        Label  (l,r,c+4, get="Model ", 
                        hide=lambda: not self.polar_def.is_neuralfoil)
        ComboBox (l,r,c+5,  width=80, colSpan=3,  
                        options=Neuralfoil_Evaluator.available_model_sizes(),
                        obj=self.polar_def, prop=Polar_Definition.nf_model_size,
                        hide=lambda:not self.polar_def.is_neuralfoil,
                        toolTip="Select NeuralFoil model size for this polar.")
        r += 1
        SpaceR (l, r, height=10, stretch=0)
        r += 1

        Label  (l,r,c, get="Polar type")
        _tip = "T1: fixed Reynolds number. T2: fixed Re * sqrt(cl)."
        ComboBox (l,r,c+1,  width=70, options=polarType.values(),
                        obj=self.polar_def, prop=Polar_Definition.type,
                disable=lambda: self._polar_type_fixed,
                        toolTip=_tip)
        Label  (l,r,c+2, get="Fix", style=style.COMMENT,
                hide=lambda: not self._polar_type_fixed)
        r += 1
        FieldF (l,r,c, width=70, step=10, lim=(1, 99999), unit="k", dec=0,
                        lab=lambda: "Re number" if self.polar_def.type == polarType.T1 else "Re · √Cl", 
                        obj=self.polar_def, prop=Polar_Definition.re_asK)
        l.setColumnMinimumWidth (c,85)
        c += 2
        ToolButton  (l,r,c, icon=Icon.EDIT, set=self.calc_re,
                        toolTip=self._tooltip_calc_re)
        c += 1
        SpaceC  (l,c, width=10)
        c += 1
        _tip = lambda: "Mach number is always 0.0 for NeuralFoil polars" if self.polar_def.is_neuralfoil else "Mach number for Xfoil polars"
        FieldF (l,r,c, lab="Mach", width=60, step=0.1, lim=(0, 1.0), dec=2,
                        obj=self.polar_def, prop=Polar_Definition.ma,
                        disable=lambda: self.polar_def.is_neuralfoil,
                        toolTip=_tip)   # neuralfoil: ma is always 0.0
        l.setColumnMinimumWidth (c,50)
        c += 2
        SpaceC  (l,c, width=10)
        c += 1
        FieldF (l,r,c, lab="Ncrit", width=60, step=1, lim=(1, 20), dec=1,
                        obj=self.polar_def, prop=Polar_Definition.ncrit)
        l.setColumnMinimumWidth (c,50)
        c += 2
        l.setColumnStretch(c, 1)

        c = 0 
        
        if not self._small_mode:
            r += 1
            FieldF (l,r,c, width=70, unit="m/s", dec=1,
                            lab=lambda: "Velocity", obj=self, prop=Polar_Definition_Dialog.v,
                            disable=True,
                            hide = lambda: self._fixed_chord is None or self.polar_def.type==polarType.T2)
            r += 1 
            SpaceR (l, r, height=15, stretch=0) 

            if self._allow_transition:
                r += 1 
                CheckBox (l,r,c, text="Force transition at ...", colSpan=7,
                                obj=self.polar_def, prop=Polar_Definition.has_xtrip,
                                toolTip="Define a forced laminar-turbulent transition." )
                r += 1
                FieldF  (l,r,c, lab="Upper side", width=60, step=1, lim=(0.0, 100), dec=0, unit='%',
                                obj=self.polar_def, prop=Polar_Definition.xtript,
                                hide=lambda: not self.polar_def.has_xtrip)
                FieldF  (l,r,c+4, lab="Lower", width=60, step=1, lim=(0.0, 100), dec=0, unit='%',
                                obj=self.polar_def, prop=Polar_Definition.xtripb,
                                hide=lambda: not self.polar_def.has_xtrip)
                r += 1 
                SpaceR (l, r, height=5, stretch=0) 

            r += 1 
            CheckBox (l,r,c, text="Enable flap ...", colSpan=7,
                            obj=self.polar_def, prop=Polar_Definition.is_flapped,
                            toolTip="This polar will be calculated with a flap definition.\n" + 
                                     "The flap definition is stored in the polar definition.")

            r += 1 
            FieldF  (l,r,c, lab="Flap angle", width=70, step=0.5, lim=(-20,20), dec=1, unit='°', 
                            obj=lambda: self.flap_def, prop=Flap_Definition.flap_angle,
                            disable=lambda: self.polar_def.is_flap_optimized,
                            hide=lambda: not self.polar_def.is_flapped )

            if self._allow_flap_opt:
                angles = Flap_Definition.OPTIMIZE_ANGLES
                CheckBox (l,r,c+4, colSpan=7,
                                text=f"Optimize flap between {angles[0]}° and {angles[-1]}°",
                                obj=lambda: self.flap_def, prop=Flap_Definition.optimized,
                                hide=lambda: not self.polar_def.is_flapped,
                                disable=lambda: not self.polar_def.is_neuralfoil,
                                toolTip="The polar shows what is possible with a flap: the point of the lowest cd\n" +
                                        "of each flap angle. Several polars are calculated in the background - NeuralFoil only.")
            r += 1
            FieldF  (l,r,c+0, lab="Hinge x", width=70, step=1, lim=(1, 98), dec=1, unit="%",
                            obj=lambda: self.flap_def, prop=Flap_Definition.x_flap,
                            hide=lambda: not self.polar_def.is_flapped)
            FieldF  (l,r,c+4, lab="Hinge y", width=60, step=1, lim=(0, 100), dec=0, unit='%',
                            obj=lambda: self.flap_def, prop=Flap_Definition.y_flap,
                            hide=lambda: not self.polar_def.is_flapped)

            Label  (l,2,7, get=f"Δ {"alpha" if self.polar_def.specVar == var.ALPHA else "cl"}", colSpan=2)
            _tip = "<br>The smaller the value, the smoother the polar, the more time is needed."
            _tip_a = "Step size for polar values of alpha." + _tip
            _tip_c = "Step size for polar values of cl."    + _tip
            FieldF (l,2,8, width=60, step=0.1, lim=(0.1, 1.0), dec=2,
                            obj=self.polar_def, prop=Polar_Definition.valRange_step,
                            hide = lambda: self.polar_def.specVar != var.ALPHA,
                            toolTip=_tip_a)
            FieldF (l,2,8, width=60, step=0.01, lim=(0.01, 0.1), dec=2,
                            obj=self.polar_def, prop=Polar_Definition.valRange_step,
                            hide = lambda: self.polar_def.specVar != var.CL,
                            toolTip=_tip_c)

        r += 1
        SpaceR (l, r, height=5, stretch=1)

        return l


    @override
    @property
    def is_live_update(self):
        """ live update is only active for NeuralFoil polars """

        if self.polar_def.is_xfoil:
            return False
        elif not Polar_Definition.POLAR_NEURALFOIL in Polar_Definition.drivers():
            return False
        else:
            return super().is_live_update


    def calc_re (self):
        """ calc re from velocity and chord length"""

        if self.polar_def.type == polarType.T1:
            dialog = Calc_Reynolds_Dialog (self, self.polar_def.re, fixed_chord=self._fixed_chord,
                                        parentPos=(0.4, 0.4), dialogPos=(0,1.0))
        else:
            dialog = Calc_Re_Sqrt_Cl_Dialog (self, self.polar_def.re, fixed_chord=self._fixed_chord,
                                        parentPos=(0.4, 0.4), dialogPos=(0,1.0))

        dialog.sig_changed.connect (self._set_polar_re)
        dialog.show()   


    def _set_polar_re (self, re : float):
        """ apply calculated Reynolds value returned by helper dialog """

        self.polar_def.set_re (re)

        # refresh and register changes
        self._on_widget_changed(None)


    def _tooltip_calc_re (self):
        if self.polar_def.type == polarType.T1:
            return "Calculate Reynolds number from velocity and chord length"
        else:
            return "Calculate Re·√Cl from wing load and chord length"


    @override
    def done(self , result: int) -> None: 
        """ close or x-Button pressed"""

        # ensure no flap def with flap angle == 0.0 - an optimized flap has no single angle
        if self.flap_def and not self.flap_def.optimized and self.flap_def.flap_angle == 0.0:
            self.polar_def.set_is_flapped (False) 

        # normal close 
        super().done(result)



class Airfoil_Scale_Dialog (Dialog_Modeless):
    """ small dialog to edit scale factor of an (reference) airfoil"""

    _width  = 320
 
    name = "Scale Airfoil"

    @property
    def scale_factor (self) -> float:
        return self.dataObject

    def set_scale_factor (self, aVal):
        self._dataObject = aVal


    def _init_layout(self) -> QLayout:

        l = QGridLayout()
        r,c = 0,0 
        Label  (l,r,c, style=style.COMMENT, height=50, colSpan=3,
                get="Set a scale factor for the selected reference airfoil.<br>" +\
                    "This also scales the Reynolds numbers of its polars,<br>" +\
                    "so airfoils can be compared at their wing section.<br>")
        r += 1
        SpaceR (l, r, height=5, stretch=0)
        r += 1
        FieldF (l,r,c, lab="Scale to", width=60, unit="%", step=5, dec=0, lim=(5,500),
                obj=self, prop=Airfoil_Scale_Dialog.scale_factor)
        r += 1
        SpaceR (l, r, height=5, stretch=0)
        l.setColumnMinimumWidth (0,80)
        l.setColumnStretch (2,2)

        return l



class Calc_Reynolds_Dialog (Dialog_Modeless):
    """ Little dialog to calculate Reynolds from velocity and chord"""

    _width  = 220

    name = "Calculate Re"

    def __init__ (self, *args, 
                  fixed_chord : float = None,           # fixed chord length in mm
                  **kwargs): 

        self._v      = 30.0
        self._chord  = fixed_chord if fixed_chord is not None else 200
        self._chord_fixed = fixed_chord is not None

        super().__init__ (*args, **kwargs)
        
        if self.re is not None:   # we have an initial value for re_asK, so we can calculate v from it
            self.set_v (v_from_re(self.re, self.chord/1000, round_dec=None))              # chord in m
            self.refresh()    # update v field
  
    @property
    def re (self) -> float: 
        """ Reynolds number """
        return self._dataObject

    def _update_re_asK (self):
        """ update re_asK from v and chord"""
        self._dataObject = re_from_v(self.v, self.chord/1000, round_to=None)


    @property
    def v (self) -> float:
        """ velocity in m/s """
        return self._v  
    
    def set_v (self, aVal : float):
        if isinstance(aVal, (int, float)):
            self._v = aVal
            self._update_re_asK()   # update re_asK from v and chord


    @property
    def chord (self) -> float:
        """ chord in mm """
        return self._chord
    def set_chord (self, aVal : float):
        if isinstance(aVal, (int, float)):
            self._chord = aVal
            self._update_re_asK()   # update re_asK from v and chord


    def _init_layout(self) -> QLayout:

        l = QGridLayout()
        r,c = 0,0 
        FieldF  (l,r,c, lab="Chord", width=80, step=10, lim=(10, 9999), dec=0, unit="mm",
                        obj=self, prop=Calc_Reynolds_Dialog.chord,
                        disable=self._chord_fixed)
        r += 1
        FieldF  (l,r,c, lab="Velocity", width=80, unit="m/s", step=1, lim=(1, 360), dec=1,
                        obj=self, prop=Calc_Reynolds_Dialog.v)
        r += 1
        SpaceR  (l, r, stretch=0, height=5) 
        r += 1
        Label   (l,r,c, style=style.COMMENT, colSpan=5, height=50,
                        get=f"ρ={AIR_RHO}, η={AIR_ETA:.2E} <br> at {TEMP_DEFAULT}°C and {ALT_DEFAULT}m")

        l.setColumnMinimumWidth (0,60)
        l.setColumnStretch (2,2)   

        return l




class Calc_Re_Sqrt_Cl_Dialog (Dialog_Modeless):
    """ Little dialog to calculate Re.sqrt(Cl) from wing load and chord"""

    _width  = 220

    name = "Calculate Re·√Cl"

    def __init__ (self, *args,  
                  fixed_chord : float = None,           # fixed chord length in mm
                  **kwargs): 

        self._load   = 40.0                             # wing load in g/dm²
        self._chord  = fixed_chord if fixed_chord is not None else 200
        self._chord_fixed = fixed_chord is not None

        super().__init__ (*args, **kwargs)
        
        if self.re is not None:
            self.set_load (load_from_re_sqrt(self.re, self.chord/1000, round_dec=None)*10)   # chord in m
            self.refresh()   # update widgets with new values


    @property
    def re (self) -> float: 
        """ Reynolds number """
        return self._dataObject
    
    def _update_re_asK (self):
        """ update re_asK from load and chord"""
        self._dataObject = re_sqrt_from_load(self.load/10, self.chord/1000, round_to=None)
     

    @property
    def load (self) -> float:
        """ wing load in g/dm² """
        return self._load   
    def set_load (self, aVal : float):
        if isinstance(aVal, (int, float)):
            self._load = aVal
            self._update_re_asK()


    @property
    def chord (self) -> float:
        """ chord in mm """
        return self._chord
    def set_chord (self, aVal : float):
        if isinstance(aVal, (int, float)):
            self._chord = aVal
            self._update_re_asK()


    def _init_layout(self) -> QLayout:

        l = QGridLayout()
        r,c = 0,0 
        FieldF  (l,r,c, lab="Chord", width=90, step=10, lim=(10, 9999), dec=0, unit="mm",
                        obj=self, prop=Calc_Re_Sqrt_Cl_Dialog.chord,
                        disable=self._chord_fixed)
        r += 1
        FieldF  (l,r,c, lab="Wing load", width=90, unit="g/dm²", step=1, lim=(1, 999), dec=1,
                        obj=self, prop=Calc_Re_Sqrt_Cl_Dialog.load)
        r += 1
        SpaceR  (l, r, stretch=0, height=5) 
        r += 1
        Label   (l,r,c, style=style.COMMENT, colSpan=5, height=50,
                        get=f"ρ={AIR_RHO}, η={AIR_ETA:.2E} <br> at {TEMP_DEFAULT}°C and {ALT_DEFAULT}m")

        l.setColumnMinimumWidth (0,70)
        l.setColumnStretch (2,2)   

        return l
