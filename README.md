# Measuring the surface of an ink-marked hydroxyapatite disc

This experiment used a Nikon Ti2, a DS-Fi3 brightfield camera, and AX and NSPARC confocal detection to estimate the microscope Z position of the glass-facing disc surface. Where ink follows the surface, the fluorescence peak provides a local height estimate. The measured Z is the microscope’s stage coordinate for that mounting and objective.

## Explore the results

Download or clone the repository and open the HTML files locally in a desktop browser. Keep the folder structure together so the reports can find their figures and measurements. The interactive reports include image planes for viewing. Original ND2 acquisitions and OME-TIFF exports are stored separately on the microscope workstation.

| Experiment | What to open |
| --- | --- |
| **12 December 2026 · Five marks, 10×** | The [acquisition record](outputs/Surface-series/Run-record.html) documents the setup. The [surface-height map](outputs/Surface-series/3D-surface.html) compares brightfield focus and 488 nm ink focus. The [rotatable fluorescence viewer](outputs/Surface-series/Raw-fluorescence.html) shows 13 planes at Graffiti yellow, point 3. Toggle 405, 488, 561, and 640 nm individually or together and switch between NSPARC and AX. |
| **14 December 2026 · Remounted disc, one field at 40×** | The [40× report](outputs/Surface-series/Runs/20261214_060804_982325_remounted_40x/40x-results.html) includes the measured Z planes and detector counts. The [488 nm side views and profiles](outputs/Surface-series/Runs/20261214_060804_982325_remounted_40x/488-field-profiles/488-axial-profiles.png) show the field-mean fluorescence peaks at Ti2 Z 2056.50 µm on NSPARC and 2054.96 µm on AX. |
| **Overview and registration** | The [4× brightfield overview](outputs/Disk-overview.png) locates all five marks. The [fiducial report](outputs/Fiducial-registration.pdf) compares channels for aligning the ink patterns. |

## Analyze saved stacks

The Python analyses use `nd2`, NumPy, SciPy, OpenCV (`opencv-python`), Matplotlib, and Pillow. The low-ink brightfield analysis also uses pandas, and OME-TIFF export uses tifffile. The finished HTML viewers run offline. Rebuilding reports from native acquisitions requires the original stacks. Some archived scripts also read absolute workstation paths from the run metadata, which need to be mapped to your local copies.

From the repository root, this example analyzes the recorded 40× AX GFP stack and writes its figures and measurements to a new analysis folder.

```sh
python work/remount-40/qc40.py outputs/Surface-series/Runs/20261214_060804_982325_remounted_40x/AX-Z2018.5-2078.5-by0.5.nd2 --band GFP --grid 8 --out work/remount-40/reanalysis-AX
```

The [10× focus analysis](work/ink_surface_analysis.py) reads the paired five-point stacks and compares local 488 nm focus. The [40× axial analysis](work/remount-40/fluor_axial_section.py) reads completed acquisition files and their status records to produce X–Z sections, native detector-count profiles, and tile measurements. If supplying acquisition files separately, place them at their recorded relative paths under `outputs/`. For a relocated checkout, set `work/remount-40/current.txt` to the local 40× run directory before running the axial analysis.

## Repeat an acquisition

The Windows launchers operate Nikon NIS-Elements AR. The [guided acquisition instructions](outputs/Surface-series/Job/RUN-GUIDE.txt) describe the required camera presets, point-list order, pilot stack, and local clearance checks. The original 10× run imaged through a full microscope slide with the ink facing down. Relocate the marks and verify focus and objective clearance after a remount.

The [40× repeat script](outputs/Surface-series/Runs/20261214_060804_982325_remounted_40x/Repeat-40x.py) previews the recorded settings by default. Its acquisition mode is specific to that physical mount, field, and confirmed Z range. The saved NIS macros contain workstation paths. Check these against the local installation and output directory before live replay.
