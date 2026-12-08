# Changelog

All notable changes to Audio Chip Decoder are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/). Installers for every version are on the
[Releases](https://github.com/ItsVogue/Audio-Chip-Decoder/releases) page.

## [0.9.1] - 2026-12-08
### Fixed
- The position of a removed end burst is reported from the end of the sound, not from the end of the chip's
  blank filler.

## [0.9.0] - 2026-12-08
### Added
- **Remove glitch at end**: silences the stop marker that decodes as a click on the last sample, and any short
  stray burst left after the sound has gone quiet. Applies to playback and exports, is recorded in the export
  report, and is available on the command line as `--end-glitch`. Off by default; the choice is remembered.
- 34,000 and 36,000 Hz in the Speed list and the by-ear buttons.
- Speeds typed by hand or set by ear are remembered and offered again, marked "used before".

## [0.8.3] - 2026-12-04
### Added
- Screenshot of the main window in the README.
- Every release on GitHub now carries its changelog entry as release notes.

## [0.8.2] - 2026-12-04
### Added
- Contribution guide, code of conduct, security policy, changelog, and issue and pull-request templates.
### Changed
- The installer now shows the terms of use and disclaimer on a standard licence page.
- README reorganised, with status badges and a short disclaimer section.

## [0.8.1] - 2026-12-04
### Added
- **Hold the reader** for XGecu programmers: keeps the programmer awake while the Read screen is open,
  reports the moment it stops answering, and names other programs that are holding it.
### Changed
- The bundled minipro helper turns off USB auto-suspend for the length of a session.
- Presence checks, the hold and reads are serialised, so they can never overlap.

## [0.8.0] - 2026-12-04
### Added
- Open `.zip` and `.7z` archives directly; they are unpacked in memory and treated like folders.
- **Port** box on the Read screen: lists the USB and COM ports with a reader attached, selects the matching
  reader automatically, shows the port in the status line, and refreshes when a reader is plugged in or removed.

## [0.7.0] - 2026-12-04
### Added
- **Tone** correction. Collections that store the step between samples (which sound thin and hissy when played
  as stored) are detected and reconstructed automatically. Standard de-emphasis curves (J.17, 50 us, 75 us, CD)
  are available by hand. The setting is carried by exports, reports, profiles and the command line (`--tone`).
- Disclaimer in the README, the in-app help and the installer.

## [0.6.9] - 2026-12-04
### Changed
- Relicensed as free software under the GNU General Public License, version 3 or later.
- Documented each bundled helper program, its source and how to rebuild it.

## [0.6.8] - 2026-12-04
### Added
- Live log panel on the Read screen and a log file of every exchange with an XGecu programmer.
### Fixed
- XGecu reads retry link failures up to three times and report what happened on every attempt.

## [0.6.7] - 2026-12-03
### Fixed
- XGecu T48 reads no longer stall at 0% on Windows (block reads on endpoint 2, pipe time-outs).

## [0.6.6] - 2026-12-03
### Fixed
- The package filter no longer hides chips that only exist in another package.

## [0.6.5] - 2026-12-03
### Fixed
- XGecu programmers are found by USB ID under any driver identifier.

## [0.6.4] - 2026-11-27
### Fixed
- A stalled XGecu read can no longer hang the window; reads can be stopped.

## [0.6.3] - 2026-11-19
### Fixed
- ARM PCs are recognised reliably when the app runs under x64 emulation.

## [0.6.2] - 2026-11-18
### Changed
- Reader driver set-up is aware of ARM PCs.
- Speed estimation treats 12,000 and 24,000 Hz as standard rates and no longer favours the slower neighbour.

## [0.6.1] - 2026-11-15
### Added
- GeneralPlus A1800 decoding (talking-toy flash dumps and `.a18` files).

## [0.6.0] - 2026-11-14
### Added
- FFmpeg helper for AAC, WMA, AMR, Speex, ADX and other coded formats.
- SNES BRR, Yamaha ADPCM-A and Nintendo DSP decoders.
- 24-series I2C EEPROM reading through FT232H boards.

## [0.5.1] - 2026-11-13
### Fixed
- Export crash; slow decoders no longer freeze the window; hardened against malformed input.

## [0.5.0] - 2026-11-13
### Added
- Additional codecs as an add-on module.

## [0.4.0 - 0.4.4] - 2026-11-13
### Added
- More decoders, sound splitting, more readers, export options and the Windows installer.
- Speed setting by ear with a live, gapless slider; chip markings and packages; About box.
### Changed
- Starts maximised and fits small screens.

Earlier versions are recorded in the commit history.

[0.9.1]: https://github.com/ItsVogue/Audio-Chip-Decoder/releases/tag/v0.9.1
[0.9.0]: https://github.com/ItsVogue/Audio-Chip-Decoder/releases/tag/v0.9.0
[0.8.3]: https://github.com/ItsVogue/Audio-Chip-Decoder/releases/tag/v0.8.3
[0.8.2]: https://github.com/ItsVogue/Audio-Chip-Decoder/releases/tag/v0.8.2
[0.8.1]: https://github.com/ItsVogue/Audio-Chip-Decoder/releases/tag/v0.8.1
[0.8.0]: https://github.com/ItsVogue/Audio-Chip-Decoder/releases/tag/v0.8.0
[0.7.0]: https://github.com/ItsVogue/Audio-Chip-Decoder/releases/tag/v0.7.0
[0.6.9]: https://github.com/ItsVogue/Audio-Chip-Decoder/releases/tag/v0.6.9
[0.6.8]: https://github.com/ItsVogue/Audio-Chip-Decoder/releases/tag/v0.6.8
[0.6.7]: https://github.com/ItsVogue/Audio-Chip-Decoder/releases/tag/v0.6.7
[0.6.6]: https://github.com/ItsVogue/Audio-Chip-Decoder/releases/tag/v0.6.6
[0.6.5]: https://github.com/ItsVogue/Audio-Chip-Decoder/releases/tag/v0.6.5
[0.6.4]: https://github.com/ItsVogue/Audio-Chip-Decoder/releases/tag/v0.6.4
[0.6.3]: https://github.com/ItsVogue/Audio-Chip-Decoder/releases/tag/v0.6.3
[0.6.2]: https://github.com/ItsVogue/Audio-Chip-Decoder/releases/tag/v0.6.2
[0.6.1]: https://github.com/ItsVogue/Audio-Chip-Decoder/releases/tag/v0.6.1
[0.6.0]: https://github.com/ItsVogue/Audio-Chip-Decoder/releases/tag/v0.6.0
