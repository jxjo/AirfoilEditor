#!/usr/bin/env pythonnowfinished
# -*- coding: utf-8 -*-
"""  

    handle Xoptfoil2 input file 

    |-- Case_Xo2_Optimize       - a single case, define specs for an optimization 
        |-- Input               - proxy of the Xopfoil2 input file 

                                          
"""

from numbers                import Real
from operator               import attrgetter
from pathlib                import Path
from typing                 import TextIO, Callable

import f90nml                                       # fortran namelist parser

from ..base.common_utils    import * 

from .polar_set                 import * 
from .airfoil                   import Airfoil, GEO_BASIC, usedAs
from .geometry                  import geo_parm
from .geometry_bezier           import Geometry_Bezier
from .airfoil_examples          import Example



#-------------------------------------------------------------------------------
# Input file  
#-------------------------------------------------------------------------------


class Input_File:
    """ 
    Proxy to Xoptfoil2 input file, manage input data of an optimization      
    """

    INPUT_FILE_EXT = [".xo2", ".inp"]


    @staticmethod
    def files_in_dir (workingDir : str|None,
                      exclude_versions = False) -> list[str]: 
        """ 
        Returns list of xo2 input file path in directory workingDir
        All .inp and .xo2 files are collected 
        """

        if workingDir is None or not Path (workingDir).is_dir(): return []

        input_files = []

        for file in (p.name for p in Path (workingDir).iterdir()):
            extension = Path(file).suffix
            if not extension.lower() in Input_File.INPUT_FILE_EXT:
                continue
            if file.startswith("tmp~") :                         # ignore temporary polar generation files
                continue        
            if exclude_versions and '_v' in file:
                continue    
            input_files.append (file)
        return sorted (input_files, key=str.casefold)


    @staticmethod
    def is_xo2_input (pathFileName_abs : str) -> bool:
        """ True if fileName is a Xo2 input file - if workingDir is set, also do file check"""

        if not pathFileName_abs: return False

        fileName_ext = Path(pathFileName_abs).suffix
        for ext in Input_File.INPUT_FILE_EXT:
            if ext.lower() == fileName_ext.lower():
                return Path (pathFileName_abs).is_file()
        return False


    @staticmethod
    def fileName_of (airfoil : Airfoil) -> str:
        """ returns fileName of xo2 input file belonging to airfoil - or None if not existing"""

        for extension in Input_File.INPUT_FILE_EXT:
            pathFileName = Path (airfoil.pathName_abs) / (airfoil.fileName_stem + extension)
            if pathFileName.is_file():
                return airfoil.fileName_stem + extension
        return None 


    @staticmethod
    def new_fileName_version (input_fileName : str, workingDir=None) -> str:
        """ 
        returns new fileName of xo2 input file with _vXX appended. 
        """

        if not input_fileName: 
            raise ValueError (f"Input_fileName is missing")

        new_fileName = None 

        if (Path (workingDir) / input_fileName).is_file():

            fileName_stem = Path(input_fileName).stem
            fileName_ext  = Path(input_fileName).suffix

            # already a version number appended to fileName?
            digits =""
            for i in reversed(range(len(fileName_stem))):
                if fileName_stem[i].isdigit():
                    digits = fileName_stem[i] + digits
                else: 
                    break
            if digits and i > 0 and fileName_stem[i] == 'v':
                new_fileName = input_fileName
                new_version  = int(digits)
                # loop until unused version number is found 
                while (Path (workingDir) / new_fileName).is_file():
                    new_version +=  1
                    new_fileName = f"{fileName_stem[:i+1]}{new_version}{fileName_ext}"
            
            # no - create first version 
            if new_fileName is None: 
                new_fileName = f"{fileName_stem}_v1{fileName_ext}"

        return new_fileName


    # ---------------------------------------------


    def __init__(self, fileName: str, workingDir: str = '', is_new=False ):
        """
        """
        if not workingDir and fileName:                                         # ensure fileName is just basename
            workingDir = str (Path(fileName).parent)
            fileName   = Path(fileName).name

        self._workingDir = workingDir                                           # working dir of optimizer
        self._fileName   = fileName

        self._parse_error_text = None                                           # parse/load error text
        self._migration_warnings = []                                           # one-time migration notes for UI

        if not Path (self.pathFileName).exists() and not is_new:
            raise ValueError (f"Input file '{self.pathFileName}' doesn't exist")
        
        elif Path (self.pathFileName).is_file() and is_new:
            Path (self.pathFileName).unlink()                                   # there could be an old 'corpse'

        # read all the namelist group from nml_file
         
        self._init_nml (is_new=is_new)

        # save namelist dict as string for later change detection 

        if not self.has_parse_error:
            self.opPoint_defs.set_nml()                                         # dummy write to have same format
            self.nml_geometry_targets.geoTarget_defs.set_nml ()

        self._nml_file_str = str(self.nml_file)


    def _init_nml (self, is_new=False): 
        """" init and read all single namelist objects"""

        # fortran namelist of the input file  

        self._nml_file_dict = None                                              # f90nml namelist as dict 
        self._parse_error_text = None                                           # reset parse state per load
        self._migration_warnings = []                                           # reset per load

        # single namelists within the input file 

        self._nml_info                   = Nml_info (self)                      # added for AE
        self._nml_operating_conditions   = Nml_operating_conditions (self)
        self._nml_optimization_options   = Nml_optimization_options (self)
        self._nml_hicks_henne_options    = Nml_hicks_henne_options (self)
        self._nml_bezier_options         = Nml_bezier_options (self)
        self._nml_paneling_options       = Nml_paneling_options (self)
        self._nml_particle_swarm_options = Nml_particle_swarm_options (self)
        self._nml_xfoil_run_options      = Nml_xfoil_run_options (self)
        self._nml_curvature              = Nml_curvature (self)
        self._nml_constraints            = Nml_constraints (self)
        self._nml_geometry_targets       = Nml_geometry_targets (self)

        # Legacy, deprecated namelist group - no longer supported.
        self.nml_file.pop('camb_thick_options', None)

        # higher level objects based on input file definitions 

        self._airfoil_seed   = None                                             # seed Airfoil    
        self._airfoils_ref   = None                                             # optional reference airfoils in input file     
        self._opPoints_def   = None                                             # op Points definition in input file
        self._polar_defs     = None                                             # Polar definitions in input file
        self._geoTargets_def = None                                             # geo targets definition in input file

        # additional consistency 

        if not is_new and not self.has_parse_error:
            self.airfoil_seed                                                   # will check if exists, if not create Example                             
            self.airfoils_ref                                                   # will check if exists, if not empty list 

            if self.airfoil_seed.isBezierBased:
                self.set_airfoil_seed (self.airfoil_seed)                       # will asign control points of seed to shape functions


    @property
    def workingDir (self) -> str: 
        """ working dir of optimizer - absolut"""
        return self._workingDir
    
    def set_workingDir (self, aDir : str):
        self._workingDir = aDir 


    @property
    def outName(self) -> str:  
        """ name of input file without .inp - equals to final airfoil"""
        return Path(self.fileName).stem

    def set_outName (self, aStr: str):
        if aStr: 
            self._fileName = Path (aStr).stem + self.INPUT_FILE_EXT [0]

    @property
    def airfoil_final_fileName (self) -> str:  
        """ fileName of the the final airfoil created by Xo2"""
        return self.outName + '.dat'

    @property
    def airfoil_final_pathFileName (self) -> str:  
        """ fileName of the the final airfoil created by Xo2"""
        return str (Path (self.workingDir) / self.airfoil_final_fileName)

    @property
    def fileName(self) -> str:  
        """ name of xo2 input file including extension"""
        return self._fileName


    @property
    def pathFileName (self) -> str: 
        """returns the path of the input file rebuild from name """
        return str (Path (self.workingDir) / self.fileName)
    

    @property
    def nml_file (self) -> f90nml.Namelist:
        """ self as f90nml namelist object (dict) """

        if self._nml_file_dict is None: 
            if Path (self.pathFileName).is_file(): 
                parser = f90nml.Parser()
                parser.global_start_index = 1
                try: 
                    self._nml_file_dict = parser.read(self.pathFileName)   # fortran namelist as object  
                except Exception as e: 
                    # Fallback 1: retry with default parser settings for broader compatibility.
                    try:
                        self._nml_file_dict = f90nml.read(self.pathFileName)
                    except Exception as e2:
                        self._nml_file_dict = {}
                        msg = str(e2) if str(e2) else repr(e2)
                        self._set_parse_error(f'Namelist parse error: {msg}')
            else: 
                # new, not existing input file 
                self._nml_file_dict = {}    

        return self._nml_file_dict

    @property 
    def nml_info (self) -> 'Nml_info':
        return self._nml_info

    @property 
    def nml_operating_conditions (self) -> 'Nml_operating_conditions':
        return self._nml_operating_conditions

    @property 
    def nml_optimization_options (self) -> 'Nml_optimization_options':
        return self._nml_optimization_options

    @property 
    def nml_hicks_henne_options (self) -> 'Nml_hicks_henne_options':
        return self._nml_hicks_henne_options

    @property 
    def nml_bezier_options (self) -> 'Nml_bezier_options':
        return self._nml_bezier_options

    @property 
    def nml_paneling_options (self) -> 'Nml_paneling_options':
        return self._nml_paneling_options

    @property 
    def nml_particle_swarm_options (self) -> 'Nml_particle_swarm_options':
        return self._nml_particle_swarm_options

    @property 
    def nml_xfoil_run_options (self) -> 'Nml_xfoil_run_options':
        return self._nml_xfoil_run_options

    @property 
    def nml_curvature (self) -> 'Nml_curvature':
        return self._nml_curvature

    @property 
    def nml_constraints (self) -> 'Nml_constraints':
        return self._nml_constraints

    @property 
    def nml_geometry_targets (self) -> 'Nml_geometry_targets':
        return self._nml_geometry_targets

    @property
    def has_parse_error(self) -> bool:
        """True if the input file had a parse/load error."""
        return bool(self._parse_error_text)


    @property
    def parse_error_text(self) -> str | None:
        """Parse/load error text of the input file or None."""
        return self._parse_error_text


    def _set_parse_error(self, message: str):
        """Set parse/load error state for unified issue reporting."""
        self._parse_error_text = message
        logger.error(message)


    def get_issue_messages(self) -> dict[str, list[str]]:
        """Return current user-visible issues grouped by severity."""
        errors = [self.parse_error_text] if self.parse_error_text else []
        warnings = self._migration_warnings[:]
        return {"errors": errors, "warnings": warnings}


    def add_migration_warning(self, message: str):
        """Store one migration warning message to be shown once in the UI."""
        if message and message not in self._migration_warnings:
            self._migration_warnings.append(message)


    def pop_migration_warnings(self) -> list[str]:
        """Return and clear migration warning messages."""
        warnings = self._migration_warnings[:]
        self._migration_warnings = []
        return warnings


    @property
    def airfoil_seed (self) -> Airfoil:  
        """ seed airfoil as defined in input file"""

        # special handling - the airfoil file in input couldn't exist - avoid retry all the time 
        if self._airfoil_seed is None: 
            airfoil = None 
            airfoil_fileName  = self.nml_optimization_options.airfoil_file

            if airfoil_fileName:
                try: 
                    airfoil = Airfoil.onFileType (airfoil_fileName, workingDir=self.workingDir, geometry=GEO_BASIC)
                    airfoil.load()
                except:
                    logger.error (f"{airfoil_fileName} could not be read. Using Example airfoil")
            else: 
                logger.warning (f"Seed airfoil is missing in input file. Using Example airfoil.")

            if airfoil is None:
                airfoil = Example(workingDir=self.workingDir)
                airfoil.save ()

            airfoil.set_usedAs (usedAs.SEED)
            self._airfoil_seed = airfoil
        
        # ensure a default polar set 

        if self._airfoil_seed.polarSet is None: 
            polar_defs = self.opPoint_defs.polar_defs
            self._airfoil_seed.set_polarSet (Polar_Set (self._airfoil_seed, polar_def=polar_defs))

        return self._airfoil_seed

    
    def set_airfoil_seed (self, airfoil: Airfoil | str):  
        """ set new seed airfoil in input file"""

        if isinstance (airfoil, Airfoil): 
            self.nml_optimization_options.set_airfoil_file(airfoil.pathFileName)
        else:
            self.nml_optimization_options.set_airfoil_file(airfoil)

        # reset existing Airfoil - will be re-created 
        self._airfoil_seed = None

        # if seed is bezier, init shape Bezier with number of control points of seed as Xo2 will do it 
        if self.airfoil_seed.isBezierBased:

            geo : Geometry_Bezier = self.airfoil_seed.geo
            ncp_top = geo.upper.ncp
            ncp_bot = geo.lower.ncp
            self.nml_bezier_options.set_ncp_top (ncp_top)
            self.nml_bezier_options.set_ncp_bot (ncp_bot)

        # init reversals 
        if self.airfoil_seed.isReflexed:
            self.nml_curvature.set_max_curv_reverse_top (1)

        if self.airfoil_seed.isRearLoaded:
            self.nml_curvature.set_max_curv_reverse_bot (1)

        # Keep active constraints within current effective limits of new seed settings.
        self.nml_constraints.revalidate_to_seed()


    @property
    def airfoils_ref (self) -> list[Airfoil]:
        """ individual reference airfoils of this input file"""

        # cache list for performance 
        if self._airfoils_ref is None:

            self._airfoils_ref = []

            # get reference file names form info namelist of input file 
            for i, pathFileName in enumerate (self.nml_info.ref_airfoils_pathFileName):
                try: 
                    airfoil = Airfoil.onFileType (pathFileName, workingDir=self.workingDir, geometry=GEO_BASIC)
                    airfoil.load ()
                    if airfoil.isLoaded:
                        airfoil.set_property ("show", False)
                        airfoil.set_usedAs (usedAs.REF)
                        airfoil.set_scale_factor (self.nml_info.ref_airfoils_scale[i])
                        # polar_set in app to get complete set of polars
                        self._airfoils_ref.append (airfoil)
                except: 
                    logger.warning (f"{self.fileName} reference airfoil {pathFileName} not found or valid. Ignored.")

            # write back updated list of airfoils 
            self.airfoils_ref_set_nml ()

        return self._airfoils_ref


    def airfoils_ref_set_nml (self):
        """ set reference airfoils back into namelist"""

        pathFileNames = []
        scales = []
        for airfoil in self.airfoils_ref: 
            # ensure relative path to working dir 
            pathFileNames.append (relative_path (airfoil.pathFileName_abs, self.workingDir))
            scales.append (airfoil.scale_factor)    
        self.nml_info.set_ref_airfoils_pathFileName (pathFileNames)
        self.nml_info.set_ref_airfoils_scale (scales)


    @property
    def opPoint_defs (self) -> 'OpPoint_Definitions':  
        """ op points definition as defined in input file """
        return self.nml_operating_conditions.opPoint_defs


    @property
    def nxfoil_per_step (self) -> int:
        """ no of xfoil calculations per step (particles * nopPoints)"""
        return self.nml_particle_swarm_options.pop * self.nml_operating_conditions.noppoint


    # ---- Methods -------------------------------------------


    def as_text (self) -> str: 
        "returns the content of input file as text string"

        text = ""
        if Path (self.pathFileName).is_file(): 
            with open(self.pathFileName,'r') as f:
                text = f.read()
        return text


    def text_save (self, text, pathFileName=None): 
        "save text to input file - overwrite existing data - re-init nml"

        if pathFileName is None: pathFileName = self.pathFileName

        with open(pathFileName,'w') as f:
            f.write(text)

        # reset f90nml 
        self._init_nml ()


    def check_content (self, text) -> tuple: 
        """check text being input definition with Worker for errors

        Returns:
            returncode: = 0 no errors 
            error_text: the error text from Xoptfoil2
        """

        # create a temporary input file to check with Worker 
        tmpFile = self.fileName + '.tmp'
        tmpFilePath = str (Path (self.workingDir) / tmpFile)
        self.text_save (text, pathFileName=tmpFilePath)

        # run Worker in 'check-input' mode 
        returncode,error_text = Worker().check_inputFile (inputFile = tmpFilePath)

        Path (tmpFilePath).unlink()

        return returncode,error_text


    @property
    def is_changed (self) -> bool:
        """ True if changes were made to the namelist"""

        return str(self._nml_file_dict) != self._nml_file_str


    def update_nml (self):
        """ update namelist dict from list objects """

        self.opPoint_defs.set_nml() 
        self.nml_geometry_targets.geoTarget_defs.set_nml ()
        self.airfoils_ref_set_nml ()


    def save_nml (self) -> bool:
        """ save current namelist to file - return False if no changes, no save"""

        # the namelist is empty after a parse error - never overwrite the user's (broken) file
        if self.has_parse_error: return False
   
        self.update_nml ()                                              # ensure namelist dict is up to date

        if not self.is_changed: return False                             # no changes - no save

        # write namelist dictionaries to file 
        with open(self.pathFileName, 'w') as nml_stream:

            nml_file = dict (self.nml_file)                             # make a copy 

            # first write info namelist with description to the file 
            if "info" in nml_file:
                Nml_info (self).write_to_stream (nml_stream)
                nml = nml_file.pop('info', None)

            # afterwards all other namelist
            for namelist_name in nml_file:
                try: 
                    nml_class = globals()['Nml_'+ namelist_name]
                except: 
                    nml_class = None
                    logging.error (f"Class for namelist '{namelist_name}' not found")

                if nml_class:
                    nml : Nml_Abstract = nml_class(self)
                    nml.write_to_stream (nml_stream)

            self._nml_file_str = str(self.nml_file)                     # for change detection

        return True



