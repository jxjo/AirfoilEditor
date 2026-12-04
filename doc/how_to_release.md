## Release checklist

1. Set `__version__` in `airfoileditor/app.py`. Update `CHANGELOG.md`,
   `README.md`, and `doc/README_PyPi.md` as needed. Regenerate `README.pdf`
   for the Windows distribution.
2. Set `DEV_MODE = False` in `airfoileditor/resources.py` and check that no
   `logger.setLevel(logging.DEBUG)` is active. Run the full test suite,
   including slow tests:

   ```powershell
   pytest tests
   ```

3. Build the Python wheel and source distribution:

   ```powershell
   hatch build
   ```

   Verify the versioned files in `dist`. Install the wheel in a clean virtual
   environment and smoke-test the application and NeuralFoil.
4. Build the Windows bundle and installer:

   ```powershell
   python dev/win_build.py all
   ```

   This runs non-slow tests, builds the windowed onedir executable and installer,
   and includes `README.pdf` when present. Launch the executable and test the
   installer. Outputs are in `dist`; no ZIP is produced.
5. Review the final diff and artifacts. Commit the release changes, tag the
   release (for example, `v5.0.5`), and create the GitHub release. Only then
   publish the wheel and source distribution to PyPI with
   `dev/package_to_PyPI.bat`.
