#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
    Polars of an airfoil 

    A Polar_Definition defines a polars 

        type      like T1 or T2
        re        like 400000
        ma        like 0.0 
        ncrit     like 7.0 
        autoRange
        specVar   like cl or alpha
        valRange  like -2, 12, 0.2

    At runtime an airfoil may have a Polar Set having some Polars

    A Polar consists out of n OpPoints holding the aerodynamic values like cd or cm 


    Object Model  

        Polar_Definition                            - defines a single Polar

        Airfoil
            |-- Polar_Set                           - manage polars of an airfoil
                -- Polar                            - a single polar  
                    |-- OpPoint                     - operating point holding aero values 

"""

import math
import os
from copy                   import copy 
from typing                 import Tuple, override
from enum                   import StrEnum

import numpy as np

from ..base.common_utils    import * 
from ..base.math_util       import * 

from .airfoil               import Airfoil, Flap_Definition
from .geometry              import Geometry
from .geometry_cst          import Geometry_CST
from .polar_dto             import Polar_Data_Set, Polar_File_Meta
from .xo2_driver            import Worker
from .nf_driver             import Neuralfoil_Evaluator, Airfoil_As_CST

import logging
logger = logging.getLogger(__name__)
# logger.setLevel(logging.DEBUG)


#-------------------------------------------------------------------------------
# enums   
#-------------------------------------------------------------------------------

class StrEnum_Extended (StrEnum):
    """ enum extension to get a list of all enum values"""
    @classmethod
    def values (cls):
        return [c.value for c in cls]


class var (StrEnum_Extended):

    @classmethod
    def list_small (cls) -> list['var']:
        """ returns a small list of main polar variables vars"""
        l = list (cls) [:]
        l.remove(var.CDF)
        l.remove(var.XTR)
        l.remove(var.BUBBLE_TOP)
        l.remove(var.BUBBLE_BOT)
        return l


    @override
    @classmethod
    def values (cls) -> list[str]:
        """ returns a list of all enum values as strings"""

        # exclude cdf (friction drag) from list of values
        val_list = super().values()
        val_list.remove("cdf")
        val_list.remove("xtr")
        val_list.remove("bubble_top")
        val_list.remove("bubble_bot")

        return val_list


    """ polar variables """
    ALPHA   = "alpha"               
    CL      = "cl"               
    CD      = "cd"               
    CDP     = "cdp"                                     # pressure drag
    CDF     = "cdf"                                     # friction drag
    GLIDE   = "cl/cd" 
    CM      = "cm"   
    CP_MIN  = "cp_min"
    RE_CALC = "Re"                                      # Reynolds number calculated for Type 2 polars
    SINK    = "sink"                                    # "cl^1.5/cd"              
    XTRT    = "xtrt"               
    XTRB    = "xtrb"    
    XTR     = "xtr"                                     # mean value of xtrt and xtrb (used by xo2)       
    BUBBLE_TOP      = "bubble_top"                      # bubble chord range on top side
    BUBBLE_BOT      = "bubble_bot"                      # bubble chord range on bottom side
    NF_CONFIDENCE   = "nf_confidence"                   # NeuralFoil prediction confidence [0..1]


class polarType (StrEnum_Extended):
    """ xfoil polar types """
    T1      = "T1"
    T2      = "T2"

SPEC_ALLOWED = [var.ALPHA, var.CL]
MA_SCALE_ROUND_DEC = 2


def re_scale_round_to (re: float) -> int:
    """Reynolds grid step for a scaled polar, finer below Re 50k."""
    return 1000 if re < 50000 else 2000


# Coarse, fixed Re grid used to bracket-interpolate a polar between precomputed
# T1 polars at discrete Re levels (see Polar_Interpolated, Polar_Set.ensure_re_values).
RE_GRID_T2 = [10_000, 20_000, 50_000, 100_000, 
              200_000, 400_000, 800_000, 1_600_000, 3_200_000]


def re_grid_values (re_min: float, re_max: float, grid: list[float] = RE_GRID_T2) -> list[float]:
    """
    Return the grid Re values needed to bracket-interpolate anywhere in [re_min, re_max]:
    every grid point inside the range, plus the nearest grid point just below re_min and
    just above re_max so the range's own edges can still be bracketed.
    """
    if re_min > re_max:
        re_min, re_max = re_max, re_min

    inside = [re for re in grid if re_min <= re <= re_max]

    below = [re for re in grid if re < re_min]
    if below:
        inside.insert (0, below[-1])

    above = [re for re in grid if re > re_max]
    if above:
        inside.append (above[0])

    return inside


#--- Aero constants ---------------------------------------------------------------------------

TEMP_DEFAULT = 15                       # default temperature in °C
ALT_DEFAULT  = 0                        # default altitude in m (sea level)


def air_rho (temp_C = TEMP_DEFAULT, alt_m = ALT_DEFAULT) -> float: 
    """ 
    calc air density ρ (rho) in kg/m³ from temperature and altitude

    Args:   
        temp_C: temperature in °C
        alt_m: altitude in m
    """

    p = 101325 * (1 - 2.25577e-5 * alt_m)**5.25588      # calc pressure p in Pa
    t = temp_C + 273.15                                 # calc absolute temperature t in K
    
    rho = p / (287.05 * t)                              # calc air density ρ (rho) in kg/m³

    return round (rho, 3)


def air_eta (temp_C = TEMP_DEFAULT) -> float:
    """ 
    calc dynamic viscosity η (eta) in Pa·s (k/m.s) from temperature

    Args:   
        temp_C: temperature in °C
    """

    t = temp_C + 273.15                                 # calc absolute temperature t in K

    eta = 1.458e-6 * t**1.5 / (t + 110.4)               # Sutherland's formula

    return round(eta, 10)


def air_ny (temp_C = TEMP_DEFAULT, alt_m = ALT_DEFAULT) -> float:
    """ 
    calc kinematic viscosity ν (nu) in m²/s from temperature and altitude

    Args:   
        temp_C: temperature in °C
        alt_m: altitude in m
    """

    rho = air_rho (temp_C, alt_m)
    eta = air_eta (temp_C)

    ny = eta / rho 

    return round(ny, 10)


# convenience constants - at 15°C, sea level

AIR_RHO     = air_rho (temp_C = TEMP_DEFAULT, alt_m = ALT_DEFAULT)  # density air kg/m³ at 15°C, sea level
AIR_ETA     = air_eta (temp_C = TEMP_DEFAULT)                       # η dynamic viscosity air Pa·s (k/m.s) at 15°C, sea level
AIR_NY      = AIR_ETA / AIR_RHO                                     # ν kinematic viscosity air m²/s at 15°C, η = ν * ρ

INVISCID_LIFT_SLOPE = 0.1097                                        # inviscid slope is 2*pi per radian, or 0.1097 per degree



#--- Re, Re*sqrt(CL), v ----------------------------------------------------------------


def re_from_v (v : float, chord : float, round_to = 1000) -> float:
    """ 
    calc Re number from v (velocity)
    
    Args:   
        v: velocity in m/s
        chord: chord length in m
        round_to: if int, will round the Re number to this value
    """

    re = round (v * chord * AIR_RHO / AIR_ETA,0)

    if isinstance (round_to, int) and round_to:
        re = round (re / round_to, 0)
        re = re * round_to

    return re


def v_from_re (re : float, chord : float, round_dec = 1) -> float:
    """ 
    calc v (velocity) from Renumber

    Args:   
        re: Reynolds number
        chord: chord length in m
        round_dec: if int, will round the velocity to this decimal places
    """

    v = re * AIR_ETA / (chord * AIR_RHO)

    if isinstance (round_dec, int):
        v = round (v, round_dec)

    return v


def re_sqrt_from_load (load : float, chord : float, round_to = 1000) -> float:
    """ 
    calc Re*sqrt(CL) from load (kg/m²)
    
    Args:   
        load: load in kg/m² = 10 * g/dm²
        chord: chord length in m
        round_to: if int, will round the Re number to this value
    """

    re_sqrt_cl = chord * np.sqrt(AIR_RHO) / AIR_ETA * np.sqrt(2 * 9.81 * load)
    re_sqrt_cl = round (re_sqrt_cl,0)

    if isinstance (round_to, int) and round_to:
        re_sqrt_cl = round (re_sqrt_cl / round_to, 0)
        re_sqrt_cl = re_sqrt_cl * round_to

    return re_sqrt_cl




def load_from_re_sqrt (re_sqrt_cl : float, chord : float, round_dec = None) -> float:
    """ 
    calc load (kg/m²) from Re*sqrt(CL)
    
    Args:   
        re_sqrt_cl: Re*sqrt(CL)
        chord: chord length in m
        round_to: if int, will round the load to this value
    """

    load = (re_sqrt_cl * AIR_ETA / (np.sqrt(AIR_RHO) * chord))**2  / (2 * 9.81)

    if isinstance (round_dec, int):
        load = round (load / round_dec, 0)
 
    return load 


def q_dyn_from_load (load : float, cl : float) -> float | None:
    """ 
    calc dynamic pressure q_dyn [N/m²] for a level-flight (T2) condition at a given
    wing load and the lift coefficient achieved at that condition (Lift = Weight)

    Args:
        load: wing load in kg/m² = 10 * g/dm²
        cl: lift coefficient of the wing at this level-flight condition
    """

    if not cl or not np.isfinite (cl):
        return None

    return 9.81 * load / cl


def vtas_from_q_dyn (q_dyn : float) -> float | None:
    """ calc true air speed v [m/s] from dynamic pressure q_dyn [N/m²] """

    if q_dyn is None or not np.isfinite (q_dyn) or q_dyn < 0.0:
        return None

    return np.sqrt (2 * q_dyn / AIR_RHO)


#------------------------------------------------------------------------------


class Polar_Definition:
    """ 
    Defines the properties of a Polar (independent of an airfoil) 

    Polar_Definition
    Airfoil 
        |--- Polar_Set 
                |--- Polar    <-- Polar_Definition

    """
    XTRIP_VLM = 0.05                            # default xtript/xtripb for VLM sims
    XTRIP_DEFAULT = 0.7                         # default xtript/xtripb for normal polars

    MAX_POLAR_DEFS  = 5                         # limit to check in App

    VAL_RANGE_ALPHA = [-4.0, 13.0, 0.3]         # default value range for alpha polar
    VAL_RANGE_CL    = [-0.2, 1.2, 0.05]
    VAL_RANGE_CL_T2 = [0.02, 1.5, 0.05]


    POLAR_XFOIL      = 'Xfoil'                  # driver of polar calculation 
    POLAR_NEURALFOIL = 'NeuralFoil'


    @staticmethod
    def drivers () -> list[str]:
        """ list of available polar drivers (e.g. xfoil, neuralfoil)"""
        drivers = []
        if Worker.ready:
            drivers.append(Polar_Definition.POLAR_XFOIL)
        if Neuralfoil_Evaluator.ready:
            drivers.append(Polar_Definition.POLAR_NEURALFOIL)
        return drivers


    def __init__(self, dataDict : dict = None):
        
        self._nf_model_size = fromDict (dataDict, "nf_model_size", None)    # None → xfoil polar
        self._is_VLM_polar = False
        self._specVar       = None
        self._type          = None

        # init instance variables from dataDict or defaults

        self._autoRange = True   # deactivated fromDict (dataDict, "autoRange",True)
        self._valRange  = self.VAL_RANGE_ALPHA.copy()
        self.set_specVar (fromDict (dataDict, "specVar",  var.ALPHA))       # it is a enum
        self.set_type    (fromDict (dataDict, "type",     polarType.T1))    # it is a enum

        saved_range_step = fromDict (dataDict, "valRangeStep", self.valRange_step)
        self.set_valRange_step (saved_range_step)

        self._ncrit     = fromDict (dataDict, "ncrit",    7.0)
        self._xtript    = fromDict (dataDict, "xtript",   None)             # forced transition top side
        self._xtripb    = fromDict (dataDict, "xtripb",   None)             # forced transition bot side

        self._re        = fromDict (dataDict, "re",       400000)             
        self._ma        = fromDict (dataDict, "mach",     0.0)

        flap_dict       = fromDict (dataDict, "flap",     None)
        self._flap_def  = Flap_Definition (dataDict=flap_dict) if flap_dict else None

        self._active    = fromDict (dataDict, "active",   True)             # a polar definition can be in-active

        self._is_mandatory = False                                          #  polar needed e.g. for xo2

        # Driver setters require the fully initialized polar definition.
        if self.is_neuralfoil and not Neuralfoil_Evaluator.ready:
            self.set_is_xfoil(True)
            logger.warning (f"NeuralFoil is not available, switching to Xfoil polar")
        elif self.is_xfoil and not Worker.ready:
            self.set_is_neuralfoil(True)
            logger.info (f"Worker (Xfoil) is not available, switching to NeuralFoil polar")


    def __repr__(self) -> str:
        """ nice print string polarType and Re """
        return f"<{type(self).__name__} {self.name}>"

    # --- save --------------------- 

    def _as_dict (self):
        """ returns a data dict with the parameters of self """

        d = {}
        toDict (d, "type",           str(self.type))                    # type is enum
        toDict (d, "re",             self.re) 
        toDict (d, "ma",             self.ma) 
        toDict (d, "ncrit",          self.ncrit) 
        toDict (d, "specVar",        str(self.specVar))                 # specVar is enum
        toDict (d, "autoRange",      self.autoRange) 
        if self.autoRange:
            toDict (d, "valRangeStep", self.valRange_step)
        else:
            toDict (d, "valRange",       self.valRange)
        toDict (d, "active",         self.active) 

        if self._xtript is not None:
            toDict (d, "xtript",    self._xtript)
        if self._xtripb is not None:
            toDict (d, "xtripb",    self._xtripb)

        if self._flap_def:
            toDict (d, "flap", self._flap_def._as_dict ())
        if self._nf_model_size is not None:
            toDict (d, "nf_model_size", self._nf_model_size)
        return d


    def as_meta (self) -> Polar_File_Meta:
        """ polar parameters as a Polar_File_Meta DTO """
        flap = self._flap_def
        return Polar_File_Meta (
            nf_model_size = self._nf_model_size,
            polar_type  = str (self.type),
            re          = self.re,
            ma          = self.ma,
            ncrit       = self.ncrit,
            xtript      = self._xtript,
            xtripb      = self._xtripb,
            flap_angle  = flap.flap_angle  if flap else None,
            x_flap      = flap.x_flap      if flap else None,
            y_flap      = flap.y_flap      if flap else None,
            y_flap_spec = flap.y_flap_spec if flap else None,
            spec_var    = str (self.specVar),
            val_range   = tuple(self.valRange) if self.valRange is not None else None,
            auto_range  = self.autoRange,
        )
    
    
    def as_copy (self) -> 'Polar_Definition':
        """ return a copy of self """
        copied_def = Polar_Definition (dataDict=self._as_dict())
        copied_def.set_nf_model_size (self.nf_model_size)      # keep driver - init may switch it by availability
        copied_def.set_is_VLM_polar (self.is_VLM_polar)
        return copied_def


    @property
    def active (self) -> bool:
        """ True - self is in use"""
        return self._active 
    
    def set_active (self, aBool : bool):
        self._active = aBool == True 


    @property 
    def is_mandatory (self) -> bool:
        """ is self needed e.g. for Xoptfoil2"""
        return self._is_mandatory
    
    def set_is_mandatory (self, aBool):
        self._is_mandatory = aBool == True


    @property
    def ncrit (self) -> float:
        """ ncrit of polar""" 
        return self._ncrit
    def set_ncrit (self, aVal : float): 
        if aVal is not None and (aVal > 0.0 and aVal < 20.0):
            self._ncrit = aVal 


    @property
    def xtript (self) -> float:
        """ forced transition top side 0..1"""
        return self._xtript if self._xtript is not None else 1.0

    def set_xtript (self, aVal : float):
        if aVal is None or aVal == 1.0:
            self._xtript = None
        else:
            self._xtript = round (clip (aVal, 0.0, 1.0), 2)


    @property
    def xtripb (self) -> float:
        """ forced transition bottom side 0..1"""
        return self._xtripb if self._xtripb is not None else 1.0

    def set_xtripb (self, aVal : float):
        if aVal is None or aVal == 1.0:
            self._xtripb = None
        else:
            self._xtripb = round (clip (aVal, 0.0, 1.0), 2)

    @property
    def has_xtrip (self) -> bool:
        """ True if forced transition is set on top or bottom side"""
        return (self._xtript is not None) or (self._xtripb is not None)

    def set_has_xtrip (self, aBool : bool):
        if not aBool:
            self.set_xtript (None)
            self.set_xtripb (None)
        else:
            if self._xtript is None:
                self.set_xtript (self.XTRIP_DEFAULT)
            if self._xtripb is None:
                self.set_xtripb (self.XTRIP_DEFAULT)


    def set_is_VLM_polar (self, aBool : bool):
        """Set the runtime-only VLM role of this polar definition."""
        self._is_VLM_polar = bool (aBool)


    @property
    def is_VLM_polar (self) -> bool:
        """Return whether this is a separate VLM polar."""
        return self._is_VLM_polar


    @property
    def specVar (self): 
        """ ALPHA or CL defining value range"""
        return self._specVar
    
    def set_specVar (self, aVar : var): 
        """ set specVar by string or polarType"""

        if not isinstance (aVar, var):
            try:
                aVar = var(aVar)
            except ValueError:
                raise ValueError(f"{aVar} is not a valid specVar")

        if self.is_neuralfoil:
            aVar = var.CL if self.type == polarType.T2 else var.ALPHA

        if aVar in (var.ALPHA, var.CL) and self._specVar != aVar:
            self._specVar = aVar 
            if self._specVar == var.ALPHA:                              # reset value range only when changed
                self._valRange = self.VAL_RANGE_ALPHA.copy()
            elif self.is_neuralfoil and self.type == polarType.T2:
                self._valRange = self.VAL_RANGE_CL_T2.copy()
            else: 
                self._valRange = self.VAL_RANGE_CL.copy()

    @property
    def type (self) -> polarType: 
        """ polarType.T1 or T2"""
        return self._type
    
    def set_type (self, aType : polarType | str):
        """ set polar type by string or polarType"""

        if not isinstance (aType, polarType):
            try:
                aType = polarType(aType)
            except ValueError:
                raise ValueError(f"{aType} is not a valid polar type")

        if isinstance (aType, polarType) and self._type != aType: 
            # when switching an existing T1 to T2, Re number should be limited
            if self.type == polarType.T1 and aType == polarType.T2 and self.re is not None:
                self._re = min (self.re, 200000)

            self._type = aType 
            # set specification variable depending on polar type 
            if self.type == polarType.T1:
                self.set_specVar (var.ALPHA)
            else: 
                self.set_specVar (var.CL)

    @property
    def valRange (self) -> list[float]:
        """ value range of polar  [from, to, step]""" 
        return self._valRange  

    def set_valRange (self, aRange : list): 
        if isinstance(aRange, list) and len(aRange) == 3:
            self._valRange = aRange.copy()         # make a copy!
        elif isinstance(aRange, tuple) and len(aRange) == 3:
            self._valRange = list(aRange)


    @property
    def autoRange (self) -> bool:
        """ auto range mode of Worker""" 
        return self._autoRange 

    def set_autoRange (self, aBool : bool): 
        self._autoRange = (self.is_neuralfoil and self.type == polarType.T2) or aBool is True


    @property
    def valRange_string (self) -> str: 
        """ value range something like '-4, 12, 0.1' """
        if not self.autoRange:
            return ", ".join(str(x).rstrip('0').rstrip('.')  for x in self._valRange) 
        else: 
            return f"auto range ({self.valRange_step:.2f})"

    @property
    def valRange_from (self) -> float: 
        return self._valRange[0]
    def set_valRange_from (self, aVal : float): 
        if aVal < self.valRange_to:
            self._valRange[0] = aVal

    @property
    def valRange_to (self) -> float: 
        return self._valRange[1]
    def set_valRange_to (self, aVal): 
        if aVal > self.valRange_from:
            self._valRange[1] = aVal

    @property
    def valRange_step (self) -> float: 
        """ step size of value range"""
        return self._valRange[2]
    
    def set_valRange_step (self, aVal : float):
        if self.specVar == var.ALPHA:
            aVal = clip (aVal, 0.1, 1.0)
        else: 
            aVal = clip (aVal, 0.01, 0.1)
        self._valRange[2] = aVal


    @property
    def re (self) -> float: 
        """ Reynolds number of polar - in case of Type 2 it is the Re*sqrt(cl)"""
        return self._re
    def set_re (self, re): 
        if re is not None:
            re = round(float(re),0)
            self._re = clip (re, 1000, 1e+8 - 1)

    @property
    def re_asK (self) -> int: 
        """ Reynolds number base 1000 - in case of Type 2 it is the Re*sqrt(cl)"""
        return int (round (self.re / 1000)) if self.re is not None else 0
    def set_re_asK (self, aVal): 
        self.set_re (int(aVal) * 1000)


    @property
    def ma (self) -> float: 
        """ Mach number like 0.3"""
        return self._ma
    
    def set_ma (self, aMach):
        if self.is_neuralfoil:
            self._ma = 0.0                          # NeuralFoil is incompressible
        else:
            mach = aMach if aMach is not None else 0.0 
            self._ma = clip (round(mach,2), 0.0, 1.0)


    @property
    def name (self): 
        """ returns polar name as a label  """

        # driver first - a trailing tag gets cut off in narrow fields if the name is long
        text  = "NF: " if self.is_neuralfoil else "XF: "
        text += f"{self.type} Re{int(self.re/1000)}k"
        text += f" N{self.ncrit:.2f}".rstrip('0').rstrip('.')
        text += f" M{self.ma:.2f}".rstrip('0').rstrip('.') if self.ma else ""
        text += f" Trt{self._xtript:.0%}" if self._xtript is not None else ""
        text += f" Trb{self._xtripb:.0%}" if self._xtripb is not None else ""

        flap_def = self.flap_def
        if flap_def:
            text += f" F{flap_def.flap_angle:.1f}".rstrip('0').rstrip('.') +"°" if flap_def else ""
            text += f" H{flap_def.x_flap:.0%}" if flap_def.x_flap != 0.75 else ""

        text += " VLM" if self.is_VLM_polar else ""
        return text


    @property
    def name_long (self):
        """ returns polar extended name self represents """
        return f"{self.name}  {self.specVar}: {self.valRange_string}"    


    def name_with_base (self, chord : float | None = None) -> str:
        """ returns polar name with either velocity (T1)[m/s] or wing load (T2)[g/dm²] for given chord """

        if chord :
            if self.type == polarType.T1:
                v    = v_from_re (self.re, chord / 1000, round_dec=1) 
                return f"{self.name} | {v:.1f}m/s" if v is not None else self.name
            elif self.type == polarType.T2:
                load = load_from_re_sqrt (self.re, chord / 1000) * 10.0 
                return f"{self.name} | {load:.1f}g/dm²" if load is not None else self.name

        return self.name


    def is_equal_to (self, aDef: 'Polar_Definition', 
                     ignore_active=False, ignore_xtrip=False,
                     re_rel_tolerance: float | None = None) -> bool:
        """Return whether the polar definitions match.

        Args:
            aDef: Polar definition to compare with self.
            ignore_active: Exclude the active flag from comparison.
            ignore_xtrip: Exclude forced transition settings from comparison.
            re_rel_tolerance: Allowed Reynolds difference relative to the larger
                magnitude (0.05 means 5%). None requires exact equality.

        Returns:
            True if all non-ignored settings match within the Reynolds tolerance.
        """

        if isinstance (aDef, Polar_Definition):
            if re_rel_tolerance is not None:
                if not math.isclose (self.re, aDef.re, rel_tol=re_rel_tolerance):
                    return False

            self_dict = self._as_dict()
            aDef_dict = aDef._as_dict()

            if re_rel_tolerance is None and self.re_asK != aDef.re_asK:
                return False
            self_dict.pop ('re', None)
            aDef_dict.pop ('re', None)

            if ignore_active:
                self_dict.pop('active', None)
                aDef_dict.pop('active', None)

            if ignore_xtrip:
                self_dict.pop('xtript', None)
                self_dict.pop('xtripb', None)
                aDef_dict.pop('xtript', None)
                aDef_dict.pop('xtripb', None)

            if not self.is_flap_set:            # could be flapped but with zero flap angle
                self_dict.pop('flap', None)
            if not aDef.is_flap_set:
                aDef_dict.pop('flap', None)

            return self_dict == aDef_dict
        else:
            return False

    def is_in (self, polar_defs : list['Polar_Definition']):
        """ True if self is already equal in list of polar definitions"""
        for polar_def in polar_defs:
            if self.is_equal_to (polar_def, ignore_active=True): return True 
        return False 


    @property
    def is_flapped (self) -> bool:
        """ True if self has a flap definition"""
        return isinstance (self._flap_def, Flap_Definition)
    
    def set_is_flapped (self, aBool : bool):
        if aBool: 
            self.set_flap_def (Flap_Definition())
        else: 
            self.set_flap_def (None)

    @property
    def is_flap_set (self) -> bool:
        """ True if self has a flap definition with a non-zero flap angle"""
        return self.is_flapped and self.flap_def.flap_angle != 0.0

    @property
    def flap_def (self) -> Flap_Definition:
        """ an optional flap definition of self"""
        return self._flap_def 
    
    def set_flap_def (self, aDef : Flap_Definition | None):
        self._flap_def = aDef


    @property
    def nf_model_size (self) -> str | None:
        """ NeuralFoil model size — None means this is an xfoil polar """
        return self._nf_model_size

    def set_nf_model_size (self, model_size: str | None):
        if model_size is not None and model_size not in Neuralfoil_Evaluator.available_model_sizes ():
            return
        self._nf_model_size = model_size
        if model_size is not None:                      # switching to NeuralFoil — enforce constraints
            self.set_type     (self.type or polarType.T1)
            self.set_specVar  (var.CL if self.type == polarType.T2 else var.ALPHA)
            self.set_ma       (0.0)                     # incompressible only
            if self.type == polarType.T2:
                self.set_autoRange (True)
                # An XFOIL T2 range may contain zero/negative cl. When switching
                # drivers, replace that unsupported range with the NF T2 default.
                if self.valRange_from <= 0.0:
                    self.set_valRange (self.VAL_RANGE_CL_T2)


    @property
    def is_neuralfoil (self) -> bool:   
        return self._nf_model_size is not None

    def set_is_neuralfoil (self, aBool : bool):
        if aBool:
            self.set_nf_model_size (Neuralfoil_Evaluator.MODEL_SIZE_DEFAULT)
        else:
            self.set_nf_model_size (None)

    @property
    def is_xfoil (self) -> bool:        
        return self._nf_model_size is None

    def set_is_xfoil (self, aBool : bool):
        self.set_is_neuralfoil (not aBool)
       

#------------------------------------------------------------------------------

class Polar_Set:
    """ 
    Manage the polars of an airfoil   

    Polar_Definition

    Airfoil 
        |--- Polar_Set 
                |--- Polar    <-- Polar_Definition

    """

    instances : list ['Polar_Set']= []               # keep track of all instances created to reset 


    def __init__(self, myAirfoil: Airfoil, 
                 polar_def : Polar_Definition | list | None = None,
                 re_scale : float | None = None,
                 only_active : bool = False):
        """
        Main constructor for new polar set which belongs to an airfoil 

        Args:
            myAirfoil: the airfoil object it belongs to 
            polar_def: (list of) Polar_Definition to be added initially
            re_scale: will scale (down) all polars reynolds and mach number of self
            only_active: add only the 'active' polar definitions
        """

        self._airfoil           = myAirfoil
        self._polars            = []                    # list of Polars of self is holding

        re_scale = re_scale if re_scale is not None else 1.0 
        self._re_scale = clip (re_scale, 0.001, 100)

        self._add_polar_defs (polar_def, re_scale=self._re_scale, only_active=only_active)  # add initial polar def 


    def __repr__(self) -> str:
        """ nice representation of self """
        return f"<{type(self).__name__} of {self.airfoil}>"


    @property
    def airfoil (self) -> Airfoil: return self._airfoil

    @property
    def airfoil_pathFileName_abs (self) -> str:
        """ returns absolute path of airfoil used for polar generation"""

        if self.airfoil:
            if self.airfoil.isBezierBased:          # in case of Bezier we'll write only the .bez file 
                return self.airfoil.pathFileName_abs
            else:                                   # in all other cases .dat
                return self.airfoil.pathFileName_abs_dat
        else:
            return None     


    def airfoil_ensure_being_saved (self):
        """ check and ensure that airfoil is saved to file (Worker needs it)"""

        # worker can handle .dat and .bez files 
        if os.path.isfile (self.airfoil_pathFileName_abs) and not self.airfoil.isModified:
            pass 
        else: 
            if self.airfoil.isBezierBased:                      # for Bezier write only .bez - no dat
                self.airfoil.save(onlyShapeFile=True)
            else: 
                self.airfoil.save()
            logger.debug (f'Airfoil {self.airfoil_pathFileName_abs} saved for polar generation') 

 
    @property
    def polars (self) -> list ['Polar']: 
        return self._polars


    @property
    def polars_VLM (self) -> list ['Polar']: 
        """Return polars explicitly designated for VLM use."""
        return [polar for polar in self.polars if polar.is_VLM_polar]


    @property
    def polars_normal (self) -> list ['Polar']: 
        """Return polars not designated for VLM use."""
        return [polar for polar in self.polars if not polar.is_VLM_polar]


    @property
    def has_polars_not_loaded (self) -> bool: 
        """ are there polars which are still not lazyloadeds when async polar generation """
        
        polars_not_loaded = [polar for polar in self.polars if not polar.isLoaded] 
        return len(polars_not_loaded) > 0
        
        
    @property
    def re_scale (self) -> float:
        """ scale factor for re of polars """
        return self._re_scale


    def is_equal_to (self, polar_set: 'Polar_Set'):
        """ True if polar_set has the same polars (defs) """

        if polar_set is None:
            return False
        
        if self.re_scale != polar_set.re_scale: 
            return False 
        
        if len(self.polars) == len(polar_set.polars):
            for i, polar in enumerate (self.polars):
                other_polar = polar_set.polars[i]
                if polar.is_VLM_polar != other_polar.is_VLM_polar or \
                   not polar.is_equal_to (other_polar, ignore_active=False):
                    return False
        else:
            return False 
        return True 


    def reuse_polars_from (self, polar_set: 'Polar_Set'):
        """ transfer matching polars of the same airfoil, preserving data and running tasks"""

        if polar_set.airfoil is not self.airfoil:
            raise ValueError ("Cannot reuse polars from a different airfoil")
        if polar_set is self:
            return

        for index, polar in enumerate (self.polars):
            existing = next ((p for p in polar_set.polars
                              if p.is_VLM_polar == polar.is_VLM_polar
                              and p.is_equal_to (polar, ignore_active=True)), None)
            if existing is not None:
                existing.set_active (polar.active)
                polar_set.polars.remove (existing)
                polar.polar_set_detach ()
                existing._polar_set = self
                self.polars[index] = existing


    def update_polar_defs (self, polar_defs: 'list[Polar_Definition] | Polar_Definition',
                          re_scale: float | None = None):
        """
        Sync self's polars to represent polar_defs in place - keeping any that already
        exist unchanged (preserving their loaded state), replacing ones whose settings
        changed, adding missing ones, and removing active polars no longer represented.

        Any other polar not represented in polar_defs - e.g. an inactive Re-grid bracket
        "helper" polar added on demand by ensure_re_values, such as for T2 interpolation -
        is left completely untouched. 
        """

        re_scale = re_scale if re_scale is not None else self._re_scale
        self._re_scale = clip (re_scale, 0.001, 100)

        polar_def_list = polar_defs if isinstance (polar_defs, list) else [polar_defs]

        kept_polars = []
        new_defs    = []
        for polar_def in polar_def_list:
            # compare against a properly re_scale'd candidate - polar_def itself is
            # unscaled, while existing self.polars entries have re_scale already baked
            # into their own .re (see Polar.__init__), so comparing raw would mismatch
            candidate = Polar (self, polar_def, re_scale=self._re_scale)
            existing  = next ((p for p in self.polars if p.is_equal_to (candidate, ignore_active=True)), None)
            if existing is not None:
                existing.set_active (polar_def.active)
                kept_polars.append (existing)
            else:
                new_defs.append (polar_def)

        if new_defs:
            self._add_polar_defs (new_defs, re_scale=self._re_scale, only_active=False)
            kept_polars.extend (self.polars[-len (new_defs):])

        # drop active polars no longer represented by polar_defs - a helper polar is
        # never matched/kept above, so it is never a candidate for removal here
        for polar in self.polars[:]:
            if polar.active and polar not in kept_polars:
                polar.polar_set_detach ()
                self.polars.remove (polar)


    def ensure_polars_VLM (self):
        """Ensure every normal polar has a separate VLM sister."""

        polars_VLM    = self.polars_VLM

        for polar in self.polars_normal:
            if not any (polar.is_equal_to (vlm_polar, ignore_active=True, ignore_xtrip=True)
                        for vlm_polar in polars_VLM):
                # create VLM polar def 
                vlm_polar_def = polar.as_copy ()
                vlm_polar_def.set_xtript (Polar_Definition.XTRIP_VLM)
                vlm_polar_def.set_xtripb (Polar_Definition.XTRIP_VLM)
                vlm_polar_def.set_is_VLM_polar (True)

                # add VLM polar 
                self._add_polar_defs (vlm_polar_def, only_active=False)


    def ensure_re_values (self, polar_def_template: 'Polar_Definition', re_values: list[float]) -> list['Polar']:
        """
        Ensure self has a polar for each of the given re_values, based on polar_def_template
        (same type, ncrit, ma, xtrip, flap etc. - only re differs).

        Existing matching polars are reused as-is (including their active state); newly
        added polars are created inactive so they stay out of the normal 'active polar'
        display and definitions list - use load_or_generate_polars to actually generate them.

        Returns the polars in the same order as re_values.
        """
        result = []

        for re_value in re_values:
            polar_def_target = polar_def_template.as_copy ()
            polar_def_target.set_re (re_value)

            polar = next ((p for p in self.polars if p.is_equal_to (polar_def_target, ignore_active=True)), None)

            if polar is None:
                polar_def_target.set_active (False)
                self._add_polar_defs (polar_def_target, only_active=False)
                polar = self.polars[-1]

            result.append (polar)

        return result


    def ensure_polar (self, polar_def: 'Polar_Definition') -> 'Polar':
        """
        Ensure self has a polar matching the given polar_def.
        Existing matching polar is reused if available; otherwise a new inactive polar is added.

        Returns the polar.
        """
        polar = next ((p for p in self.polars if p.is_equal_to (polar_def, ignore_active=True)), None)

        if polar is None:
            polar_def.set_active (False)
            self._add_polar_defs (polar_def, only_active=False)
            polar = self.polars[-1]

        return polar

    #---------------------------------------------------------------

    def _add_polar_defs (self, polar_defs, 
                        re_scale :float | None = None,
                        only_active : bool = False):
        """ 
        Adds polars based on a active polar_def to self.
        The polars won't be loaded (or generated) 

        polar_defs can be a list or a single Polar_Definition

        re_scale will scale (down) reynolds and mach number of all polars 
        only_active will add only the 'active' polar definitions
        """

        if isinstance(polar_defs, list):
            polar_def_list = polar_defs
        else: 
            polar_def_list = [polar_defs]

        polars_to_add = []

        # create polar for each polar definition 
        polar_def : Polar_Definition
        for polar_def in polar_def_list:

            # append new polar if it is active 
            if not only_active or (only_active and polar_def.active) or polar_def.is_mandatory:

                new_polar = Polar(self, polar_def, re_scale=re_scale)

                # is there already a similar polar - remove old one 
                for polar in self.polars[:]: 
                    if polar.name == new_polar.name: 
                        polar.polar_set_detach ()
                        self.polars.remove(polar)

                polars_to_add.append (new_polar)

        self.polars.extend(polars_to_add)


    def remove_polars (self):
        """ Removes all polars of self  """
        polar: Polar
        for polar in self.polars[:]: 
            polar.polar_set_detach ()
            self.polars.remove(polar)


    def remove_polars_VLM (self):
        """Remove separate VLM polars, preserving normal polars."""
        polar: Polar
        for polar in self.polars[:]: 
            if polar.is_VLM_polar:
                polar.polar_set_detach ()
                self.polars.remove(polar)


    def reset_polars (self):
        """ Resets all loaded polar data of polars of self """

        for polar in self.polars:
            polar.unload()


    def load_or_generate_polars (self, normal=True, VLM=True,
                                 only_polars: list['Polar'] | None = None):
        """ 
        Either loads or (if not already exist) generate polars of myAirfoil 
            for normal and/or VLM polars of self.
        For a list of airfoils use the static load_or_generate
        """

        Polar_Set._generate_polars (self._load_polars (normal, VLM, only_polars))


    @staticmethod
    def load_or_generate (airfoils : list[Airfoil], normal=True, VLM=False):
        """ 
        Either loads or (if not already exist) generate polars of all airfoils 
            for normal and/or VLM polars - single entry point for a list of airfoils
        VLM: the VLM polars (forced transition) are added to the polar sets - or removed if False 
        """

        polars_not_loaded : list['Polar'] = []

        for airfoil in airfoils:

            polar_set : Polar_Set = airfoil.polarSet
            if not polar_set:
                logger.debug (f"{airfoil} has no polarSet to load or generate")
                continue

            if VLM:
                polar_set.ensure_polars_VLM ()
            else:
                polar_set.remove_polars_VLM ()

            polars_not_loaded.extend (polar_set._load_polars (normal, VLM))

        Polar_Set._generate_polars (polars_not_loaded)


    def _load_polars (self, normal, VLM, only_polars: list['Polar'] | None = None) -> list['Polar']:
        """ 
        Loads existing Xfoil polar files of self.
        Returns the polars (Xfoil and NeuralFoil) which still have to be generated 
        """

        polars_not_loaded = []

        for polar in self.polars:

            if only_polars is not None and polar not in only_polars: continue
            if not (VLM if polar.is_VLM_polar else normal): continue
            if polar.isLoaded: continue

            polar.load_polar ()                                             # only Xfoil has polar files 

            if not polar.isLoaded:
                polars_not_loaded.append(polar)

        return polars_not_loaded


    @staticmethod
    def _generate_polars (polars_not_loaded : list['Polar']):
        """ 
        Generate polars not loaded yet - bundled into Polar_Tasks.
            Xfoil tasks run asynchronously by a Worker, NeuralFoil tasks synchronously  
        """

        if not polars_not_loaded: return 

        for polar_set in {polar.polar_set for polar in polars_not_loaded if polar.is_xfoil}:
            polar_set.airfoil_ensure_being_saved ()                         # Worker needs a real airfoil file

        all_polars_of_tasks = Polar_Task.get_polars_of_tasks ()

        # build polar tasks bundled for same airfoil, backend, ncrit, type, ... 

        new_tasks : list [Polar_Task] = []

        for polar in polars_not_loaded: 

            if polar in all_polars_of_tasks: continue                       # polar is already in a task 

            if not any (task.add_polar (polar) for task in new_tasks):      # try to add to existing task 
                new_tasks.append (Polar_Task.create (polar))                # new task needed 

        # run all tasks - async Xfoil tasks are taken care of by class Polar_Task and WatchDog 

        for task in new_tasks:
            task.run ()

#------------------------------------------------------------------------------


class Polar_Point:
    """ 
    A single point of a polar of an airfoil   

    airfoil 
        --> Polar_Set 
            --> Polar   (1..n) 
                --> Polar_Point  (1..n) 
    """
    def __init__(self, values: dict[var, np.ndarray] | None = None, index: int | None = None):
        """
        Main constructor for new opPoint 

        """
        self.spec   = var.ALPHA                         # self based on ALPHA or CL
        self.alpha : float = None
        self.cl    : float = None
        self.cd    : float = None
        self.cdp   : float = None
        self.cm    : float = None 
        self.cp_min: float = None
        self.xtrt  : float = None                       # transition top side
        self.xtrb  : float = None                       # transition bot side

        self.bubble_top : tuple = None                  # bubble top side (x_start, x_end)
        self.bubble_bot : tuple = None                  # bubble bot side (x_start, x_end)

        self.nf_confidence : float = None               # NeuralFoil confidence value for this point

        if values is not None and index is not None:
            self._set_from_values_cache (values, index)


    def _set_from_values_cache (self, values: dict[var, np.ndarray], index: int):
        """Load one operating point from cached polar value arrays."""

        self.alpha = values[var.ALPHA][index]
        self.cl = values[var.CL][index]
        self.cd = values[var.CD][index]
        self.cdp = values[var.CDP][index]
        self.cm = values[var.CM][index]
        self.cp_min = values[var.CP_MIN][index]
        self.xtrt = values[var.XTRT][index]
        self.xtrb = values[var.XTRB][index]
        self.bubble_top = values[var.BUBBLE_TOP][index]
        self.bubble_bot = values[var.BUBBLE_BOT][index]
        self.nf_confidence = values[var.NF_CONFIDENCE][index] 

    @property
    def cdf (self) -> float: 
        if self.cd and self.cdp:                  
            return self.cd - self.cdp                   # friction drag = cd - cdp 
        else: 
            return 0.0 

    @property
    def glide (self) -> float: 
        if self.cd and self.cl:                  
            return round(self.cl/self.cd,3)  
        else: 
            return 0.0 

    @property
    def sink (self) -> float: 
        if self.cd > 0.0 and self.cl >= 0.0:                  
            return round(self.cl**1.5 / self.cd,3)
        else: 
            return 0.0 

    @property
    def xtr (self) -> float: 
        return (self.xtrt + self.xtrb) / 2 


    def get_value (self, op_var : var) -> float:
        """ get the value of the opPoint variable with id"""

        if op_var == var.CD:
            val = self.cd
        elif op_var == var.CDF:
            val = self.cdf
        elif op_var == var.CDP:
            val = self.cdp
        elif op_var == var.CL:
            val = self.cl
        elif op_var == var.ALPHA:
            val = self.alpha
        elif op_var == var.CM:
            val = self.cm
        elif op_var == var.CP_MIN:
            val = self.cp_min
        elif op_var == var.XTRT:
            val = self.xtrt
        elif op_var == var.XTRB:
            val = self.xtrb
        elif op_var == var.BUBBLE_TOP:
            val = self.bubble_top
        elif op_var == var.BUBBLE_BOT:
            val = self.bubble_bot
        elif op_var == var.GLIDE:
            val = self.glide
        elif op_var == var.RE_CALC:
            val = None                                              # not available here 
        elif op_var == var.SINK:
            val = self.sink
        elif op_var == var.XTR:
            val = self.xtr
        elif op_var == var.NF_CONFIDENCE:
            val = self.nf_confidence
        else:
            raise ValueError (f"Op point variable '{op_var}' not known")
        return val 


    def set_value (self, op_var : var, val : float) -> float:
        """ set the value of the opPoint variable with var id"""

        if op_var == var.CD:
            self.cd = val
        elif op_var == var.GLIDE:
            self.cd = round_down(self.cl/val,6) if val != 0.0 else 0.0
        elif op_var == var.SINK:
            self.cd = round_down(self.cl**1.5/val,6) if val != 0.0 else 0.0
        elif op_var == var.CDP:
            self.cdp = val
        elif op_var == var.CL:
            self.cl = val
        elif op_var == var.ALPHA:
            self.alpha = val
        elif op_var == var.CM:
            self.cm = val
        elif op_var == var.CP_MIN:
            self.cp_min = val
        elif op_var == var.XTRT:
            self.xtrt  = val
        elif op_var == var.XTRB:
            self.xtrb = val
        elif op_var == var.BUBBLE_TOP:
            self.bubble_top = val
        elif op_var == var.BUBBLE_BOT:
            self.bubble_bot = val
        else:
            raise ValueError (f"Op point variable '{op_var}' not supported")

    @classmethod
    def from_values (cls,
                     alpha: float = None,
                     cl: float = None,
                     cd: float = None,
                     cdp: float = None,
                     cm: float = None,
                     cp_min: float = None,
                     xtrt: float = None,
                     xtrb: float = None,
                     bubble_top: tuple = None,
                     bubble_bot: tuple = None) -> 'Polar_Point':
        """Alternate constructor: build a Polar_Point from cached values."""
        op = cls ()
        op.alpha  = alpha
        op.cl     = cl
        op.cd     = cd
        op.cdp    = cdp
        op.cm     = cm
        op.cp_min = cp_min
        op.xtrt   = xtrt
        op.xtrb   = xtrb
        op.bubble_top = bubble_top
        op.bubble_bot = bubble_bot
        return op


    @property
    def is_bubble_bot_turbulent_separated (self) -> bool:
        """ 
        True if bottom side has turbulent separated bubble 

        Laminar BL separates, transition happens while still separated (xtr), 
        but the flow stays separated even though it’s now turbulent and only reattaches further downstream.

        Effect: You now have a turbulent separated bubble over a longer chordwise distance. 
        That thick, separated shear layer produces a big momentum deficit and a fatter wake.

        Drag: Strongly higher—longer separated region, larger displacement thickness, 
        much more pressure drag.
        """
        if self.bubble_bot:
            _, x_end = self.bubble_bot
            return x_end >= min(1.0, self.xtrb + 0.02) and self.xtrb < 1.0
        else:
            return False
        
    @property
    def is_bubble_top_turbulent_separated (self) -> bool:
        """ True if top side has turbulent separated bubble """
        if self.bubble_top:
            _, x_end = self.bubble_top
            return x_end >= min(1.0, self.xtrt + 0.02) and self.xtrt < 1.0
        else:
            return False

#------------------------------------------------------------------------------


class Polar_Comparison:
    """Aligned samples from a current polar and its interpolated reference polar."""

    MIN_SLOPE_FRACTION = 0.6                    # cl is compared where dcl/dalpha is above this fraction of its median 

    def __init__ (self, current_polar: 'Polar', ref_polar: 'Polar | None'):

        self._current_polar = current_polar
        self._ref_polar     = ref_polar

        # cl is only unique up to cl_max and gets very sensitive when rounding off to stall -
        #   the valid range is the same for all deviations with cl as base
        self._current_range = self._valid_cl_range (current_polar)
        self._ref_range     = self._valid_cl_range (ref_polar) if ref_polar is not None else None


    def deviation (self, base_var: var, value_var: var) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Return base, current, and interpolated reference samples in alpha order."""

        current_alpha   = self._current_polar._ofVar (var.ALPHA)
        current_base    = self._current_polar._ofVar (base_var)
        current_values  = self._current_polar._ofVar (value_var)

        n_current = min (len (current_alpha), len (current_base), len (current_values))
        current_alpha   = current_alpha[:n_current]
        current_base    = current_base[:n_current]
        current_values  = current_values[:n_current]
        current_range   = self._current_range[:n_current]

        order = np.argsort (current_alpha, kind="stable")
        current_alpha   = current_alpha[order]
        current_base    = current_base[order]
        current_values  = current_values[order]
        current_range   = current_range[order]

        if n_current == 0:
            return current_base, current_values, np.full (n_current, np.nan)

        if self._ref_polar is None:
            reference_values = np.full (n_current, np.nan)
        else:
            ref_alpha   = self._ref_polar._ofVar (var.ALPHA)
            ref_base    = self._ref_polar._ofVar (base_var)
            ref_values  = self._ref_polar._ofVar (value_var)

            if base_var == var.CL:
                keep = self._ref_range
                ref_alpha, ref_base, ref_values = ref_alpha[keep], ref_base[keep], ref_values[keep]

            reference_values = self._interpolate_reference (ref_alpha, ref_base, ref_values, current_base)

            # ... and cut self too - so the delta ends at the lower of both stall ranges 
            if base_var == var.CL:
                reference_values[~current_range] = np.nan

        reference_values[~np.isfinite (current_values)] = np.nan

        return current_base, current_values, reference_values


    @classmethod
    def _valid_cl_range (cls, polar: 'Polar') -> np.ndarray:
        """
        Boolean mask (in order of the samples of polar) of the range where cl is unique and 
        meaningful to compare: from cl_min to cl_max without the rounding off to stall, 
        where the lift slope dcl/dalpha is below MIN_SLOPE_FRACTION of its median.
        """

        alpha = polar._ofVar (var.ALPHA)
        cl    = polar._ofVar (var.CL)

        n = min (len (alpha), len (cl))
        mask = np.zeros (len (alpha), dtype=bool)
        mask[:n] = True

        if n < 3 or not np.any (np.isfinite (cl[:n])):
            return mask                                                 # too few samples to judge 

        order = np.argsort (alpha[:n], kind="stable")
        a = alpha[:n][order]
        c = cl[:n][order]

        # main branch from cl_min up to cl_max
        i_max = int (np.argmax (np.where (np.isfinite (c), c, -np.inf)))
        i_min = int (np.argmin (np.where (np.isfinite (c[:i_max + 1]), c[:i_max + 1], np.inf)))

        # lift slope - cut the ends of the branch where the slope has become small compared to the 
        #   typical slope. The median is robust against local steep spots - the maximum isn't
        with np.errstate (all="ignore"):
            slope = np.gradient (c, a)
        slope = np.where (np.isfinite (slope), slope, -np.inf)[i_min:i_max + 1]

        if np.any (np.isfinite (slope)):
            steep = np.flatnonzero (slope >= cls.MIN_SLOPE_FRACTION * np.median (slope[np.isfinite (slope)]))
        else:
            steep = np.array ([], dtype=int)

        if steep.size:
            i_lo, i_hi = i_min + steep[0], i_min + steep[-1]
        else:
            i_lo, i_hi = i_min, i_max

        mask[:] = False
        mask[order[i_lo:i_hi + 1]] = True
        return mask


    @staticmethod
    def _interpolate_reference (alpha: np.ndarray, base: np.ndarray, values: np.ndarray,
                                base_values: np.ndarray) -> np.ndarray:
        """Interpolate finite reference samples, rejecting out-of-range or ambiguous values."""

        n_samples = min (len (alpha), len (base), len (values))

        # trim arrays to the same length
        alpha  = np.asarray (alpha[:n_samples], dtype=float)
        base   = np.asarray (base[:n_samples], dtype=float)
        values = np.asarray (values[:n_samples], dtype=float)

        # keep only finite samples for interpolation
        valid  = np.isfinite (alpha) & np.isfinite (base) & np.isfinite (values)
        order  = np.argsort (alpha[valid], kind="stable")

        base   = base[valid][order]
        values = values[valid][order]

        base_values  = np.asarray (base_values, dtype=float)
        interpolated = np.full (base_values.shape, np.nan)

        # a base value reached more than once with different results (e.g. cl behind cl_max) is ambiguous
        for index, base_value in np.ndenumerate (base_values):
            if not np.isfinite (base_value):
                continue

            candidates = list (values[base == base_value])
            for i in range (len (base) - 1):
                base_start, base_end = base[i], base[i + 1]
                if base_start == base_end == base_value:
                    candidates.extend ((values[i], values[i + 1]))
                elif min (base_start, base_end) <= base_value <= max (base_start, base_end) \
                        and base_start != base_end:
                    fraction = (base_value - base_start) / (base_end - base_start)
                    candidates.append (values[i] + fraction * (values[i + 1] - values[i]))

            if candidates and np.allclose (candidates, candidates[0], rtol=1e-9, atol=1e-12):
                interpolated[index] = candidates[0]

        return interpolated



