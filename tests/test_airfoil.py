#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""

    Airfoil pytest classes

"""

import pytest
import numpy as np 

# -> pyproject.toml
# pythonpath = ["airfoileditor"]          # add project root to sys.path to find airfoileditor moduls

from airfoileditor.model.airfoil          import Airfoil, Airfoil_Bezier, GEO_BASIC, GEO_SPLINE
from airfoileditor.model.airfoil_examples import Root_Example, Tip_Example
from airfoileditor.model.geometry         import Geometry, Flap_Setter, Flap_Definition
from airfoileditor.model.geometry_spline  import Geometry_Splined, Curvature_of_Spline
from airfoileditor.model.geometry_bezier  import Geometry_Bezier
from airfoileditor.model.geometry_curve   import Curvature_of_Curve
from airfoileditor.model.xo2_driver       import Worker
from airfoileditor.base.common_utils      import relative_path


# temp_dir will be injected by pytest in the arguments of test functions
@pytest.fixture
def temp_dir(tmp_path):
    """Create a temporary directory for test files"""
    # just a wrapper for naming
    return tmp_path


class Test_Airfoil:

    def test_geo_basic (self): 

        airfoil = Root_Example(geometry = GEO_BASIC)
        geo : Geometry = airfoil.geo
        print (f"\n{airfoil} having {geo}")

        # base data 

        assert airfoil.nPoints == 200
        assert airfoil.nPanels == 199
        assert airfoil.isNormalized
        assert geo.te_gap == 0.03 / 100

        # thickness, camber 

        assert np.allclose(geo.thickness.highpoint.xy, (0.2904050357, 0.0764998856), atol=1e-7)
        assert np.allclose(geo.camber.highpoint.xy, (0.4152061, 0.0170131), atol=1e-7)

        geo.set_max_thick  (0.08)
        assert round(geo.max_thick,4) == 0.08

        # with pytest.raises(NotImplementedError):
        geo.set_max_thick_x (0.40)

        geo.set_max_camb   (0.02)
        assert round(geo.max_camb,3) == 0.02

        # with pytest.raises(NotImplementedError):
        geo.set_max_camb_x  (0.30)

        # normalize, repanel 

        assert not geo.normalize(), "should be False because no normalizaton needed"
        assert geo.isNormalized
        with pytest.raises(NotImplementedError):
            geo.repanel()
        
        # curvature

        airfoil = Root_Example(geometry = GEO_BASIC)
        curv : Curvature_of_Spline = airfoil.geo.curvature

        assert round(curv.upper.highpoint.y,0) == 317
        assert round(np.min (np.abs(curv.lower.y[-10:])),3) == 0.032

    
    def test_geo_splined (self): 


        airfoil = Root_Example(geometry = GEO_SPLINE)
        geo : Geometry_Splined = airfoil.geo
        print (f"\n{airfoil} having {geo}")

        # base data 

        assert airfoil.nPoints == 200
        assert airfoil.nPanels == 199
        assert not airfoil.isNormalized       
        assert geo.te_gap == 0.03 / 100 
        assert geo.le_real           == (0.0, 1.29e-05)

        # thickness, camber 

        assert np.allclose(geo.thickness.highpoint.xy, (0.2903913345, 0.0765022615), atol=1e-7)
        assert np.allclose(geo.camber.highpoint.xy, (0.4152475, 0.0170127), atol=1e-7)

        geo.set_max_thick  (0.08)
        assert round(geo.max_thick,4) == 0.08
        assert geo.x[geo.iLe] == 0.0 
        assert geo.y[geo.iLe] == 0.0 

        geo.set_max_thick_x (0.40)
        assert round(geo.max_thick_x,3) == 0.40

        geo.set_max_camb   (0.02)
        assert round(geo.max_camb,3) == 0.02

        geo.set_max_camb_x  (0.30)
        assert round(geo.max_camb_x,3) == 0.30

        assert geo.nPoints == 203, "nPoints changed with rebuild from upper and lower "


        # normalize, repanel 

        airfoil = Root_Example(geometry = GEO_SPLINE)
        geo : Geometry_Splined = airfoil.geo

        assert geo.le == (0.0, 0.0) 
        assert geo.le_real == (0.0, 1.29e-05)          

        assert geo.normalize(), "should be True because normalization needed"
        assert geo.isNormalized
        assert geo.le == (0.0, 0.0) 

        geo.repanel(nPanels=250)
        assert geo.nPanels == 250

        
        # curvature

        airfoil = Root_Example(geometry = GEO_SPLINE)
        curv : Curvature_of_Spline = airfoil.geo.curvature

        assert round(curv.upper.highpoint.y,0) == 317
        assert round(curv.lower.highpoint.y,0) == 376
        assert round(np.min (np.abs(curv.lower.y[-10:])),3) == 0.032



    def test_airfoil_geo_functions (self):

        airfoil = Root_Example(geometry = GEO_SPLINE)
        geo : Geometry_Splined = airfoil.geo

        # teGap 

        geo.set_te_gap (1.0 / 100)
        assert geo.te_gap == 1.0 / 100 
        
        # normalize, repanel 

        assert airfoil.normalize(), "should be True because normalizaton needed"
        assert airfoil.isNormalized

        # thickness, camber 

        geo.set_max_thick (10.0 / 100)
        assert round(geo.max_thick,3) == 10.0 / 100 
        geo.set_max_thick_x (30.0 / 100)
        assert round(geo.max_thick_x,2) == 30.00 / 100
        geo.set_max_camb (3.0 / 100)
        assert round(geo.max_camb,3) == 3.0 / 100
        geo.set_max_camb_x (40.0 / 100)
        assert round(geo.max_camb_x,2) == 40.00 / 100

        # blend  - splined

        airfoil  = Airfoil (name="<blend>", geometry = GEO_SPLINE)
        airfoil.set_fileName (airfoil.name + '.dat')
        airfoil1 = Root_Example(geometry = GEO_SPLINE)
        airfoil2 = Tip_Example (geometry = GEO_SPLINE)

        # as airfoil1 and 2 are not normalized thickness would differ a little 
        airfoil1.normalize()
        airfoil2.normalize()

        t1 = airfoil1.geo.max_thick
        t2 = airfoil2.geo.max_thick
        airfoil.do_blend (airfoil1, airfoil2, blendBy=0.0)
        t = airfoil.geo.max_thick
        assert t == t1  


        airfoil.do_blend (airfoil1, airfoil2, blendBy=0.5)
        t = airfoil.geo.max_thick
        assert t == 7.3015 / 100


    def test_flap(self):

        airfoil = Root_Example(geometry=GEO_SPLINE)

        flap_def = Flap_Definition()
        flap_def.set_x_flap(0.70)
        flap_def.set_flap_angle(10.0)

        airfoil.do_flap(flap_def)

        _, y_te_upper, _, y_te_lower = airfoil.geo.te
        y_te_mid = (y_te_upper + y_te_lower) / 2.0

        assert np.isclose(y_te_mid, -0.052248234128998296)



    def test_flap_concave_corner_uses_spline_intersection(self):
        side_x = np.array([0.60, 0.65, 0.70, 0.72, 0.75, 0.80, 0.85])
        side_y = np.array([0.02, 0.035, 0.05, 0.067, 0.082, 0.11, 0.16])

        x_hinge = 0.70
        y_hinge = 0.05
        beta = 15.0

        x_corner, y_corner = Flap_Setter._find_concave_corner(
            side_x, side_y, x_hinge, y_hinge, beta
        )

        assert np.isfinite(x_corner)
        assert np.isfinite(y_corner)
        assert np.isclose(x_corner, x_hinge)
        assert np.isclose(y_corner, y_hinge)

    def test_flap_concave_corner_requires_matching_xy_hinge(self):
        side_x = np.array([0.60, 0.65, 0.70, 0.72, 0.75, 0.80, 0.85])
        side_y = np.array([0.02, 0.035, 0.04, 0.067, 0.082, 0.11, 0.16])

        x_hinge = 0.70
        y_hinge = 0.05
        beta = 15.0

        x_corner, y_corner = Flap_Setter._find_concave_corner(
            side_x, side_y, x_hinge, y_hinge, beta
        )

        assert not np.isclose(x_corner, x_hinge) or not np.isclose(y_corner, y_hinge)
        assert np.isfinite(x_corner)
        assert np.isfinite(y_corner)

    def test_flap_concave_side_stays_monotone_after_corner(self):
        side_x = np.array([0.35, 0.42, 0.49, 0.56, 0.63, 0.70, 0.77, 0.84, 0.90])
        side_y = np.array([0.015, 0.022, 0.032, 0.045, 0.061, 0.088, 0.114, 0.146, 0.18])

        x_hinge = 0.55
        y_hinge = 0.10714285714285715
        beta = 4.0

        x_corner, y_corner = Flap_Setter._find_concave_corner(
            side_x, side_y, x_hinge, y_hinge, beta
        )
        x_new, y_new = Flap_Setter._process_concave_side(
            side_x, side_y, x_hinge, y_hinge, beta
        )

        assert np.isfinite(x_corner)
        assert np.isfinite(y_corner)
        assert np.all(np.diff(x_new) >= -1e-12)
        assert not np.any(np.isclose(x_new[:-1], x_new[1:]))

    def test_airfoil_file_functions (self, temp_dir):

        from pathlib import Path
        import shutil

        airfoil = Root_Example(geometry = GEO_SPLINE)
        airfoil.normalize()

        # saveAs 

        airfoil = Root_Example(geometry = GEO_SPLINE)

        destName = 'haha'
        newPathFileName = airfoil.saveAs (dir=str(temp_dir), destName=destName)
        new_airfoil = Airfoil (pathFileName=newPathFileName)
        new_airfoil.load()

        # test abs and rel path 

        absPathFileName = str(Path(newPathFileName).absolute())
        new_airfoil = Airfoil (pathFileName=absPathFileName)
        new_airfoil.load()

        workingDir = Path.cwd()
        relPath    = relative_path (absPathFileName, workingDir)
        new_airfoil = Airfoil (workingDir=workingDir, pathFileName=relPath)
        new_airfoil.load()



class Test_Airfoil_Lednicer:

    UPPER = [(0.0, 0.0), (0.5, 0.06), (1.0, 0.0)]
    LOWER = [(0.0, 0.0), (0.5, -0.04), (1.0, 0.0)]

    @staticmethod
    def _lines (upper, lower, counts="3. 3.", blank=True, columns=2) -> list[str]:
        sep   = ["\n"] if blank else []
        fmt   = "  %.4f  %.4f" + "  0.0" * (columns - 2) + "\n"
        return (["Test Lednicer\n", f" {counts}\n"] + sep +
                [fmt % p for p in upper] + sep + [fmt % p for p in lower])

    def _load (self, lines):
        return Airfoil ()._loadLines (lines)

    def test_selig_order_and_name (self):
        name, x, y = self._load (self._lines (self.UPPER, self.LOWER))

        assert name == "Test Lednicer"
        assert list (zip (x, y)) == [(1.0, 0.0), (0.5, 0.06), (0.0, 0.0), (0.5, -0.04), (1.0, 0.0)]

    def test_without_blank_lines (self):
        _, x, y = self._load (self._lines (self.UPPER, self.LOWER, blank=False))

        assert len (x) == 5 and y[1] == 0.06

    def test_more_than_two_columns (self):
        _, x, _ = self._load (self._lines (self.UPPER, self.LOWER, columns=3))

        assert len (x) == 5

    def test_lower_side_first_is_made_counter_clockwise (self):
        _, x, y = self._load (self._lines (self.LOWER, self.UPPER))

        assert list (zip (x, y)) == [(1.0, 0.0), (0.5, 0.06), (0.0, 0.0), (0.5, -0.04), (1.0, 0.0)]

    def test_different_point_counts (self):
        upper = self.UPPER + [(1.0, 0.0)]
        _, x, _ = self._load (self._lines (upper, self.LOWER, counts="4. 3."))

        assert len (x) == 6

    def test_selig_file_is_unchanged (self):
        lines = ["Selig\n", "1.0 0.0\n", "0.5 0.06\n", "0.0 0.0\n", "0.5 -0.04\n", "1.0 0.0\n"]

        name, x, y = self._load (lines)

        assert name == "Selig"
        assert list (x) == [1.0, 0.5, 0.0, 0.5, 1.0]

    def test_wrong_point_count_is_no_lednicer (self):
        assert Airfoil._lednicer_xy (self._lines (self.UPPER, self.LOWER, counts="4. 3.")) is None

    @pytest.mark.parametrize("counts", ["nan nan", "inf inf", "1. 3.", "3.5 3.5"])
    def test_invalid_counts_are_no_lednicer (self, counts):
        assert Airfoil._lednicer_xy (self._lines (self.UPPER, self.LOWER, counts=counts)) is None


class Test_Airfoil_Bezier:


    def test_geo_bezier (self): 

        airfoil = Airfoil_Bezier()
        geo : Geometry_Bezier = airfoil.geo
        print (f"\n{airfoil} having {geo}")

        # base data 

        assert airfoil.nPoints == 161
        assert airfoil.nPanels == 160
        assert airfoil.isNormalized       
        assert airfoil.geo.te_gap == 0.0
        assert geo.le_real == (0.0, 0.0)

        # u default distribution  

        assert len(geo.upper._u) == 81
        assert round(sum(geo.upper._u),6) == 45.622499

        # eval y on u

        checksum = 0.0 
        u = np.linspace (0.0, 1.0, 10)
        y = [0] * 10 
        for i in range(len(u)):
            y[i] = geo.upper.bezier.eval_y (u[i])
            checksum += y[i]
        print (y)

        # eval y on x

        checksum = 0.0 
        x = np.linspace (0.0, 1.0, 10)
        y = [0] * 10 
        for i in range(len(x)):
            y[i] = geo.upper.yFn (x[i])
            checksum += y[i]
        print (y)

        
        # thickness, camber 

        assert np.allclose(geo.thickness.highpoint.xy, (0.3141853326, 0.1110653662), atol=1e-7)
        assert np.allclose(geo.camber.highpoint.xy, (0.3974111949, 0.0140228974), atol=1e-7)

        with pytest.raises(NotImplementedError):
            geo.set_maxThick  (0.08)


        # normalize, repanel 

        assert not geo.normalize(), "should be False because no normalizaton needed"
        assert geo.isNormalized

        geo.repanel(nPanels=250)
        assert geo.nPanels == 250

        
        # curvature

        airfoil = Airfoil_Bezier()
        curv : Curvature_of_Curve = airfoil.geo.curvature

        assert round(curv.upper.highpoint.y,0) == 61.0
        assert round(curv.lower.highpoint.y,0) == 104.0

        te_curv = curv.lower.y[-10:]
        assert round(np.min (np.abs(te_curv)),3) == 0.062


    def test_geo_bezier_set_te_gap(self):

        airfoil = Airfoil_Bezier()
        geo : Geometry_Bezier = airfoil.geo

        assert geo.te_gap == 0.0

        # During moving, changing only xBlend must still reshape the control points.
        geo.set_te_gap(1.0 / 100, xBlend=0.25, moving=True)
        upper_cp_blend_025 = np.array(geo.upper.cPoints)

        geo.set_te_gap(1.0 / 100, xBlend=0.85, moving=True)
        upper_cp_blend_085 = np.array(geo.upper.cPoints)

        assert not np.allclose(upper_cp_blend_025, upper_cp_blend_085)

        # Finalize move and ensure final TE gap is applied.
        geo.set_te_gap(1.0 / 100, xBlend=0.85, moving=False)
        assert geo.te_gap == 1.0 / 100
    


class Test_Worker:

    WORKER_MIN_VERSION          = '1.0.3'

    def test_worker_ready (self):

        # handle different current dir 

        Worker().isReady (".", min_version=self.WORKER_MIN_VERSION)

        if not Worker.ready:
            # check .\assets\...

            Worker.exe_dir = None               # reset exe_dir
            Worker().isReady ("..", min_version=self.WORKER_MIN_VERSION)

        assert Worker.ready


    @pytest.mark.slow                       # vscode: activate in settings.json
    def test_worker_generate_polar (self, temp_dir):

        from pathlib import Path
        import shutil
        import time

        Worker().isReady (".", min_version=self.WORKER_MIN_VERSION)
        assert Worker.ready

        worker = Worker()
        airfoil = Root_Example(geometry = GEO_SPLINE)

        # saveAs 

        airfoil = Root_Example(geometry = GEO_SPLINE)

        destName = 'haha'
        airfoil_path = airfoil.saveAs (dir=str(temp_dir), destName=destName)

        # ------- sync test ---------------------------------------------

        print (f"\n{Worker.NAME_EXE} running sync polar generation ...")

        worker.generate_polar (airfoil_path, 'T1', 700000, 0.0, 8.0, run_async=False)

        polar_file = worker.get_existingPolarFile (airfoil_path, 'T1', 700000, 0.0, 8.0, None, None, None, None)

        if polar_file:
            print  (f"polar file found: {polar_file}")
        else: 
            print (f"polar file not found")

        assert polar_file

        # ------- async test ---------------------------------------------

        print (f"\n{Worker.NAME_EXE} running async polar generation ...")

        worker.generate_polar (airfoil_path, 'T1', 700000, 0.0, 8.0, run_async=True)

        secs = 0 
        while worker.isRunning ():
            time.sleep (0.5)
            secs += 0.5
            print (f"{worker} waiting: {secs}s")

        if worker.finished_returncode == 0:

            polar_file = worker.get_existingPolarFile (airfoil_path, 'T1', 700000, 0.0, 8.0, None, None, None, None)

            if polar_file:
                print  (f"polar file found: {polar_file}")
            else: 
                print (f"polar file not found")
        else: 
            print (f"{worker}: {worker.finished_errortext}")

        assert polar_file