#-------------------------------------------------------------------------------
# OpPoint Definition 
#-------------------------------------------------------------------------------


#   if (opt_type /= 'min-drag' .and. &
#       opt_type /= 'max-glide' .and. &
#       opt_type /= 'min-sink' .and. &
#       opt_type /= 'max-lift' .and. &
#       opt_type /= 'target-moment' .and. &
#       opt_type /= 'target-drag' .and. &
#       opt_type /= 'target-lift' .and. &
#       opt_type /= 'target-glide' .and. &
#       opt_type /= 'max-xtr') & 

OPT_TARGET          = "target"
OPT_MIN             = "min"
OPT_MAX             = "max"

OPT_TYPES   = [OPT_TARGET, OPT_MIN, OPT_MAX]
OPT_VARS    = [var.CD, var.CL, var.GLIDE, var.CM, var.XTR, var.CP_MIN]
OPT_ALLOWED = [(OPT_TARGET,var.CD), 
               (OPT_TARGET,var.GLIDE),
               (OPT_TARGET,var.CL),
               (OPT_TARGET,var.CM),
               (OPT_TARGET,var.CP_MIN),
               (OPT_MIN,   var.CD),
               (OPT_MIN,   var.SINK),
               (OPT_MAX,   var.GLIDE),
               (OPT_MAX,   var.CL),
               (OPT_MAX,   var.XTR)]
SPEC_TYPES  = [var.CL, var.ALPHA]