class Polar (Polar_Definition):
    """ 
    A single polar of an airfoil created by Worker

    Polar_Definition

    Airfoil 
        |--- Polar_Set 
                |--- Polar    <-- Polar_Definition
    """

    def __init__(self, mypolarSet: Polar_Set, 
                       polar_def : Polar_Definition = None, 
                       re_scale = 1.0):
        """
        Main constructor for new polar which belongs to a polar set 

        Args:
            mypolarSet: the polar set object it belongs to 
            polar_def: optional the polar_definition to initialize self definitions
            re_scale: will scale (down) polar reynolds and mach number of self

        """
        super().__init__()

        self._polar_set = mypolarSet

        self._airfoil_as_CST    = None                      # CST repersentation of airfoil for NeuralFoil (lazy loaded)
        self._re_scale          = re_scale  
        self._error_reason      = None                      # if error occurred during polar generation 

        self._values : dict[var, np.ndarray] = {}           # cached polar values: var → array
        self._pre_stall_branch_cache = None                 # lazy, see _pre_stall_branch property

        if polar_def: 
            self.set_active     (polar_def.active)
            self.set_type       (polar_def.type)
            self.set_re         (polar_def.re)     
            self.set_ma         (polar_def.ma)
            self.set_ncrit      (polar_def.ncrit)
            self.set_xtript     (polar_def.xtript)
            self.set_xtripb     (polar_def.xtripb)
            self.set_autoRange  (polar_def.autoRange)
            self.set_specVar    (polar_def.specVar)
            self.set_valRange   (polar_def.valRange)        # at the end to ensure correct specVar and autoRange are set first

            if re_scale is not None and re_scale != 1.0:                              # scale reynolds if requested
                re_target = self.re * re_scale
                re_step = re_scale_round_to (re_target)
                re_scaled = round (re_target / re_step, 0) * re_step
                ma_scaled = round (self.ma * re_scale,  MA_SCALE_ROUND_DEC)
                self.set_re (re_scaled)
                self.set_ma (ma_scaled)
                self._re_scale  = 1.0                         # scale is now 1.0 again

            # sanity - no polar with flap angle == 0.0 
            if polar_def.flap_def and polar_def.flap_def.flap_angle != 0.0:
                self.set_flap_def   (copy (polar_def.flap_def))

            self.set_nf_model_size  (polar_def.nf_model_size)   # neuralfoil model size - None means xfoil polar
            self.set_is_VLM_polar   (polar_def.is_VLM_polar)


    def __repr__(self) -> str:
        """ nice print string wie polarType and Re """
        return f"<{type(self).__name__} {self.name}>"

    #--------------------------------------------------------

    @property
    def polar_set (self) -> Polar_Set: return self._polar_set
    def polar_set_detach (self):
        """ detaches self from its polar set"""
        self._polar_set = None


    @property
    def re_scale (self) -> float:
        """ scale value for reynolds number """
        return self._re_scale


    @property
    def airfoil_as_CST (self) -> Airfoil_As_CST | None:
        """ returns a CST representation of the airfoil for NeuralFoil """

        if self._airfoil_as_CST is None and self.polar_set.airfoil is not None:

            geo = self.polar_set.airfoil.geo

            # flap if needed - for NeuralFoil we need the airfoil with flap deflection applied
            if self.flap_def:
                geo = Geometry (geo.x, geo.y)
                geo.set_flap (flap_def= self.flap_def, moving=True)

                logger.debug (f'Airfoil {self.polar_set.airfoil} with flap {self.flap_def.flap_angle:.1f}° applied for CST conversion')

            u, l, le, te, derot = Geometry_CST.as_CST (geo, n_weights=8)

            self._airfoil_as_CST = Airfoil_As_CST (filename = self.polar_set.airfoil.fileName_stem,
                                                   upper_weights = u, lower_weights = l,
                                                   le_weight = le, te_thickness = te,
                                                   derotation_angle = derot)

            logger.debug (f'Airfoil {self.polar_set.airfoil} converted to CST. Derotation angle: {derot:.2f}°')
            
        return self._airfoil_as_CST


    def point_at (self, index: int) -> Polar_Point | None:
        """Return one Polar_Point view at index."""

        if index < 0 or index >= self._n_points:
            return None

        return self._make_point_at (index)


    @property
    def _n_points (self) -> int:
        """Number of cached operating points."""

        alpha = self._values.get (var.ALPHA)
        return len (alpha) if alpha is not None else 0


    def _make_point_at (self, index: int) -> Polar_Point:
        """Build one Polar_Point view from the cached value arrays."""

        return Polar_Point (self._values, index)
        
    @property
    def isLoaded (self) -> bool: 
        """ is polar data loaded from file (for async polar generation)"""
        return bool (self._values) or self.error_occurred
    
    @property 
    def error_occurred (self) -> bool:
        """ True if error occurred during polar generation"""
        return self._error_reason is not None
    
    @property
    def error_reason (self) -> str:
        """ reason of error during polar generation """
        return self._error_reason

    def set_error_reason (self, aStr: str):
        self._error_reason = aStr


    @property
    def alpha (self) -> np.ndarray:     return self._ofVar (var.ALPHA)

    @property
    def _pre_stall_branch (self) -> np.ndarray:
        """
        alpha of self's pre-stall lift branch (cl_min to cl_max) - cached since self's
        alpha/cl never change once loaded. The same grid polar is typically the left or
        right bracket side of many different Polar_Interpolated constructions (e.g.
        across opPoints/viscous-loop iterations of a T2 polar), so this avoids redoing
        the branch search for each of them.
        """
        if self._pre_stall_branch_cache is None:
            self._pre_stall_branch_cache = _compute_pre_stall_branch (self)
        return self._pre_stall_branch_cache

    @property
    def cl (self) -> np.ndarray:        return self._ofVar (var.CL)

    @property
    def cd (self) -> np.ndarray:        return self._ofVar (var.CD)

    @property
    def cdp (self) -> np.ndarray:       return self._ofVar (var.CDP)

    @property
    def cdf (self) -> np.ndarray:       return self._ofVar (var.CDF)

    @property
    def glide (self) -> np.ndarray:     return self._ofVar (var.GLIDE)

    @property
    def sink (self) -> np.ndarray:      return self._ofVar (var.SINK)

    @property
    def re_calc (self) -> np.ndarray:   return self._ofVar (var.RE_CALC)

    @property
    def cm (self) -> np.ndarray:        return self._ofVar (var.CM)

    @property
    def cp_min (self) -> np.ndarray:    return self._ofVar (var.CP_MIN)

    @property
    def xtrt (self) -> np.ndarray:      return self._ofVar (var.XTRT)

    @property
    def xtrb (self) -> np.ndarray:      return self._ofVar (var.XTRB)

    @property
    def xtr (self) -> np.ndarray:       return self._ofVar (var.XTR)

    @property
    def bubble_top (self) -> np.ndarray:
        return self._ofVar (var.BUBBLE_TOP)

    @property
    def bubble_bot (self) -> np.ndarray:
        return self._ofVar (var.BUBBLE_BOT)

    @property
    def nf_confidence (self) -> np.ndarray: return self._ofVar (var.NF_CONFIDENCE)


    @property
    def xtript_end_idx (self) -> int | None:
        """ 
        Last index where forced transition on top side is active.
        Forced region: [0:idx+1], Natural region: [idx+1:]
        Returns None if not defined.
        """

        if self.xtrt is None or len(self.xtrt) == 0 or self._xtript is None:
            return None

        # sanity - first xtrt value must be equal forced transition
        if not np.isclose(self.xtrt[0], self._xtript, atol=1e-5):
            return None

        # find last polar point with xtrt == forced transition
        for i, xtrt in enumerate (self.xtrt):
            if not np.isclose(xtrt, self._xtript, atol=1e-5):
                return i-1
        return None


    @property
    def xtripb_start_idx (self) -> int | None:
        """
        First index where forced transition on bottom side starts.
        Natural region: [0:idx], Forced region: [idx:]
        Returns None if not defined.
        """
        if self.xtrb is None or len(self.xtrb) == 0 or self._xtripb is None:
            return None

        # no sanity as xfoil shows bug here - sometimes last xtrb value isn't equal forced transition

        # find first polar point with xtrb == forced transition
        for i, xtrb in enumerate (self.xtrb):
            if np.isclose(xtrb, self._xtripb, atol=1e-5):
                return i
        return None


    @property
    def has_bubble_top (self) -> bool:
        """ True if bubble top side is defined in any polar point """
        bubble_top = self._values.get (var.BUBBLE_TOP)
        return bool (bubble_top is not None and any (bubble_top))        
    
    @property
    def has_bubble_bot (self) -> bool:  
        """ True if bubble bot side is defined in any polar point """
        bubble_bot = self._values.get (var.BUBBLE_BOT)
        return bool (bubble_bot is not None and any (bubble_bot))


    def is_bubble_top_turbulent_separated_at (self, index: int) -> bool:
        """True if the top-side bubble at index is turbulent separated."""

        if index < 0 or index >= len (self.xtrt):
            return False

        bubble = self.bubble_top[index]
        if bubble:
            _, x_end = bubble
            return x_end >= min (1.0, self.xtrt[index] + 0.02) and self.xtrt[index] < 1.0
        else:
            return False


    def is_bubble_bot_turbulent_separated_at (self, index: int) -> bool:
        """True if the bottom-side bubble at index is turbulent separated."""

        if index < 0 or index >= len (self.xtrb):
            return False

        bubble = self.bubble_bot[index]
        if bubble:
            _, x_end = bubble
            return x_end >= min (1.0, self.xtrb[index] + 0.02) and self.xtrb[index] < 1.0
        else:
            return False


    @property
    def min_cd (self) -> Polar_Point:
        """ returns a Polar_Point at min cd - or None if not valid"""
        if np.any(self.cd):
            ip = np.argmin (self.cd)
            return self.point_at (ip)


    @property
    def max_glide (self) -> Polar_Point:
        """ returns a Polar_Point at max glide - or None if not valid"""
        if np.any(self.glide):
            ip = np.argmax (self.glide)
            return self.point_at (ip)

    @property
    def max_cl (self) -> Polar_Point:
        """ returns a Polar_Point at max cl - or None if not valid"""
        if np.any(self.cl):
            ip = np.argmax (self.cl)
            return self.point_at (ip)

    @property
    def min_cl (self) -> Polar_Point:
        """ returns a Polar_Point at min cl - or None if not valid"""
        if np.any(self.cl):
            ip = np.argmin (self.cl)
            return self.point_at (ip)


    @property
    def alpha0_lr (self) -> float:
        """ 
        alpha at cl=0 from linear regression of polar of alpha range around alpha0
            Use forced transition at 0.05 on upper and lower for good results
            ! no advantage in this case to alpha0 (linear interpolation)  !
        """
        if not np.any(self.cl) or not np.any(self.alpha): return None

        # define mask range around alpha0 for linear regression
        alpha_min = self.alpha0 - 2.0
        alpha_max = self.alpha0 + 4.0
        mask = (self.alpha >= alpha_min) & (self.alpha <= alpha_max)
        if np.sum(mask) < 2: return None                     # not enough points for linear regression

        cl_lr    = self.cl[mask]
        alpha_lr = self.alpha[mask]

        # do linear regression
        a, b = np.polyfit(alpha_lr, cl_lr, 1)
        alpha0_lr = -b / a

        return round(alpha0_lr, 2)


    @property
    def alpha0 (self) -> float:
        """ 
        alpha at cl=0 from linear interpolation of polar for cl=0
            Use forced transition at 0.05 on upper and lower for good results!
        """
        if np.any(self.cl) and np.any(self.alpha):
            return self.get_interpolated (var.CL, 0.0, var.ALPHA)
        else: 
            return None


    @property
    def cm_0 (self) -> float:
        """ returns cm at alpha=0 - or None if not valid"""
        if np.any(self.cm) and np.any(self.alpha):
            return self.get_interpolated (var.ALPHA, 0.0, var.CM)
        else:
            return None



    def ofVars (self, xyVars: Tuple[var, var]):
        """ returns x,y polar of the tuple xyVars"""
    
        if isinstance(xyVars, tuple):
            x = self._ofVar (xyVars[0])
            y = self._ofVar (xyVars[1])
        else:
            x, y = np.array([]), np.array([])
        return x,y 


    DELTA_MIN_FRACTION = 0.1                    # relative glide / sink deviation only above this fraction of the max 

    def deviation_from (self, ref_polar: 'Polar', 
                        delta_vars: Tuple[var, var] | None) -> tuple[np.ndarray, np.ndarray, bool]:
        """
        Return deviation of self to a reference polar.

        Args:
            ref_polar: The reference polar to compare against.
            delta_vars: Tuple containing the base variable and the comparison variable.

        Returns:
            (base, deviation, is_relative), with a boolean identifying relative values.
            CD, CDP, CDF, glide and sink use (current - reference) / reference;
            other quantities use current - reference in their original units.
            Relative samples with near-zero references are returned as NaN - for glide and sink 
            this is everything below DELTA_MIN_FRACTION of the maximum reference value.
            With cl as base only the range of both polars up to stall is compared, 
            see Polar_Comparison.MIN_SLOPE_FRACTION - samples outside are NaN.
            Missing delta_vars returns empty arrays and is_relative=False.
        """

        if delta_vars is None:
            return np.array([]), np.array([]), False

        base_var, value_var = delta_vars
        base, current, reference = Polar_Comparison (self, ref_polar).deviation (base_var, value_var)

        reference_min = {
            var.CD:    1e-8,
            var.CDP:   1e-8,
            var.CDF:   1e-8,
            var.GLIDE: 0.05,
            var.SINK:  0.05,
        }.get (value_var)

        if reference_min is None:
            return base, current - reference, False

        valid = np.isfinite (current) & np.isfinite (reference)
        valid &= reference > reference_min

        # glide and sink run through zero - relative deviation only where the reference is significant
        if value_var in (var.GLIDE, var.SINK) and np.any (valid):
            valid &= reference >= self.DELTA_MIN_FRACTION * np.max (reference[valid])

        relative = np.full (current.shape, np.nan)
        np.divide (current - reference, reference, out=relative, where=valid)
        return base, relative, True


    def _ofVar (self, polar_var: var) -> np.ndarray:
        """ return cached values for a polar variable """
        return self._values.get (polar_var, np.array([]))
        

    def get_interpolated (self, xVar : var, xVal : float, yVar : var,
                          allow_outside_range = False) -> float:
        """
        Interpolates yVar in polar (xVar, yVar) - returns None if not successful
           allow_outside_range = True will return the y value at the boundaries 
        """

        if not self.isLoaded: return None

        xVals = self._ofVar (xVar)
        yVals = self._ofVar (yVar)

        # find the index in xVals which is right before x
        i = bisection (xVals, xVal)
        
        # now interpolate the y-value  
        if i < (len(xVals) - 1) and i >= 0:
            x1 = xVals[i]
            x2 = xVals[i+1]
            y1 = yVals[i]
            y2 = yVals[i+1]
            y = interpolate (x1, x2, y1, y2, xVal)
            y = round (y,5) if yVar == var.CD else round(y,3)

        elif allow_outside_range:
            if xVar == yVar:                                # e.g. alpha interpolatted in alpha 
                y = xVal 
            else:
                y = yVals[0] if i < 0 else yVals[-1]        # all other cases take the boundary value

        else: 
            y = None

        return y




    def get_interpolated_point (self, xVar : var, xVal : float, allow_outside_range = False) -> Polar_Point:
        """
        Returns an interpolated Polar_Point for xVar at xVal.
            If not successful, None is returned.
        allow_outside_range = True will return the point at the boundaries"""

        if not self.isLoaded: return None

        point_values = {xVar: xVal}

        # do not interpolate self 
        vars =  [var.CL, var.CD, var.CDP, var.ALPHA, var.CM, var.CP_MIN, var.XTRT, var.XTRB]
        if xVar in vars: vars.remove(xVar)

        # set other polar variables interpolated
        for yVar in vars:

            yVal = self.get_interpolated (xVar, xVal, yVar, allow_outside_range=allow_outside_range)

            if yVal is None:
                return None                                     # no interpolation possible     

            point_values[yVar] = yVal

        return Polar_Point.from_values (
            alpha = point_values.get (var.ALPHA),
            cl = point_values.get (var.CL),
            cd = point_values.get (var.CD),
            cdp = point_values.get (var.CDP),
            cm = point_values.get (var.CM),
            cp_min = point_values.get (var.CP_MIN),
            xtrt = point_values.get (var.XTRT),
            xtrb = point_values.get (var.XTRB),
        )


    @property
    def info_as_html (self) -> str:
        """ polar key values as HTML table for the click-info tooltip """

        def row (label: str, value: str, label_at : str=None, value_at: str=None) -> str:
            return (f"<tr>"
                    f"<td style='padding-right: 5px'>{label}</td>"
                    f"<td style='padding-right:10px'>{value}</td>"
                    f"<td style='padding-right: 5px'>{'at'     if label_at is not None else ''}</td>"
                    f"<td style='padding-right: 5px'>{label_at if label_at is not None else ''}</td>"
                    f"<td style='padding-right: 5px'>{value_at if value_at is not None else ''}</td>"
                    f"</tr>")

        def fmt (value, spec: str, unit: str = "") -> str:
            return "-" if value is None else f"{value:{spec}}{unit}"

        rows = []
        max_cl, min_cd, max_glide = self.max_cl, self.min_cd, self.max_glide
        if max_cl is not None:
            rows.append (row ("cl_max",    fmt (max_cl.cl, ".2f"),       "alpha", fmt (max_cl.alpha, ".2f", "°")))
        if min_cd is not None:
            rows.append (row ("cd_min",    fmt (min_cd.cd, ".5f"),       "cl",    fmt (min_cd.cl, ".2f")))
        if max_glide is not None:
            rows.append (row ("cl/cd max", fmt (max_glide.glide, ".1f"), "cl",    fmt (max_glide.cl, ".2f")))
        rows.append (row ("cm_0",    fmt (self.cm_0, ".3f")))
        rows.append (row ("alpha_0", fmt (self.alpha0, ".2f", "°")))

        html  = f"<b>{self.polar_set.airfoil.fileName}</b><br>"""
        html += f"{self.name}<br>"""
        html += f"<table>{''.join(rows)}</table>"
        return html



    #--------------------------------------------------------
   

    def load_polar (self):
        """ 
        Loads self from an existing Xfoil polar file.
            NeuralFoil polars have no file - they are evaluated by a Polar_Task.

        If loading could be done or error occurred, isLoaded will be True 
        """

        if self.isLoaded or not self.is_xfoil: return 

        try: 
            path = self.polar_set.airfoil_pathFileName_abs
            data_set = Worker.load_polar_data_set (path, self.as_meta())
            if data_set:
                self._import_from_data_set (data_set)
                logger.debug (f'{self} loaded for {self.polar_set.airfoil}') 

        except (RuntimeError) as exc:  

            self.set_error_reason (str(exc))                # polar will be 'loaded' with error
            logger.error (f'{self} load failed: {exc}')


    def unload (self):
        """ unloads self - clears cached polar values """
        self._values.clear ()
        self._error_reason = None
        self._airfoil_as_CST = None                         # lazy loaded CST representation will be cleared too


    def _import_from_data_set (self, data_set: Polar_Data_Set):
        """
        Map backend-agnostic polar DTO payload into cached arrays.
        """

        self._validate_data_set_meta (data_set)

        if not data_set.rows:
            raise RuntimeError("Could not map polar dataset")

        self._values.clear ()

        n_points = len (data_set.rows)

        self._values[var.ALPHA] = np.empty (n_points)
        self._values[var.CL] = np.empty (n_points)
        self._values[var.CD] = np.empty (n_points)
        self._values[var.CDP] = np.empty (n_points)
        self._values[var.CM] = np.empty (n_points)
        self._values[var.CP_MIN] = np.empty (n_points)
        self._values[var.XTRT] = np.empty (n_points)
        self._values[var.XTRB] = np.empty (n_points)
        self._values[var.BUBBLE_TOP] = np.empty (n_points, dtype=object)
        self._values[var.BUBBLE_BOT] = np.empty (n_points, dtype=object)
        self._values[var.NF_CONFIDENCE] = np.empty (n_points)

        for i, row in enumerate (data_set.rows):
            self._values[var.ALPHA][i] = row.alpha
            self._values[var.CL][i] = row.cl
            self._values[var.CD][i] = row.cd
            self._values[var.CDP][i] = row.cdp if row.cdp is not None else np.nan
            self._values[var.CM][i] = row.cm
            self._values[var.CP_MIN][i] = row.cp_min if row.cp_min is not None else np.nan
            self._values[var.XTRT][i] = row.xtrt
            self._values[var.XTRB][i] = row.xtrb
            self._values[var.BUBBLE_TOP][i] = (row.bubble_top.x_start, row.bubble_top.x_end) if row.bubble_top else None
            self._values[var.BUBBLE_BOT][i] = (row.bubble_bot.x_start, row.bubble_bot.x_end) if row.bubble_bot else None
            self._values[var.NF_CONFIDENCE][i] = row.nf_confidence if row.nf_confidence is not None else np.nan

        cl = self._values[var.CL]
        cd = self._values[var.CD]
        cdp = self._values[var.CDP]
        xtrt = self._values[var.XTRT]
        xtrb = self._values[var.XTRB]

        self._values[var.CDF] = cd - cdp
        self._values[var.XTR] = (xtrt + xtrb) / 2

        glide = np.zeros (n_points)
        glide_mask = (cd != 0.0) & (cl != 0.0)
        glide[glide_mask] = np.round (cl[glide_mask] / cd[glide_mask], 3)
        self._values[var.GLIDE] = glide

        sink = np.zeros (n_points)
        sink_mask = (cd > 0.0) & (cl >= 0.0)
        sink[sink_mask] = np.round (cl[sink_mask] ** 1.5 / cd[sink_mask], 3)
        self._values[var.SINK] = sink

        if self.type == polarType.T2:
            re_calc = np.zeros (n_points)
            if self.re:
                re_mask = cl != 0.0
                re_calc[re_mask] = self.re / np.sqrt (np.abs (cl[re_mask]))
        else:
            re_calc = np.full (n_points, self.re if self.re else 0.0)
        self._values[var.RE_CALC] = re_calc


    def _validate_data_set_meta (self, data_set: Polar_Data_Set):
        """Validate DTO metadata against this Polar definition where available."""

        my  = self.as_meta()
        got = data_set.meta
        mismatches = []

        if my.re is not None and got.re is not None and \
                int (round (my.re / 1000)) != int (round (got.re / 1000)):
            mismatches.append (f"Re {my.re} ≠ {got.re}")
        if my.ma         != got.ma:          mismatches.append (f"Ma {my.ma} ≠ {got.ma}")
        if my.polar_type != got.polar_type:  mismatches.append (f"type {my.polar_type} ≠ {got.polar_type}")
        if my.ncrit      != got.ncrit:       mismatches.append (f"Ncrit {my.ncrit} ≠ {got.ncrit}")
        if my.xtript     != got.xtript:      mismatches.append (f"xtript {my.xtript} ≠ {got.xtript}")
        if my.xtripb     != got.xtripb:      mismatches.append (f"xtripb {my.xtripb} ≠ {got.xtripb}")
        if got.flap_angle is not None and my.flap_angle != got.flap_angle:
            mismatches.append (f"flap_angle {my.flap_angle} ≠ {got.flap_angle}")
        if got.x_flap is not None and my.x_flap != got.x_flap:
            mismatches.append (f"x_flap {my.x_flap} ≠ {got.x_flap}")
        if got.y_flap is not None and my.y_flap != got.y_flap:
            mismatches.append (f"y_flap {my.y_flap} ≠ {got.y_flap}")

        if mismatches:
            msg = f"Polar Data Set does not match: {', '.join(mismatches)}"
            logger.error (msg)
            raise RuntimeError (msg)




