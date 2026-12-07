@echo off

rem ---- install the newest package from PyPI

echo.
echo ------ pip install airfoileditor from PyPI
echo.

python -m pip install --upgrade --force-reinstall --index-url https://pypi.org/simple airfoileditor

echo.
echo ------ Finished
echo.
pause