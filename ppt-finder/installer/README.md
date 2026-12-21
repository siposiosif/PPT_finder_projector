# Publishing a PPT Finder update

The Git-tracked [VERSION](../VERSION) file supplies the four numeric components of the application, the Windows installer and the web manifest. Increase it in the source commit for a release. Use the same number for the release tag. The application offers one stable update. It has no version picker or experimental channel.

1. On Windows, follow the [build instructions](../../README.md) and run `./build.ps1 -Installer` from the ppt-finder directory. Setup uses the x64 .NET Framework 4 compiler supplied with Windows. Run `python installer/test_setup.py -v` for isolated lifecycle tests.
2. The builder checks the packaged executable version and verifies the hashes of the extracted payloads. Test installation, updating from the previous release, and uninstallation in a separate Windows account. Verify a downloaded copy before distribution. The build does not provide a code-signing certificate.
3. If you sign the finished installer, regenerate the manifest afterward with `python installer/manifest.py`. Check its file size and SHA-256 against the published file.
4. On **each** mirror, upload the installer first to `/downloads/PPT-Finder-Setup.exe`. Make sure the web host accepts files larger than 2 GB. Publish `dist/version.json` at `/version.json` only after that download works. Serve JSON directly over HTTPS with a short cache lifetime and no redirects.

| Site | Manifest | Download |
| --- | --- | --- |
| Romania | [version.json](https://www.pptfinder.ro/version.json) | [PPT-Finder-Setup.exe](https://www.pptfinder.ro/downloads/PPT-Finder-Setup.exe) |
| Europe | [version.json](https://www.pptfinder.eu/version.json) | [PPT-Finder-Setup.exe](https://www.pptfinder.eu/downloads/PPT-Finder-Setup.exe) |

The generated JSON includes `version`, `tag`, `download`, `bytes` and `sha256`. The client compares numeric versions, requires matching version and tag when both are present, chooses the higher valid version and uses the responding site's fixed download path. The file size and digest are for website and manual verification. The application never executes downloaded code. Changing the marketing text on the homepage does not trigger an update.
