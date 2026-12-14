@echo off
setlocal
echo Repeat the saved 40x stacks at X 6137.8, Y 4845.0 on the December 14 mount.
echo Select the matching light path and preset in NIS and stop Live.
echo For Fi3 use transmitted light with manual exposure set to 30 ms.
choice /C BNA /M "Choose Brightfield (B), NSPARC (N), or AX (A)"
if errorlevel 3 (set "MODALITY=AX") else if errorlevel 2 (set "MODALITY=NSPARC") else (set "MODALITY=Fi3")
python -B "%~dp0Repeat-40x.py" %MODALITY%
if errorlevel 1 goto finished
choice /C YN /M "Is this the same physical mount and field with clearance through Z 2078.5 um"
if errorlevel 2 goto finished
python -B "%~dp0Repeat-40x.py" %MODALITY% --run-on-same-mount
:finished
pause