class OpPoint_Definition:
    """ 
    A single op point definition of optimization   
    """
    def __init__(self, 
                    myList : 'OpPoint_Definitions', 
                    specVar = var.ALPHA, 
                    specValue = 0.0, 
                    optVar  = var.CD, 
                    optType = None, 
                    optValue = 0.0, 
                    re = None, 
                    weighting = None):
        """
        New operating point definition

        """

        self._myList     = myList 

        # sanity check of specVar and optVar
        if not (specVar in SPEC_TYPES and optVar in OPT_VARS):
            raise ValueError (f"specVar {specVar} and optVar {optVar} are not supported for opPoint definition")

        if optType is not None and optType not in OPT_TYPES:
            raise ValueError (f"optType {optType} is not supported for opPoint definition")

        # if provided - check optType if there is a posiible combination like TARGET-CD or MIN-CD

        if optType is not None:
      
            if not any ((opt[1] != specVar and opt[0] == optType and opt[1] == optVar) for opt in OPT_ALLOWED ):
                raise ValueError (f"optType {optType} and optVar {optVar} are not allowed for opPoint definition")

        # if not provided get best optType - normally 'target'

        else: 
            opt_possible = [opt for opt in OPT_ALLOWED if (opt[1] != specVar and opt[1] == optVar)]
            if not opt_possible:
                raise ValueError (f"optType {optType} and optVar {optVar} are not allowed for opPoint definition")   
            optType = opt_possible[0][0]        # take first allowed type

        # init values as arguments 

        self._specVar    = specVar              # polar var self is based 
        self._specValue  = specValue            # the value of this variable
        self._optVar     = optVar               # polar var which should be optimized
        self._optType    = optType              # type of optimization 
        self._optValue   = optValue if optType == OPT_TARGET else None   # an optional value 
        self._weighting  = weighting            # weighting during optimization 
        self._re         = re                   # an individual re number of self
        self._ma         = None                 # an individual re number of self
        self._ncrit      = None                 # an individiual xfoil ncrit 
        self._flap_angle = None                 # an individiual flap angle        
        self._flap_optimize = None              # optimize this flap angle 

        # set to format values 
        self.set_specValue (specValue)
        self.set_optValue  (optValue)


    def __repr__(self) -> str:
        """ nice print string polarType and Re """
        return f"<{type(self).__name__} {self.iPoint}: {self.specVar} {self.specValue:4.2f}>"


    def _get_labelLong (self, optType: str, optVar:var, optValue:float, fix=False): 
        """ 
        long label including spec like 'cl: 0.2  target-cd: .00123 600k N7'
            if fix=True 0-decimals are not cutted
        """
        # format spec Value 

        valstr = f"{self.specValue:4.2f}" 
        if not fix: 
                valstr = (f"{valstr}").rstrip('0')                          # remove trailing 0
                valstr = valstr if valstr[-1] != "." else valstr + "0"      # at least one '0'

        spec = f"{self.specVar} {valstr}: " 

        iPoint = f"{self.iPoint}:  "

        # add re, ncrit, flap if defined for opPoint 

        re      = f"  {int(self._re/1000):3d}k"     if self._re else ''
        ncrit   = f"  N{int(self._ncrit)}"          if self._ncrit else ''

        flap = ''
        if self._myList.use_flap: 
            if self.flap_optimize:
                flap = "  F-opt"
            elif self.flap_angle != 0.0 and self.flap_angle is not None:
                valstr = f"{self.flap_angle:4.1f}".strip()
                if not fix: 
                    valstr = (f"{valstr}").rstrip('0')                          # remove trailing 0
                    valstr = valstr if valstr[-1] != "." else valstr + "0"      # at least one '0'
                flap = f"  F{valstr}"

        return iPoint + spec + self._get_opt_label (optType, optVar, optValue, fix=fix) + re + ncrit + flap


    def _get_opt_label (self, optType : str, optVar : var, optValue : float, fix=False): 
        """ short label like 'target-cd: .00123' or 'Min-cd' 
            if fix=True 0-decimals are not cutted """


        if optType == OPT_TARGET:

            if optValue is None: 
                return ""

            if optVar == var.CL:
                valstr = f"{optValue:4.2f}"

            elif optVar == var.CD:
                if optValue >= 0.0:       
                    valstr = (f"{optValue:7.5f}")[1:]                   # remove leading 0 
                else:                                                   # altValue can be negative
                    valstr = "-" +(f"{optValue:7.5f}")[2:]  

            elif optVar == var.GLIDE or optVar == var.SINK:
                valstr = (f"{optValue:.1f}")                            # remove leading 0 
            elif optVar == var.CM:
                valstr = f"{optValue:5.3f}"
            else:
                valstr = f"{optValue:5.3f}"

            if not fix: 
                valstr = (f"{valstr}").rstrip('0')                          # remove trailing 0
                valstr = valstr if valstr[-1] != "." else valstr + "0"      # at least one '0'

            return f"targ-{optVar} {valstr}"
        else: 
            return f"{optType}-{optVar}"



    def get_polar_value (self, variable : var, or_target=False) -> float|None:
        """ 
        Returns an interpolated variable value in self polar of seed airfoil.
        If 'or_target' is True, return the target value or derive CD/glide from a fixed CL.
            None if polar doesn't exist 
        """

        if self.optType == OPT_TARGET and or_target:
            if variable == self.optVar:
                return self.optValue                               # target (opt)value is absolute value

            if self.specVar == var.CL and (
                (self.optVar == var.GLIDE and variable == var.CD) or
                (self.optVar == var.CD and variable == var.GLIDE)
            ):
                if self.optValue is None or self.optValue == 0.0:
                    logger.error (f"{self} - cannot derive {variable} from missing or zero target {self.optVar}")
                    return None
                return self.specValue / self.optValue


        polar = self._myList.get_seed_polar (self)
        if polar is None: 
            logger.error (f"{self} - no polar found")
            return None
        elif not polar.isLoaded:
            logger.debug (f"{self} - {polar} not (yet) loaded")
            return None
        
        # get interpolated polar point in this polar - allow vals lt, gt than seed

        val =  polar.get_interpolated (self.specVar, self.specValue, variable, allow_outside_range=True)

        if val is None: 
            logger.error (f"{self.__class__} - no value found in seed polar for variable {variable}")
            return None

        return val


    @property
    def specVar (self): return self._specVar
    def set_specVar (self, aVal): 
        if aVal in SPEC_TYPES: 
            self._specVar = aVal
            if not (self.opt in self.opt_allowed()):
                self.set_opt(self.opt_allowed()[0])


    @property
    def specValue (self): return self._specValue
    """ set specValue -  with 3 dec"""
    def set_specValue (self, aVal):  
        if self.specVar == var.ALPHA:
            self._specValue = round (aVal,4)
        else: 
            self._specValue = round (aVal,4)

    def set_specValue_limited (self, aVal):  
        """ set specValue - assures aVal is between specValues of self neighbours"""
        lower_limit, upper_limit = self.specValue_limits () 
        if lower_limit and aVal and aVal < lower_limit:
            aVal = lower_limit
        if upper_limit and aVal and aVal > upper_limit:
            aVal = upper_limit
        self.set_specValue (aVal) 


    @property
    def opt (self) -> tuple:
        """ returns optType and optvar as tuple like (OPT_TARGET, CD)""" 
        return (self.optType, self.optVar)
    
    def set_opt (self, aOpt: tuple):  
        if aOpt in OPT_ALLOWED: 
            self._optType = aOpt[0] 
            self._optVar  = aOpt[1] 

    def opt_allowed (self) -> list: 
        """ return list of allowed (optType,optVar) combinations depending on specVar"""
        return [opt for opt in OPT_ALLOWED if opt[1] != self.specVar]  

    @property 
    def opt_asString(self) -> str: 
        return f"{self.opt[0]}-{self.opt[1]}"
    def set_opt_asString (self, opt_string: str): 
        opt = tuple(opt_string.split('-'))
        optType = opt[0]
        optVar  = opt[1] 
        # set optVar and type with an initial value 
        if opt in OPT_ALLOWED and (optType != self._optType or optVar != self._optVar): 
            self._optType  = optType
            self._optValue = self.get_polar_value (optVar) 
            self._optVar   = optVar 


    def opt_allowed_asString (self) -> list [str]: 
        """ return allowed optType,optVar combinations depending on specVar"""
        return [f"{opt[0]}-{opt[1]}" for opt in OPT_ALLOWED if opt[1] != self.specVar]  

    @property
    def optType (self): 
        """ type of optimization eg TARGET"""
        return self._optType

    def set_optType (self, aVal):  
        if aVal in OPT_TYPES: 
            self._optType = aVal 
            if aVal in [OPT_MIN, OPT_MAX]:
                self._optValue = None                       # no target value 

    @property
    def optVar (self): 
        """ variable to be optimized eg CD"""
        return self._optVar

    def set_optVar (self, aVal):  
        if aVal in OPT_VARS: 
            self._optVar = aVal 

    @property
    def optValue (self): 
        """ 
        the target value to optimize - only for optType 'target'
        or - the current value on the seed polar for optType 'min/max'
        """
        if self.optType == OPT_TARGET:
            return self._optValue
        else: 
            return self.get_polar_value(self.optVar)
        
        
    def set_optValue (self, aVal):  
        if self.optType == OPT_TARGET and aVal is not None:

            if self.optVar == var.CD:
                aVal = clip (aVal, 0.001, 0.1) 
                self._optValue = round (aVal,6)
            elif self.optVar == var.CL:
                aVal = clip (aVal, 0.001, 5.0) 
                self._optValue = round (aVal,4)
            elif self.optVar == var.GLIDE:
                aVal = clip (aVal, 0, 200.0) 
                self._optValue = round (aVal,3)
            elif self.optVar == var.CM:
                aVal = clip (aVal, -0.5, 0.5) 
                self._optValue = round (aVal,4)
            else: 
                self._optValue = round (aVal,4)
        else: 
            self._optValue = None 

    @property
    def re (self): 
        """ the individual reynolds number - normally the default value is returned"""
        return self._myList.re_default if self._re is None else self._re

    def set_re (self, aVal):
        if aVal == self._myList.re_default: 
            self._re = None
        elif aVal:  
            self._re = clip (aVal, 1000, 1e8-1) 
        else: 
            self._re = None

    @property
    def re_asK (self) -> int: 
        """ the individual reynolds number in k - normally the default value is returned"""
        return int (self.re/1000) if self.re is not None else 0 
    def set_re_asK (self, aVal): self.set_re (aVal * 1000)

    @property
    def re_type (self) -> polarType:
        """ either polarType.T1 or T2 from operating_conditions"""
        return self._myList.re_type_default

    @property
    def ma (self): 
        """ the individual mach number - normally a common default value is used"""
        if self._ma is None:
            return self._myList.ma_default
        else: 
            return self._ma
        
    def set_ma (self, aVal):
        if aVal == self._myList.ma_default: 
            self._ma = None
        else: 
            self._ma = aVal

    @property
    def ncrit (self): 
        """ the individual xfoil ncrit - normally a common default value is used"""
        if self._ncrit is None:
            return self._myList.ncrit
        else: 
            return self._ncrit
        
    def set_ncrit (self, aVal):
        if aVal == self._myList.ncrit: 
            self._ncrit = None
        else: 
            self._ncrit = aVal


    @property
    def has_individual_polar (self) -> bool:
        """ True if op point has individual polar (re, ma, ncrit != None) """
        return self._re != None or self._ma != None or self._ncrit != None 

    def set_has_individual_polar (self, aBool : bool):
        if not aBool:
            self._re    = None
            self._ma    = None
            self._ncrit = None


    @property
    def polar_def (self) -> Polar_Definition | None:
        """ individial polar definition (re, ma, ncrit) or None """
        if self.has_individual_polar:
            return Polar_Definition ({"re": self.re, "mach": self.ma, "ncrit": self.ncrit, "type": self.re_type})
        else: 
            return None
        
    @property
    def polar_def_or_default (self) -> Polar_Definition | None:
        """ either individual or default polar definition """
        if self.has_individual_polar:
            return self.polar_def
        else: 
            return self._myList.polar_def_default


    def set_polar_def (self, polar_def : Polar_Definition):
        self.set_re (polar_def.re)
        self.set_ma (polar_def.ma)
        self.set_ncrit (polar_def.ncrit)


    @property
    def weighting (self): 
        """ an individual weighting - default is 1 """
        return 1.0 if self._weighting is None else self._weighting
        
    def set_weighting (self, aVal): 
        if aVal is None or aVal == 1.0: 
            self._weighting = None
        else: 
            self._weighting = abs(aVal)


    @property
    def has_individual_weighting (self) -> bool:
        """ True if op point has default weighting """
        return not self._weighting == None

    def set_has_individual_weighting (self, aBool : bool):
        self._weighting = 1.0 if aBool else None


    @property
    def flap_angle (self): 
        """ the individual flap angle """
        return self._myList.flap_angle_default if self._flap_angle is None else self._flap_angle

    def set_flap_angle (self, aVal : float): 
        if isinstance(aVal, float):
            if aVal == self._myList.flap_angle_default:
                self._flap_angle = None
            else:
                self._flap_angle = aVal
        else: 
            self._flap_angle = None 
    
    @property
    def flap_optimize (self) -> bool: 
        """ optimize this flap angle"""
        return self._flap_optimize is True
    def set_flap_optimize (self, aVal : bool): 
        self._flap_optimize = aVal
    
    @property
    def has_default_flap (self) -> bool:
        """ True if op point has default (no) flap settings """
        return not self._myList.use_flap or \
              (self._myList.use_flap and self._flap_angle is None ) 

    #------------

    @property
    def iPoint (self):
        """ number 1...n of self""" 
        return self._myList.index (self) + 1 if self._myList else None 


    @property
    def label (self): 
        """ short label like 'target-cd: .00123' or 'Min-cd' """
        return self._get_opt_label(self.optType, self.optVar, self.optValue)


    @property
    def labelLong (self): 
        """ long label including spec like 'cl: 0.2  target-cd: .0012 600k N7' """
        return self._get_labelLong(self.optType, self.optVar, self.optValue, fix=True)
    

    def labelLong_for (self, xyVars : tuple = None, fix=True ): 
        """ 
        long label including spec like 'cl: 0.200  target-cd: .00124 600k N7' with fixed decimals
            - will be converted to xyVars of diagram
            - fix==False will cut trailing '0'        
        """

        optType = self.optType

        if self._xyVars_are_indirect (xyVars): 
            # recalc cl/cd to cd  - or vice versa 
            if self.optVar == var.GLIDE and self.specVar == var.CL:
                optVar = var.CD 
                optValue = self.specValue / self.optValue       # cd = cl / glide
                if optType == OPT_MAX:                              # max glide will be min cd
                    optType = OPT_MIN
            elif self.optVar == var.CD and self.specVar == var.CL:
                optVar = var.GLIDE 
                optValue = self.specValue / self.optValue       # glide = cl / cd
                if optType == OPT_MIN:                              # min cd will be max glide
                    optType = OPT_MAX
            else:
                optVar   = None
                optValue = 0.0
        else:
            optVar   = self.optVar
            optValue = self.optValue

        return self._get_labelLong (optType, optVar, optValue, fix=fix)
    

    def specValue_limits (self) -> tuple:
        """ 
        returns tuple of lower and upper limits of specValue defined by neighbour opPoints
            If there is no neighbour with same specVar and optVarreturn None 
        """

        lower_limit = None 
        upper_limit = None 

        # get opPoints having the same polar 

        opPoints_same_polar : OpPoint_Definitions = []

        for op in self._myList:
            if op.polar_def_or_default.is_equal_to (self.polar_def_or_default) :
                opPoints_same_polar.append(op)

        # get and check neighbours 

        n = len (opPoints_same_polar) 
        index = opPoints_same_polar.index(self)

        opPoint_before  = opPoints_same_polar [index-1] if index > 0 else None
        opPoint_after   = opPoints_same_polar [index+1] if index < (n-1) else None

        if opPoint_before:
            if opPoint_before.optVar == self.optVar and opPoint_before.specVar == self.specVar:          
                lower_limit = opPoint_before.specValue * 1.02

        if opPoint_after:
            if opPoint_after.optVar == self.optVar and opPoint_after.specVar == self.specVar:
                upper_limit = opPoint_after.specValue * 0.98

        return (lower_limit, upper_limit)


    @property
    def isTarget_type (self) -> bool:
        """ is self based on targets"""
        return self.optType == OPT_TARGET


    def _xyVars_are_indirect (self, xyVars : tuple):
        """ 
        true if xyVar is 'indirect' to self - e.g. (GLIDE,CL) is indirect to (CL,CD) 
        """

        indirect = False 
        specVar = self.specVar
        optVar  = self.optVar

        if (specVar, optVar) == (var.CL, var.CD) or (specVar, optVar) == (var.CD, var.CL): 
            if xyVars == (var.GLIDE, var.CL) or xyVars == (var.CL, var.GLIDE): 
                indirect = True
        elif (specVar, optVar) == (var.CL, var.GLIDE) or (specVar, optVar) == ( var.GLIDE, var.CL): 
            if xyVars == (var.CD, var.CL) or xyVars == (var.CL, var.CD): 
                indirect = True
        return indirect 


    def xyVars_as_spec (self, xyVars : tuple, xyValues : tuple = None):
        """ 
        returns specVar and optVar of the tuple xyVar which could be flipped. 
            if xyVar does not find return None  
        if xyValues are provided, these are returned as specValue and optValue """

        specVar   = None
        optVar    = None
        optValue  = None
        specValue = None

        xVar, yVar     = xyVars[0], xyVars[1]
        xValue, yValue = xyValues [0], xyValues [1]

        if xVar == self.specVar:
            specVar = xVar
            specValue = xValue
            if yVar == self.optVar:
                optVar = yVar
                optValue = yValue
        elif yVar == self.specVar:
            specVar = yVar
            specValue = yValue
            if xVar == self.optVar:
                optVar = xVar
                optValue = xValue 

        return specVar, optVar, specValue, optValue
        

    def set_xyValues_for_xyVars (self,xyVar : tuple, xyValues : tuple):
        """ 
        sets x,y values for either optVar or specVar in x or y
            if xVar and yVar does not fit return None 
            if indirect cd/cl optVars will be calculated to cd and vice versa"""

        if self._xyVars_are_indirect (xyVar): 
            # recalc cl/cd to cd  - or vice versa 
            xVar, yVar     = xyVar [0], xyVar[1]
            xValue, yValue = xyValues [0], xyValues [1]

            if xVar == var.GLIDE and yVar == var.CL:
                xValue = yValue / xValue                    # cd = cl / glide
                xVar   = var.CD
            elif xVar == var.CL and yVar == var.GLIDE:
                yValue = xValue / yValue                    # cd = cl / glide
                yVar   = var.CD
            elif xVar == var.CD and yVar == var.CL:
                xValue = yValue / xValue                    # glide = cl / cd
                xVar   = var.GLIDE 
            elif xVar == var.CL and yVar == var.CD:
                yValue = xValue / yValue                    # glide = cl / cd
                yVar   = var.GLIDE 
            else:
                raise ValueError (f"{self} xyVar: {xyVar} do not fit into myself")

            xyVar = xVar, yVar 
            xyValues = xValue, yValue 

        # handle flipped x any y

        specVar, optVar, specValue, optValue = self.xyVars_as_spec (xyVar, xyValues)

        if specVar is None or specValue is None: return         # xy doesn't fit 

        self.set_specValue_limited (specValue)                  # check neighbour values 

        if self.isTarget_type: 
            # do not set if seed couldn't be calculated
            if optValue is not None: 
                self.set_optValue  (optValue) 

        return 


    def optVar_type_for_xyVars (self, xyVars : tuple) -> tuple [var, float]:
        """ 
        Returns optVar and optType in x or y
            e.g. max-glide becomes min-cd in cd(cl)-diagram
            Return None, None if it doesn't match
        """

        optVar   = self.optVar
        optType  = self.optType

        newVar   = None
        newType  = None

        if self._xyVars_are_indirect (xyVars): 
            # recalc cl/cd to cd  - or vice versa 
            if optType == OPT_MAX and optVar== var.GLIDE:
                if var.CD in xyVars and var.CL in xyVars: 
                    newVar  = var.CD
                    newType = OPT_MIN
            elif optType == OPT_MIN and optVar== var.SINK:
                if var.CD in xyVars and var.CL in xyVars: 
                    newVar  = var.CD
                    newType = OPT_MIN
            elif optType == OPT_MIN and optVar== var.CD:
                if var.GLIDE in xyVars and var.CL in xyVars: 
                    newVar  = var.GLIDE
                    newType = OPT_MAX
            elif optType == OPT_TARGET:
                newType = optType
                if optVar== var.CD and var.GLIDE in xyVars and var.CL in xyVars: 
                    newVar  = var.GLIDE
                if optVar== var.GLIDE and var.CD in xyVars and var.CL in xyVars: 
                    newVar  = var.CD

        elif optVar == var.XTR and var.XTRT in xyVars:                  # special case xo2 max-xtr
            newVar   = var.XTRT
            newType  = optType   
        elif optVar == var.XTR and var.XTRB in xyVars: 
            newVar   = var.XTRB
            newType  = optType   

        elif optVar in xyVars:
            newVar   = optVar
            newType  = optType

        return newVar, newType