def _compute_pre_stall_branch (polar) -> np.ndarray:
    """
    polar's pre-stall lift branch (alpha from cl_min to cl_max) - the expensive part of
    Polar_Interpolated._build_alpha_mapping (argmin/argmax branch search). Shared by
    Polar._pre_stall_branch and Polar_Interpolated._pre_stall_branch, each caching their
    own result since a polar's alpha/cl never change once loaded.
    """
    alpha, cl = np.asarray (polar.alpha), np.asarray (polar.cl)
    if not alpha.size:
        raise ValueError ("Cannot interpolate an empty polar")

    # cl_min of the pre-stall branch is searched only *before* cl_max - a real polar
    # extending into deep stall commonly has cl crashing below its low-alpha cl at high
    # alpha (post-stall), which would otherwise be mis-picked as the global argmin and
    # put index_min after index_max
    index_max = int (np.argmax (cl))
    index_min = int (np.argmin (cl[:index_max + 1])) if index_max > 0 else 0

    if index_min >= index_max:
        raise ValueError (
            f"{polar}: no pre-stall branch from cl_min to cl_max "
            f"(alpha {alpha[0]:.1f}..{alpha[-1]:.1f}°, cl {cl.min():.3f}..{cl.max():.3f})")

    return alpha[index_min:index_max + 1]


