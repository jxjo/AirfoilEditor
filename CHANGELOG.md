# Changelog

All notable changes to this project will be documented in this file.

## 5.0.7

### Added

- Polar definition: Option 'Optimize flasp (NeuralFoil only) - the polar shows what is possible with a flap: the point of the lowest cd of each flap angle
- Airfoil files in Lednicer format (upper side, then lower side, both from the leading edge) are now read correctly


## 5.0.6

This is just a maintenance release.

### Changed

- Combo boxes use entry-field backgrounds in light and dark modes; dark-mode Fusion button rendering is retained.

### Fixed

- Windows installer version: the Xoptfoil2 console window now shows the optimizer output
- Legend flicker in diagram
- Squeeze of Panel Optimization
- Diagram jumped when opening pop menu and mouse pan afterwards


## 5.0.5

### Added

- Optimization: Show the design airfoil's NeuralFoil polar during optimization
- Airfoil diagram: Option 'Show data' shows the geometry data of all airfoils in a table instead of the legend

### Changed

- Improved the airfoil description in DXF exports
- Various minor UI improvements

### Fixed

- Editing a polar definition no longer reevaluates unchanged NeuralFoil polars
- Blended airfoils are now always normalized
- Improved detection of rear-loaded airfoils

### Internal

- Preparation for VLM T2 polars, including vectorized NeuralFoil evaluation

## 5.0.4

### Added

- Polar delta diagram: compares the polar of the current airfoil with any other shown airfoil, selectable in the Polars panel

### Fixed

- Te gap now up to 50% (needed for tip airfoil) 

### Updated

- Worker v 2.0.2 with minor improvements 

## 5.0.3

### Added

- Recent airfoils in the Open button's drop-down menu
- Calculate airfoil blending from two section chords and an intermediate chord

### Fixed

- Modify: handling of symmetric airfoils
- Optimize: Info and examples didn't show
- Closing the window now cleans up and saves settings 

## 5.0.2

### Fixed

- #28: Fixed Worker and Xoptfoil2 version detection when help output contains ANSI color codes
- #29: Avoided native message-box crashes reported on macOS 27 with Qt 6.12
- #30: Fixed widget colors and icons when following a dark system appearance
- Restored numeric field border height with Fusion without changing layout spacing
- Matched colored backgrounds of text and numeric fields


## 5.0.1

### Fixed

- Fixed startup crash when loading saved T2 polar settings if the XFOIL Worker is unavailable or fails the version check
- Fixed blank and clipped numeric fields with Qt 6.12.0


## 5.0.0

### Added

- Support for CST (Kulfan)-based airfoils
- Integrated [NeuralFoil](https://github.com/peterdsharpe/NeuralFoil) as a fast alternative to XFOIL-based polar generation supporting T1 and T2 polars
- Flap deflection is now handled internally instead of through the XFOIL routine, so changing flap geometry no longer requires the `Worker` executable

### Changed

- Numerous minor improvements
- Extensive refactoring

### Fixed

- Various bug fixes


## 5.0b2

### Added

- NeuralFoil: bubble detection and cp_min at operating point
- NeuralFoil: T2 polars 

### Fixed

- save polar settings XFOIL



## 5.0b1

### Added

- Support for CST (Kulfan)-based airfoils
- Integrated [NeuralFoil](https://github.com/peterdsharpe/NeuralFoil) as a fast alternative to XFOIL-based polar generation
- Flap setting is now handled internally instead of the XFOIL routine, eliminating the need to run the `Worker` executable

### Changed

- Numerous minor improvements
- Extensive refactoring

### Fixed

- Various bug fixes



## 4.3.2

### Fixed

- Polar view now refreshes automatically after adding a new polar
- Prevented accidental airfoil deletion when renaming an airfoil
- Added a user message when the app is disabled (for example during startup)
- Ensured view refresh after closing the repanel dialog

### Tweaks

- Refined the polar definition dialog (context-dependent field visibility and helper comments)

### Thanks

- Special thanks to Christian for his huge support in finding bugs and improving the app.


## 4.3.1

### Fixed

- Changed got lost, wenn modeless dialog was directly closed via close-Button after an edit



## 4.3.0

### Added

- Support for Xoptfoil2 version 2.0 new features
  - Geometry constraints 
  - cp_min: being optimization target, added to polar generation 
  - B-Spline shape functions (experimental)
  - see Xoptfoil2 [CHANGELOG](https://github.com/jxjo/Xoptfoil2/blob/main/CHANGELOG.md) for details

- Export airfoil to DXF file - either as B-Spline or cubic spline
- Set trailing edge gap of Bezier based airfoils
- Match B-Spline (experimental) 

### Removed

- Xoptfoil2 version 2.0 deprecated parameters in particular:
  - Shape functions `camb-thick`
  - Negative target values interpreted as factor
  - Dynamic weighting during particle swarm optimization
  - see Xoptfoil2 [CHANGELOG](https://github.com/jxjo/Xoptfoil2/blob/main/CHANGELOG.md) for details

### More ...

* New light weight dialogs for small edits
* Support multi screens 
* Some Bug fixes


## 4.2.0

### Added

- Individual settings for an airfoil like polars and reference airfoils (thanks to Christian!)
- Change polar diagram variables directly in the diagram
- Maximize / minimize lower data panel
- Revised Match Bezier UI
- Now using OS dependent user data directory for settings and examples 

#### More ...
* A lot of minor improvements
* Extensive refactorings 
* Bug fixes


## 4.1.1
This is a maintenance release with some smaller features and a bunch of fixes

### Added
- LE radius - set and visualize blending range
- TE gap- set and visualize blending range (thanks to Heinz!)
- Repaneling improved, show LE panel angle 
- Optimization - improved support for flap angle optimization (thanks to Manuel!)

#### More ...
* Minor improvements and helper functions
* Bug fixes and refactorings 



## 4.1.0

This is a functional release extending version 4.0

### Added
- Show laminar separation bubbles 
  * Based on Xfoil panel negative shear stress 
  * Visualized in in xtrt/xtrb polar 

- Scale reference airfoils and their polars 
  * Used to design airfoils along the wing sections 
  * Reynolds number of polars based on scale value 

#### More ...
* Minor improvements and helper functions
* Bug fixes and refactorings 


## 4.0

This major release features ...

### Added

- Setting Flap
  * Create 'flapped' airfoil as a design in Modify mode
  * Alternatively use 'flapped' polars for ad hoc analysis and comparisons

- Airfoil Optimization 
  * Uses [Xoptfoil2 ](https://github.com/jxjo/Xoptfoil2) as optimization engine 
  * Setup optimization case with graphical operating point definition
  * Run and analyze an optimization case
  * Linux: `worker`and `xoptfoil2`have to be installed separately 

- Simplified installation
  * Now available as Python package: `pip install airfoileditor`
  * Windows: Ready-built app as attached asset

#### More ...
* Minor improvements and helper functions
* Bug fixes and refactorings 