class OpPoint_Definitions (list [OpPoint_Definition]):
    """ 
    container (list) for operating point definitions of Input 
    
        |-- Case
            |-- Input_File
                |-- OpPoint_Definitions
                    |-- OpPoint_Definition

    """

    def __init__ (self, nml : 'Nml_operating_conditions', input_file: 'Input_File'):
        super().__init__ ([])

        self._nml = nml 
        self._input_file    = input_file
        self._polar_defs    = [] 

        # read self from namelist 

        op_points = nml._get ('op_point', []) 
        n = nml.noppoint
 
        if n == 0: return None

        # f90nml delivers op point values as list 

        optimization_types  = nml._get('optimization_type')
        target_values       = nml._get('target_value',   default=[None] * n)
        weightings          = nml._get('weighting',      default=[None] * n)
        reynolds            = nml._get('reynolds',       default=[None] * n)        
        machs               = nml._get('mach',           default=[None] * n)    
        ncrits              = nml._get('ncrit_pt',       default=[None] * n)
        op_modes            = nml._get('op_mode',        default=[None] * n)
        flap_angles         = nml._get('flap_angle',     default=[None] * n)
        flap_optimizes      = nml._get('flap_optimize',  default=[None] * n)

        skipped_negative_targets = 0

        # collect opPoint definitions

        for iop in range (n):

            op_def = OpPoint_Definition(self)

            if op_modes[iop] == "spec-al":
                op_def.set_specVar (var.ALPHA)
            else: 
                op_def.set_specVar (var.CL)

            op_def.set_specValue    (op_points[iop])
            op_def.set_re           (reynolds[iop])
            op_def.set_ma           (machs[iop])
            op_def.set_ncrit        (ncrits[iop])
            op_def.set_weighting    (weightings[iop])
            op_def.set_flap_angle   (flap_angles[iop])
            op_def.set_flap_optimize(flap_optimizes[iop])

            opt = optimization_types[iop]
            if opt == 'min-drag':
                op_def.set_optType (OPT_MIN)
                op_def.set_optVar  (var.CD)
            elif opt == 'max-glide':
                op_def.set_optType (OPT_MAX)
                op_def.set_optVar  (var.GLIDE)
            elif opt == 'max-lift':
                op_def.set_optType (OPT_MAX)
                op_def.set_optVar  (var.CL)
            elif opt == 'target-moment':
                op_def.set_optType (OPT_TARGET)
                op_def.set_optVar  (var.CM)
            elif opt == 'target-drag':
                op_def.set_optType (OPT_TARGET)
                op_def.set_optVar  (var.CD)
            elif opt == 'target-lift':
                op_def.set_optType (OPT_TARGET)
                op_def.set_optVar  (var.CL)
            elif opt == 'target-glide':
                op_def.set_optType (OPT_TARGET)
                op_def.set_optVar  (var.GLIDE)
            elif opt == 'target-cp-min':
                op_def.set_optType (OPT_TARGET)
                op_def.set_optVar  (var.CP_MIN)
            elif opt == 'max-xtr':
                op_def.set_optType (OPT_MAX)
                op_def.set_optVar  (var.XTR)
            else:
                raise ValueError (f"Type '{opt}' of Operating point {iop} not known. Using default")

            target_val = target_values[iop]

            # Legacy migration: negative target values formerly meant "factor of seed value".
            if opt in ('target-drag', 'target-glide', 'target-lift') and \
               isinstance(target_val, (int, float)) and target_val < 0.0:           
                skipped_negative_targets += 1
            else:

                op_def.set_optValue     (target_val)                    # opt type and var had to be set
                self.append (op_def) 


        if skipped_negative_targets > 0:
            self._input_file.add_migration_warning(
                f"{skipped_negative_targets} Operating Point with legacy negative target value were skipped.")



    def set_nml (self)  :
        """ set op points definition back to namelist """

        op_points     = []
        optimization_types = []
        target_values = []
        weightings    = []
        reynolds      = []        
        machs         = []   
        ncrits        = []
        op_modes      = []
        flap_angles   = []
        flap_optimizes= []


        for opPoint_def in self:

            if opPoint_def.specVar == var.ALPHA:
                op_modes.append ("spec-al")
            else:
                op_modes.append (None)                  # spec-cl is default value 

            op_points.append (opPoint_def.specValue)

            # use raw value - so default values won't be in input file 
             
            target_values.append (opPoint_def._optValue)             
            reynolds.append (opPoint_def._re)
            machs.append (opPoint_def._ma)
            ncrits.append (opPoint_def._ncrit)
            weightings.append (opPoint_def._weighting)
            
            flap_angles.append (opPoint_def._flap_angle)
            flap_optimizes.append (opPoint_def._flap_optimize)

            if opPoint_def.optType == OPT_MIN and opPoint_def.optVar == var.CD:
                opt = 'min-drag'
            elif opPoint_def.optType == OPT_MAX and opPoint_def.optVar == var.GLIDE:
                opt = 'max-glide'
            elif opPoint_def.optType == OPT_MAX and opPoint_def.optVar == var.CL:
                opt = 'max-lift'
            elif opPoint_def.optType == OPT_TARGET and opPoint_def.optVar == var.CM:
                opt = 'target-moment'
            elif opPoint_def.optType == OPT_TARGET and opPoint_def.optVar == var.CD:
                opt = 'target-drag'
            elif opPoint_def.optType == OPT_TARGET and opPoint_def.optVar == var.CL:
                opt = 'target-lift'
            elif opPoint_def.optType == OPT_TARGET and opPoint_def.optVar == var.GLIDE:
                opt = 'target-glide'
            elif opPoint_def.optType == OPT_TARGET and opPoint_def.optVar == var.CP_MIN:
                opt = 'target-cp-min'
            elif opPoint_def.optType == OPT_MAX and opPoint_def.optVar == var.XTR:
                opt = 'max-xtr'
            else:
                logger.warning ("Unknown optType, optVar combination - using default optimization type")
                opt = 'min-drag'
                
            optimization_types.append(opt)

        self._nml._set ('noppoint', clip (len(self), 0, 50)) 

        # f90nml wants op point values as list 

        self._nml._set ('op_mode', op_modes)
        self._nml._set ('op_point', op_points)
        self._nml._set ('optimization_type', optimization_types)
        self._nml._set ('target_value', target_values)
        self._nml._set ('weighting', weightings)
        self._nml._set ('reynolds', reynolds)
        self._nml._set ('mach', machs)
        self._nml._set ('ncrit_pt', ncrits)
        self._nml._set ('flap_angle', flap_angles)
        self._nml._set ('flap_optimize', flap_optimizes)


    def _sort (self):
        """ sorts self with ascending specValue """

        self.sort(key=attrgetter('specValue'))  
        self.sort(key=attrgetter('specVar'), reverse=True)  


    def _create_polar_defs (self) -> list[Polar_Definition]: 
        """ returns list of polar definitions defined in self (namelist)"""

        polar_defs_dict = {}

        # at least default polar 

        polar_def = Polar_Definition ()
        polar_def.set_ncrit (self.ncrit)
        polar_def.set_autoRange (True)                          # auto range is default 
        polar_def.set_re (self.re_default)
        polar_def.set_type (self.re_type_default)
        polar_def.set_ma (self.ma_default)
        polar_def.set_is_mandatory (True)                       # user may not change it directly 

        key = str([self.re_default,self.ma_default, self.ncrit, self.re_type_default])
        polar_defs_dict[key] = polar_def

        # explicit polars of operating points 
         
        for opPoint_def in self: 
            # build unique key to detect duplicates
            key = str([opPoint_def.re, opPoint_def.ma, opPoint_def.ncrit, opPoint_def.re_type])

            if not (key in polar_defs_dict):

                polar_def = Polar_Definition ()
                polar_def.set_ncrit (opPoint_def.ncrit)
                polar_def.set_autoRange (True)                          # auto range is default 
                polar_def.set_re (opPoint_def.re)
                polar_def.set_type (opPoint_def.re_type)
                polar_def.set_ma (opPoint_def.ma)
                polar_def.set_is_mandatory (True)                       # user may not change it directly 
                polar_defs_dict[key] = polar_def

        return list(polar_defs_dict.values())


    @property
    def ncrit (self) -> float:  
        return self._input_file.nml_xfoil_run_options.ncrit

    @property
    def re_default (self) -> float:  
        return self._nml.re_default

    @property
    def re_type_default (self) -> float:  
        return polarType.T2 if self._nml.re_default_as_resqrtcl else polarType.T1

    @property
    def ma_default (self) -> float:  
        return self._nml.mach_default
    
    @property
    def flap_angle_default (self) -> float:
        return self._nml.flap_angle_default
    
    @property
    def use_flap (self) -> float:
        return self._nml.use_flap
    
    @property
    def allow_improved_target (self) -> bool:  
        return self._nml.allow_improved_target
    
    @property
    def polar_defs (self) -> list[Polar_Definition]: 
        """ the polar definitions defined within self"""

        polar_defs_nml = self._create_polar_defs ()                     # get actual definitions from namelist 

        # try to keep the current list to have .active flag preserved 
        if len(polar_defs_nml) != len(self._polar_defs):                # compare to cached polar_defs
            self._polar_defs = polar_defs_nml
        else: 
            for i, polar_def in enumerate(polar_defs_nml):
                if not polar_def.is_equal_to (self._polar_defs[i], ignore_active=True):
                    self._polar_defs = polar_defs_nml
                    break

        return self._polar_defs


    @property
    def polar_def_default(self) -> Polar_Definition: 
        """ default polar definition for opPoints"""

        for polar_def in self.polar_defs:
            if polar_def.re == self.re_default and polar_def.ma == self.ma_default \
               and polar_def.ncrit == self.ncrit:
                return polar_def
        return None 

    def set_polar_def_default (self, polar_def : Polar_Definition):
        self._nml.set_re_default (polar_def.re)
        self._nml.set_mach_default (polar_def.ma)
        self._nml.set_re_default_as_resqrtcl (polar_def.type == polarType.T2)
        self._input_file.nml_xfoil_run_options.set_ncrit (polar_def.ncrit)
        

    def create_after (self, opPoint_def : OpPoint_Definition | None) -> OpPoint_Definition | None:
        """
        Create and add a new opPoint_def after opPoint_def with
            a best fit of specVar, specVal.
        Return new opPoint_def
        """

        if opPoint_def in self: 
            index = self.index (opPoint_def)
        else: 
            index = 0 

        opPoint_before : OpPoint_Definition = None 
        opPoint_after  : OpPoint_Definition = None 
        
        ilast = len (self) - 1

        # get neighbours 
        if index <= ilast:
            opPoint_after = self [index]

        if index <= ilast and index > 0:    
            opPoint_before = self [index-1]
        elif index > ilast and ilast >= 0 : 
            opPoint_before = self [-1]

        if opPoint_before:
            specVar = opPoint_before.specVar
            optVar  = opPoint_before.optVar
            optType = opPoint_before.optType
        elif opPoint_after: 
            specVar = opPoint_after.specVar
            optVar  = opPoint_after.optVar
            optType = opPoint_after.optType
        else: 
            specVar = var.CL 
            optVar  = var.CD
            optType = OPT_MIN

        # try to find best specValue from neighbours 
        if opPoint_before and opPoint_after and (opPoint_before.specVar == opPoint_after.specVar): 
            specVal = round ((opPoint_before.specValue + opPoint_after.specValue) / 2, 2) 
        elif opPoint_before: 
            if opPoint_before.specVar == var.CL: 
               specVal = opPoint_before.specValue + 0.1
            else: 
               specVal = opPoint_before.specValue + 1
        elif opPoint_after: 
            if opPoint_after.specVar == var.CL: 
               specVal = opPoint_after.specValue - 0.1
            else: 
               specVal = opPoint_after.specValue - 1
        else: 
            specVal = 0.1    

        # optValue equals seed 
        if optType == OPT_TARGET:
            if optVar == var.CM: 
                optValue = 0.0                  # cm doesn't support '-1' (equals seed) 
            else: 
                optValue = -1.0 
        else: 
            optValue = None 
    
        # return new instance 

        new_opPoint_def = OpPoint_Definition (self, specVar=specVar, specValue=specVal, optType=optType,
                                                    optVar = optVar, optValue = optValue)
        self.insert (index, new_opPoint_def)
        return new_opPoint_def


    def create_in_xyVars (self, xyVars, x, y, re=None):
        """
        Alternate constructor for new opPoint definition coming from diagram with 
            xyVars like CD or CL with corresponding x,y values 
        New opPoint_def is added to self und current is set to new 

        Args:
            xyVars: tuple of polar variables like (CD,CL)
            x,y: the values of xyVars 
            re:  a guess for the reynolds number 
        Returns:
            new OpPoint_Definition instance: 
        """

        xVar, yVar = xyVars
        specVar, optVar = None, None

        if not (xVar in var.values() and yVar in var.values()):
            raise ValueError (f"'{xyVars}' are not supported for opPoint definition")

        # special case xtrb and xtrt - change to xtr
        xVar = var.XTR if xVar in (var.XTRB, var.XTRT) else xVar
        yVar = var.XTR if yVar in (var.XTRB, var.XTRT) else yVar

        # try to find what is 'spec' and what is 'opt'
        if xVar in SPEC_TYPES: 
            specVar = xVar
            specValue = x
            if yVar in OPT_VARS:
                optVar = yVar 
                optValue = y
        elif yVar in SPEC_TYPES: 
            specVar = yVar
            specValue = y
            if xVar in OPT_VARS:
                optVar = xVar 
                optValue = x

        if specVar in SPEC_TYPES and optVar in OPT_VARS:
            try: 
                new_opPoint_def = OpPoint_Definition (self, specVar=specVar, specValue=specValue, 
                                                            optVar = optVar, optValue = optValue)
                self.add (new_opPoint_def)
                return new_opPoint_def
            
            except ValueError as e:
                logger.warning (f"OpPoint Definition cannot be created: {e}")
                return None


    def create_from_polar_point (self, aPoint : Polar_Point, 
                                 specVar=var.CL, optType=OPT_TARGET, optVar=var.CD, factor = 1.0):
        """ 
        Creates and adds new OpPoint_Definition based on a Polar_point.
            an optional factor is applied to optValue.
        """

        if not isinstance (aPoint, Polar_Point): return                 # aPoint can be None

        specValue = aPoint.get_value (specVar)
        optValue  = aPoint.get_value (optVar) * factor

        new_opPoint_def = OpPoint_Definition (self, specVar=specVar, specValue=specValue, 
                                                    optType=optType, optVar = optVar, optValue = optValue)
        self.add (new_opPoint_def)


    def create_initial (self, polarSet: Polar_Set, 
                              nOp : int,
                              target_max_glide = 1.0,
                              target_min_cd = 1.0,
                              target_low_cd = 1.0):
        """ 
        create n new opPoint defs based on default polar in polarSet 
            and replaces the existing in self
        target-factors to seed airfoil can be supplied
        """

        # "delete" all existing opPoint defs 
        self.clear()                                    
         
        # get polar from polarSet which is equal to self default polar 
        polar = None
        for p in polarSet.polars:
            if p.is_equal_to (self.polar_def_default) and p.isLoaded:
                polar = p 
                break
        if not polar: return

        # target point at min_cd 
        if len(self) < nOp:
            self.create_from_polar_point (polar.min_cd, optVar=var.CD, factor=target_min_cd)

        # target point at max_glide 
        if len(self) < nOp:
            self.create_from_polar_point (polar.max_glide, optVar=var.GLIDE, factor=target_max_glide)

        # target point below min cd 
        if len(self) < nOp and polar.min_cd:
            cl_min_cl    = polar.min_cl.cl
            cl_min_cd    = polar.min_cd.cl
            if (cl_min_cd - cl_min_cl) > 0.35:
                cl_between   = round ((cl_min_cl + cl_min_cd) / 2, 2) 
                idx   = np.abs(polar.cl - cl_between).argmin()
                new_point    = polar.point_at (idx)
                if (cl_min_cd - new_point.cl) > 0.2:                            # ensure min distance 
                    self.create_from_polar_point (new_point, optVar=var.CD, factor = target_low_cd)

        # target point below max_cl 
        if len(self) < nOp and polar.max_cl:
            cl_near_max = polar.max_cl.cl * 0.95
            idx   = np.abs(polar.cl - cl_near_max).argmin()
            new_point = polar.point_at (idx)
            self.create_from_polar_point (new_point, optVar=var.GLIDE)

        # target point between min cd und max glide 
        if len(self) < nOp and polar.max_glide and polar.min_cd:
            cl_max_glide = polar.max_glide.cl
            cl_min_cd    = polar.min_cd.cl
            if (cl_max_glide - cl_min_cd) > 0.35:
                cl_between   = round ((cl_max_glide + cl_min_cd) / 2, 2) 
                idx   = np.abs(polar.cl - cl_between).argmin()
                new_point = polar.point_at (idx)
                self.create_from_polar_point (new_point, optVar=var.CD)


    def delete (self, opPoint_def : OpPoint_Definition ) -> OpPoint_Definition:
        """
        Delete opPoint_def if it is not the last. Set new current opPoint def
        Returns next opPoint_def
        """

        # sanity checks 

        if len(self) <= 1: return

        if opPoint_def in self: 
            index = self.index (opPoint_def)
        else: 
            return  

        # delete 

        self.remove (opPoint_def) 
        opPoint_def._myList = None 

        # set new current after deletion 

        if index == len(self) - 1:
            new_index = -1
        elif index > 0:
            new_index = index - 1
        else:
            new_index = 0 
        return self[new_index] if self else None



    def add (self, aOpPoint_def : 'OpPoint_Definition'):
        """ add (a new) opPoint definition and resort self"""

        self.append (aOpPoint_def) 
        self._sort ()


    def get_seed_polar (self, opPoint_def : OpPoint_Definition) -> Polar:
        """ 
        Returns the associated seed polar of opPoint_def 
            None if polar doesn't exist 
        """

        airfoil_seed = self._input_file.airfoil_seed

        if airfoil_seed is None or airfoil_seed.polarSet is None: 
            return None 

        # find polar in seed airfoils polars which fits to opPoint_def
        polarSet : Polar_Set = airfoil_seed.polarSet
        polarSet.load_or_generate_polars ()                         # ensure loaded (if possible) 

        for polar in polarSet.polars:
            if opPoint_def.re    == polar.re    and opPoint_def.ma      == polar.ma and \
               opPoint_def.ncrit == polar.ncrit and opPoint_def.re_type == polar.type:
                
                return polar
                
        return None





