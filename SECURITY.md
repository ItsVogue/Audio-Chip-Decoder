# Security Policy

## Supported versions

Security fixes are made to the latest release only. Please update to the
[latest version](https://github.com/ItsVogue/Audio-Chip-Decoder/releases/latest) before reporting.

## Reporting a vulnerability

Please **do not open a public issue** for a security problem.

Report it privately through GitHub: open the repository's **Security** tab and choose
**Report a vulnerability**. Include the app version, what you did, what happened, and a file that reproduces
the problem if there is one.

You can expect an acknowledgement within seven days. Once a fix is released, the report is credited in the
release notes unless you prefer otherwise.

## Scope

Of particular interest:

- a crafted dump file, audio file or archive that makes the app crash, hang, or read or write outside the
  folders the user chose;
- problems in how the app starts its bundled helper programs (minipro, FFmpeg, a1800);
- problems in the installer or the update check.

Vulnerabilities in the bundled third-party components should also be reported to their own projects; see
[THIRD-PARTY.txt](THIRD-PARTY.txt).

## Verifying a download

Installers are built by GitHub Actions from the source in this repository and published on the Releases page.
They are not code-signed, so Windows SmartScreen may show a warning. Only download installers from this
repository's Releases page.
