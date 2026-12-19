# Codex Buddy

Watch Codex work from a small Windows companion or a **Waveshare ESP32-C6-Touch-AMOLED-2.16** on your desk. A 48 × 48 pixel robot acts out 17 states, from reading a file and applying a patch to running tests and waiting for input. The desktop and the display share the same animation frames.

Inspired by [juppeee’s Claude Session Browser](https://github.com/juppeee/claude-session-browser) and [Clawdmeter fork](https://github.com/juppeee/Clawdmeter), building on [Hermann Björgvin’s original Clawdmeter](https://github.com/HermannBjorgvin/Clawdmeter). [Full credits](#credits) include the C6 port, artwork and community contributions.

![Codex Buddy showing a terminal, file, patch, test results and pace meters with sample data](docs/images/preview.gif)

[Downloads](#quick-start) · [Windows setup](#run-the-windows-app) · [Flash the display](#flash-the-display) · [Print a case](#print-a-case) · [Usage and pace](#usage-and-pace) · [Build and test](#build-and-test) · [Credits](#credits) · [License](#license)

## Quick start

**[Download Codex Buddy for Windows x64](https://github.com/icepuente/codex-buddy/releases/latest/download/CodexBuddy.exe)**. This one file includes the app, the C6 firmware and an offline USB installer. No separate downloads, terminal commands or build tools are needed.

| Download | What to use it for |
| --- | --- |
| [Latest release](https://github.com/icepuente/codex-buddy/releases/latest) | Release notes and all downloads |
| [Factory firmware](https://github.com/icepuente/codex-buddy/releases/latest/download/CodexBuddy-C6-2.16-factory.bin) | Optional manual flash at `0x0`. Already included in the Windows app. |
| [App-only firmware](https://github.com/icepuente/codex-buddy/releases/latest/download/CodexBuddy-C6-2.16-app.bin) | Optional manual update for a compatible board booting from `app0`, at `0x10000` |

[SHA-256 checksums](https://github.com/icepuente/codex-buddy/releases/latest/download/SHA256SUMS.txt) · [Third-party notices](https://github.com/icepuente/codex-buddy/releases/latest/download/CodexBuddy-notices.zip)

### Run the Windows app

1. Save `CodexBuddy.exe` in a folder you want to keep. The app is portable and unsigned, so Windows may show a publisher warning.
2. Double-click `CodexBuddy.exe`. Start a session in Codex Desktop or the Codex CLI. The robot follows local activity, and the meters appear when Codex reports usage.
3. Use the menu in **Usage** to switch between **Large meters** (default) and **Large buddy** (the original layout). Your choice is saved and applies to the dashboard and the connected display. The floating buddy stays 96 × 96 pixels.

To update the app, quit it from the system tray and replace the executable with the latest download. Boards running the first v1.0.0 build keep their original layout until you flash the revised firmware.

![Windows dashboard with sample sessions and usage](docs/images/dashboard.png)

### Flash the display

Use the **Waveshare ESP32-C6-Touch-AMOLED-2.16 with 16 MiB flash**. The ESP32-S3 model is incompatible. Flashing replaces the installed firmware.

1. Connect the display with a USB data cable. Close any other apps using its serial port. Bluetooth works for live updates after installation.
2. In Codex Buddy, go to **Desk display → Flash firmware**. Select the board’s USB port. If it is missing, reconnect the cable and click **Refresh**.
3. Check the exact model printed on the board. The app can check the chip and flash size, but it cannot identify the panel. Tick the confirmation box and click **Back up and install**.
4. Leave the cable connected until you see **Firmware verified**. Click **Backups** to open the saved copy, then **Close**. The app resumes any previous connection automatically.

The installer checks the bundled files, reads all 16 MiB of flash and verifies the backup before writing the factory image. It also checks the write. Backups and their SHA-256 files stay in `%LOCALAPPDATA%\Codex Buddy\Backups`. Keep them private because they may contain credentials. See [recovery](docs/firmware.md#restore-your-backup) if needed.

<details>
<summary>Optional manual flashing with esptool and PowerShell</summary>

1. Download **one** firmware file from the [table above](#quick-start). Choose **factory** for a first install. The **app-only** update requires a matching Codex Buddy bootloader and partition table with `app0` as the active slot.
2. Download [Espressif’s standalone esptool for Windows x64 (ZIP)](https://github.com/espressif/esptool/releases/download/v5.7.0/esptool-v5.7.0-windows-amd64.zip) and select **Extract All**. Put the `.bin` file next to `esptool.exe` in the extracted `esptool-windows-amd64` folder.
3. Quit Codex Buddy from the system tray and close any serial monitors. Connect the board with a USB data cable. In **Device Manager → Ports (COM & LPT)**, find the port that appears when you plug it in.
4. Open the folder containing `esptool.exe` in File Explorer, type `powershell` in the address bar and press Enter. Replace `COM4` below with your port. Keep this PowerShell window open for all commands.

```powershell
$port = 'COM4'
.\esptool.exe --chip esp32c6 --port $port flash-id
```

**Back up the board.** Continue only if the output identifies an ESP32-C6 with 16 MB of flash. Save and verify the original firmware before writing. Stop if any command fails. Keep the backup private because it may contain credentials.

```powershell
$backup = "c6-backup-$(Get-Date -Format yyyyMMdd-HHmmss).bin"
if (Test-Path -LiteralPath $backup) { throw 'Backup already exists' }
.\esptool.exe --chip esp32c6 --port $port read-flash 0 0x1000000 $backup
if ($LASTEXITCODE -ne 0 -or (Get-Item $backup).Length -ne 16777216) { throw 'Incomplete backup' }
.\esptool.exe --chip esp32c6 --port $port verify-flash 0 $backup
if ($LASTEXITCODE -ne 0) { throw 'Backup verification failed' }
(Get-FileHash $backup -Algorithm SHA256).Hash | Set-Content -Encoding ascii "$backup.sha256"
```

Keep the backup and its `.sha256` file together for [recovery](docs/firmware.md#restore-your-backup). **Run only one of the following commands.**

**First install** writes the bootloader, partition table, boot selection and app.

```powershell
.\esptool.exe --chip esp32c6 --port $port write-flash 0x0 .\CodexBuddy-C6-2.16-factory.bin
```

**App-only update** writes just the application to a compatible board.

```powershell
.\esptool.exe --chip esp32c6 --port $port write-flash 0x10000 .\CodexBuddy-C6-2.16-app.bin
```

Wait for esptool to verify the write and restart the board. **Offline** is normal until the app sends its first update.

</details>

### Connect a desk display

1. The board shows **Offline** until the first update. In the app, choose **Bluetooth** and click **Connect**. The app scans for the first matching Buddy. No Windows pairing is required. For a wired connection, select the board’s USB port instead and click **Connect**.
2. Tap the display to switch between the robot and detailed usage. The device also shows usage briefly every five minutes.
3. Press the side **KEY** button to rotate the screen in 90° steps. The default orientation puts the buttons on top. Power cycling restores the default.

### Print a case

For the **Waveshare ESP32-C6-Touch-AMOLED-2.16**, you can print [3DJupp’s Clawdmeter Case on MakerWorld](https://makerworld.com/en/models/3116911-clawdmeter-case-desk-buddy-for-claude-code?from=search#profileId-3515648). The [creator’s assembly guide](https://3djupp.de/instructions/clawdmeter-case-setup-guide/) shows how to fit the board and clip the back cover into place. Use the [Codex Buddy firmware](#flash-the-display) for the animations and usage meters shown here.

To match Codex Buddy’s terminal robot, try a white shell with graphite accents. Use a mint paint marker to add a `>_` prompt below the screen and square brackets on either side. Keep the buttons and USB-C port clear.

### Desktop controls

- **Follow Codex** picks an animation from local activity. **Play all animations** cycles through the set. Selecting a preview changes the animation on both screens and keeps real usage visible unless you started in demo mode.
- **Float buddy** hides the dashboard and shows a draggable 96 × 96 robot. Double-click to dismiss it while the desk display keeps updating. Right-click the robot to return to the dashboard. Use the tray menu to show the robot again or quit.
- **Only while Codex is focused** shows the floating buddy over Codex Desktop and recognized CLI terminals. This optional setting is available on the dashboard and in the tray menu. Switching away hides the robot temporarily. Double-clicking dismisses it until you turn it back on.
- **Sessions** searches titles, project directories, IDs and models. Copy a session ID or double-click a row to launch `codex resume` in the original directory. Resume requires the CLI or the executable bundled with Codex Desktop.

The focus filter checks the foreground executable. In supported terminal hosts it can also match console handles and active tab titles. A standalone “Codex” in the title counts as a match. Generic or identical titles, renamed tabs and remote shells can be ambiguous. Naming the active tab **Codex** can help. Use the packaged app or `pythonw.exe` for full console detection. Running from an attached `python.exe` shell limits terminal matching to explicit titles.

## Usage and pace

Each five-hour or weekly window gets a usage bar, a reset countdown and a pace meter. Codex Buddy recognizes the reported duration, so five-hour-only, weekly-only and combined accounts each get the appropriate layout.

![C6 showing sample five-hour usage at 1.50× and weekly usage at 0.50×](docs/images/pace-example.png)

Pace is the fraction of the allowance used divided by the fraction of time elapsed. For example, using 75% halfway through a window gives **1.50×**. This is the average since the window started, so the pace can change while Codex is idle.

| Reading | Meaning |
| --- | --- |
| Green, below 1× | Under pace. At this rate you would have usage left at reset. |
| Center, 1× | On pace to use the full allowance by reset. |
| Amber, above 1× | Over pace. At this rate you would run out before reset. |

The pointer stops at 2× and the number continues above it. A missing reset time or a window that has just started can make pace unavailable. The board receives whole percentages and seconds, so its rounded value can differ slightly from the desktop. The app issues a tray notification at 90% usage once per reported window during a run.

## Local data and limitations

- The monitor reads `$CODEX_HOME/sessions/**/rollout-*.jsonl` and `session_index.jsonl`, normally under `%USERPROFILE%\.codex`. It reads the first record and up to 3 MiB of recent history per file, follows new records and discovers new files about every three seconds. Subagents contribute activity without duplicating session rows.
- Usage comes from the latest local Codex rate-limit report. Usage from other devices appears when Codex records updated limits. Expired windows disappear until the next report. Session token counts include cached input and are separate from plan usage.
- The app infers activity from task and tool events. It may miss short operations, unlogged prompts and long silent tools. Busy states time out after three minutes, questions after ten. The robot sleeps after 15 minutes of inactivity.
- The monitor needs no API key or hooks. It leaves authentication files alone. Connection preferences, position and focus mode use local Qt settings. Session text, IDs, folders, commands, titles and token counts stay on the PC.
- The display accepts Bluetooth writes without pairing. Keep one active Buddy in range. The [wire protocol](#protocol-v1) carries animation state, clock, flags, usage and reset intervals.

## Build and test

The packaging script runs `python -m tools.prepare_installer` to cache the pinned factory image and [Espressif esptool 5.7.0](https://github.com/espressif/esptool/releases/tag/v5.7.0) under `build/installer`. Run that step separately to enable flashing from a source checkout. The build checks SHA-256 hashes, packages only those files and the tool’s license, then runs `CodexBuddy.exe --check-installer` without opening a serial port.

To run from source, use Windows, Python 3.12 and PowerShell. Run these commands from the repository root.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe codex_buddy.py --demo
```

Close the demo and run `.\.venv\Scripts\pythonw.exe codex_buddy.py` to follow your local Codex sessions. Close any running copy of `dist\CodexBuddy.exe` before rebuilding it. The packaging script produces an unsigned Windows executable in `dist\`. The repository tracks source and demo images. Local builds, credentials, session logs and device backups are excluded.

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m pip install pyinstaller==6.22.3
.\tools\package.ps1
```

| Launch option | Effect |
| --- | --- |
| `--demo` | Use simulated usage and activity. |
| `--float` | Start directly in floating mode. |
| `--connect Bluetooth` or `--connect COM4` | Select a connection at launch. Substitute your board’s port. |
| `--home D:\codex-home` | Read a different Codex home directory. |

Run `.\tools\test-screen.cmd` with MSVC 2022 Build Tools to exercise the C++ renderer without hardware. For device tests and PlatformIO builds see the [firmware guide](docs/firmware.md).

<details>
<summary>Regenerate the README previews</summary>

The app’s capture mode and the C++ renderer both use simulated data. The GIF encoder requires Pillow.

```powershell
.\.venv\Scripts\python.exe codex_buddy.py --capture docs\images\dashboard.png
.\tools\test-screen.cmd build\preview.raw
.\.venv\Scripts\python.exe -m pip install Pillow
.\.venv\Scripts\python.exe tools\preview.py
```

The [USB diagnostic](tools/check_device.py) saves the dual-window sample as `build/screens/dual.png`. Use that sample for `docs/images/pace-example.png`.

</details>

## Protocol v1

The custom BLE service is `d7044110-3fc7-441b-9a5c-e2b3633ad517`. Replace the first eight digits with `d7044111` for the write characteristic and `d7044112` for the read-only power characteristic. The host writes on changes and sends a heartbeat every ten seconds. After 35 seconds without a valid packet the firmware displays Offline and clears the meters. The offline screen dims after inactivity.

| Bytes | Little-endian value |
| --- | --- |
| 0–2 | ASCII CB, version 1 |
| 3 | Animation index in `buddy/art.py` |
| 4–5 | Five-hour and weekly percent used, 255 for missing |
| 6 | Bit 0 marks a preview, bit 1 marks a report older than 30 minutes, bit 2 selects Large meters |
| 7 | Frame from 0 to 15 |
| 8–11 | Local seconds since midnight |
| 12–15, 16–19 | Seconds to each reset, 0 for an unknown time |

Power reads return ASCII OK followed by the battery percentage (255 if unavailable) and a flag byte (bit 0 charging, bit 1 USB, bit 2 supports layout switching). The app waits for the layout capability before sending the new flag. USB serial uses 115200 baud and ASCII `CB:` followed by the packet as 40 hex digits and a newline. Acknowledgements use `OK:` followed by the two power bytes in hex. The serial diagnostics are `INFO`, `PAGE`, and `SNAP`.

## Credits

### Projects that inspired Codex Buddy

| Creator and project | Contribution |
| --- | --- |
| [Hermann Björgvin Haraldsson](https://github.com/HermannBjorgvin) · [Clawdmeter](https://github.com/HermannBjorgvin/Clawdmeter) | Created the original ESP32 desk display, its board abstraction, LVGL interface, Bluetooth service and animation engine. |
| [juppeee](https://github.com/juppeee) · [Claude Session Browser](https://github.com/juppeee/claude-session-browser) | Combined a Windows session browser with a floating companion and used transcript events to select animations for the desktop and a Bluetooth display. |
| [juppeee](https://github.com/juppeee) · [Clawdmeter, csb-buddy-eigen branch](https://github.com/juppeee/Clawdmeter/tree/csb-buddy-eigen) | Extended Hermann’s firmware with host-selected animations, shared desktop and device frames, single-limit layouts and [C6 rotation in strips](https://github.com/juppeee/Clawdmeter/commit/c5f9cd42ba6554115c12b3f1f924dd894e52a725). |

The [Waveshare board examples](https://github.com/waveshareteam/ESP32-C6-Touch-AMOLED-2.16) and the [Clawdmeter C6 board port](https://github.com/juppeee/Clawdmeter/tree/csb-buddy-eigen/firmware/src/boards/waveshare_amoled_216_c6) informed this firmware’s pin assignments, power sequence and display initialization. [Alexander Wennerstrøm](https://github.com/AlexanderYW) [added support for the C6 2.16″ board](https://github.com/HermannBjorgvin/Clawdmeter/commit/37bfcf85b5650fa8c1bd97fac62b8c798415af00). [Jerome Tay](https://github.com/skie97) [corrected the CO5300 panel setup](https://github.com/HermannBjorgvin/Clawdmeter/commit/d92a74488aaef74e4abf0044245ef02d739f04c1).

### Artwork and community contributions in the reference projects

The [Session Browser credits](https://github.com/juppeee/claude-session-browser#credits) and [Clawdmeter fork credits](https://github.com/juppeee/Clawdmeter/tree/csb-buddy-eigen#credits) acknowledge the following work.

- **Character and animation.** Clawd is Anthropic’s mascot. [@amaanbuilds](https://x.com/amaanbuilds) created the [claudepix](https://claudepix.vercel.app) pixel-art library that both projects drew from. juppeee reworked and extended those animations for the Session Browser.
- **Icons and typography.** Clawdmeter used [Lucide](https://lucide.dev) Bluetooth and battery icons, [Tiempos Text](https://klim.co.nz/blog/tiempos-design-information/) from Klim Type Foundry and [Styrene B](https://vault.commercialtype.com/news/new_release_styrene_by_berton_hasebe) from Commercial Type. The fork also documents DejaVu Sans Mono for its monospaced text.
- **Clawdmeter on macOS.** [Chris Davidson (@lorddavidson)](https://github.com/lorddavidson) ported the host daemon, LaunchAgent and flashing helper.
- **Session Browser ports.** [@JayceTheGaymer](https://github.com/JayceTheGaymer/claude-session-browser) made a Linux port. The [Session Browser’s port list](https://github.com/juppeee/claude-session-browser#linux-and-macos) also credits [@ryanmaule](https://github.com/ryanmaule/claude-session-browser/tree/macos-ble-port), [@amcgready](https://github.com/amcgready/claude-session-browser) and [@wdonega](https://github.com/wdonega/claude-session-browser) for macOS ports.
- **Enclosure.** [3DJupp (@Juppi187)](https://makerworld.com/en/@Juppi187) designed the [Clawdmeter Case – desk buddy for Claude Code](https://makerworld.com/en/models/3116911-clawdmeter-case-desk-buddy-for-claude-code?from=search#profileId-3515648). The [Codex-themed finish](#print-a-case) is a suggestion for personalizing the original print.

### What this repository includes

Codex Buddy is an independent project. Its [terminal robot](buddy/art.py), [Codex monitor](buddy/monitor.py), [wire format](buddy/link.py) and [screen renderer](firmware/src/screen.h) were written for this project. The upstream mascot sprites, icon files and font files are absent from this repository.

The [Session Browser’s MIT license](https://github.com/juppeee/claude-session-browser/blob/main/LICENSE) applies to that project’s code. Its [artwork note](https://github.com/juppeee/claude-session-browser#license) and [Clawdmeter’s licensing notice](https://github.com/juppeee/Clawdmeter/tree/csb-buddy-eigen#licensing-gray-area-warning) explain the separate status of the artwork and fonts.

The [Windows app](requirements.txt) uses [Qt for Python](https://doc.qt.io/qtforpython-6/), [Bleak](https://github.com/hbldh/bleak) and [pySerial](https://github.com/pyserial/pyserial). The [firmware build](firmware/platformio.ini) uses [PlatformIO](https://platformio.org/), [pioarduino](https://github.com/pioarduino/platform-espressif32), [Arduino GFX](https://github.com/moononournation/Arduino_GFX), [SensorLib](https://github.com/lewisxhe/SensorLib), [XPowersLib](https://github.com/lewisxhe/XPowersLib) and [NimBLE-Arduino](https://github.com/h2zero/NimBLE-Arduino).

## License

Codex Buddy is released under the [MIT License](LICENSE). Third-party dependencies and the projects listed in [Credits](#credits) retain their own licenses and notices.

The installer launches Espressif’s unmodified [esptool 5.7.0 executable](https://github.com/espressif/esptool/releases/tag/v5.7.0) as a separate program. Its [source](https://github.com/espressif/esptool/tree/v5.7.0) and [GPL license](https://github.com/espressif/esptool/blob/v5.7.0/LICENSE) are available from Espressif.
