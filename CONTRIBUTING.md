# Contributing to NUBO Studio

Bug reports and pull requests in English or Russian are welcome.

## Reproduce a problem

Start with the silent example. Include the OS, browser, Python version, the steps you took and the result you expected. For timing bugs, include the cue time in milliseconds. For export bugs, include the audio container and codec if known.

A project embeds the original media. Please do not attach private recordings, access tokens, local paths or song files to a public issue. A short synthetic fixture is usually enough.

## Change the code

- The editor and full-screen preview live in `player/`. No frontend build step is required.
- Keep the base editor usable with the Python standard library. Load optional ML and codec packages only where needed.
- Changes to the container should include a [format note](docs/nbo.md), a round-trip test and a malformed-input test.
- Run `python -S -m unittest discover -s tests -v` for the base install. Run again without `-S` with NumPy installed to cover signal processing.
- In the browser, start the silent example, toggle full screen, pause and return to the editor. Check that all four cues remain. Save an NBO, reopen it and try KFN export.

Open a pull request describing the behavior change, how you tested it and any remaining limitations. Use only material you can contribute under the project's MIT license.
