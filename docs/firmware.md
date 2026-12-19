# Building and flashing the C6 display

For a first install or an update from Windows, use [Flash firmware in Codex Buddy](../README.md#flash-the-display). The standalone app includes the factory image and USB flashing utility. The steps below cover source builds, diagnostics and manual recovery.

This firmware targets the [Waveshare ESP32-C6-Touch-AMOLED-2.16](https://github.com/waveshareteam/ESP32-C6-Touch-AMOLED-2.16) with 16 MiB flash, a 480 × 480 CO5300 panel, CST92xx touch and AXP2101 power management. Check the exact model printed on the board. The similarly named ESP32-S3 board has a different pin layout.

Run these examples from the repository root in PowerShell. Install [PlatformIO Core](https://docs.platformio.org/en/latest/core/installation/index.html) and check that `pio` is on your PATH. For backup and recovery the examples use [esptool 5](https://docs.espressif.com/projects/esptool/en/latest/esp32c6/esptool/basic-commands.html). The app's Python environment can run it with `.\.venv\Scripts\python.exe -m pip install esptool==5.2.0`.

## Build without a board

```powershell
pio run -d firmware -e waveshare_amoled_216_c6
```

[The pre-build script](../firmware/artwork.py) packs the [desktop animation frames](../buddy/art.py) into a four-bit atlas in flash. The renderer expands the pixels into rotated strips 12 pixels wide to fit in the C6's internal memory.

PlatformIO writes the images to `firmware/.pio/build/waveshare_amoled_216_c6/`. These outputs are excluded from Git.

| Build output | Intended use |
| --- | --- |
| `firmware.bin` | Application only, at `0x10000` on a board with the matching bootloader and partition table booting app0. |
| `firmware.factory.bin` | Combined image at `0x0`, including bootloader, partition table, boot selection and application. |

## Back up a board before flashing

Quit Codex Buddy and close any serial monitors. Use a USB data cable. Identify your board's port with `pio device list` and substitute it for the example below. First check that esptool identifies an ESP32-C6 with 16 MiB of flash.

```powershell
$port = 'COM4'
$python = '.\.venv\Scripts\python.exe'
& $python -m esptool --chip esp32c6 --port $port flash-id
```

Save the original flash to a new file and [verify it against the board](https://docs.espressif.com/projects/esptool/en/latest/esp32c6/esptool/advanced-commands.html#verify-flash-data-verify-flash) before continuing. Keep the backup private. It may contain settings, credentials or Bluetooth bonds.

```powershell
New-Item -ItemType Directory -Force -Path backups | Out-Null
$backup = Join-Path backups ("c6-" + (Get-Date -Format 'yyyyMMdd-HHmmss') + '.bin')
if (Test-Path -LiteralPath $backup) { throw 'Backup already exists' }
& $python -m esptool --chip esp32c6 --port $port --baud 921600 read-flash 0 0x1000000 $backup
if ($LASTEXITCODE -ne 0 -or (Get-Item -LiteralPath $backup).Length -ne 16777216) { throw 'Incomplete backup' }
& $python -m esptool --chip esp32c6 --port $port verify-flash 0 $backup
if ($LASTEXITCODE -ne 0) { throw 'Flash verification failed' }
(Get-FileHash -LiteralPath $backup -Algorithm SHA256).Hash | Set-Content -Encoding ascii -LiteralPath "$backup.sha256"
```

## Install and test

Uploading replaces the installed firmware. The [PlatformIO upload command](https://docs.platformio.org/en/latest/core/userguide/cmd_run.html) uses the offsets from the board configuration.

```powershell
pio run -d firmware -e waveshare_amoled_216_c6 -t upload --upload-port $port
```

After boot the display shows **Offline** until the first update. In the [Windows app](../README.md#quick-start), select Bluetooth or your USB port and click **Connect**. Tap the display to see quota and pace details.

For diagnostics, disconnect the live app first. These tests send sample data. The USB test checks initialization, all 17 animations, both display layouts and three combinations of usage limits. It saves logical framebuffer captures under `build/screens/`.

```powershell
.\.venv\Scripts\python.exe tools\check_device.py $port
.\.venv\Scripts\python.exe tools\check_device.py ble
```

## Restore your backup

This overwrites **all 16 MiB**. Use only a verified backup from the same board. In PowerShell, set `$python` and `$port` as above and set `$backup` to the path of the original full flash image.

For a backup made by the Windows app, use **Flash firmware → Backups** to find the timestamped folder for your board. Choose its `backup.bin` and keep `backup.bin.sha256` alongside it. An incomplete `backup.partial` is unsuitable for recovery.

```powershell
if ((Get-Item -LiteralPath $backup).Length -ne 16777216) { throw 'Expected a full 16 MiB backup' }
if ((Get-FileHash -LiteralPath $backup -Algorithm SHA256).Hash -ne (Get-Content -LiteralPath "$backup.sha256" -ErrorAction Stop)) { throw 'Backup mismatch' }
& $python -m esptool --chip esp32c6 --port $port --baud 921600 write-flash 0 $backup
if ($LASTEXITCODE -ne 0) { throw 'Restore failed' }
& $python -m esptool --chip esp32c6 --port $port verify-flash 0 $backup
```