#------------------------------------------------------------------------------


class Polar_Interpolated:
    """
    Airfoil polar interpolated between two existing polars.

    Blends the aerodynamic coefficients of two polars along an arbitrary bracket
    value - e.g. chord (to interpolate a polar between two spanwise wing sections)
    or Re (to interpolate a polar between two Reynolds-bracketing T1 polars of the
    same airfoil). Both a linear and a logarithmic fraction of the bracket value
    are computed, as the logarithmic one better approximates the non-linear
    dependency of a polar on Reynolds number.

    self is an immutable, lightweight result object - a new instance is created
    for each bracket value to interpolate at.
    """

    def __init__ (self, polar_left: 'Polar', polar_right: 'Polar',
                  value_left: float, value_right: float, value_target: float,
                  clamped: bool = False):

        # sanity - a NaN bracket value here always originates further upstream (e.g. a
        # NaN cl feeding a Re-from-cl calculation) - fail fast with a clear, actionable
        # message instead of silently propagating NaN into alpha/cl and failing deep
        # inside _build_alpha_mapping with a confusing, hard to trace error
        if not (np.isfinite (value_left) and np.isfinite (value_right) and np.isfinite (value_target)):
            raise ValueError (
                f"Cannot interpolate between {polar_left} and {polar_right}: "
                f"non-finite bracket value (left={value_left}, right={value_right}, target={value_target})")

        self._polar_left  = polar_left
        self._polar_right = polar_right
        self._clamped     = clamped

        dv = value_right - value_left
        is_valid_log = value_left > 0.0 and value_right > 0.0 and value_target > 0.0 and dv != 0.0

        # linear fraction of value_target between value_left and value_right
        self._fraction     = (0.0 if dv == 0.0 else (value_target - value_left) / dv)

        # logarithmic fraction - handles the non-linear dependency of Reynolds number and polar
        self._fraction_log = (self._fraction if not is_valid_log else
                               (np.log (value_target) - np.log (value_left)) / (np.log (value_right) - np.log (value_left)))

        self._alpha  = None
        self._cl     = None
        self._cd     = None
        self._cdp    = None
        self._cm     = None
        self._cp_min = None
        self._xtrt   = None
        self._xtrb   = None

        self._pre_stall_branch_cache = None                 # lazy, see Polar._pre_stall_branch
        self._branch_mask_cache      = None                 # lazy, see _branch_mask property

        # sanity - polars must be loaded
        if not polar_left.isLoaded or not polar_right.isLoaded:
            raise ValueError ("polars must be loaded")

        # interpolate main aerodynamic coefficients
        self._alpha, self._alpha_left, self._alpha_right = self._build_alpha_mapping ()
        self._cl = self._interpolate_values (var.CL, log=True)
        self._cd = self._interpolate_values (var.CD, log=True)


    def __repr__(self) -> str:
        # overwrite to get a nice print string
        return f"<{type(self).__name__} at {self._fraction:.2f} >"


    @classmethod
    def from_grid (cls, grid_polars: list['Polar'], re_target: float) -> 'Polar_Interpolated':
        """
        Build a Polar_Interpolated for re_target from a (not necessarily sorted) list of
        grid polars, each defining its own Re (T1) or Re*sqrt(cl) (T2) via .re.

        If re_target falls outside the grid's covered range, it is clamped to the nearest
        covered edge polar - see the clamped property to detect this.
        """

        if len (grid_polars) < 2:
            raise ValueError ("from_grid needs at least two grid polars to bracket")

        re_min, re_max = grid_polars[0].re, grid_polars[-1].re
        clamped_target = min (max (re_target, re_min), re_max)

        # find the bracketing pair - last polar (before the final one) whose re is <= clamped_target
        index = 0
        for i, polar in enumerate (grid_polars[:-1]):
            if polar.re <= clamped_target:
                index = i
            else:
                break

        polar_left, polar_right = grid_polars[index], grid_polars[index + 1]

        return cls (polar_left, polar_right, polar_left.re, polar_right.re, clamped_target,
                    clamped=(clamped_target != re_target))


    @property
    def isLoaded (self) -> bool:
        """Always True - a successfully constructed instance is always fully resolved,
        so self can itself be used as a Polar-like input to another Polar_Interpolated
        (e.g. Re-bracket-interpolated per section, then chord-interpolated across sections)."""
        return True


    @property
    def error_occurred (self) -> bool:
        """Always False - construction raises instead of producing a failed instance."""
        return False


    @property
    def error_reason (self) -> str | None:
        return None


    @property
    def clamped (self) -> bool:
        """True if the requested value_target had to be clamped to the nearest covered grid edge."""
        return self._clamped


    @property
    def polar_left (self) -> 'Polar':
        """The lower-bracket source polar."""
        return self._polar_left


    @property
    def polar_right (self) -> 'Polar':
        """The upper-bracket source polar."""
        return self._polar_right


    def _build_alpha_mapping (self) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Align pre-stall alpha ranges from cl_min (0) to cl_max (1)."""

        branch_left  = self._polar_left._pre_stall_branch
        branch_right = self._polar_right._pre_stall_branch

        # at an exact bracket edge (fraction_log == 0 or 1 - e.g. a from_grid clamp, or
        # the target matching a grid point exactly), the result must exactly reproduce
        # that side's own pre-stall curve - skip interpolation entirely rather than
        # needing both sides' native points on one shared grid just to cover this case
        if self._fraction_log == 0.0:
            return branch_left, branch_left, branch_left
        if self._fraction_log == 1.0:
            return branch_right, branch_right, branch_right

        normalized_left  = (branch_left  - branch_left[0])  / (branch_left[-1]  - branch_left[0])
        normalized_right = (branch_right - branch_right[0]) / (branch_right[-1] - branch_right[0])

        # interpolate using each branch's own real normalized-position-to-alpha mapping,
        # not just its two endpoints - the branch's own points are not evenly spaced in
        # normalized position, so a 2-point linear map mis-locates alpha at the other
        # branch's normalized positions (visible as a few tenths of a degree of alpha
        # misalignment, which then propagates into a few percent of cd/cm error).
        if len (branch_left) >= len (branch_right):
            normalized  = normalized_left
            alpha_left  = branch_left
            alpha_right = np.interp (normalized, normalized_right, branch_right)
        else:
            normalized  = normalized_right
            alpha_right = branch_right
            alpha_left  = np.interp (normalized, normalized_left, branch_left)

        alpha = alpha_left + self._fraction_log * (alpha_right - alpha_left)

        return alpha, alpha_left, alpha_right


    def _interpolate_values (self, polar_var: var, log: bool = False) -> np.ndarray:
        """
        Interpolate the given polar variable between the left and right polars.
        - either logarithmic interpolation or linear based on the bracket fraction
        """
        fraction = self._fraction_log if log else self._fraction
        values_left  = np.interp (self._alpha_left, self._polar_left.alpha,
                                 self._polar_left._ofVar (polar_var))
        values_right = np.interp (self._alpha_right, self._polar_right.alpha,
                                  self._polar_right._ofVar (polar_var))
        return values_left + fraction * (values_right - values_left)


    @property
    def alpha (self) -> np.ndarray:
        return self._alpha

    @property
    def _pre_stall_branch (self) -> np.ndarray:
        """alpha of self's pre-stall branch - cached, see Polar._pre_stall_branch.
        Typically used once here (self is usually a fresh, short-lived blend), but
        checked once and reused just the same for consistency in case self is ever
        itself reused as a bracket source."""
        if self._pre_stall_branch_cache is None:
            self._pre_stall_branch_cache = _compute_pre_stall_branch (self)
        return self._pre_stall_branch_cache

    @property
    def cl (self) -> np.ndarray:
        return self._cl

    @property
    def cd (self) -> np.ndarray:
        return self._cd

    @property
    def cdp (self) -> np.ndarray:
        if self._cdp is None:
            self._cdp = self._interpolate_values (var.CDP)
        return self._cdp

    @property
    def cm (self) -> np.ndarray:
        if self._cm is None:
            self._cm = self._interpolate_values (var.CM)
        return self._cm

    @property
    def cp_min (self) -> np.ndarray:
        if self._cp_min is None:
            self._cp_min = self._interpolate_values (var.CP_MIN)
        return self._cp_min

    @property
    def xtrt (self) -> np.ndarray:
        if self._xtrt is None:
            self._xtrt = self._interpolate_values (var.XTRT)
        return self._xtrt

    @property
    def xtrb (self) -> np.ndarray:
        if self._xtrb is None:
            self._xtrb = self._interpolate_values (var.XTRB)
        return self._xtrb


    def _ofVar (self, polar_var: var) -> np.ndarray:
        """Return values for a polar variable - mirrors Polar._ofVar, including derived ones.

        Dispatches with if/elif (not a dict) so only the requested, possibly lazily
        computed property is evaluated - building an eager dict would force every lazy
        property (cdp, cm, cp_min, xtrt, xtrb), which can fail for polars missing that data.
        """

        if polar_var == var.ALPHA:   return self.alpha
        if polar_var == var.CL:      return self.cl
        if polar_var == var.CD:      return self.cd
        if polar_var == var.CDP:     return self.cdp
        if polar_var == var.CM:      return self.cm
        if polar_var == var.CP_MIN:  return self.cp_min
        if polar_var == var.XTRT:    return self.xtrt
        if polar_var == var.XTRB:    return self.xtrb

        with np.errstate (divide='ignore', invalid='ignore'):
            if polar_var == var.GLIDE:
                return np.where (self.cd != 0.0, self.cl / self.cd, 0.0)
            if polar_var == var.SINK:
                return np.where ((self.cd > 0.0) & (self.cl >= 0.0),
                                 np.abs (self.cl) ** 1.5 / self.cd, 0.0)

        return np.array ([])


    def ofVars (self, xyVars: tuple[var, var]) -> tuple[np.ndarray, np.ndarray]:
        """Return x,y arrays for the tuple xyVars - mirrors Polar.ofVars."""
        return self._ofVar (xyVars[0]), self._ofVar (xyVars[1])


    @property
    def alpha0 (self) -> float | None:
        finite_samples = np.isfinite (self.alpha) & np.isfinite (self.cl)
        if not finite_samples.any():
            raise ValueError (f"{self}: Cannot estimate alpha0 without finite pre-stall samples")

        alpha0 = self._interpolate_at_cl (0.0, self.alpha)
        if alpha0 is not None:
            return alpha0

        branch_mask = self._branch_mask & finite_samples
        if not branch_mask.any():
            raise ValueError (f"{self}: Cannot estimate alpha0 without finite pre-stall samples")

        index = np.flatnonzero (branch_mask)[np.argmin (np.abs (self.cl[branch_mask]))]
        logger.warning (f"{self}: CL=0 is outside polar; estimating alpha0")
        return float (self.alpha[index] - self.cl[index] / INVISCID_LIFT_SLOPE)

    @property
    def cl_max (self) -> float | None:
        return float (np.max (self.cl)) if len (self.cl) else None

    @property
    def cl_min (self) -> float | None:
        return float (np.min (self.cl)) if len (self.cl) else None

    @property
    def alpha_max (self) -> float | None:
        if not len (self.cl):
            return None
        return float (self.alpha [np.argmax (self.cl)])

    def cd_at_cl (self, cl: float) -> float | None:
        return self._interpolate_at_cl (cl, self.cd)

    def cm_at_cl (self, cl: float) -> float | None:
        return self._interpolate_at_cl (cl, self.cm)

    def xtr_at_cl (self, cl: float) -> tuple[float | None, float | None]:
        """Return the transition points xtrt and xtrb at a given cl."""
        xtrt = self._interpolate_at_cl (cl, self.xtrt)
        xtrb = self._interpolate_at_cl (cl, self.xtrb)
        return xtrt, xtrb


    @property
    def _branch_mask (self) -> np.ndarray:
        """Mask of samples on the increasing-lift branch, strictly increasing in cl."""

        if self._branch_mask_cache is None:
            i_min, i_max = int (np.argmin (self.cl)), int (np.argmax (self.cl))
            cl       = self.cl[i_min:i_max + 1]
            prev_max = np.maximum.accumulate (np.r_[-np.inf, cl[:-1]])
            increasing_cl_mask = cl > prev_max
            branch_mask = np.zeros (self.cl.shape, dtype=bool)
            branch_mask[i_min:i_max + 1] = increasing_cl_mask
            self._branch_mask_cache = branch_mask
        return self._branch_mask_cache


    def _interpolate_at_cl (self, cl: float, values: np.ndarray) -> float | None:
        """Interpolate on the increasing-lift branch, excluding post-stall points."""

        if not len (self.cl) or not np.isfinite (cl):
            return None

        branch_mask = self._branch_mask
        val = np.interp (cl, self.cl[branch_mask], values[branch_mask], left=np.nan, right=np.nan)
        return float (val) if np.isfinite (val) else None


#------------------------------------------------------------------------------


class Polar_Task:
    """ 
    Abstract Task to generate polars of an airfoil - use Polar_Task.create to get one 
    May generate many polars having compatible settings (ncrit, type, ...)

        Polar_Task_Xfoil        asynchronous by a Worker process - registered in instances, 
                                polled by WatchDog
        Polar_Task_NeuralFoil   synchronous - polars are loaded when run() returns

    Airfoil 
        |--- Polar_Set 
                |--- Polar    <-- Polar_Definition
                |--- Polar_Task
    """

    instances : list ['Polar_Task_Xfoil'] = []          # running async tasks - polled by WatchDog

    def __init__(self, polar: Polar):

        self._polars : list[Polar] = [polar]            # my polars to generate - first one defines settings
        self._finalized  = False                        # task has done the job  


    @staticmethod
    def create (polar : Polar) -> 'Polar_Task':
        """ factory - returns a new task for the backend of polar"""

        if polar.is_neuralfoil:
            return Polar_Task_NeuralFoil (polar)
        else:
            return Polar_Task_Xfoil (polar)


    def __repr__(self) -> str:
        """ nice representation of self """
        p0 = self._polars[0] if self._polars else None
        if p0 is None:
            return f"<{type(self).__name__} finalized>"
        flap_angles = [p.flap_def.flap_angle for p in self._polars if p.is_flapped]
        return f"<{type(self).__name__} of {p0.type} Re {[p.re for p in self._polars]} " + \
               f"Ma {[p.ma for p in self._polars]} Ncrit {p0.ncrit} Flap {flap_angles}>"

    #---------------------------------------------------------------

    @classmethod
    def get_instances (cls) -> list ['Polar_Task_Xfoil']:
        """ removes finalized instances and returns list of active (async) instances"""

        n_running   = 0 
        n_finalized = 0 

        for task in Polar_Task.instances [:]:                       # copy as we modify list 
            if task.isRunning():
                n_running += 1
            elif task._finalized:                                   # task finalized - remove from list 
                n_finalized += 1
                Polar_Task.instances.remove (task)

        if len (Polar_Task.instances):
            logger.debug (f"-- {cls.__name__} {len (Polar_Task.instances)} instances, {n_running} running, {n_finalized} finalized")

        return Polar_Task.instances


    @classmethod
    def get_polars_of_tasks (cls) -> list ['Polar']:
        """ list of all polars which are currently in (async) tasks"""

        polars = []

        for task in cls.get_instances():
            polars.extend (task._polars)
        return polars


    @classmethod
    def get_total_n_polars_running (cls) -> int:
        """ total number of polars being generated in all (async) tasks"""

        nPolarsRunning = 0

        for task in cls.get_instances():
            nPolarsRunning += task.n_polars_running
        return nPolarsRunning


    @classmethod
    def terminate_task_of_polar (cls, polar : Polar):
        """ if polar is in a Task, terminate Task"""

        for task in cls.get_instances():
            if polar in task._polars:
                task.terminate()


    @classmethod
    def terminate_instances_except_for (cls, airfoils):
        """ terminate all polar tasks except for 'airfoil' and Designs"""

        tasks = cls.get_instances () 

        for task in tasks: 

            airfoil = task._polars[0].polar_set.airfoil             # a bit complicated to get airfoil of task 

            if (not airfoil in airfoils) and (not airfoil.usedAsDesign): 
                task.terminate()                                    # will kill process 


    #---------------------------------------------------------------

    @property
    def n_polars (self) -> int:
        """ number of polars of self should generate"""
        return len(self._polars)

    @property
    def n_polars_running (self) -> int:
        """ number of polars of self which are still running"""
        return len ([polar for polar in self._polars if not polar.isLoaded])


    def isCompleted (self) -> bool:
        """ True if all polars of self are loaded"""
        return all (polar.isLoaded for polar in self._polars)


    def add_polar (self, polar : Polar) -> bool:
        """
        add (another) polar which fits for self (airfoil, polar type, ncrit, ... are the same)
        Returns True if polar is taken over by self
        """    

        if polar.isLoaded or polar in self._polars: return False
        if not self._is_compatible (polar): return False

        self._polars.append (polar)
        return True 


    def run (self):
        """ run self to generate polars - errors are set into the polars of self"""

        try:
            self._execute ()

        except Exception as exc:

            logger.warning (f"{self} - polar generation failed - error: {exc}")
            self._set_error_reason (str(exc))
            self.finalize ()


    def finalize (self):
        """ all polars generated - clean up """

        self._finalized = True 
        self._polars    = []


    def _is_compatible (self, polar : Polar) -> bool:
        """ True if polar can be generated together with the polars of self - to be overridden"""
        raise NotImplementedError


    def _execute (self):
        """ backend specific generation of polars - to be overridden"""
        raise NotImplementedError


    def _set_error_reason (self, reason : str):
        """ set error into all polars of self not loaded yet - they will be 'loaded'"""

        for polar in self._polars:
            if not polar.isLoaded:
                polar.set_error_reason (reason)



class Polar_Task_Xfoil (Polar_Task):
    """ 
    Task generating Xfoil polars asynchronously by a Worker process.
        Self is registered in Polar_Task.instances - the WatchDog loads polars when ready  
    """

    def __init__(self, polar: Polar):
        super().__init__(polar)

        self._myWorker   = None                         # Worker instance which does the job
        self._nPoints    = None                         # speed up polar generation with limited coordinate points
        self._airfoil_pathFileName_abs = polar.polar_set.airfoil_pathFileName_abs

        Polar_Task.instances.append (self) 


    def _is_compatible (self, polar : Polar) -> bool:
        """ 
        Polars of the same airfoil file with same type, ncrit, xtript, xtripb, specVar, valRange
            and flap hinge to allow Worker multi-threading 
        """

        p0 = self._polars[0]

        return polar.is_xfoil and \
               self._airfoil_pathFileName_abs == polar.polar_set.airfoil_pathFileName_abs and \
               p0.type == polar.type and p0.ncrit == polar.ncrit and \
               p0._xtript == polar._xtript and p0._xtripb == polar._xtripb and \
               p0.autoRange == polar.autoRange and \
               p0.specVar == polar.specVar and p0.valRange == polar.valRange and \
               Flap_Definition.have_same_hinge (p0.flap_def, polar.flap_def)


    def _execute (self):
        """ start Xfoil Worker asynchronously"""

        p0 = self._polars[0]
        flap_def = p0.flap_def

        self._myWorker = Worker ()

        self._myWorker.generate_polar (self._airfoil_pathFileName_abs, 
                    p0.type, 
                    [p.re for p in self._polars], 
                    [p.ma for p in self._polars], 
                    p0.ncrit, 
                    xtript=p0._xtript, xtripb=p0._xtripb,           # use instance variables to allow None
                    autoRange=p0.autoRange, spec=p0.specVar, 
                    valRange=p0.valRange, run_async=True,
                    flap_angle=[p.flap_def.flap_angle for p in self._polars if p.is_flapped], 
                    x_flap=flap_def.x_flap if flap_def else None, 
                    y_flap=flap_def.y_flap if flap_def else None, 
                    y_flap_spec=flap_def.y_flap_spec if flap_def else None, 
                    nPoints=self._nPoints)
        logger.debug (f"{self} started")


    def terminate (self):
        """ kill an active worker polar generation """
        if self._myWorker and self.isRunning():
            logger.warning (f"terminating {self}")
            self._myWorker.terminate()
        self.finalize ()


    def finalize (self):
        """ all polars generated - worker clean up """

        if self._myWorker:
            self._myWorker.finalize ()
            self._myWorker = None 

        super().finalize ()


    def isRunning (self) -> bool:
        """ is worker still running"""
        return self._myWorker.isRunning() if self._myWorker else False


    def load_polars (self) -> int:
        """ 
        Tries to load new generated of self polars of Worker
            Returns number of newly loaded polars
        """

        if self.isRunning():   return 0                           # if worker is still working return 

        # get worker returncode 
        worker_returncode = self._myWorker.finished_returncode if self._myWorker else 0

        nLoaded    = 0
        for polar in self._polars:

            if not polar.isLoaded:
                if worker_returncode:
                    # set error into polar - will be 'loaded'
                    polar.set_error_reason (self._myWorker.finished_errortext)
                else: 
                    # load - if error occurs, error_reason will be set 
                    polar.load_polar ()

                if polar.isLoaded: 
                    nLoaded += 1           

        return nLoaded



class Polar_Task_NeuralFoil (Polar_Task):
    """ 
    Task evaluating NeuralFoil polars synchronously - polars are loaded when run() returns.
        T1 polars differing only in Re are evaluated in one vectorized call.
        Self is never registered in Polar_Task.instances 
    """

    def __init__(self, polar: Polar):
        super().__init__(polar)

        self._batch_key = self._key (polar)


    @staticmethod
    def _key (polar : Polar) -> tuple:
        """ settings which have to be equal for a NeuralFoil batch of Re values"""
        meta = polar.as_meta ()
        return Neuralfoil_Evaluator.t1_batch_key (meta) + (meta.nf_model_size,)


    def _is_compatible (self, polar : Polar) -> bool:
        """ T1 polars of the same airfoil with all settings equal except Re"""

        p0 = self._polars[0]

        return polar.is_neuralfoil and \
               polar.polar_set is p0.polar_set and \
               p0.type == polarType.T1 and \
               self._batch_key == self._key (polar)


    def _execute (self):
        """ evaluate NeuralFoil synchronously and load polars of self"""

        p0    = self._polars[0]
        metas = [p.as_meta () for p in self._polars]

        if p0.type == polarType.T1:
            data_sets = Neuralfoil_Evaluator.get_polar_data_sets (p0.airfoil_as_CST, metas,
                                                                  model_size=p0.nf_model_size)
        else:
            data_sets = [Neuralfoil_Evaluator.get_polar_data_set (p0.airfoil_as_CST, metas[0],
                                                                  model_size=p0.nf_model_size)]

        if len (data_sets) != len (self._polars):
            raise RuntimeError ("NeuralFoil returned an incomplete polar batch")

        for polar, data_set in zip (self._polars, data_sets):
            try:
                polar._import_from_data_set (data_set)
                logger.debug (f'{polar} evaluated for {polar.polar_set.airfoil}') 
            except (RuntimeError, ValueError) as exc:
                polar.set_error_reason (str(exc))                   # polar will be 'loaded' with error
                logger.error (f"{polar} NeuralFoil load failed: {exc}")

        self.finalize ()