#-------------------------------------------------------------------------------
# Geometry target Definition 
#-------------------------------------------------------------------------------


GEO_OPT_VARS    = [geo_parm.THICKNESS, geo_parm.CAMBER]

class GeoTarget_Definition:
    """ 
    A geometry target definition for optimization   
    """

    def __init__(self, 
                 myList : 'GeoTarget_Definitions', 
                 optVar  = None, 
                 optValue = 0.0, 
                 weighting = None):
        
        self._myList     = myList
        self._optVar     = optVar                   # either Thickness or Camber
        self._optValue   = optValue                 # target value 
        self._weighting  = weighting                # weighting during optimization 


    @property
    def optType (self): 
        """ geometry is always 'target'"""
        return OPT_TARGET
    
    @property
    def optVar (self) -> geo_parm | None: 
        return self._optVar
    
    def set_optVar (self, aVal : geo_parm | str | None):  

        if isinstance(aVal, geo_parm) or aVal is None:
            self._optVar = aVal
        elif isinstance(aVal, str):
            for var in GEO_OPT_VARS:
                if var.value == aVal:
                    self._optVar = var
                    break

    @property
    def optValue (self): 
        """ the target value to optimize """
        return self._optValue
    def set_optValue (self, aVal):  
        self._optValue = round(aVal,4)


    @property
    def weighting (self): 
        """ an individual weighting - default is 1"""
        return self._weighting if self._weighting is not None else 1.0   

    def set_weighting (self, aVal): 
        if aVal is None or aVal == 1.0: 
            self._weighting = None
        else: 
            self._weighting = abs(aVal)

    @property
    def label (self): 
        """ short label """
        return f"{self.optVar.value}:  {self.optValue_in_perc:.2f}%"



class GeoTarget_Definitions (list [GeoTarget_Definition]):
    """ 
    container (list) for geometry target definitions of Input 
    
        |-- Case
            |-- Input_File
                |-- GeoTarget_Definitions
                    |-- GeoTarget_Definition

    """

    def __init__ (self, nml : 'Nml_geometry_targets'):
        super().__init__ ([])

        self._nml = nml 
 
        # read self from namelist 

        ngeo = nml.ngeo_targets
 
        if ngeo == 0: return None

        target_types    = self._nml._get('target_type',         default=[None]  * ngeo) 
        target_values   = self._nml._get('target_value',        default=[None]  * ngeo)
        if target_values == [None] * ngeo:
            target_values   = self._nml._get('target_geo',      default=[None]  * ngeo)  # compatibility to older versions
        weightings      = self._nml._get('weighting',           default=[1.0]   * ngeo)

        for igeo in range (ngeo):

            geo_def = GeoTarget_Definition (self)

            geo_def.set_optVar    (target_types [igeo])
            geo_def.set_optValue  (target_values [igeo])
            geo_def.set_weighting (weightings [igeo])
            
            self.append (geo_def) 

        return 


    def set_nml (self)  :
        """ set op geo targets definition back to namelist """

        target_types  = []
        target_values = []
        weightings    = []

        for geo_def in self:

            target_types.append (geo_def.optVar.value)
            target_values.append (geo_def.optValue)
            weightings.append (geo_def._weighting)                                          # raw value (None for default)

        self._nml._set ('ngeo_targets', len(self) if self else None) 

        # f90nml wants op point values as list
        if target_types: 
            self._nml._set ('target_type',       target_types)
            self._nml._set ('target_value',      target_values)
            self._nml._set ('weighting',         weightings)
        else: 
            # remove empty dict items 
            self._nml.nml.pop ('target_type', None)
            self._nml.nml.pop ('target_value', None)
            self._nml.nml.pop ('weighting', None)

        # Remove deprecated setting in all cases.
        self._nml.nml.pop ('preset_to_target', None)


#-------------------------------------------------------------------------------
# Namelists within Xoptfoil2 Input file  
#-------------------------------------------------------------------------------


class Nml_Abstract:
    """
    Abstract superclass

    Represents a single Fortran namelist in the Xoptfoil2 input file" 
    """

    name = "nml_abstract"

    INDENT = '  '                               #  spaces to indent when writing vars to file

    def __init__(self, input_file: Input_File):

        self._input_file = input_file 

    @property
    def nml (self) -> dict:
        """ the namelist as dict self represents""" 

        return fromDict (self._input_file.nml_file,self.name, default={})

    @property
    def label_long (self) -> str:
        """ qualified label for self"""
        # to be overridden
        return ""


    def _get (self, key: str, default=None):
        """ returns a namelist entry in self having 'key'"""

        try: 
            entry = self.nml[key]

            if default == entry:                                    # clean up namelist from default entries 
                del self.nml[key]

        except: 
            entry = default

        if isinstance (entry, list):
            # create a copy so dict won't be changed 
            entry = entry [:]

        # f90nml gets arrays only up to highest index defined in namelist
        # --> fill up with default values
        if isinstance (entry, list) and isinstance(default, list):
            entry : list
            if len(entry) < len(default): 
                entry.extend (default [(len(entry)-len(default)):])

        # return numeric two element arrays as tuple (e.g. min_thickness_at_x).
        # Keep non-numeric pairs as list to avoid accidental scalar serialization.
        elif isinstance(entry, list) and len(entry) == 2 and all(
            (v is None) or (isinstance(v, Real) and not isinstance(v, bool)) for v in entry
        ):
            entry = tuple(entry)

        return entry    


    def _set (self, key: str, aVal): 
        """ sets a namelist entry in self having key"""

        def _normalize_for_namelist(value):
            # f90nml cannot serialize Python tuples as values; normalize to lists.
            if isinstance(value, tuple):
                return [_normalize_for_namelist(v) for v in value]
            if isinstance(value, list):
                return [_normalize_for_namelist(v) for v in value]
            if isinstance(value, dict):
                return {k: _normalize_for_namelist(v) for k, v in value.items()}
            return value

        aVal = _normalize_for_namelist(aVal)

        if isinstance (aVal, list):
            none_val = aVal.count(None) == len(aVal)
        else:
            none_val = aVal is None 

        # create namelist group if it doesn't exist up to now 
        if not (self.name in self._input_file.nml_file):
            if none_val:
                return                                      # do nothing = default 
            else: 
                self._input_file.nml_file [self.name] = self.nml

        if not none_val:
            toDict (self.nml, key, aVal)                    # set entry 
        else: 
            self.nml.pop (key, None)                        # remove existing entry = default 



    def _write_entry (self, aStream : TextIO, varName, value):
        """ write a single variables to stream"""

        if value is not None  : 
            if   type(value) == type(True) and value: 
                valString = ".true."
            elif type(value) == type(True) and not value: 
                valString = ".false."
            elif isinstance(value, str):
                valString = f"'{value}'"
            elif isinstance(value, tuple):
                valString = ", ".join (str(v) for v in value)
            else: 
                valString = str(value)

            aStream .write (f"{self.INDENT}{varName} = {valString}\n")


    def _write_arrays (self, aStream : TextIO):
        """ write arrays to stream"""
        # must be implemented by subClass
        pass

    
    def write_to_stream (self, aStream: TextIO):
        """ write the variables of self to sStream"""

        if self.nml:                                    # only nml with data 

            aStream.write (f"&{self.name}\n")           # &namelist

            for varName in self.nml:                    # write all simple variables var = 123.3
                value = self._get (varName, default=None)
                if not isinstance(value, list) : 
                    self._write_entry (aStream, varName, value)

            self._write_arrays  (aStream)               #   op_point(1) = 0.2

            aStream.write (f"/\n")                      # /
            aStream.write (f"\n")                       # blank line at end 

    @property
    def isDefault (self) -> bool:
       """ True if no options are set"""
       return not bool (self.nml) 


    def set_to_default (self):
        """ resets self to default values """

        # just remove complete namelist group 
        nml : dict = self._input_file.nml_file
        nml.pop (self.name, None) 


# --------- Concrete subclasses ------------------------------------


class Nml_info (Nml_Abstract):
    # additional namelist for AE with meta informations 
    """ 
    &info                                          ! main control of optimization
    description(1)   = 'The first line ...'        ! description for thsi input file 
    description(2)   = 'and the second and so on'  !  
    author           = 'Jochen Guenzel'            ! author of ths input file 
    ref_airfoil(1)   = 'MH30.dat'                  ! reference airfoils 
    ref_airfoil(2)   = 'JX-GS3-100.dat'
    / 
    """

    name = "info"


    @override
    def _write_arrays (self, aStream : TextIO):
        """ write arrays to stream"""

        # write description as single value like 
        # description(1)   = 'first line'                    
        # description(2)   = 'second'                    
        # ref_airfoil(1)   = 'MH30.dat'                  ! reference airfoils 
        # ref_airfoil_scale(1)   = 1.0                   ! reference airfoils scale

        descriptions = self._get('description', [])        
        for i, description in enumerate (descriptions):
            self._write_entry (aStream, f"description({i+1})", description)

        ref_airfoils = self._get('ref_airfoil', [])        
        for i, ref_airfoil in enumerate (ref_airfoils):
            self._write_entry (aStream, f"ref_airfoil({i+1})", ref_airfoil)

        for i, ref_airfoil_scale in enumerate (self.ref_airfoils_scale):
            self._write_entry (aStream, f"ref_airfoil_scale({i+1})", ref_airfoil_scale)
            

    @property
    def author (self) -> str:                   return self._get('author', default='')
    def set_author (self, aVal):                self._set ('author', aVal) 

    @property
    def descriptions (self) -> list :           
        return self._get('description', default=[])[:2]
    def set_descriptions (self, aList : list):  self._set ('description', [line for line in aList if line][:2]) 

    @property
    def descriptions_string (self) -> str:      
        return '\n'.join(self.descriptions)

    @property
    def ref_airfoils_pathFileName (self) -> list[str]: 
        refs = self._get('ref_airfoil', default=[])
        return list(dict.fromkeys(refs))                    # sanity - remove duplicates
    def set_ref_airfoils_pathFileName (self, aList:list):   self._set ('ref_airfoil', [line for line in aList if line]) 

    @property
    def ref_airfoils_scale (self) -> list[float|None]: 
        nref_airfoils = len (self.ref_airfoils_pathFileName)
        scales = self._get('ref_airfoil_scale', default=[None] * nref_airfoils)
        if len(scales) < nref_airfoils:
            scales.extend ([None] * (nref_airfoils - len(scales)))
        return scales
    
    def set_ref_airfoils_scale (self, aList:list):   
        self._set ('ref_airfoil_scale', [scale for scale in aList if scale]) 


