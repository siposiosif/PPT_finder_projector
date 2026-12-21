# Publishing a PPT Finder update

The [VERSION](../VERSION) file sets the version for the app, Windows installer and update manifest. Use a numeric release tag such as `2.1.0` that matches this file exactly. Three-part versions have a zero fourth field in Windows file metadata.

1. On Windows, follow the [build instructions](../../README.md) and run `./build.ps1 -Installer` from the ppt-finder directory. Setup uses the x64 .NET Framework 4 compiler supplied with Windows. Run `python installer/test_setup.py -v` for isolated lifecycle tests.
2. The builder checks the packaged executable version and verifies the hashes of the extracted payloads. Test installation, updating from the previous release, and uninstallation in a separate Windows account. Verify a downloaded copy before distribution. The build does not provide a code-signing certificate.
3. If you sign the finished installer, regenerate the manifest afterward with `python installer/manifest.py`. Check its file size and SHA-256 against the published file.
4. Create a stable [GitHub release](https://github.com/siposiosif/PPT_finder_projector/releases/new) from the source commit. Attach only `dist/PPT-Finder-Setup.exe`. Keep the filename unchanged for the [latest installer link](https://github.com/siposiosif/PPT_finder_projector/releases/latest/download/PPT-Finder-Setup.exe). Check that the release asset is under 2 GiB and its digest matches the manifest.
5. Once the tagged download works, the site owner can publish `dist/version.json` at [pptfinder.ro/version.json](https://www.pptfinder.ro/version.json) and [pptfinder.eu/version.json](https://www.pptfinder.eu/version.json). Serve JSON directly over HTTPS with a short cache lifetime and no redirects. Both sites can link directly to the installer on GitHub.

The generated JSON includes `version`, `tag`, `download`, `bytes` and `sha256`. The client checks both mirrors and constructs the download URL from the newest valid version and the fixed GitHub repository and filename. It opens the download in a browser. Users can verify the file size and digest before running Setup.
