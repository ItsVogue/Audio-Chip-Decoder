# Contributing to Audio Chip Decoder

Thank you for taking the time to help. Bug reports, chip dumps that decode badly, reader test results and code
are all welcome.

## Reporting a problem

Open an issue using the **Bug report** form. The most useful reports include:

- the app version (shown in the window title and in Help);
- your Windows version and whether the PC is Intel/AMD or ARM;
- the reader and the chip marking, if a chip was being read;
- the text from **Show what is happening** on the Read screen, or `Report.txt` from an export;
- for decoding problems, the dump file itself if you are able to share it.

Please do not attach material you do not have the right to share.

## Suggesting a feature

Open an issue using the **Feature request** form and describe the problem you are trying to solve. For a new
audio format, a sample dump and any documentation of the format make all the difference.

## Development set-up

Requires Python 3.12 on Windows, macOS or Linux (reading hardware is Windows-only).

```
git clone https://github.com/ItsVogue/Audio-Chip-Decoder.git
cd Audio-Chip-Decoder
python -m pip install -r requirements.txt pytest
python -m audiochip            # start the app
python -m pytest -q tests      # run the tests
```

Set `QT_QPA_PLATFORM=offscreen` to run the window tests without a display.

## Pull requests

1. Create a branch from `main`.
2. Keep the change focused; unrelated clean-ups belong in their own pull request.
3. Add or update tests. Decoders are tested against reference output; readers are tested against simulated
   devices in `tests/`, so no hardware is needed.
4. Run the full test suite and make sure it passes.
5. Describe what changed and how it was tested in the pull request.

Every push to `main` is built and tested on Windows by GitHub Actions.

### Ground rules for code

- **Read-only.** The app never writes to or erases a chip. Changes that add write or erase operations will not
  be accepted.
- **Evidence over guesses.** Detection must explain itself: a new format needs a measurable test and a
  plain-language reason shown to the user.
- **No silent failure.** Errors from hardware and files are reported in words a non-specialist can act on.
- User-facing text is plain English, without jargon where a common word exists.
- New source files carry the two-line licence header used throughout the project.

## Licence of contributions

By submitting a contribution you agree that it is licensed under the
[GNU General Public License, version 3 or later](LICENSE.txt), the same licence as the project.