class Nml_optimization_options (Nml_Abstract):
    """ 
    &optimization_options                          ! main control of optimization
    airfoil_file     = '<mySeedAirfoil>'           ! either '.dat', '.bez' or '.hicks' file 
    shape_functions  = 'hicks-henne'               ! either 'hicks-henne' or 'bezier'
    cpu_threads      = -1                          ! no of cpu threads or -n less than available 
    show_details     = .true.                      ! show details of actions and results 
    """

    name = "optimization_options"

    HICKS_HENNE = 'hicks-henne'
    BEZIER      = 'bezier'
    LEGACY_CAMB_THICK = 'camb-thick'

    SHAPE_FUNCTIONS = [HICKS_HENNE, BEZIER]

    def __init__(self, *args):

        super().__init__(*args)

        # Migrate deprecated legacy value immediately during init.
        shape = self._get('shape_functions', default=self.HICKS_HENNE)
        if shape == self.LEGACY_CAMB_THICK:
            self._input_file.add_migration_warning(
                "Legacy shape_functions 'camb-thick' was migrated to 'bezier'."
            )
            self._set('shape_functions', self.BEZIER)
  
    @property
    def airfoil_file (self) -> str:             return self._get ('airfoil_file', default=None) 
    def set_airfoil_file (self, aStr : str):    
        self._set ('airfoil_file', relative_path (aStr, self._input_file.workingDir)) 

    @property 
    def show_details (self) -> bool:            return self._get ('show_details', default=True)
    def set_show_details (self, aVal : bool):   self._set('show_details', aVal is True)

    @property 
    def cpu_threads (self) -> int:              return self._get ('cpu_threads', default=-1)
    def set_cpu_threads (self, aVal : int):     self._set('cpu_threads', aVal is True)

    @property 
    def shape_functions (self) -> str: 
        shape = self._get ('shape_functions', default=self.BEZIER)
        return shape if shape in self.SHAPE_FUNCTIONS else self.BEZIER
    def set_shape_functions (self, aShape):     
        if aShape in self.SHAPE_FUNCTIONS:  
            self._set('shape_functions', aShape)

    @property
    def shape_functions_label_long (self) -> str:
        """  current shape functions as long label"""
        return self.shape_functions_nml.label_long 
    
    def set_shape_functions_label_long (self, aLabel : str):
        """ set actualshape functions with long label"""
        if aLabel == self._input_file.nml_bezier_options.label_long:
            self.set_shape_functions (Nml_optimization_options.BEZIER)
        else:
            self.set_shape_functions (Nml_optimization_options.HICKS_HENNE)


    @property
    def shape_functions_nml (self) -> Nml_Abstract:
        """ namelist of current shape functions"""

        if self.shape_functions == self.BEZIER:
            return self._input_file.nml_bezier_options
        else:
            return self._input_file.nml_hicks_henne_options

    @property
    def shape_functions_list (self) -> list [str]:
        """ list of available shape functions as label_long"""
        l = []
        l.append (self._input_file.nml_bezier_options.label_long)
        l.append (self._input_file.nml_hicks_henne_options.label_long)
        return l



class Nml_hicks_henne_options (Nml_Abstract):
    """ 
    &hicks_henne_options                               ! options for shape_function 'hicks-henne'
        nfunctions_top   = 3                           ! hicks-henne functions on top side              
        nfunctions_bot   = 3                           ! hicks-henne functions on bot side
        initial_perturb  = 0.1                         ! max. perturb when creating initial designs 
    """
    name = "hicks_henne_options"

    def __init__(self, *args):

        super().__init__(*args)

        # Remove deprecated option silently for legacy input files.
        self.nml.pop('smooth_seed', None)

    @property
    def label_long (self) -> str:
        return f"Hicks-Henne  ({self.nfunctions_top} top, {self.nfunctions_bot} bot)"

    @property
    def nfunctions_top (self) -> int:           return self._get ('nfunctions_top', default=3) 
    def set_nfunctions_top (self, aVal : int):  self._set ('nfunctions_top',  clip (int(aVal), 0, 10)) 

    @property
    def nfunctions_bot (self) -> int:           return self._get ('nfunctions_bot', default=3) 
    def set_nfunctions_bot (self, aVal : int):  self._set ('nfunctions_bot',  clip (int(aVal), 0, 10)) 

    @property
    def initial_perturb (self) -> float:        return self._get ('initial_perturb', default=0.1) 
    def set_initial_perturb (self, aVal:float): self._set ('initial_perturb', clip (aVal, 0.01, 0.5)) 

    @property
    def ndesign_var (self) -> int:
        """ number of design variables based on ncp"""
        return (self.nfunctions_top * 3) + (self.nfunctions_bot * 3)



class Nml_bezier_options (Nml_Abstract):
    """ 
    &bezier_options                                    ! options for shape_function 'bezier'
        ncp_top          = 5                           ! no of bezier control points on top side              
        ncp_bot          = 5                           ! no of bezier control points on bot side
        initial_perturb  = 0.1                         ! max. perturb when creating initial designs    
    """
    name = "bezier_options"

    @property
    def label_long (self) -> str:
        return f"Bezier  ({self.ncp_top} top, {self.ncp_bot} bot)"
    
    @property
    def ncp_top (self) -> int:                  return self._get ('ncp_top', default=6) 
    def set_ncp_top (self, aVal : int):         self._set ('ncp_top', clip (int(aVal), 3, 10) )

    @property
    def ncp_bot (self) -> int:                  return self._get ('ncp_bot', default=6) 
    def set_ncp_bot (self, aVal : int):         self._set ('ncp_bot', clip (int(aVal), 3, 10) )

    @property
    def initial_perturb (self) -> float:        return self._get ('initial_perturb', default=0.1) 
    def set_initial_perturb (self, aVal:float): self._set ('initial_perturb', clip (aVal, 0.01, 0.5)) 

    @property
    def ndesign_var (self) -> int:
        """ number of design variables based on ncp"""
        return (self.ncp_top * 2 - 5) + (self.ncp_bot * 2 - 5)


class Nml_operating_conditions (Nml_Abstract):
    """ 
    &operating_conditions

        allow_improved_target  = .true.                ! allow result to be better than target value
        
        re_default             = 400000                ! use this Reynolds number for operating points
        re_default_as_resqrtcl = .false.               ! interpret re number as type 2 (Re*sqrt(cl)) 
        mach_default           = 0.0                   ! use this Mach number for operating points 
        
        use_flap               = .false.               ! activate flap setting or optimization
        x_flap                 = 0.75                  ! chord position of flap 
        y_flap                 = 0.0                   ! vertical hinge position 
        y_flap_spec            = 'y/c'                 ! ... in chord unit or 'y/t' relative to height
        flap_angle_default     = 0.0                   ! default flap angle for all op points

        noppoint         = 0                           ! no of operating points  

        op_mode(1)       = 'spec_cl'                   ! op either 'spec_cl' or 'spec_al' based             
        op_point(1)      = 0.0                         ! value of either cl or alpha         
        optimization_type(1) = 'target-drag'           ! 'min-drag', 'max-glide', 'min-sink', 
                                                       ! 'max-lift', 'max-xtr', 
                                                       ! 'target-drag', 'target-glide', 'target-moment', 
        target_value(1)  = 0.0                         ! target value if type = 'target-...'              
        weighting(1)     = 1.0                         ! weighting during optimization 
        reynolds(1)      =                             ! individual re number of op (default: re_default) 
        mach(1)          =                             ! individual mach number of op (default: mach_default) 
        ncrit_pt(1)      =                             ! individual ncrit of op  

        flap_angle(1)    =                             ! individual flap angle (default: flap_angle_default)
        flap_optimize(1) = .false.                     ! optimize this flap angle         
    """

    name = "operating_conditions"

    def __init__ (self, *args):

        self._opPoint_defs = None 
        super().__init__(*args)


    @override
    def _write_arrays (self, aStream : TextIO):
        """ write arrays to stream"""

        # write op_points as single value like 
        # op_mode(1)       = 'spec_cl'                    
        # op_point(1)      = 0.0                           
        # optimization_type(1) = 'target-drag'        

        op_points = self._get('op_point', [])        

        noneArr = [None] * len(op_points)                       # len op_points is master

        optimization_types  = self._get('optimization_type', noneArr)
        target_values       = self._get('target_value', noneArr)
        weightings          = self._get('weighting', noneArr)
        reynolds            = self._get('reynolds', noneArr)        
        machs               = self._get('mach', noneArr)    
        ncrits              = self._get('ncrit_pt', noneArr)
        op_modes            = self._get('op_mode', noneArr)
        flap_optimizes      = self._get('flap_optimize', noneArr)
        flap_angles         = self._get('flap_angle', noneArr)

        for i, op_point in enumerate (op_points):

            aStream .write (f"\n")                      # blank line 

            self._write_entry (aStream, f"op_mode({i+1})", op_modes[i])
            self._write_entry (aStream, f"op_point({i+1})", op_point)
            self._write_entry (aStream, f"optimization_type({i+1})", optimization_types[i])
            self._write_entry (aStream, f"target_value({i+1})", target_values[i])
            self._write_entry (aStream, f"weighting({i+1})", weightings[i])
            self._write_entry (aStream, f"reynolds({i+1})", reynolds[i])
            self._write_entry (aStream, f"mach({i+1})", machs[i])
            self._write_entry (aStream, f"ncrit_pt({i+1})", ncrits[i])
            self._write_entry (aStream, f"flap_optimize({i+1})", flap_optimizes[i])
            self._write_entry (aStream, f"flap_angle({i+1})", flap_angles[i])


    @property
    def re_default (self) -> float:             return self._get('re_default', default=400000)
    def set_re_default (self, aVal):            self._set ('re_default', clip (aVal, 1000, 1e8-1)) 

    @property
    def re_default_asK (self) -> int:           return int (self.re_default/1000) 
    def set_re_default_asK (self, aVal):        self.set_re_default (aVal * 1000)

    @property
    def mach_default (self) -> float:           return self._get('mach_default', default=0) 
    def set_mach_default (self, aVal):          self._set ('mach_default', clip (aVal, 0, 10)) 

    @property 
    def re_default_as_resqrtcl (self) -> bool:  return self._get ('re_default_as_resqrtcl', default=False)
    def set_re_default_as_resqrtcl (self, aVal : bool): self._set ('re_default_as_resqrtcl', aVal is True)

    @property 
    def allow_improved_target (self) -> bool:   return self._get('allow_improved_target', default=True)
    def set_allow_improved_target (self, aVal : bool): self._set('allow_improved_target', aVal is True)

    @property 
    def use_flap (self) -> bool:                return self._get('use_flap', default=False)
    def set_use_flap (self, aVal : bool):       self._set('use_flap', aVal is True)

    @property
    def x_flap (self) -> float:                 return self._get('x_flap', default=0.75)
    def set_x_flap (self, aVal):                self._set ('x_flap', clip (aVal, 0.0, 1.0)) 

    @property
    def y_flap (self) -> float:                 return self._get('y_flap', default=0.0)
    def set_y_flap (self, aVal):                self._set ('y_flap', clip (aVal, 0.0, 1.0)) 

    @property
    def flap_angle_default (self) -> float:     return self._get('flap_angle_default', default=0.0)
    def set_flap_angle_default (self, aVal):    self._set ('flap_angle_default', clip (aVal, -45.0, 45.0)) 

    @property 
    def y_flap_of_thickness (self) -> bool:     
        """ is y position value as fraction from thickness"""
        entry = self._get('y_flap_spec', default='y/t')
        return True if entry == 'y/t' else False    
    def set_y_flap_of_thickness (self, aVal : bool): self._set('y_flap_spec', 'y/t' if aVal else 'y/c')

    @property
    def noppoint (self) -> int:                 return self._get('noppoint', default=0)
    def set_noppoint (self, aVal):              self._set ('noppoint', clip (int(aVal), 0, 50)) 


    @property
    def opPoint_defs (self) -> OpPoint_Definitions :
        """ 
        op point definitions as list of OpPoint_Definition 
        ! set is done via OpPoint_Definitions " 
        """

        if self._opPoint_defs is None: 
            self._opPoint_defs = OpPoint_Definitions(self, self._input_file)
        return self._opPoint_defs



class Nml_paneling_options (Nml_Abstract):
    """ 
    &paneling_options                                  ! options for re-paneling before optimization 
        npan             = 160                         ! no of panels of airfoil
        npoint           = 161                         ! alternative: number of coordinate points
        le_bunch         = 0.86                        ! panel bunch at leading edge  - 0..1 (max) 
        te_bunch         = 0.6                         ! panel bunch at trailing edge - 0..1 (max) 
    """
    name = "paneling_options"

    @property
    def npoint (self) -> int:                   return self._get('npoint', default=161) 
    def set_npoint (self, aVal : int):          self._set ('npoint', clip (int(aVal), 80, 300)) 
    
    @property
    def npan (self) -> int:                     return self.npoint - 1 
    def set_npan (self, aVal : int):            self.set_npoint (aVal + 1)
    
    @property
    def le_bunch (self) -> float:               return self._get('le_bunch', default=0.86) 
    def set_le_bunch (self, aVal : float):      self._set('le_bunch', clip (aVal, 0.0, 1.0)) 

    @property
    def te_bunch (self) -> float:               return self._get('te_bunch', default=0.6) 
    def set_te_bunch (self, aVal : float):      self._set('te_bunch', clip (aVal, 0.0, 1.0)) 



