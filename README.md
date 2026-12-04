# Audio Chip Decoder

[![Latest release](https://img.shields.io/github/v/release/ItsVogue/Audio-Chip-Decoder?label=release)](https://github.com/ItsVogue/Audio-Chip-Decoder/releases/latest)
[![Build](https://github.com/ItsVogue/Audio-Chip-Decoder/actions/workflows/build.yml/badge.svg)](https://github.com/ItsVogue/Audio-Chip-Decoder/actions/workflows/build.yml)
[![Downloads](https://img.shields.io/github/downloads/ItsVogue/Audio-Chip-Decoder/total)](https://github.com/ItsVogue/Audio-Chip-Decoder/releases)
[![Licence: GPL v3 or later](https://img.shields.io/badge/licence-GPL--3.0--or--later-blue)](LICENSE.txt)
![Platform: Windows 10 and 11](https://img.shields.io/badge/platform-Windows%2010%20%7C%2011-informational)

**Reads a memory chip, works out how the audio on it is stored, decodes it, and saves it as normal audio files — all in one Windows program.**

![The main window with a three-track collection loaded: detected encoding, waveform, spectrogram and the encoding, speed and tone controls](docs/screenshot.png)

Point it at a chip dump (or read the chip directly with a cheap USB programmer), and it figures out the format on its own, shows you the sounds it found, lets you set the playback speed by ear, and exports WAV, FLAC, MP3, Ogg or Opus.

## Download

**[⬇ Get the latest installer](https://github.com/ItsVogue/Audio-Chip-Decoder/releases/latest)** — on that page, under **Assets**, click `AudioChipDecoder-Setup-x.y.z.exe` and run it.

One file, no Python to install, installs for your user only. Windows SmartScreen may warn because the installer isn't code-signed — choose **More info → Run anyway**.

> The installer lives on the **Releases** page (the link above), not in the file list at the top of the repo.

## What it does

- **Finds the audio automatically.** It tests the dump against many encodings and tells you which fits, with its reasoning and how sure it is — you don't have to know the format up front.
- **Decodes a wide range of formats.** Raw PCM, µ-law/A-law, OKI/IMA/Yamaha ADPCM, CVSD, TI LPC, NEC µPD7759, OKI MSM6295, PlayStation ADPCM, SNES BRR, Yamaha ADPCM-A, Nintendo DSP, GeneralPlus A1800 (talking toys), and — through a bundled mini-FFmpeg — AAC, WMA, AMR, Speex, QCELP, CRI ADX, EA ADPCM, Bink and more. Many of these are also found when they sit *inside* a larger dump.
- **Splits out individual sounds** and exports them one by one or as one track.
- **Speed by ear.** The playback speed isn't stored on a chip, so it estimates a shortlist and gives you a slider and a listening check to lock it in.
- **Reads chips directly** over common USB programmers, or opens a dump file you already have.

## Reading hardware

| Programmer | Chips | Notes |
|---|---|---|
| CH341A (the common black SOIC-8 clip kit) | 25-series SPI flash, 24-series I2C EEPROM | WCH driver, or WinUSB |
| CH347 | 25-series SPI, 24-series I2C | WCH driver |
| FT232H / FT2232H | 25-series SPI, 24-series I2C | FTDI's driver (has an ARM build) |
| XGecu TL866 / T48 / T56 | EPROMs and flash in its own huge chip list | needs XGecu's driver |
| Pico / Arduino running serprog | 25-series SPI | over a COM port |

**On an ARM PC (Surface Pro 11, Snapdragon laptops):** WCH's CH341 driver has no ARM version, so the CH341A uses Windows' built-in WinUSB instead — the app sets that up for you (SPI chips only). The **FT232H** is the smoothest ARM option, since FTDI ships ARM drivers. See [README.txt](README.txt) for the details.

## Opening files

Dump files (`.bin`, Intel HEX, Motorola S-record), audio files, whole folders, and **`.zip` / `.7z` archives** open directly: use Open, or drag them onto the window. Archives are unpacked in memory.

## Building from source

Requires Python 3.12.

```
git clone https://github.com/ItsVogue/Audio-Chip-Decoder.git
cd Audio-Chip-Decoder
python -m pip install -r requirements.txt pytest
python -m audiochip            # start the app
python -m pytest -q tests      # run the tests
```

There is also a command line: `python -m audiochip convert <folder> -o <out>`.

## Contributing

Bug reports, test results from real hardware, sample dumps and pull requests are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md) and the [Code of Conduct](CODE_OF_CONDUCT.md). Security problems are reported privately, as described in [SECURITY.md](SECURITY.md). Changes in each version are listed in the [changelog](CHANGELOG.md).

## Licence

Copyright © 2026 ItsVogue.

Audio Chip Decoder is free software, released under the [GNU General Public License, version 3 or later](LICENSE.txt). You may use, study, share and modify it; anything you distribute that is based on it must be released under the same licence, with its source.

The bundled helper programs (FFmpeg, minipro, a1800_codec) and libraries are separate works under their own open-source licences, listed in [THIRD-PARTY.txt](THIRD-PARTY.txt).

## Disclaimer

The software is provided "as is", without warranty of any kind, and the authors accept no liability for damage or loss arising from its use, including damage to chips, readers or other equipment and loss of data. You are responsible for the hardware you connect and for having the right to copy the material you read. The app is designed to read chips only; it has no function to write or erase them. The full terms are in [DISCLAIMER.txt](DISCLAIMER.txt).

## What's in the ready-built files

Three helper programs are stored ready-built so the app works straight after installing. Each can be rebuilt from source:

| File | What it is | Rebuild |
|---|---|---|
| `audiochip/readers/xgecu/minipro.exe` | [minipro](https://gitlab.com/DavidGriffith/minipro) with fixes to its Windows USB code | source + patch + notes in `tools/minipro-build/` |
| `audiochip/ffhelper/ffmpeg.exe` | FFmpeg n8.1.3, audio decoders only | `tools/build-ffmpeg.sh win` |
| `audiochip/a18helper/a1800.exe` | [a1800_codec](https://github.com/John-K/a1800_codec) 1.1.0, unchanged | `tools/build-a1800.sh` |

The installer on the Releases page is built by GitHub Actions from this source ([workflow](.github/workflows/build.yml)); nothing is added by hand. Hex strings and files under `tests/data` are short test recordings, labelled where they're used.

## More

Full instructions, the complete format list, the readers, and exactly how far each part has been tested: **[README.txt](README.txt)**.
