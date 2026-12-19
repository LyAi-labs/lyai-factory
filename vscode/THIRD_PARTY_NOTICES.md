# Third-party notices

lyai-factory is MIT-licensed (see `LICENSE`). It uses the following third-party software.

## Runtime

| Component | Version | License | Used by |
|---|---|---|---|
| [PyYAML](https://github.com/yaml/pyyaml) | >= 6.0 (tested 6.0.3) | MIT | `nucleo/` (YAML parsing) |

## Bundled into the VS Code extension (`vscode/dist/extension.js`)

| Component | Version | License | Notes |
|---|---|---|---|
| [esbuild](https://github.com/evanw/esbuild) | 0.28.2 | MIT | Build tool; the bundle may contain small esbuild runtime helpers. Copyright (c) 2020 Evan Wallace. |

## Development only (not distributed)

| Component | Version | License |
|---|---|---|
| [TypeScript](https://github.com/microsoft/TypeScript) | 5.x | Apache-2.0 |
| [@types/node](https://github.com/DefinitelyTyped/DefinitelyTyped) | 20.x | MIT |
| [@types/vscode](https://github.com/DefinitelyTyped/DefinitelyTyped) | 1.x | MIT |
| [pytest](https://github.com/pytest-dev/pytest) | >= 8 | MIT |
| [Playwright for Python](https://github.com/microsoft/playwright-python) (optional, UI tests) | >= 1.40 | Apache-2.0 |

---

### esbuild — MIT License

Copyright (c) 2020 Evan Wallace

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.

### PyYAML — MIT License

Copyright (c) 2017-2021 Ingy döt Net
Copyright (c) 2006-2016 Kirill Simonov

Permission is hereby granted, free of charge, to any person obtaining a copy of
this software and associated documentation files (the "Software"), to deal in
the Software without restriction, including without limitation the rights to
use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies
of the Software, and to permit persons to whom the Software is furnished to do
so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