class Nml_particle_swarm_options (Nml_Abstract):
    """ 
    &particle_swarm_options                            ! options for particle swarm optimization - PSO
        pop              = 30                          ! swarm population - no of particles 
        min_radius       = 0.001                       ! design radius when optimization shall be finished
        max_iterations   = 500                         ! max no of iterations 
        max_retries      = 2                           ! no of particle retries for geometry violations
        max_speed        = 0.1                         ! max speed of a particle in solution space 0..1 
        init_attempts    = 1000                        ! no of tries to get initial, valid design 
        convergence_profile = 'exhaustive'             ! either 'exhaustive' or 'quick'
    """
    name = "particle_swarm_options"

    EXHAUSTIVE  = 'exhaustive'
    QUICK       = 'quick'
    LEGACY_QUICK_CAMB  = 'quick_camb_thick'

    POSSIBLE_PROFILES = [EXHAUSTIVE, QUICK]

    def __init__(self, *args):

        super().__init__(*args)

        # Normalize deprecated legacy profile value on load.
        profile = self._get('convergence_profile', default=self.EXHAUSTIVE)
        if profile == self.LEGACY_QUICK_CAMB:
            self._set('convergence_profile', self.QUICK)

    @property
    def pop (self) -> int:                      return self._get('pop', default=30) 
    def set_pop (self, aVal : int):             self._set('pop', clip (int(aVal), 5, 100)) 

    @property
    def max_iterations (self) -> int:           return self._get('max_iterations', default=500) 
    def set_max_iterations (self, aVal : int):  self._set('max_iterations', clip (int(aVal), 0, 9999))

    @property
    def min_radius (self) -> float:             return self._get('min_radius', default=0.001) 
    def set_min_radius (self, aVal : float):    self._set('min_radius', clip (aVal, 0.0, 1.0))

    @property
    def max_retries (self) -> int:              return self._get('max_retries', default=2) 
    def set_max_retries (self, aVal : int):     self._set('max_retries', clip (int(aVal), 0, 5))

    @property
    def max_speed (self) -> float:              return self._get('max_speed', default=0.1) 
    def set_max_speed (self, aVal : float):     self._set('max_speed', clip (aVal, 0.01, 0.7))

    @property
    def init_attempts (self) -> int:            return self._get('init_attempts', default=1000) 
    def set_init_attempts (self, aVal : int):   self._set('init_attempts', clip (int(aVal), 0, 9999))

    @property
    def random_seed (self) -> int:              return self._get('random_seed', default=0) 
    def set_random_seed (self, aVal : int):     self._set('random_seed', clip (int(aVal), 0, 9999))

    @property
    def convergence_profile (self) -> str:
        profile = self._get('convergence_profile', default=self.EXHAUSTIVE)
        return profile if profile in self.POSSIBLE_PROFILES else self.EXHAUSTIVE
    def set_convergence_profile (self,aVal:str):
        if aVal in self.POSSIBLE_PROFILES:      self._set('convergence_profile', aVal) 



class Nml_xfoil_run_options (Nml_Abstract):
    """ 
    &xfoil_run_options
        ncrit            = 9                           ! ncrit default value for op points 
        xtript           = 1.0                         ! forced transition point 0..1 - top  
        xtripb           = 1.0                         ! forced transition point 0..1 - bot  
        bl_maxit         = 50                          ! max no of xfoil iterations to converge
        vaccel           = 0.005                       ! xfoil vaccel parameter
        fix_unconverged  = .true.                      ! auto retry when op point doesn't converge
        reinitialize     = .false.                     ! reinit xfoil boundary layer after each op point 
    """
    name = "xfoil_run_options"

    @property
    def ncrit (self) -> float:                  return self._get('ncrit', default=9) 
    def set_ncrit (self, aVal : float):         self._set('ncrit', clip (aVal, 1.0, 20.0))

    @property
    def xtript (self) -> float:                 return self._get('xtript', default=1.0) 
    def set_xtript (self, aVal : float):        self._set('xtript', clip (aVal, 0.01, 1.0))

    @property
    def xtripb (self) -> float:                 return self._get('xtripb', default=1.0) 
    def set_xtripb (self, aVal : float):        self._set('xtripb', clip (aVal, 0.01, 1.0))

    @property
    def bl_maxit (self) -> int:                 return self._get('bl_maxit', default=50) 
    def set_bl_maxit (self, aVal : int):        self._set('bl_maxit', clip (int(aVal), 1, 500))

    @property
    def vaccel (self) -> float:                 return self._get('vaccel', default=0.005) 
    def set_vaccel (self, aVal : float):        self._set('vaccel', clip (aVal, 0.0, 0.1))

    @property
    def fix_unconverged (self) -> bool:         return self._get('fix_unconverged', default=True) 
    def set_fix_unconverged (self, aVal:bool):  self._set('fix_unconverged', aVal is True) 
                                            
    @property
    def reinitialize (self) -> bool:            return self._get('reinitialize', default=False) 
    def set_reinitialize (self, aVal:bool):     self._set('reinitialize', aVal is True) 



class Nml_curvature (Nml_Abstract):
    """ 
    &curvature                                         ! geometry curvature constraints for optimization 
        check_curvature  = .true.                      ! check curvature during optimization
        auto_curvature   = .true.                      ! auto determine thresholds for curvature and bumps
        max_curv_reverse_top = 0                       ! max no of curvature reversals - top ("reflexed"?)
        max_curv_reverse_bot = 0                       ! max no of curvature reversals - bot ("rearloading"?)
        curv_threshold   = 0.1                         ! threshold to detect reversals 
        max_te_curvature = 5.0                         ! max curvature at trailing edge
/    """
    name = "curvature"

    def __init__ (self, *args):

        super().__init__(*args)

        # Remove deprecated curvature options silently for legacy input files.
        self.nml.pop('curv_top_spec', None)
        self.nml.pop('curv_bot_spec', None)
        self.nml.pop('max_spikes_top', None)
        self.nml.pop('max_spikes_bot', None)
        self.nml.pop('spike_threshold', None)
        self.nml.pop('max_le_curvature_diff', None)

    @property
    def check_curvature (self) -> bool:         return self._get('check_curvature', default=True) 
    def set_check_curvature (self, aVal:bool):  self._set('check_curvature', aVal is True) 

    @property
    def auto_curvature (self) -> bool:          return self._get('auto_curvature', default=True) 
    def set_auto_curvature (self, aVal : bool): self._set('auto_curvature', aVal is True) 

    @property
    def max_curv_reverse_top (self) -> int:     return self._get('max_curv_reverse_top', default=0) 
    def set_max_curv_reverse_top (self, aVal: int | bool):
        if isinstance (aVal, bool):
            aVal = 1 if aVal else 0
        self._set('max_curv_reverse_top', clip (int(aVal), 0, 5))

    @property
    def max_curv_reverse_bot (self) -> int:     return self._get('max_curv_reverse_bot', default=0) 
    def set_max_curv_reverse_bot (self, aVal: int | bool): 
        if isinstance (aVal, bool):
            aVal = 1 if aVal else 0
        self._set('max_curv_reverse_bot', clip (int(aVal), 0, 5))

    @property
    def curv_threshold (self) -> float:         return self._get('curv_threshold', default=0.1) 
    def set_curv_threshold (self, aVal:float):  self._set('curv_threshold', clip (aVal, 0.01, 1.0))

    @property
    def max_te_curvature (self) -> float:       return self._get('max_te_curvature', default=5.0) 
    def set_max_te_curvature (self,aVal:float): self._set('max_te_curvature', clip (aVal, 0.01, 50) if aVal != 5.0 else None)




#-------------------------------------------------------------------------------
# Geometric Constraint Definition 
#-------------------------------------------------------------------------------


CON_MIN             = "min"
CON_MAX             = "max"

class GeoConstraint_Definition:
    """
    A single geometry constraint definition.
    Geometry parameters are accessed through the unified get_geo_parm() API.
    """

    TE_SIDE_SAFETY_DELTA = 1.0
    SEED_SAFETY_EPSILON = 0.0001                            # eg for thickness 0.0800, smallest max is 0.0801, biggest min is 0.0799 

    def __init__(self,
                 myList,
                 key: str,                                  # xo2 name like "max_tickness"
                 parm : geo_parm,                           # associated geo_parm 
                 kind: str,                                 # CON_MIN or CON_MAX
                 default = None,
                 physical_lim: tuple | None = None,         # physical limits (lo, hi) - if not set, no physical limits
                 physical_x_lim: tuple | None = None,       # for tuple constraints: physical limits for x value (lo, hi) 
                 physical_t_lim: tuple | None = None,       # for tuple constraints: physical limits for t value (lo, hi)
                 disabled_getter: Callable | None = None,   # function to check if constraint is disabled 
                 ):

        if not key:
            raise ValueError("GeoConstraint_Definition requires non-empty key")

        if not isinstance(parm, geo_parm):
            raise TypeError(f"Invalid geo_parm for constraint '{key}': {parm}")

        if kind not in (CON_MIN, CON_MAX):
            raise ValueError(f"Invalid constraint kind for '{key}': {kind}")

        is_tuple_def = physical_x_lim is not None or physical_t_lim is not None
        if is_tuple_def and parm != geo_parm.THICKNESS_AT:
            raise ValueError(f"Tuple constraint '{key}' requires parm THICKNESS_AT")
        if parm == geo_parm.THICKNESS_AT and not is_tuple_def:
            raise ValueError(f"Constraint '{key}' with THICKNESS_AT requires tuple limits")
        if is_tuple_def and (physical_x_lim is None or physical_t_lim is None):
            raise ValueError(f"Tuple constraint '{key}' requires both x and t limits")

        self._myList = myList
        self._key = key
        self._parm = parm
        self._kind = kind
        self._default = default
        self._physical_lim = physical_lim
        self._physical_x_lim = physical_x_lim
        self._physical_t_lim = physical_t_lim
        self._disabled_getter = disabled_getter

    @property
    def parm(self) -> geo_parm:
        return self._parm

    @property
    def _nml(self) -> 'Nml_constraints':
        """Owner Nml_constraints."""
        return self._myList


    @property
    def key(self) -> str:
        return self._key


    @property
    def is_tuple(self) -> bool:
        return self.physical_t_lim is not None or self.physical_x_lim is not None


    @property
    def is_min(self) -> bool:
        return self._kind == CON_MIN 


    @property
    def is_max(self) -> bool:
        return self._kind == CON_MAX

    @property
    def physical_lim(self) -> tuple | None:
        return self._physical_lim


    @property
    def physical_x_lim(self) -> tuple | None:
        return self._physical_x_lim


    @property
    def physical_t_lim(self) -> tuple | None:
        return self._physical_t_lim


    @property
    def default(self):
        """ default value - if not set, take seed value """
        if self._default is not None:
            return self._default
        if self.is_tuple:
            x_val = self.seed_at
            t_val = self.seed_value
            if x_val is None and t_val is None:
                return None
            return (x_val, t_val)
        return self.seed_value


    @property
    def disabled(self) -> bool:
        if self._disabled_getter is None:
            return False
        try:
            return bool(self._disabled_getter())
        except Exception:
            return False
    

    def _clip_x(self, x_val: float) -> float:
        """Clip x value to physical x limits."""
        if self.physical_x_lim is not None and x_val is not None:
            return clip(x_val, self.physical_x_lim[0], self.physical_x_lim[1])
        return x_val

    def _clip_val(self, val: float, lim: tuple | None = None, x_val: float | None = None) -> float:
        """Clip value to limits, deriving effective limits when not explicitly provided."""
        if lim is None:
            lim = self._effective_limit(x_val=x_val)

        if self.is_tuple and isinstance(lim, (tuple, list)) and len(lim) >= 2:
            # Tuple constraints use (x_lim, t_lim); clip scalar t against t_lim.
            lim = lim[1]

        if lim is not None and val is not None:
            return clip(val, lim[0], lim[1])
        return val

    def _seed_geo_value(self, x_val: float | None = None):
        """Seed geometry value (scalar), queried optionally at x for tuple constraints."""
        try:
            airfoil = self._nml.airfoil_seed
            if airfoil is None or airfoil.geo is None:
                return None

            if x_val is None:
                seed_result = airfoil.geo.get_geo_parm(self._parm)
            else:
                seed_result = airfoil.geo.get_geo_parm(self._parm, x=x_val)

            return seed_result[1] if isinstance(seed_result, (tuple, list)) and len(seed_result) >= 2 else seed_result

        except (AttributeError, TypeError, ValueError):
            return None

    def _effective_limit(self, x_val: float | None = None):
        """Effective constraint limit for current state or an optional x position."""
        seed_val = None

        if self.is_tuple:
            x_lim = self.physical_x_lim
            t_lim = self.physical_t_lim
            query_x = self.value_x if x_val is None else x_val
            if t_lim is None or query_x is None:
                return (x_lim, t_lim)

            if self.is_max or self.is_min:
                seed_val = self._seed_geo_value(query_x)
            lo, hi = t_lim
        else:
            lim = self.physical_lim
            if lim is None:
                return None

            lo, hi = lim

            if self.is_max or self.is_min:
                seed_val = self.seed_value

        if seed_val is not None:
            if self.is_max:
                seed_guard = seed_val + self.SEED_SAFETY_EPSILON
                lo = max(lo, seed_guard)
            elif self.is_min:
                seed_guard = seed_val - self.SEED_SAFETY_EPSILON
                hi = min(hi, seed_guard)

        if not self.is_tuple:
            # Keep side TE angle constraints separated by a safety margin.
            # This avoids upper/lower helper lines crossing during editing.
            if self._parm == geo_parm.TE_ANGLE_UPPER:
                other = self._nml.max_te_bot_angle
                other_val = other.value if other.is_active else None
                if other_val is not None:
                    lo = max(lo, float(other_val) + self.TE_SIDE_SAFETY_DELTA)
            elif self._parm == geo_parm.TE_ANGLE_LOWER:
                other = self._nml.min_te_top_angle
                other_val = other.value if other.is_active else None
                if other_val is not None:
                    hi = min(hi, float(other_val) - self.TE_SIDE_SAFETY_DELTA)

        if lo > hi:
            lo = hi

        return (x_lim, (lo, hi)) if self.is_tuple else (lo, hi)

    @property
    def seed_value(self):
        """Get seed value (scalar) for this constraint via get_geo_parm() API."""
        if self.is_tuple:
            x_val = self.value_x
            if x_val is None:
                return None
            return self._seed_geo_value(x_val)
        return self._seed_geo_value()


    @property
    def seed_at(self) -> float | None:
        """x anchor/seed position for plotting helpers and markers."""

        x_val = None

        if self.is_tuple:
            x_val = self.value_x
        else:
            # For scalar constraints, try to get x from seed value
            try:
                seed_val = self._nml.airfoil_seed.geo.get_geo_parm(self._parm)
                x_val    = seed_val[0]
            except (AttributeError, TypeError, ValueError, IndexError):
                pass

        if x_val is None:
            return None

        return self._clip_x(x_val)


    @property
    def effective_limits(self):
        """ effective limits for this constraint, taking into account physical limits and seed value"""
        return self._effective_limit()


    @property
    def value(self):
        if self.is_tuple:
            val = self._nml._get(self._key, default=None)
            if isinstance (val, (tuple, list)) and len(val) >= 2:
                return (val[0], val[1])
            return None
        return self._nml._get(self._key, default=None)


    @property
    def _value_decimals(self) -> int | None:
        key = self.key.lower()
        if "angle" in key:
            return 2
        if "thickness" in key or "camber" in key:
            return 4
        return None


    def _round_for_storage(self, value):
        if value is None:
            return None

        decimals = self._value_decimals
        if decimals is None:
            return value

        try:
            return round(float(value), decimals)
        except (TypeError, ValueError):
            return value


    def set_value(self, aVal):
        # Handle None case upfront (same for both tuple and non-tuple)
        if aVal is None:
            self._nml._set(self._key, None)
            return

        if self.is_tuple:
            # For tuple constraints, aVal must be a (x, t) tuple
            if not (isinstance(aVal, (tuple, list)) and len(aVal) >= 2):
                raise TypeError(f"Constraint '{self.key}' expects tuple value (x, t)")

            x_val = aVal[0]
            t_val = aVal[1]

            # Clip x to physical limits
            x_val = self._clip_x(x_val)

            # Clip t to limits and store
            t_val = self._clip_val(t_val, x_val=x_val)
            t_val = self._round_for_storage(t_val)
            self._nml._set(self._key, (x_val, t_val) if x_val is not None or t_val is not None else None)
        else:
            # For scalar constraints, clip to effective limits
            aVal = self._clip_val(aVal)
            aVal = self._round_for_storage(aVal)
            self._nml._set(self._key, aVal)


    @property
    def is_active(self) -> bool:
        if self.disabled:
            return False
        val = self.value
        if isinstance(val, (tuple, list)):
            return len(val) >= 2 and val[0] is not None and val[1] is not None
        return val is not None


    def set_is_active(self, on: bool):
        if on and self.disabled:
            return
        if on and not self.is_active:
            self.set_value (self.default)
        elif not on:
            self.set_value (None)


    @property
    def value_x (self) -> float | None:
        if not self.is_tuple:
            return None

        val = self.value
        if isinstance(val, (tuple, list)) and len(val) >= 1 and val[0] is not None:
            return self._clip_x(val[0])

        if self.physical_x_lim is not None:
            x_lo, x_hi = self.physical_x_lim
            return self._clip_x((x_lo + x_hi) / 2.0)

        return self._clip_x(0.5)


    def set_value_x (self, aVal : float | None):
        val = self.value
        t_val = val[1] if isinstance(val, (tuple, list)) else None
        self.set_value ((aVal, t_val))


    @property
    def value_t (self) -> float | None:
        val = self.value
        return val[1] if isinstance(val, (tuple, list)) else None


    def set_value_t (self, aVal : float | None):
        val = self.value
        x_val = val[0] if isinstance(val, (tuple, list)) else None
        self.set_value ((x_val, aVal))


    @property
    def x_lim (self) -> tuple | None:
        return self.physical_x_lim



    def limits(self) -> tuple:
        """Placeholder for future seed-dependent limits."""
        return self.effective_limits




