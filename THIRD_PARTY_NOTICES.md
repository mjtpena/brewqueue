# Third-Party Notices

BrewQueue's own code is MIT-licensed (see `LICENSE`). It ships no third-party code:
the packages below are downloaded when you install it. This list was generated on
6 December 2026 from `requirements-dev.txt` (license metadata of the installed
packages) and `web/package-lock.json` (each package's `license` field). Regenerate
it whenever either lock changes. Each package's own license file is in its
distribution and is authoritative.

## Python (`requirements-dev.txt`, 29 packages)

| Package | Version | License |
|---|---|---|
| annotated-doc | 0.0.7 | MIT |
| annotated-types | 0.8.0 | MIT |
| anyio | 4.16.0 | MIT |
| ast-serialize | 0.13.1 | MIT |
| click | 8.5.1 | BSD-3-Clause |
| colorama (Windows only) | 0.4.6 | BSD-3-Clause |
| fastapi | 0.136.3 | MIT |
| h11 | 0.16.0 | MIT |
| httpcore2 | 2.18.0 | BSD-3-Clause |
| httpx2 | 2.18.0 | BSD-3-Clause |
| httpx2-jsfetch (Emscripten only) | 1.0 | not checked; never installed on Linux, macOS or Windows |
| idna | 3.21 | BSD-3-Clause |
| iniconfig | 2.3.1 | MIT |
| librt | 0.17.0 | MIT |
| mypy | 2.4.1 | MIT |
| mypy-extensions | 1.2.0 | MIT |
| packaging | 26.4 | Apache-2.0 OR BSD-2-Clause |
| pathspec | 1.1.1 | MPL-2.0 |
| pluggy | 1.7.0 | MIT |
| pydantic | 2.13.4 | MIT |
| pydantic-core | 2.46.4 | MIT |
| pygments | 2.21.0 | BSD-2-Clause |
| pytest | 9.0.3 | MIT |
| ruff | 0.17.6 | MIT |
| starlette | 1.10.0 | BSD-3-Clause |
| truststore | 0.10.5 | MIT |
| typing-extensions | 4.16.0 | PSF-2.0 |
| typing-inspection | 0.4.5 | MIT |
| uvicorn | 0.49.0 | BSD-3-Clause |

## JavaScript (`web/package-lock.json`)

Direct dependencies:

| Package | Version | License |
|---|---|---|
| react | 19.3.1 | MIT |
| react-dom | 19.3.1 | MIT |
| @eslint/js | 10.0.1 | MIT |
| @playwright/test | 1.65.2 | Apache-2.0 |
| @types/react | 19.3.3 | MIT |
| @types/react-dom | 19.3.0 | MIT |
| @vitejs/plugin-react | 4.7.0 | MIT |
| dependency-cruiser | 18.0.0 | MIT |
| eslint | 10.16.0 | MIT |
| typescript | 5.9.3 | Apache-2.0 |
| typescript-eslint | 8.74.0 | MIT |
| vite | 6.4.6 | MIT |

All 254 locked packages, by license: MIT 213, Apache-2.0 17, ISC 12, BSD-2-Clause 6,
BlueOak-1.0.0 3, BSD-3-Clause 2, CC-BY-4.0 1 (browser-compatibility data used at build
time only).

## Browser

`npx playwright install chromium` downloads a Chromium build for the end-to-end tests.
It is not part of this repository; Chromium's licenses ship with the download.

## Ideas credited (no third-party code included)

- `skills/split-verifiable-prs/` began as `sequence-verifiable-units`, a name taken
  from Lauren Tan's `pstack` toolkit (MIT,
  https://github.com/cursor/plugins/tree/master/pstack). The skill text is
  BrewQueue's own; no `pstack` files are copied here.
