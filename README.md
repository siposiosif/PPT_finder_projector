# PPT Finder

[Instrucțiuni și lista comenzilor în limba română (TXT)](README_RO.txt)

PPT Finder runs local song search, slide previews, audience projection, PowerPoint control, the mobile remote, Bible lookup, online lyrics and Romanian voice recognition from one Windows executable.

## Install on Windows

Download [PPT-Finder-Setup.exe](https://github.com/siposiosif/PPT_finder_projector/releases/latest/download/PPT-Finder-Setup.exe) and run it on 64-bit Windows. Setup installs PPT Finder under `%LOCALAPPDATA%\Programs\PPT Finder` for the current Windows user. Open **PPT Finder** from Start. **PPT Finder - Launch options** lists all 23 shortcuts. Close the running application before updating. Users of the date-numbered build `2026.12.21.2` need to run the 2.1.0 installer manually once.

Setup verifies the files it extracts, keeps personal settings and downloaded models, and registers an uninstaller in **Settings → Apps → Installed apps**. Removing an installed copy leaves personal files on disk. A portable copy is separate. Its settings and index are not automatically copied to an installed copy.

## Run the application

Open `release\PPT_Finder.exe` from a writable folder on 64-bit Windows. The operator page and audience page open separately. The executable contains the interface, translations and speech libraries. Your presentations, settings and model weights stay separate so you can update them independently.

1. Open **Settings** (Setări), add the folders containing your PPT and PPTX songs, and click **Reindex**. If you have a previous installation, reuse its `config.txt` and `ppt_index.json` beside the executable.
2. Type a title, lyric, number such as `#124`, or reference such as `Ioan 3:16`. Press **Enter** or click **Search**. Typing alone makes no search requests. Editing the query clears the selection and discards late results.
3. Press **↑** or **↓** to select a local result. Press **Enter** again to open the selected file in the Windows default app.
4. Choose **Project text** for the separate audience window. Choose **PowerPoint COM** in COM mode to control a native presentation. Only a successful COM open clears an active text projection. Opening a file through its Windows association leaves projection controls unchanged.

Each launch loads the saved index, then checks configured folders in the background. Existing results remain available during that check. Use **Reindex** after changing the library during a session. The scanner preserves cached files from unavailable folders and reads slides without opening PowerPoint. Image-only slides keep their position.

### Bible search

Select a translation and type a book name, a reference, a range, or words you remember. These examples use the Romanian translation.

| Search | First result |
| --- | --- |
| `Ioan` | Ioan 1:1 |
| `Ioan 3` | Ioan 3:1 |
| `Ioan 3 16` or `Ioan 3:16` | Ioan 3:16 |
| `1 Ioan 4 8` | 1 Ioan 4:8 |
| `Psalmul 23` or `Pslam 23` | Psalmii 23:1 |
| `1 Corinteni 13:4-8` | 1 Corinteni 13:4, followed by verses 5–8 |

You can also say a short reference in one phrase, such as “Ioan trei șaisprezece” or “Psalmul douăzeci și trei”. The voice feature looks up these references locally in the Romanian Cornilescu Bible. The Bible column ranks up to 12 matches. Exact names and phrases score 100% after ignoring case, accents and punctuation. Other results reflect spelling, word coverage and word order.

For example, searching for `Domnul este pastrul meu` in the Romanian Cornilescu translation finds **Psalmii 23:1** despite the missing letter. **Project text** opens the chapter at the selected verse. The audience sees the original text without the score.

## Windows shortcuts

Open **PPT Finder** from Start to use the local desktop window. **PPT Finder - Launch options** opens the same folder as `release\Shortcuts`. Choose one shortcut at a time. Close the running app before switching modes on the same ports.

| Folder | What the shortcuts do |
| --- | --- |
| Desktop | Open a native window and launch the projector on demand. |
| Browser | Open the operator and projector pages in the default browser. |
| Background | Run without opening a window. Visit `http://127.0.0.1:8080` on this computer. |
| Ports | Use port 9000 for PPT Finder, port 9001 for voice, or both. |
| Diagnostics | Check the app or the app and voice libraries. Read `release\.cache\ppt-finder.log` for the results. |

Desktop, Browser and Background each include Local, PowerPoint and LAN Remote + PowerPoint, with optional voice preloading. LAN Remote enables the phone remote on your local network. Voice preloading leaves the microphone off.

For a **portable copy only**, run `Register-PPT-Finder.cmd` beside the executable to register it under your Windows account. Removing this registration through **Settings → Apps → Installed apps** removes the Windows entries. The portable folder and your data stay intact. Remove the registration before moving the folder.

## Checking for updates

The local operator checks both official sites once per launch, in parallel, and offers only the newest stable release if it is newer than the running build. Offline or invalid responses do not block search or projection. **Update** opens the official installer download in the browser. Close PPT Finder and run the download to install. **Ignore** lasts until the next launch. **Never ask again** turns checks off, including on restart. Open **Settings** to turn checks back on or run a manual check.

The app sends no local files, search queries or machine identifier to the version endpoints. The preference is stored in `update-settings.json` beside the executable. Presentation screens and LAN remotes cannot change it.

## Launch options

Run the following commands from the repository root or add the flags to a Windows shortcut.

| Command | Behavior |
| --- | --- |
| `.\release\PPT_Finder.exe` | Local operator and projector on port 8080, using the default viewer |
| `.\release\PPT_Finder.exe --com` | Add native PowerPoint control on this computer |
| `.\release\PPT_Finder.exe --server` | Enable PowerPoint control and the remote on the local network |
| `.\release\PPT_Finder.exe --voice` | Preload local speech recognition |
| `.\release\PPT_Finder.exe --native-window` | Use a desktop operator window with an independent projector window |
| `.\release\PPT_Finder.exe --headless` | Start the service without opening pages |

Combine flags as needed. Use `--ppt-port 9000 --voice-port 9001` to change ports. The browser launcher keeps serving after browser tabs close. Use native window mode for a desktop application that exits when its windows close. PowerPoint COM requires desktop Microsoft PowerPoint. Use server mode on a trusted LAN and open the URL or QR code shown under **Remote**. The access code changes on each launch. The operator page and the integrated speech service stay local.

### Settings and data

The application creates `config.txt`, `ppt_index.json` and `.cache\ppt-finder.log` beside the executable. In source mode these live in `ppt-finder\`. The configuration has a language and one absolute folder per line.

```text
language=ro
D:\Cântări Comun
D:\Prezentări
```

Set `language=en` for English. Local XML files in `open-bibles-master\` override bundled translations of the same key. Online lyric searches send the submitted query to Resurse Creștine. Local song and Bible results can work offline.

### Speech recognition

Select **Voice** in the operator window. The same application starts a loopback WebSocket service on port 8765. The first activation per launch needs time and several GB of temporary space for the GPU libraries. The microphone stays off until you start it. Use a CUDA-capable NVIDIA GPU and compatible drivers. The first model load needs internet access or an existing model cache. Keep `model-cache\`, `voice-models.json` and `voice-settings.json` beside the executable when upgrading.

See [voice controls and diagnostics](ppt-finder/app/voice/README.md) for recording, playback, model selection and Bible lookup.

## Build from source

The application has one entry point, `ppt-finder/ppt_finder.py`, and one PyInstaller specification. The tested toolchain is Python 3.13 x64 and PyInstaller 6.21.0. Use a dedicated environment because the packaging step includes its installed dependencies. From PowerShell in the repository root, run

```powershell
Set-Location ppt-finder
.\setup.ps1 -WithVoice
.\.venv\Scripts\Activate.ps1
python restore_bibles.py
python ppt_finder.py --com
```

For search and projection development alone, omit `-WithVoice`. To build the complete executable, install the voice dependencies and use

```powershell
.\build.ps1 -Installer
```

Attach **dist/PPT-Finder-Setup.exe** to the matching GitHub release. The build also writes **dist/version.json** for the two update sites. See [Publishing an update](ppt-finder/installer/README.md). The optional illustrated guide is included when present. The portable files and machine-specific shortcuts go into `release\`. Keep that working folder private, as it can include personal settings, the song index and voice models.

The repository tracks the build inputs, tests and original artwork. The 46 Bible translations and notices come from a pinned [Open Bibles](https://github.com/seven1m/open-bibles) revision. Run `python restore_bibles.py --check` to check the local copies without internet. Downloaded dependencies, model weights, installer binaries, logs and user data stay out of source control.

Git ignores `release\` and the compressed resources in `.build\`. Use `.\build.ps1 -ReuseResources` only if both resource archives are present and the voice dependencies, packaging script and translation files are unchanged. To use a separate existing Python environment for the speech dependencies, pass its absolute path with `-VoiceEnv`. Use the same Python architecture and minor version.

## Verification

Run the following from the source directory. The JavaScript tests use Node's built-in test runner.

```powershell
python -m unittest discover -s tests -v
node --test tests/search_ui.test.cjs tests/update_ui.test.cjs
python installer/test_setup.py -v
python tests/benchmark_search.py
```

The benchmark uses the existing index and configured paths. It times twelve queries against the local Flask route, including JSON decoding. It reports the first request separately from the median of three repeats. It does not measure browser rendering, online searches, PowerPoint startup or initial extraction. Use `--app-dir` to compare another checkout with the same index and configuration, and `--save-results` to compare ranks, scores and snippets.

On the supplied 2,132-deck cache, a Windows test run produced identical local results for all 12 queries. Eleven searches returned 100 matches each. The numeric query was a miss. The following figures are medians across the queries, with memory measured in separate Python processes before loading Bible or voice data.

| Measurement | Previous code | Unified code |
| --- | ---: | ---: |
| First request per query | 176.65 ms | 7.53 ms |
| Repeated request | 173.01 ms | 1.11 ms |
| Working set after loading the index | 92.78 MiB | 60.93 MiB |

These are local measurements. The original implementation repeatedly opened the configuration and checked paths on disk, so the speedup depends on storage latency. The 200× target was exceeded on some repeated multiword searches but was not reached across the full workload.

Run `PPT_Finder.exe --self-test` to check the packaged pages, local search and Romanian Bible without opening Office. Add `--voice` to load the speech dependencies, WebSocket routes, Parakeet and Whisper code offline. The log records the result. This check does not bind a port, load model weights or test GPU transcription.

[MIT license](LICENSE)