class Nml_constraints (Nml_Abstract):
    """ 
    &constraints                                       ! geometry constraints for optimization
        check_geometry   = .true.                      ! check geometry against geometry constraints 
        min_te_angle     = 2.d0                        ! min trailing edge angle in degrees
        symmetrical      = .false.                     ! force airfoil to be symmetrical 
        min_thickness    =                             ! min thickness        (better use geometry targets) 
        max_thickness    =                             ! max thickness        (better use geometry targets) 
        min_camber       =                             ! min camber           (better use geometry targets) 
        max_camber       =                             ! max camver           (better use geometry targets) 
        min_te_top_angle =                             ! min top-side trailing edge angle in degrees
        max_te_bot_angle =                             ! max bottom-side trailing edge angle in degrees
        min_flap_angle   =                             ! minimum flap angle in degrees
        max_flap_angle   =                             ! maximum flap angle in degrees
        min_thickness_at_x =                           ! minimum thickness at x/c location
    """
    name = "constraints"

    def __init__ (self, *args):
        super().__init__(*args)
        self._min_thickness = None
        self._min_thickness_at_x = None
        self._max_thickness = None
        self._min_camber = None
        self._max_camber = None
        self._min_te_angle = None
        self._min_te_top_angle = None
        self._max_te_bot_angle = None
        self._min_flap_angle = None
        self._max_flap_angle = None

    @property 
    def airfoil_seed (self) -> Airfoil:
        """Airfoil seed for geometry constraints."""
        return self._input_file.airfoil_seed


    def _disabled_geometry_off(self) -> bool:
        return False


    def _disabled_non_symmetric(self) -> bool:
        return self.symmetrical


    @property
    def all_constraints(self) -> list[GeoConstraint_Definition]:
        """All geometry constraint definitions in a stable order."""
        return [
            self.min_thickness,
            self.min_thickness_at_x,
            self.max_thickness,
            self.min_camber,
            self.max_camber,
            self.min_te_angle,
            self.min_te_top_angle,
            self.max_te_bot_angle,
            self.min_flap_angle,
            self.max_flap_angle,
        ]

    
    @property
    def min_thickness (self) -> GeoConstraint_Definition:
        if self._min_thickness is None:
            self._min_thickness = GeoConstraint_Definition(self, 'min_thickness',
                parm = geo_parm.THICKNESS,
                kind = CON_MIN,
                physical_lim = (0.001, 0.30),
                disabled_getter = self._disabled_geometry_off)
        return self._min_thickness

    @property
    def min_thickness_at_x (self) -> GeoConstraint_Definition:
        if self._min_thickness_at_x is None:
            self._min_thickness_at_x = GeoConstraint_Definition(self, 'min_thickness_at_x',
                parm = geo_parm.THICKNESS_AT,
                kind = CON_MIN,
                physical_x_lim = (0.0, 1.0),
                physical_t_lim = (0.001, 0.30),
                disabled_getter = self._disabled_geometry_off)
        return self._min_thickness_at_x

    @property
    def max_thickness (self) -> GeoConstraint_Definition:
        if self._max_thickness is None:
            self._max_thickness = GeoConstraint_Definition(self, 'max_thickness',
                parm = geo_parm.THICKNESS,
                kind = CON_MAX,
                physical_lim = (0.001, 0.30),
                disabled_getter = self._disabled_geometry_off)
        return self._max_thickness

    @property
    def min_camber (self) -> GeoConstraint_Definition:
        if self._min_camber is None:
            self._min_camber = GeoConstraint_Definition(self, 'min_camber',
                parm = geo_parm.CAMBER,
                kind = CON_MIN,
                physical_lim = (0.001, 0.30),
                disabled_getter = self._disabled_non_symmetric)
        return self._min_camber

    @property
    def max_camber (self) -> GeoConstraint_Definition:
        if self._max_camber is None:
            self._max_camber = GeoConstraint_Definition(self, 'max_camber',
                parm = geo_parm.CAMBER,
                kind = CON_MAX,
                physical_lim = (-0.30, 0.30),
                disabled_getter = self._disabled_non_symmetric)
        return self._max_camber

    @property
    def min_te_angle (self) -> GeoConstraint_Definition:
        if self._min_te_angle is None:
            self._min_te_angle = GeoConstraint_Definition(self, 'min_te_angle',
                parm = geo_parm.TE_ANGLE,
                kind = CON_MIN,
                physical_lim = (0.1, 40.0),
                disabled_getter = self._disabled_geometry_off)
        return self._min_te_angle

    @property
    def min_te_top_angle (self) -> GeoConstraint_Definition:
        if self._min_te_top_angle is None:
            self._min_te_top_angle = GeoConstraint_Definition(self, 'min_te_top_angle',
                parm = geo_parm.TE_ANGLE_UPPER,
                kind = CON_MIN,
                physical_lim = (-90.0, 90.0),
                disabled_getter = self._disabled_non_symmetric)
        return self._min_te_top_angle

    @property
    def max_te_bot_angle (self) -> GeoConstraint_Definition:
        if self._max_te_bot_angle is None:
            self._max_te_bot_angle = GeoConstraint_Definition(self, 'max_te_bot_angle',
                parm = geo_parm.TE_ANGLE_LOWER,
                kind = CON_MAX,
                physical_lim = (-90.0, 90.0),
                disabled_getter = self._disabled_non_symmetric)
        return self._max_te_bot_angle

    @property
    def min_flap_angle (self) -> GeoConstraint_Definition:
        if self._min_flap_angle is None:
            self._min_flap_angle = GeoConstraint_Definition(self, 'min_flap_angle',
                parm = geo_parm.FLAP_ANGLE,
                kind = CON_MIN,
                default = -15.0,
                physical_lim = (-45.0, 45.0),
                disabled_getter = self._disabled_geometry_off)
        return self._min_flap_angle

    @property
    def max_flap_angle (self) -> GeoConstraint_Definition:
        if self._max_flap_angle is None:
            self._max_flap_angle = GeoConstraint_Definition(self, 'max_flap_angle',
                parm = geo_parm.FLAP_ANGLE,
                kind = CON_MAX,
                default = 15.0,
                physical_lim = (-45.0, 45.0),
                disabled_getter = self._disabled_geometry_off)
        return self._max_flap_angle


    def revalidate_to_seed (self):
        """Re-apply effective limits to all currently active constraints."""
        for con in self.all_constraints:
            if con.is_active:
                con.set_value(con.value)


    @override
    def write_to_stream (self, aStream: TextIO):

        # ensure check_geometry is consistent with active constraints 
        self._set('check_geometry', self.check_geometry)

        super().write_to_stream(aStream)


    @property
    def check_geometry (self) -> bool:
        return any(con.is_active for con in self.all_constraints)

    def set_check_geometry (self, aVal:bool):
        # Legacy compatibility: "off" clears all constraints. "on" is derived from active constraints.
        if not aVal:
            for con in self.all_constraints:
                con.set_value(None)

    @property
    def symmetrical (self) -> bool:             return self._get('symmetrical', default=False) 
    def set_symmetrical (self, aVal : bool):    self._set('symmetrical', aVal is True) 




class Nml_geometry_targets (Nml_Abstract):
    """ 
    &geometry_targets                                  ! geometry targets which should be achieved
        ngeo_targets     = 0                           ! no of geometry targets 
        target_type(1)   = ''                          ! either 'camber', 'thickness'
        target_value(1)  = 0.0                         ! target value to achieve 
        weighting(1)     = 1.0                         ! weighting of this target
    """
    name = "geometry_targets"

    def __init__ (self, *args):

        self._geoTarget_defs = None 
        super().__init__(*args)


    @override
    def _write_arrays (self, aStream : TextIO):
        """ write arrays to stream"""

        # write geo targets as single value like 
        # target_type(1)   = 'thickness'                          
        # target_value(1)  = 0.078                         
        # target_string(1) = 0.0                       
        # weighting(1)     = 1.0                        

        target_types = self._get('target_type', [])        

        noneArr = [None] * len(target_types)                       # len op_points is master

        target_values = self._get('target_value',       noneArr)
        weightings    = self._get('weighting',          noneArr)

        for i, _ in enumerate (target_types):

            if i > 0: aStream .write (f"\n")                       # blank line 

            self._write_entry (aStream, f"target_type({i+1})",      target_types[i])
            self._write_entry (aStream, f"target_value({i+1})",     target_values[i])
            self._write_entry (aStream, f"weighting({i+1})",        weightings[i])

    @property
    def ngeo_targets (self) -> int:             return self._get('ngeo_targets', default=0) 
    def set_ngeo_targets (self, aVal):          
        self._set ('ngeo_targets', clip (int(aVal), 0, 3)) 

    @property
    def geoTarget_defs (self) -> GeoTarget_Definitions:

        if self._geoTarget_defs is None: 
            self._geoTarget_defs = GeoTarget_Definitions (self)
        return self._geoTarget_defs

    @property
    def thickness (self) -> GeoTarget_Definition | None:
        """ thickess geo target if defined - else None """

        for geoTarget in self.geoTarget_defs:
            if geoTarget.optVar == geo_parm.THICKNESS:
                return geoTarget 
        return None     
    
    @property
    def camber (self) -> GeoTarget_Definition | None:
        """ camber geo target if defined - else None """

        for geoTarget in self.geoTarget_defs:
            if geoTarget.optVar == geo_parm.CAMBER:
                return geoTarget 
        return None 
    

    def activate_thickness (self, on: bool):
        """ activate / deactivate thickess geo target"""

        if not on and self.thickness:
            self.thickness._myList = None 
            self.geoTarget_defs.remove (self.thickness) 

        elif on and not self.thickness:
            geo_def = GeoTarget_Definition (self.geoTarget_defs)
            geo_def.set_optVar    (geo_parm.THICKNESS)
            thickness_seed = self._input_file.airfoil_seed.geo.max_thick
            geo_def.set_optValue  (thickness_seed)

            self.geoTarget_defs.append(geo_def)


    def activate_camber (self, on: bool):
        """ activate / deactivate camber geo target"""

        if not on and self.camber:
            self.camber._myList = None 
            self.geoTarget_defs.remove (self.camber) 

        elif on and not self.camber:
            geo_def = GeoTarget_Definition (self.geoTarget_defs)
            geo_def.set_optVar    (geo_parm.CAMBER)
            thickness_seed = self._input_file.airfoil_seed.geo.max_camb
            geo_def.set_optValue  (thickness_seed)

            self.geoTarget_defs.append(geo_def)
