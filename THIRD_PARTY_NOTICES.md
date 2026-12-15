# Third-party notices

## Chat formulas

`runtime/math-service.mjs` is built from [MathJax 4.1.3](https://github.com/mathjax/MathJax-src/tree/4.1.3) (`@mathjax/src`) and its New Computer Modern SVG font data (`@mathjax/mathjax-newcm-font` 4.1.3), copyright The MathJax Consortium (Apache-2.0), bundled into one file by `runtime/math/build.mjs`. The complete license is in `licenses/mathjax-APACHE.txt`.

## Shell environment snapshot

`runtime/shell-snapshot.mjs` adapts the session capture and replay design from OpenAI Codex `rust-v0.172.0` (Apache-2.0). See `licenses/codex-NOTICE.txt` for the source files and license.

## Tool permission classifier

`runtime/tool-permissions.mjs` adapts the command-position guard (`AT_CMD`), quote masking (`stripQuoted`), recursive Windows deletion family (`WINDOWS_ROOT_WIPE`), critical command families and write-only normalized path-rule structure from `@xynogen/pix-gate` 0.4.5, copyright 2026 xynogen (MIT). Source: https://github.com/xynogen/pix-mono/blob/f07f04c186a8b43adb5c443ee65a2ebee53f4e0c/packages/pix-gate/src/lib.ts . The complete license appears in both that module and `licenses/pix-gate-MIT.txt`. Umeko applies its own seven permission categories in place of the upstream default policy. Pi Coding Agent 1.3.0's `permission-gate` and `protected-paths` extension examples (https://github.com/earendil-works/pi/tree/main/packages/coding-agent/examples/extensions) supply the `tool_call` integration pattern under the Pi MIT notice below. `cc-safety-net` 2.7.0 (https://github.com/kenryu42/cc-safety-net/tree/v2.7.0) supplied categories and the test checklist only; no implementation code is copied or bundled.

## Command prefix rules

`runtime/tool-permissions.mjs` adapts command prefix matching, decision precedence, and reusable approvals from [OpenAI Codex rust-v0.172.0](https://github.com/openai/codex/tree/rust-v0.172.0/codex-rs/execpolicy), copyright 2025 OpenAI (Apache-2.0). The source attribution and full license are in `licenses/codex-execpolicy.txt`.

## Git Bash for Windows sandbox commands

Windows CI packages include [Portable Git for Windows 2.56.1](https://github.com/git-for-windows/git/releases/tag/v2.56.1.windows.1) under the sandbox runtime. The package retains its notices and includes the [MSYS2 runtime license](https://github.com/git-for-windows/msys2-runtime/blob/d25c02bd8bbfef7da4b42eab6f0834bcb9d9343e/winsup/CYGWIN_LICENSE). The runtime source is [git-for-windows/msys2-runtime at d25c02b](https://github.com/git-for-windows/msys2-runtime/tree/d25c02bd8bbfef7da4b42eab6f0834bcb9d9343e), with the packaged `umeko-signal-pipe.patch` applied. The build recipe is `scripts/build-sandbox-git-bash.bash`.

## Codex apply_patch

`runtime/apply-patch.mjs` and the patch scenarios in `tests/fixtures/codex-apply-patch.json` adapt the OpenAI Codex `apply-patch` crate and tool grammar from [rust-v0.172.0](https://github.com/openai/codex/tree/rust-v0.172.0/codex-rs/apply-patch). The Apache 2.0 license and source attribution are in `licenses/codex-apply-patch-APACHE.txt`.

## Desktop plugin artwork

The file-tree and version-management plugins include unmodified Microsoft Codicons 0.0.46-24 (CC-BY-4.0, https://github.com/microsoft/vscode-codicons) and the Seti file icon theme shipped by VS Code 1.143.1 (MIT, https://github.com/jesseweed/seti-ui). Seti's WOFF font is repackaged as TTF with the glyph outlines unchanged. Each standalone plugin includes the full license notices and `assets/sources.json` with source versions and SHA-256 hashes. The source-control layout uses the VS Code SCM stylesheet as its sizing reference: https://github.com/microsoft/vscode/blob/main/src/vs/workbench/contrib/scm/browser/media/scm.css .

The plugin-management illustration is the unmodified Puzzle Piece 3D asset from Microsoft Fluent Emoji (MIT, https://github.com/microsoft/fluentui-emoji). Its pinned source and SHA-256 are in `app/icons/fluent/sources.json`; the complete license is in `licenses/Fluent-Emoji-MIT.txt`.

## Terminal widget

The terminal widget also uses the unmodified Microsoft Codicons font noted above. VT parsing uses pyte 0.8.2 (LGPL-3.0, https://github.com/selectel/pyte), character widths use wcwidth 0.2.13 (MIT, https://github.com/jquast/wcwidth), and macOS/Linux PTYs use ptyprocess 0.7.0 (ISC, https://github.com/pexpect/ptyprocess). Their unmodified, editable Python sources, copyright notices and license texts ship under `umeko-plugins/terminal/vendor/`. Download URLs, versions and SHA-256 hashes are recorded in `vendor/sources.json`; `scripts/prepare-terminal-vendor.py` reproduces those sources. These dependencies load from that external plugin directory rather than being embedded in the executable.

## Bundled search tools

Release bundles include fd 10.3.0 (MIT or Apache-2.0, https://github.com/sharkdp/fd/tree/v10.3.0) and ripgrep 14.1.1 (MIT or Unlicense, https://github.com/BurntSushi/ripgrep/tree/14.1.1) so Pi's find/grep tools work without a first-run download. Their upstream license files accompany the binaries under `runtime/releases/coding-1.5.2/bin`. Archive SHA-256 values are pinned in `scripts/search-tools.json`.

## Remote network proxy

`runtime/remote-http-proxy.mjs` adapts the HTTP CONNECT handler from [dsh-remote-explorer 0.8.12](https://github.com/btsd321/dsh-remote-explorer/blob/fd660312bd5ceb7bebd39346c46d87955f70a61f/src/tunnel/local-http-proxy.ts), under Apache-2.0. The original license is in `licenses/dsh-remote-explorer-APACHE-2.0.txt`.

## Codex exec-server

Remote environments use the official `codex-exec-server` binaries from OpenAI Codex `rust-v0.172.0`, under Apache-2.0. The JavaScript client implements the tagged `codex-rs/exec-server-protocol/src/protocol.rs` and `rpc.rs` wire formats. The upstream license and notice are retained in `licenses/codex-exec-server-APACHE.txt` and `licenses/codex-exec-server-NOTICE.txt`. Release assets and SHA-256 values are pinned in `runtime/remote-exec-assets.json`. Source: https://github.com/openai/codex/tree/rust-v0.172.0/codex-rs/exec-server .

## Remote working directory helpers (`dsh-remote` and Pi SSH example)

`runtime/remote-ssh-config.mjs`, `app/qml/WorkspacePicker.qml`, and the remote path normalization / Windows drive-listing / SSH terminal launch patterns adapt logic and dialog copy from `dsh-remote` 1.4.1 (MIT, https://www.npmjs.com/package/dsh-remote , `lib/sshconfig.js`, `lib/paths.js`, `lib/routes-fs.js`, `lib/remote-shell-child.cjs`, and `lib/client.js`). The upstream license is retained in `licenses/dsh-remote-MIT.txt`.

`runtime/remote-workspace-tools.mjs` adapts the Pi built-in tool override pattern (`createReadToolDefinition`, `createWriteToolDefinition`, `createEditToolDefinition`, `createBashToolDefinition`, `createLsToolDefinition`, `createFindToolDefinition`, `user_bash`, and `before_agent_start`) from Pi Coding Agent 1.5.2's `examples/extensions/ssh.ts` example under the Pi MIT notice below.

Qt / PySide6 is provided under its upstream LGPLv3 / GPLv3 / commercial terms. The application dynamically loads the unmodified Qt libraries. Their notices and license files are included in the installed PySide6 distribution. Source and licensing: https://www.qt.io/licensing/ and https://code.qt.io/pyside/pyside-setup.git/ .

Pi Coding Agent and its dependencies are from https://github.com/earendil-works/pi (version 1.5.2). The complete upstream coding agent, tools, resource loader and session implementation are retained unmodified. The Pi AI built-in provider catalog and generated model list are replaced with empty catalogs; the application registers its explicit loopback gateway. Upstream protocol SDKs and their individual licenses remain in the runtime node_modules directory.

Copyright (c) 2025 Mario Zechner

MIT License

Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated documentation files (the "Software"), to deal in the Software without restriction, including without limitation the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to permit persons to whom the Software is furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.

Dependencies retain their license files in the runtime's node_modules directory. PyInstaller uses GPLv2 with its bootloader exception; application packaging is permitted by that exception. Locally drawn SVG interface icons are part of this project. The application avatar icon was supplied by the user.

## Pi subagents

Release bundles include the unmodified npm package `@gotgenes/pi-subagents` 25.0.5 (MIT) in the runtime's `node_modules` directory. Official source: https://github.com/gotgenes/pi-packages/tree/pi-subagents-v25.0.5/packages/pi-subagents . The full upstream copyright and permission notice is included in `licenses/pi-subagents-MIT.txt` and retained with the package.

Release bundles include `@gotgenes/pi-subagents-worktrees` 0.3.3 (MIT) in the runtime's `node_modules` directory. The notice is retained with the npm package and in `licenses/pi-subagents-worktrees-MIT.txt`.

Global agent worktrees adapt the overlapping-directory rule from `@wjj865-code/dsh-orchestrator` 0.33.1 and the Git sync/merge sequence from `opencode-mission-control` 2.0.1. Their MIT notices are in `licenses/dsh-orchestrator-MIT.txt` and `licenses/opencode-mission-control-MIT.txt`.

## Background jobs

The bundled background-job extension uses `@alexlikevibe/pi-bg` 2.3.0 (MIT), specifically its per-session registry and file-backed spawn primitive. Its default extension entry is not loaded. The hidden Windows spawn implementation is adapted from that primitive; process-tree termination and cursor-based reads are Umeko adaptations. Source: https://github.com/iefnaf/pi-bg . The upstream license is retained in `licenses/pi-bg-MIT.txt` and with the npm package. The bash guard follows the `tool_call` blocking mechanism in Pi's `permission-gate.ts` example; no confirmation UI is used.

## Pygments 2.19.2

Syntax tokenization uses Pygments, under its BSD 2-Clause license. Project: https://pygments.org/ . Authors: https://github.com/pygments/pygments/blob/2.19.2/AUTHORS .

Copyright (c) 2006-2022 by the respective authors (see AUTHORS file).
All rights reserved.

Redistribution and use in source and binary forms, with or without
modification, are permitted provided that the following conditions are
met:

* Redistributions of source code must retain the above copyright
  notice, this list of conditions and the following disclaimer.

* Redistributions in binary form must reproduce the above copyright
  notice, this list of conditions and the following disclaimer in the
  documentation and/or other materials provided with the distribution.

THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS
"AS IS" AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT
LIMITED TO, THE IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR
A PARTICULAR PURPOSE ARE DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT
OWNER OR CONTRIBUTORS BE LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL,
SPECIAL, EXEMPLARY, OR CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT
LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES; LOSS OF USE,
DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND ON ANY
THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT
(INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE
OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.

## Bundled Node.js and npm

Release packages include the official Node.js 24.19.0 distribution and npm from https://nodejs.org/dist/v24.19.0/ . The full distribution retains its LICENSE files and npm dependency notices under `runtime/node/`. Downloads are pinned by SHA-256 in `scripts/node-distributions.json`; the archive origin and version are recorded in build metadata.

## Provider brand icons

The Claude and MiniMax marks are from LobeHub Icons (MIT); see `licenses/LobeHub-Icons.txt`. OpenAI, Kimi, DeepSeek and the GLM/ZCode Z icon come from their official sites. Brand marks belong to their respective owners. Source URLs and SHA-256 values are recorded in `app/icons/providers/sources.json`.

The monochrome provider-management icon (`app/icons/providers-stack.svg`) combines the existing DeepSeek and Claude marks with OpenAI and Qwen marks from LobeHub Icons, pinned to `2790e33d00f1a59ef59171218b39d26418f48f84`. Its contours are adapted for overlap and theme tinting. Sources and hashes are recorded in `app/icons/providers-stack.source.json`; the LobeHub Icons MIT notice above also applies to those components.

## Native notifications

Windows notifications use WinToast 1.3.2 (MIT), pinned to commit 693efb90376809d1e1b4e6ce867171ce20fe7e76; license: `licenses/WinToast.txt`. Small local changes retain Notification Center click handlers after banner timeout and serialize notification-buffer access. macOS uses the system UserNotifications framework; Linux uses the desktop D-Bus service.

## Fcitx5 Qt input plugin

Linux builds compile fcitx5-qt 5.1.13 from https://github.com/fcitx/fcitx5-qt (archive SHA-256 74b2c43ca865ec9ede257bcd3bdadafc20f571900cb2440a4488335e4d4e91cc) against the bundled Qt. DBusAddons is linked into the plugin. BSD-3-Clause and LGPL-2.1-or-later texts are included under licenses/fcitx5-qt. The pinned unmodified source can be downloaded using native/input-method/fetch.py; the build configuration is included in this repository.

## dbus-next

Python Linux builds use dbus-next 0.2.3 (https://github.com/altdesktop/python-dbus-next), Copyright (c) 2019 Tony Crisci, under the MIT license; see licenses/dbus-next.txt.

## Whale-girl desktop pet artwork

Six community animation assets from [yanzwzz/dsh-whale-girl-pet](https://github.com/yanzwzz/dsh-whale-girl-pet), pinned at `53e9ab8e2c779f4c0feb902cfa940c098c83d228`, are distributed under the upstream MIT license. Copyright (c) 2026 dsh-whale-girl-pet contributors. The animations were transcoded from VP9 alpha WebM to looping animated WebP; the character artwork was not redesigned. The full license and per-file source URLs/checksums are shipped in `umeko-plugins/desktop-pet/assets/whale-girl/LICENSE.txt` and `source.json`. This is a community character, unaffiliated with DeepSeek.

## Preinstalled Skills (0.6.4)

Public OpenAI Skills (Apache-2.0), Hermes Skills (MIT), and Archify (Apache-2.0 with its retained third-party notices) are distributed in `bundled-skills/`. Each folder retains its own license; `bundled-skills/sources.json` records immutable upstream commits, adaptations and file hashes. All of them come from the public upstream repositories recorded there. Optional Python/CLI/browser dependencies are not bundled or implicitly installed.

Composer pinyin matching uses pypinyin 0.55.0 (MIT); see `licenses/pypinyin-MIT.txt`.
Scheduled Tasks bundles tzdata 2026.6 (Apache-2.0) for IANA time zones when system data is unavailable. See `licenses/tzdata-NOTICE.txt` and `licenses/tzdata-APACHE.txt`.

Study Buddy uses pypdf 7.2.0 (BSD-3-Clause) and Pillow 13.0.0 (MIT-CMU) to extract embedded raster figures from local PDF references. See `licenses/pypdf-BSD-3-Clause.txt` and `licenses/Pillow-MIT-CMU.txt`.

Study Buddy includes visual design references from [Frontend Slides](https://github.com/zarazhangrui/frontend-slides) and [Beautiful HTML Templates](https://github.com/zarazhangrui/beautiful-html-templates), and uses the offline PowerPoint extractor from the Umeko Frontend Slides 1.0.0 bundle. The MIT notices are included with the resources under `cowork-skills/frontend-slides`.

## CLI activity animation

The CLI uses the Braille and moon activity frames and frame scheduling from [Kimi Code at 1c684ee](https://github.com/MoonshotAI/kimi-code/tree/1c684ee2b34c316cc6f67080ceca46d804da934c/apps/kimi-code/src/tui), copyright 2026 Moonshot AI (MIT). See `licenses/kimi-code-MIT.txt`.

## Data Q&A optional assets

[RubikSQL v0.0.2-pre](https://github.com/umekolab/umeko-rubiksql/releases/tag/v0.0.2-pre) (MIT), revision 2a986e7b807cb9834d006b0b125227d9b3a8a4b9. [Publisher inventory including individual file records](https://github.com/umekolab/umeko-rubiksql/releases/download/v0.0.2-pre/inventory.json). Missing fields are unspecified by the publisher.

- [data-qa-engine 0.0.2-pre](https://github.com/umekolab/umeko-rubiksql/releases/download/v0.0.2-pre/rubik-0.0.2-pre-windows-x64.zip) SHA-256 f2a5fe83d89f2c49388a2d3a7992e3f72c8bdf421b5e2862cc3f4fe8bde57767
- [data-qa-bge-base-zh 1.0.0](https://github.com/umekolab/umeko-rubiksql/releases/download/weights-bge-base-zh-v1.5-r1/bge-base-zh-v1.5-r1.zip) SHA-256 620da20987342cc62002a375c391eb378bbd966ad9e08e76fbd6b174cc7ffa33

### Runtime

| name | version | source | sha256 | license |
|---|---|---|---|---|
| CPython | 3.11.9 | https://www.python.org/downloads/release/python-3119/ | — | Python Software Foundation License Version 2 |
| Engine tokenizer.json | 314113f8a7dadb388215396ba5fbee2c610a04d6 | [Publisher inventory, runtime tokenizer](https://github.com/umekolab/umeko-rubiksql/releases/download/v0.0.2-pre/inventory.json) | c90dfa01249db1be4245780a052ede752e1361c612ac6d08e2bdada7d599476b | mit |

### Weights

| name | version | source | sha256 | license | bytes |
|---|---|---|---|---|---|
| tokenizer.json | 71e50dc531959f9e04ebf190ea25b00261a0a186 | https://huggingface.co/Xenova/bge-base-zh-v1.5/resolve/71e50dc531959f9e04ebf190ea25b00261a0a186/tokenizer.json | 7dfbf1966ebf99d471c3796e9b457329d2b2182b817e144f1e904b957745c839 | — | 439124 |
| model.onnx | 71e50dc531959f9e04ebf190ea25b00261a0a186 | https://huggingface.co/Xenova/bge-base-zh-v1.5/resolve/71e50dc531959f9e04ebf190ea25b00261a0a186/onnx/model_quantized.onnx | b665f3bba56c3119bc76ba131ebcc544d720a7408cb11581bdf354aaa0198d43 | — | 102868746 |
| BAAI/bge-base-zh-v1.5 | v1.5 | https://huggingface.co/BAAI/bge-base-zh-v1.5 | — | mit | — |

### Packages

| name | version | source | sha256 | license | matchedInputs |
|---|---|---|---|---|---|
| Authlib | 1.8.0 | https://files.pythonhosted.org/packages/b8/c6/6f124bcfbbfb20fba22c939b4e43a06dccfc0e1ca20e5634ca573cb1e271/authlib-1.8.0-py2.py3-none-any.whl | 88aebbd9af6757e14e912d5dc007ae1dc1f3e27e3b2152ce7c552ee2c3b3c121 | BSD-3-Clause | 95 |
| PyHive | 0.7.0 | https://files.pythonhosted.org/packages/f6/ec/5c658b3a4d99a6d9145030cc8e003c3f7efc668d866e88544812ab0af310/PyHive-0.7.0.tar.gz | 585beff9578a61b99aed47140fec97e26323e8c685a5b5d0c8550a8ebf8a24e0 | Apache License, Version 2.0 | 22 |
| PyJWT | 2.14.0 | https://files.pythonhosted.org/packages/9c/97/672cb32ce0dfea44b740cb7b4f97038463b9cf7c0ead1aacf595572851d6/pyjwt-2.14.0-py3-none-any.whl | ad0cef71c756a56e74863c2919cf0985f72decbcfcb550ee2f422e7c62b5eedc | MIT | 11 |
| PyMySQL | 1.2.0 | https://files.pythonhosted.org/packages/c4/bd/2534e130295c8cfd4f0a2e31623baab7502278f1e97bcfe61db75656a77f/pymysql-1.2.0-py3-none-any.whl | 62169ce6d5510f08e140c5e7990ee884a9764024e4a9a27b2cc11f1099322ae0 | MIT | 25 |
| PyPika | 0.51.1 | https://files.pythonhosted.org/packages/57/83/c77dfeed04022e8930b08eedca2b6e5efed256ab3321396fde90066efb65/pypika-0.51.1-py2.py3-none-any.whl | 77985b4d7ce71b9905255bf12468cf598349e98837c037541cfc240e528aec46 | Apache License Version 2.0 | 7 |
| PyYAML | 6.0.3 | https://files.pythonhosted.org/packages/da/e3/ea007450a105ae919a72393cb06f122f288ef60bba2dc64b26e2646fa315/pyyaml-6.0.3-cp311-cp311-win_amd64.whl | 9f3bfb4965eb874431221a3ff3fdcddc7e74e3b07799e0e84ca4a0f867d449bf | MIT | 18 |
| Pygments | 2.21.0 | https://files.pythonhosted.org/packages/71/46/17f022dd3e953bf20a04a028a21ec746d942f8d2af30fa0f124fa0e6a684/pygments-2.21.0-py3-none-any.whl | 2363c69b61c4a97c838da3b130dcd6468f4848992b21a82f2a63ec34377137d9 | BSD-2-Clause | 340 |
| SQLAlchemy | 2.1.0rc2 | https://files.pythonhosted.org/packages/cc/9e/14a1085298d37103b97e4616deada4cb971e67f99c08aafe34a669842166/sqlalchemy-2.1.0rc2-cp311-cp311-win_amd64.whl | b1fe5c65bf851b2d9fbbeda0e5c13acaf24f3fd52dfbb819a04f54c1be13a9f6 | MIT | 270 |
| aiofile | 3.12.3 | https://files.pythonhosted.org/packages/4e/79/6e45e778c4c3cab39e0937b007b720c15f76c50c6453d153282d0fcc3588/aiofile-3.12.3-py3-none-any.whl | 5c1bcc9e929c50834608e8cc1a4cc1d7503eb60c15a535b779fd39e2f372c017 | Apache-2.0 | 11 |
| aiohappyeyeballs | 2.7.1 | https://files.pythonhosted.org/packages/71/43/1947f06babed6b3f1d7f38b0c767f52df66bfb2bc10b468c4a7de9eceff2/aiohappyeyeballs-2.7.1-py3-none-any.whl | 9243213661e29250eb41368e5daa826fc017156c3b8a11440826b2e3ed376472 | PSF-2.0 | 5 |
| aiohttp | 3.14.3 | https://files.pythonhosted.org/packages/73/0c/2af9d1674baccd1dbd47282a93d660a22e57ef6167c856deb24b4214fbab/aiohttp-3.14.3-cp311-cp311-win_amd64.whl | e1e74298bab6ee0d6e749ed4fd1901c7e604bdda32c03d787a2cc71c46d0433d | Apache-2.0 AND MIT | 64 |
| aiosignal | 1.4.0 | https://files.pythonhosted.org/packages/fb/76/641ae371508676492379f16e2fa48f4e2c11741bd63c48be4b12a6b09cba/aiosignal-1.4.0-py3-none-any.whl | 053243f8b92b990551949e63930a839ff0cf0b0ebbe0597b0f3fb19e1a0fe82e | Apache 2.0 | 1 |
| annotated-doc | 0.0.5 | https://files.pythonhosted.org/packages/3e/30/e900b21425a860e195f32e37657aa1f7c7f2b1bfb26f03ca209b90933c06/annotated_doc-0.0.5-py3-none-any.whl | 117bac03a25ede5df5440e855b32d556049ca169ead221505badf432fed4b101 | MIT | 2 |
| annotated-types | 0.8.0 | https://files.pythonhosted.org/packages/99/91/8acff4f5e50511b911bbccb72b8628a49c68ce14148cd9f6431094859a90/annotated_types-0.8.0-py3-none-any.whl | f072f4d804ea359e4eaf198b1af7a8b0943881a87f31bb764f8bf219bb9419e0 | MIT | 1 |
| anthropic | 1.5.0 | https://files.pythonhosted.org/packages/c2/1c/c32fce35ca0be0205f2377d2238e3ed73dea5abc2be09d15fbd032091d60/anthropic-1.5.0-py3-none-any.whl | d9ce04b29ad1f7025dda3e3bc478cde8d2924d2de5417d2d4a4bb0378ecbc2a6 | MIT | 1398 |
| anyio | 4.15.1 | https://files.pythonhosted.org/packages/12/b8/4bd346e22b28902df4d651910f5242c28d84e4a5c2435ca5c3f797ed7e2e/anyio-4.15.1-py3-none-any.whl | 6152fdbbf9a77fdec97731721bebf7c4c44f7c29b424b0065826173efc7ed101 | MIT | 45 |
| attrs | 26.1.0 | https://files.pythonhosted.org/packages/64/b4/17d4b0b2a2dc85a6df63d1157e028ed19f90d4cd97c36717afef2bc2f395/attrs-26.1.0-py3-none-any.whl | c647aa4a12dfbad9333ca4e71fe62ddc36f4e63b2d260a37a8b83d2f043ac309 | MIT | 25 |
| backports.tarfile | 1.2.0 | https://files.pythonhosted.org/packages/b9/fa/123043af240e49752f1c4bd24da5053b6bd00cad78c2be53c0d1e8b975bc/backports.tarfile-1.2.0-py3-none-any.whl | 77e284d754527b01fb1e6fa8a1afe577858ebe4e9dad8919e34c862cb399bc34 | MIT License | 4 |
| backports.zstd | 1.7.0 | https://files.pythonhosted.org/packages/99/04/8f67d5436f7ef4b1d286b8b186fb4a3e371416921110f8dc0f6c4d9e497d/backports_zstd-1.7.0-cp311-cp311-win_amd64.whl | ae840be71108f6020567dd389c973e70a4374a6c0b03c02d3242c8a98a9b3cdb | PSF-2.0 | 17 |
| bcrypt | 5.0.0 | https://files.pythonhosted.org/packages/9f/b9/9d9a641194a730bda138b3dfe53f584d61c58cd5230e37566e83ec2ffa0d/bcrypt-5.0.0-cp39-abi3-win_amd64.whl | 64ee8434b0da054d830fa8e89e1c8bf30061d539044a39524ff7dec90481e5c2 | Apache-2.0 | 2 |
| beartype | 0.23.0rc0 | https://files.pythonhosted.org/packages/25/a3/ba8699a1361099ff9162c9b5de6e024f75c2dff1f753c2b58beb719d9519/beartype-0.23.0rc0-py3-none-any.whl | 5a6647bc6a777ead26fb1a781831aea95e29975cae8db26d5882f6147a45fae3 | MIT | 435 |
| cachetools | 7.1.8 | https://files.pythonhosted.org/packages/d7/3d/9487690d0e937854db587205c66bab3c3cf88d9f00ed380b74cb88cc94ee/cachetools-7.1.8-py3-none-any.whl | a81e3844acaa7355b6567f97bd67a94a14ec3a9bc2cbbdae45b9592cc036775b | MIT | 4 |
| caio | 0.12.4 | https://files.pythonhosted.org/packages/e8/e6/07100a694613344d22958fb6d803fdf914ee9395278fe58ad1b1b9c59e52/caio-0.12.4-py3-none-any.whl | 7a5e231bbf81eaed269f99afa9ef46457f51f9407952a1795c0795b3a62c23c0 | Apache-2.0 | 8 |
| certifi | 2026.7.22 | https://files.pythonhosted.org/packages/0b/a7/71ac2cff56fec219ed242bb11b8efb69fcc4bec75db06fb7bfe35de520e6/certifi-2026.7.22-py3-none-any.whl | 62f22742b58a1a33014a2b6b706588a8d7e2a88ae7bd1a6ebe8c992928483775 | MPL-2.0 | 4 |
| cffi | 2.1.1 | https://files.pythonhosted.org/packages/73/c0/77ba02423c2f7d7091143c45cd49e0e6575c4c1967394bb542bd923a9b74/cffi-2.1.1-cp311-cp311-win_amd64.whl | 42f6930c31dc7f50732c9ae793c2786c7b6b044195967bbdde40bb9be81c4cc0 | MIT-0 | 1 |
| charset-normalizer | 3.5.1 | https://files.pythonhosted.org/packages/e3/57/32f0ccea59e8612057c61d6fd22ef2cb63cca93c9fe594094919696ac170/charset_normalizer-3.5.1-cp311-cp311-win_amd64.whl | f9b1e28d0e8dbfa858abdba91d6b547beaf2df1a59bec6da6faae7b96a4991a9 | MIT | 9 |
| chromadb | 1.5.9 | https://files.pythonhosted.org/packages/eb/ce/0f7be6e5d0feafa2cda54b12e6542afeea7dea89d2d411e14da90f8abb96/chromadb-1.5.9-cp39-abi3-win_amd64.whl | 4fd0b560e56761b7f3cb4d5c6205fd5f20814484b4a3e4e9af9038c2b428fc6c | Apache Software License | 183 |
| click | 8.5.0 | https://files.pythonhosted.org/packages/58/50/6c0d534c5f134586a8e1ba4e330569e32f057e33372ae556463212fb4cd3/click-8.5.0-py3-none-any.whl | 255bc9599cf7748b4b1a446ccc735421bd08a2ae529a8b88597d3de5664ee360 | BSD-3-Clause | 22 |
| clickhouse-connect | 1.9.0 | https://files.pythonhosted.org/packages/ff/6b/fd2b9419dafd0b74c17d4b314b85497fbf922787ce2b950fa6ad20c00d14/clickhouse_connect-1.9.0-cp311-cp311-win_amd64.whl | 405eaf787b2305363401a632850e08279e99e1fd8409e35feceff0beae41962c | Apache-2.0 | 103 |
| cloudpickle | 3.1.2 | https://files.pythonhosted.org/packages/88/39/799be3f2f0f38cc727ee3b4f1445fe6d5e4133064ec2e4115069418a5bb6/cloudpickle-3.1.2-py3-none-any.whl | 9acb47f6afd73f60dc1df93bb801b472f05ff42fa6c84167d25cb206be1fbf4a | BSD-3-Clause | 3 |
| colorama | 0.4.6 | https://files.pythonhosted.org/packages/d1/d6/3965ed04c63042e047cb6a3e6ed1a63a35087b6a609aa3a15ed8ac56c221/colorama-0.4.6-py2.py3-none-any.whl | 4f1d9991f5acc0ca119f9d443620b77f9d6b33703e51011c16baf57afb285fc6 | BSD License | 6 |
| cryptography | 50.0.1 | https://files.pythonhosted.org/packages/42/8b/cb12b1b60c91b074ca6bf0fdd59aa8f10d8bc5f73af8faece86ef0421b37/cryptography-50.0.1-cp311-abi3-win_amd64.whl | aed8db4f6d71c51efb89530e12d9464e7bf2923d46c3205dc794a2a93f8c0648 | Apache-2.0 OR BSD-3-Clause | 73 |
| dnspython | 2.8.0 | https://files.pythonhosted.org/packages/ba/5a/18ad964b0086c6e62e2e7500f7edc89e3faa45033c71c1893d34eed2b2de/dnspython-2.8.0-py3-none-any.whl | 01d9bbc4a2d76bf0db7c1f729812ded6d912bd318d3b1cf81d30c0f845dbf3af | ISC | 135 |
| docstring_parser | 0.18.0 | https://files.pythonhosted.org/packages/a7/5f/ed01f9a3cdffbd5a008556fc7b2a08ddb1cc6ace7effa7340604b1d16699/docstring_parser-0.18.0-py3-none-any.whl | b3fcbed555c47d8479be0796ef7e19c2670d428d72e96da63f3a40122860374b | MIT | 9 |
| email-validator | 2.3.0 | https://files.pythonhosted.org/packages/de/15/545e2b6cf2e3be84bc1ed85613edd75b8aea69807a71c26f4ca6a9258e82/email_validator-2.3.0-py3-none-any.whl | 80f13f623413e6b197ae73bb10bf4eb0908faf509ad8362c5edeb0be7fd450b4 | Unlicense | 16 |
| et_xmlfile | 2.0.0 | https://files.pythonhosted.org/packages/c1/8b/5fe2cc11fee489817272089c4203e679c63b570a5aaeb18d852ae3cbba6a/et_xmlfile-2.0.0-py3-none-any.whl | 7a91720bc756843502c3b7504c77b8fe44217c85c537d85037f0f536151b2caa | MIT | 3 |
| exceptiongroup | 1.3.1 | https://files.pythonhosted.org/packages/8a/0e/97c33bf5009bdbac74fd2beace167cab3f978feb69cc36f1ef79360d6c4e/exceptiongroup-1.3.1-py3-none-any.whl | a7a39a3bd276781e98394987d3a5701d0c4edffb633bb7a5144577f82c773598 | MIT License | 6 |
| fastapi | 0.141.1 | https://files.pythonhosted.org/packages/cb/03/10388a42375ee7e4ac9b94eb2c5c569c8b5795e377e701c9ac3ad63de890/fastapi-0.141.1-py3-none-any.whl | bfb91aa2d334c61cb35ba9a116fc123b3d3df31640b801cf57a7a78ec3f603b3 | MIT | 39 |
| fastmcp | 4.0.3 | https://files.pythonhosted.org/packages/e4/cb/66600db497b3be21cf141f01296308169859d48ed9b1bc8ba7c9d83279b7/fastmcp-4.0.3-py3-none-any.whl | f743f43193e1daf606e6497a9dddba5bbaad7df7957a98fd093716ecf4458b99 | Apache-2.0 | 6 |
| fastmcp-slim | 4.0.3 | https://files.pythonhosted.org/packages/43/4b/6b31820d87f56d5773538860878c8634b618cd1e9044b3bfbd8a78380a0f/fastmcp_slim-4.0.3-py3-none-any.whl | 3756ed4bd9f82f40adaf51974b7cdd1463ab6b9f479cf69b69b2692969312b87 | Apache-2.0 | 176 |
| filelock | 3.32.6 | https://files.pythonhosted.org/packages/cc/06/4f138f618dbea66803291274f228f01daf29f306fe8b96bc30dab765df75/filelock-3.32.6-py3-none-any.whl | 3f16ecd0117feae0dfc147e8c62eb5daeccd8bd800378c3ddf416de9b4feb6b1 | MIT | 21 |
| flatbuffers | 25.12.19 | https://files.pythonhosted.org/packages/e8/2d/d2a548598be01649e2d46231d151a6c56d10b964d94043a335ae56ea2d92/flatbuffers-25.12.19-py2.py3-none-any.whl | 7634f50c427838bb021c2d66a3d1168e9d199b0607e6329399f04846d42e20b4 | Apache 2.0 | 9 |
| frozenlist | 1.8.0 | https://files.pythonhosted.org/packages/0a/f5/603d0d6a02cfd4c8f2a095a54672b3cf967ad688a60fb9faf04fc4887f65/frozenlist-1.8.0-cp311-cp311-win_amd64.whl | ac913f8403b36a2c8610bbfd25b8013488533e71e62b4b4adce9c86c8cea905b | Apache-2.0 | 2 |
| fsspec | 2026.7.0 | https://files.pythonhosted.org/packages/fd/3c/6a2bf344106328fd04963664a60b9bb6496fc25df8e962fcdc1367285fb9/fsspec-2026.7.0-py3-none-any.whl | b57ddbafedfaef7018c1ecab32aa200a9d7ca26b77965f64e48b70061249d279 | BSD-3-Clause | 49 |
| future | 1.0.0 | https://files.pythonhosted.org/packages/da/71/ae30dadffc90b9006d77af76b393cb9dfbfc9629f339fc1574a1c52e6806/future-1.0.0-py3-none-any.whl | 929292d34f5872e70396626ef385ec22355a1fae8ad29e1a734c3e43f9fbc216 | MIT | 63 |
| googleapis-common-protos | 1.75.3 | https://files.pythonhosted.org/packages/1a/7a/7d79170c6ce6f12e109df2b3879d6b934010cf4f99aea8de8b7e5408c174/googleapis_common_protos-1.75.3-py3-none-any.whl | a018d2bf098ca9fb6faa08d5bb780e2a2c2f73c566f069761331386c9596d3f2 | Apache-2.0 | 1 |
| griffelib | 2.3.0 | https://files.pythonhosted.org/packages/41/63/e876e789525063c840ccfa8857febdabd6523bcef9ce7eb979b9305ea895/griffelib-2.3.0-py3-none-any.whl | 1b8f9cd525681c26b1d6d574faa1371651e8459ca51d209684f50b8096ae06e0 | ISC | 43 |
| grpcio | 1.84.0rc2 | https://files.pythonhosted.org/packages/cd/cd/276a9aa62186bff6d7fe6e9f4f42e0321615a2aa0d5bfcfe0d54c1161802/grpcio-1.84.0rc2-cp311-cp311-win_amd64.whl | 975da5bf4afa71c99c328be23602c16aa0755daae3c331cacb6cef0d10be8fec | Apache-2.0 | 32 |
| h11 | 0.16.0 | https://files.pythonhosted.org/packages/04/4b/29cac41a4d98d144bf5f6d33995617b185d14b22401f75ca86f384e87ff1/h11-0.16.0-py3-none-any.whl | 63cf8bbe7522de3bf65932fda1d9c2772064ffb3dae62d55932da54b31cb6c86 | MIT | 11 |
| heavenbase | 0.1.2.3 | https://github.com/umekolab/umeko-rubiksql/blob/2a986e7b807cb9834d006b0b125227d9b3a8a4b9/vendor/heavenbase-0.1.2.3-py3-none-any.whl | 0cf46e7a0cb1e391d96824392e084b3bb2d2d97270ec5c70f1c2ce1cb84551a6 | MIT | 675 |
| httpcore | 1.0.9 | https://files.pythonhosted.org/packages/7e/f5/f66802a942d491edb555dd61e3a9961140fd64c90bce1eafd741609d334d/httpcore-1.0.9-py3-none-any.whl | 2d400746a40668fc9dec9810239072b40b4484b640a8c38fd654a024c7a1bf55 | BSD-3-Clause | 31 |
| httpcore2 | 2.12.0 | https://files.pythonhosted.org/packages/d2/74/d370e55600d9bcfa0d9794b0166126d49291a3d2b20c268fc98c453a4948/httpcore2-2.12.0-py3-none-any.whl | 7e04258ce01013d7d615e5b910a3b27fac937d7a95038227e79652b4ba3b4ceb | BSD-3-Clause | 37 |
| httptools | 0.8.0 | https://files.pythonhosted.org/packages/cc/94/97b75870dea07b71e3ec535cebe525b08d723152e4c7d13fa887e51f4de2/httptools-0.8.0-cp311-cp311-win_amd64.whl | a1b4c8e7a489a0d750d91894e9a8cdc295838f1924c0ca903ae993456fddec07 | MIT | 7 |
| httpx | 0.28.1 | https://files.pythonhosted.org/packages/2a/39/e50c7c3a983047577ee07d2a9e53faf5a69493943ec3f6a384bdc792deb2/httpx-0.28.1-py3-none-any.whl | d909fcccc110f8c7faf814ca82a9a4d816bc5a6dbfea25d6591d6985b8ba59ad | BSD-3-Clause | 23 |
| httpx2 | 2.12.0 | https://files.pythonhosted.org/packages/c8/95/411ba65569158e862368917aaf56597f3e5fa3b91b0502919638465a08f3/httpx2-2.12.0-py3-none-any.whl | cc8b6eecb8661c146b8f89a60e97456ee086e91a784ed31ac450c3a9e613dd36 | BSD-3-Clause | 37 |
| idna | 3.19 | https://files.pythonhosted.org/packages/57/b0/0e52c878c53f245edd3a11020f20979b3f490f245af532c7cae3027754b5/idna-3.19-py3-none-any.whl | 815e7be7a7806d54abb586dc943addc79e8b2ee16915059658cbeff4b1b43bf4 | BSD-3-Clause | 6 |
| importlib_metadata | 9.0.1 | https://files.pythonhosted.org/packages/b3/55/ecca97ae19075f1fac62def77731e7f535e6c1fb8f92ff08160c5e6dade8/importlib_metadata-9.0.1-py3-none-any.whl | bba5600596a7e21f3eef53281cf28d6a5195634d2f2b78ff9501a3272c6eaab0 | Apache-2.0 | 18 |
| importlib_resources | 7.1.0 | https://files.pythonhosted.org/packages/8a/db/55a262f3606bebcae07cc14095338471ad7c0bbcaa37707e6f0ee49725b7/importlib_resources-7.1.0-py3-none-any.whl | 1bd7b48b4088eddb2cd16382150bb515af0bd2c70128194392725f82ad2c96a1 | Apache-2.0 | 11 |
| jaraco.context | 6.1.2 | https://files.pythonhosted.org/packages/f2/58/bc8954bda5fcda97bd7c19be11b85f91973d67a706ed4a3aec33e7de22db/jaraco_context-6.1.2-py3-none-any.whl | bf8150b79a2d5d91ae48629d8b427a8f7ba0e1097dd6202a9059f29a36379535 | MIT | 1 |
| jaraco.functools | 4.6.0 | https://files.pythonhosted.org/packages/02/36/ecc85bc96c273dc8a11273ed4782272975e6338d4a3e9228621175edf0e3/jaraco_functools-4.6.0-py3-none-any.whl | 99e3dc0060c5cbe8fcd1cdb36258e2a65ca40f1566b2033b12abb1bb44dd3c30 | MIT | 1 |
| jiter | 0.16.0 | https://files.pythonhosted.org/packages/64/ec/2feb893eb330bd69b413866f4d5daada33c3962f1c6f270c91ca2d87fdf9/jiter-0.16.0-cp311-cp311-win_amd64.whl | e431cfc9caf44c1d5459ff77d4e64cbf85fddb6a35dad836a15c6a9ec23087c1 | MIT | 2 |
| joserfc | 1.7.5 | https://files.pythonhosted.org/packages/67/c5/82addfd375e5ee6520644e0553e4aadde92d668c4fc99cc716d337fe7bb3/joserfc-1.7.5-py3-none-any.whl | add2c2c84e8373b084d526a8b53daba5d7a513a118cd2dcd9fc9f979d0922159 | BSD-3-Clause | 52 |
| jsonref | 1.1.0 | https://files.pythonhosted.org/packages/0c/ec/e1db9922bceb168197a558a2b8c03a7963f1afe93517ddd3cf99f202f996/jsonref-1.1.0-py3-none-any.whl | 590dc7773df6c21cbf948b5dac07a72a251db28b0238ceecce0a2abfa8ec30a9 | MIT | 2 |
| jsonschema | 4.26.0 | https://files.pythonhosted.org/packages/69/90/f63fb5873511e014207a475e2bb4e8b2e570d655b00ac19a9a0ca0a385ee/jsonschema-4.26.0-py3-none-any.whl | d489f15263b8d200f8387e64b4c3a75f06629559fb73deb8fdfb525f2dab50ce | MIT | 18 |
| jsonschema-path | 0.5.0 | https://files.pythonhosted.org/packages/04/2c/9e69d73c4297508be9e3b64a970ea3971b3eb8db64ffc5802d40bd25981f/jsonschema_path-0.5.0-py3-none-any.whl | 2790a070bc7abb08ea3dbe4d340ece4efadf639223001f020c7503229ba068e2 | Apache-2.0 | 18 |
| jsonschema-specifications | 2025.9.1 | https://files.pythonhosted.org/packages/41/45/1a4ed80516f02155c51f51e8cedb3c1902296743db0bbc66608a0db2814f/jsonschema_specifications-2025.9.1-py3-none-any.whl | 98802fee3a11ee76ecaca44429fda8a41bff98b00a0f2838151b113f210cc6fe | MIT | 22 |
| kazoo | 2.11.0 | https://files.pythonhosted.org/packages/91/b9/5328ff14f7d637ac90f7144d4aad27b17bdd063325c9fb4b88c4e1f109fe/kazoo-2.11.0-py2.py3-none-any.whl | aa6be17159540dae4087661b8d4e24c7b58d4dc26170a2d5b8468b06712d84a9 | Apache 2.0 | 26 |
| lxml | 6.1.3 | https://files.pythonhosted.org/packages/45/5a/15531a0d307c96282fe8b639b3d74e8bd783e4ab4cb2b0781146ac4161b8/lxml-6.1.3-cp311-cp311-win_amd64.whl | 7ae4949f212a53b007dbc355884fda122545c5764a54256c9217e419a62a6559 | BSD-3-Clause | 40 |
| lz4 | 4.4.5 | https://files.pythonhosted.org/packages/18/47/715865a6c7071f417bef9b57c8644f29cb7a55b77742bd5d93a609274e7e/lz4-4.4.5-cp311-cp311-win_amd64.whl | 8a842ead8ca7c0ee2f396ca5d878c4c40439a527ebad2b996b0444f0074ed004 | BSD License | 14 |
| markdown-it-py | 4.2.0 | https://files.pythonhosted.org/packages/b3/81/4da04ced5a082363ecfa159c010d200ecbd959ae410c10c0264a38cac0f5/markdown_it_py-4.2.0-py3-none-any.whl | 9f7ebbcd14fe59494226453aed97c1070d83f8d24b6fc3a3bcf9a38092641c4a | MIT License | 62 |
| mcp | 2.2.0 | https://files.pythonhosted.org/packages/1b/ff/8e7eade68b8a28f7da0ed1085544341b51f9c935dbf6b95c76b7edfea6a0/mcp-2.2.0-py3-none-any.whl | bde982589473a060ae145e3406e9a5333fe538c97229ba841f5a7f92be004f81 | MIT | 131 |
| mcp-types | 2.2.0 | https://files.pythonhosted.org/packages/8f/d7/6ffba5d8cd5dd9b8a19478875c50e04945314ba5074e84d749283f27f62d/mcp_types-2.2.0-py3-none-any.whl | ea476b73ee86709ab5abc9452385ed36cc05907e582355622e294595c9a04f13 | MIT | 8 |
| mdurl | 0.1.2 | https://files.pythonhosted.org/packages/b3/38/89ba8ad64ae25be8de66a6d463314cf1eb366222074cfda9ee839c56a4b4/mdurl-0.1.2-py3-none-any.whl | 84008a41e51615a49fc9966191ff91509e3c40b939176e643fd50a5c2196b8f8 | MIT License | 6 |
| mmh3 | 5.3.0 | https://files.pythonhosted.org/packages/05/98/255190dfa39718e02f588b1f6178b5478c7a664ce545869ac9d392b4281a/mmh3-5.3.0-cp311-cp311-win_amd64.whl | d0eaf2ff43d5940112cb863c6a09d7d942b6317c006362c555d4c523eab6367a | MIT License  Copyright (c) 2011-2026 Hajime Senuma  Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated documentation files (the "Software"), to deal in the Software without restriction, including without limitation the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to permit persons to whom the Software is furnished to do so, subject to the following conditions:  The above copyright notice and this permission notice shall be included in all copies or substantial portions of the Software.  THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE. | 1 |
| more-itertools | 11.1.0 | https://files.pythonhosted.org/packages/e8/3d/1087453384dbde46a8c7f9356eead2c58be8a7bf156bca40243377c85715/more_itertools-11.1.0-py3-none-any.whl | 4b65538ae22f6fed0ce4874efd317463a7489796a0939fa66824dd542125a192 | MIT | 3 |
| multidict | 6.8.0 | https://files.pythonhosted.org/packages/71/f8/1a959771a4dcd3224bd7bb40054f66b98ba5b20d6b74fd273f548f887e0a/multidict-6.8.0-cp311-cp311-win_amd64.whl | b03ca066b47b18b205cc080dca6f76cbd159f8cdd33a02a0700164c13b37e463 | Apache License 2.0 | 5 |
| numpy | 2.4.6 | https://files.pythonhosted.org/packages/c5/31/7fc6239c12bce7e931463251cca4426c465e1876ba3cc785402ef4dd8f4e/numpy-2.4.6-cp311-cp311-win_amd64.whl | 1e254a00cdf42b1e4d5b3d68d33af63268d41340d8885df2ab6470f2e1500147 | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 | 177 |
| omegaconf | 2.4.0.dev15 | https://files.pythonhosted.org/packages/36/ed/4f24634c3925b5262a1626e76b08a13dd00f1e743f1da2501580758dc027/omegaconf-2.4.0.dev15-py3-none-any.whl | 2f2c12201d15230888d6e82ad0f3540bdf889d011c35f7f472b0e9286ce737af | BSD License | 80 |
| onnxruntime | 1.30.0 | https://files.pythonhosted.org/packages/66/68/b8aaade8c1883f569228f4b57201cce922bb7d4af6f977d619520a733430/onnxruntime-1.30.0-cp311-cp311-win_amd64.whl | 0edd0145a6e3fce8a1276491dc784d615e3c58bcb952c9b4e5c876d5c6a12ad7 | MIT License | 241 |
| openai | 3.13.0 | https://files.pythonhosted.org/packages/63/7f/ee9ebb7c5ab7abf016969faec7c748a91c1fd893078bfe1e5ba5d82e96c2/openai-3.13.0-py3-none-any.whl | e35b1f6fe99245e86e37504d9fad1ad2a363807307c424232c1d849bd0666c8e | Apache-2.0 | 1827 |
| openapi-pydantic | 0.5.1 | https://files.pythonhosted.org/packages/12/cf/03675d8bd8ecbf4445504d8071adab19f5f993676795708e36402ab38263/openapi_pydantic-0.5.1-py3-none-any.whl | a3a09ef4586f5bd760a8df7f43028b60cafb6d9f61de2acba9574766255ab146 | MIT | 68 |
| openpyxl | 3.1.5 | https://files.pythonhosted.org/packages/c0/da/977ded879c29cbd04de313843e76868e6e13408a94ed6b987245dc7c8506/openpyxl-3.1.5-py2.py3-none-any.whl | 5282c12b107bffeef825f4617dc029afaf41d0ea60823bbb665ef3079dc79de2 | MIT | 176 |
| opentelemetry-api | 1.44.0 | https://files.pythonhosted.org/packages/ca/6f/a04e900f465ff3221ccc395522503e2d10e79fa21f2723c8e177aae1e0d1/opentelemetry_api-1.44.0-py3-none-any.whl | 94b98c893a91b88657eaac1e3ba89618cdb85be6918196705354f34728b2cdef | Apache-2.0 | 35 |
| opentelemetry-exporter-otlp-proto-common | 1.44.0 | https://files.pythonhosted.org/packages/5e/71/65fd9d54c10b860f87c045ccee1264cab7011268895d3528818a29c1172a/opentelemetry_exporter_otlp_proto_common-1.44.0-py3-none-any.whl | 9a9fe61bba73d802904bc989f1d6b4a7b1ee40f06c40e98d6f85af65aaebb694 | Apache-2.0 | 10 |
| opentelemetry-exporter-otlp-proto-grpc | 1.44.0 | https://files.pythonhosted.org/packages/54/29/6ae42ba32b153ae0a44ae125f0caff2188bbe62d99c82d1768da30864e72/opentelemetry_exporter_otlp_proto_grpc-1.44.0-py3-none-any.whl | 6a1a645ea182a2f59440c51fa8301d309f3324a8f9d65f8395584b064b67ee4e | Apache-2.0 | 13 |
| opentelemetry-proto | 1.44.0 | https://files.pythonhosted.org/packages/d1/7c/8be563d68e93bbefa5c8affb82ddcff91b3ad858ce49957ba7b16fd3e0ab/opentelemetry_proto-1.44.0-py3-none-any.whl | 898b155a0e1557afd867478fb6158e8122a46329ca0bb8dc53cc55e98f017f56 | Apache-2.0 | 25 |
| opentelemetry-sdk | 1.44.0 | https://files.pythonhosted.org/packages/e7/23/ff077e61886ee020a17ce9c8b6fa11c601c8d8345b09ea24f605445df62a/opentelemetry_sdk-1.44.0-py3-none-any.whl | df081c4c6bcfdb1211e3e86140376792643128a25f8d72d1d27675936e7e96ad | Apache-2.0 | 55 |
| opentelemetry-semantic-conventions | 0.65b0 | https://files.pythonhosted.org/packages/a6/0e/49df70d9b81fb5cbae4bbf2a49d865b09bcbcbc4eb53f5851b1027738d78/opentelemetry_semantic_conventions-0.65b0-py3-none-any.whl | 1cacde7b0ad306f84c5ef08c3dbe1bbaf20165bba6f8bff43b670e555a086bcb | Apache-2.0 | 10 |
| oracledb | 26.0.0 | https://files.pythonhosted.org/packages/80/2d/1b3d8c9acbb457f2dc0f3ef5240fc914ad8a415370d6cf09c0d8f350cfc2/oracledb-26.0.0-cp311-cp311-win_amd64.whl | 072690413f6b55833e669e49cae6e03ad2561156134caa1e9cdaa5b8f8951b44 | UPL-1.0 OR Apache-2.0 | 46 |
| orjson | 3.12.0 | https://files.pythonhosted.org/packages/35/24/2ed0e6f51ea3d0af45d807233a851175af75bec83ef5fd0d6a2601904ec0/orjson-3.12.0-cp311-cp311-win_amd64.whl | fb2539159dfe8d371914f354360fa50e4a577cc89222a3828b9650a5e5040252 | MPL-2.0 AND (Apache-2.0 OR MIT) | 2 |
| overrides | 7.7.0 | https://files.pythonhosted.org/packages/2c/ab/fc8290c6a4c722e5514d80f62b2dc4c4df1a68a41d1364e625c35990fcf3/overrides-7.7.0-py3-none-any.whl | c7ed9d062f78b8e4c1a7b70bd8796b35ead4d9f510227ef9c5dc7626c60d7e49 | Apache License, Version 2.0 | 6 |
| packaging | 26.3 | https://files.pythonhosted.org/packages/63/34/ba1c580383c9eada3711951fef0795c80b829a078d72188184bcab9dd527/packaging-26.3-py3-none-any.whl | d7193f7c8e4e93f444fde0262bf90af30e16fa0ad0ad44cb553c87339b23cd1c | Apache-2.0 OR BSD-2-Clause | 16 |
| pandas | 3.0.5 | https://files.pythonhosted.org/packages/fa/9a/31f4983f191af51ab2a8f2d0c7b33dff3a84da26533f982fff02c2f9e28b/pandas-3.0.5-cp311-cp311-win_amd64.whl | b1261758dfb6cf12c3cff8300e21cefad30e7ec709abb4c24ac7318e6a52462a | BSD 3-Clause License   Copyright (c) 2008-2011, AQR Capital Management, LLC, Lambda Foundry, Inc. and PyData Development Team  All rights reserved.   Copyright (c) 2011-2026, Open source contributors.   Redistribution and use in source and binary forms, with or without  modification, are permitted provided that the following conditions are met:   * Redistributions of source code must retain the above copyright notice, this    list of conditions and the following disclaimer.   * Redistributions in binary form must reproduce the above copyright notice,    this list of conditions and the following disclaimer in the documentation    and/or other materials provided with the distribution.   * Neither the name of the copyright holder nor the names of its    contributors may be used to endorse or promote products derived from    this software without specific prior written permission.   THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS"  AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE  IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE ARE  DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR CONTRIBUTORS BE LIABLE  FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL  DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR  SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER  CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY,  OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE  OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.  | 334 |
| pathable | 0.6.0 | https://files.pythonhosted.org/packages/a2/e8/6d75ffd9784bce2e93d1ae4415649427e39a53bb172d4672b2b59c6f0a7b/pathable-0.6.0-py3-none-any.whl | 82c4ca6c98c502ad12e0d4e9779b6210afee93c38990988c8c5d1b49bdcdf566 | Apache-2.0 | 6 |
| pdfminer.six | 20251107 | https://files.pythonhosted.org/packages/64/29/d1d9f6b900191288b77613ddefb73ed35b48fb35e44aaf8b01b0422b759d/pdfminer_six-20251107-py3-none-any.whl | c09df33e4cbe6b26b2a79248a4ffcccafaa5c5d39c9fff0e6e81567f165b5401 | MIT | 188 |
| pdfplumber | 0.11.8 | https://files.pythonhosted.org/packages/12/28/3958ed81a9be317610ab73df32f1968076751d651c84dff1bcb45b7c6c0e/pdfplumber-0.11.8-py3-none-any.whl | 7dda117b8ed21bca9c8e7d7808fee2439f93c8bd6ea45989bfb1aead6dc3cad3 | MIT License | 18 |
| pillow | 13.0.0 | https://files.pythonhosted.org/packages/7d/f6/6e2d96413e4c9dbec12ea584d9e646d602877d4cce3ea669099f959deac6/pillow-13.0.0-cp311-cp311-win_amd64.whl | d7710eb676e9bb68965cb045be0d333b4c0d7f9dfbaa7fbf121385b1588683d3 | MIT-CMU | 86 |
| platformdirs | 4.11.8 | https://files.pythonhosted.org/packages/f4/e1/5b7b8bbb55084d1425bcb9bc823ff519e1b2be05f6ebb0089e2eacc38413/platformdirs-4.11.8-py3-none-any.whl | 52f2f181bbfde907966932cc8312d967d02976422d66d537ea16092b8e291081 | MIT | 8 |
| prompt_toolkit | 3.0.53 | https://files.pythonhosted.org/packages/54/6f/84908cad2d6aa5144abcf7b42709fe4fdb459bc640ec7ac5786e7693dabc/prompt_toolkit-3.0.53-py3-none-any.whl | 01c0891d7f9237d5e339f7d3e42cdae80b7534abb1c7c0e3352efba6231492f2 | BSD License | 135 |
| propcache | 0.5.2 | https://files.pythonhosted.org/packages/42/4e/f17363fb58c0afe05b067361cb6d86ed2d29de6506779a27547c4d183075/propcache-0.5.2-cp311-cp311-win_amd64.whl | 44e488ef40dbb452700b2b1f8188934121f6648f52c295055662d2191959ff82 | Apache-2.0 | 5 |
| protobuf | 7.36.1 | https://files.pythonhosted.org/packages/db/37/155788a0d8daded960375af604202805308169f9b859419ea0aa370946e2/protobuf-7.36.1-cp310-abi3-win_amd64.whl | 51139351435d9b43d88a55eaa49fb6f737fbb478fb0cbf2cf694d1a04a9d3363 | 3-Clause BSD License | 33 |
| psycopg2-binary | 2.9.13 | https://files.pythonhosted.org/packages/40/2c/dd379facaa4bd41d7b04711ff30931ca62981c00a91502250ffb49da08a7/psycopg2_binary-2.9.13-cp311-cp311-win_amd64.whl | 70d091f5c3a6177fac50c0da20181ce0e0c053f1e43c872d5f75bd6d9429c020 | LGPL with exceptions | 23 |
| pure-sasl | 0.6.2 | https://files.pythonhosted.org/packages/83/b7/a0d688f86c869073cc28c0640899394a1cf68a6d87ee78a09565e9037da6/pure-sasl-0.6.2.tar.gz | 53c1355f5da95e2b85b2cc9a6af435518edc20c81193faa0eea65fdc835138f4 | MIT | 3 |
| py-key-value-aio | 0.4.5 | https://files.pythonhosted.org/packages/f6/95/b8ba862968712caa12a19666175334fa979e1f198b896a430adb3bacfe87/py_key_value_aio-0.4.5-py3-none-any.whl | ab862adbcb8c72547d1c57821f22cbbb71ab86509039c96f36e914e0336c8dd7 | Apache-2.0 | 38 |
| pybase64 | 1.5.0 | https://files.pythonhosted.org/packages/11/9e/3e0be8871e71f05fe98074f40bd5749c17567e01b2c998b1fd88530eba38/pybase64-1.5.0-cp311-cp311-win_amd64.whl | 49c62921f55d9d7713faeb855bd9aad1edfb8e09e2c8133b7058d4c447bdaa6e | BSD-2-Clause | 7 |
| pydantic | 2.14.0b2 | https://files.pythonhosted.org/packages/95/e7/daa2cf6bc551f9434b7e3d8ba3d747baa2a9d24dd5f6572c3742924431ad/pydantic-2.14.0b2-py3-none-any.whl | 4556c932fb3dbb7e9ac773bee241b2eb7058a2f9ff1d850d45d7d11cb6e54b68 | MIT | 111 |
| pydantic-settings | 2.15.0 | https://files.pythonhosted.org/packages/30/a4/2bffa9f8e804325a09867f0e9d30795c80ea9f8d62560bd1b6ad6220eb2f/pydantic_settings-2.15.0-py3-none-any.whl | 0ba092c291c94baceb5eff768aa0d56400a457585bc0175925a5a5510303da42 | MIT | 22 |
| pydantic_core | 2.49.0 | https://files.pythonhosted.org/packages/86/92/0d56b7f8447d082ba3c9875fc1e14d2ec147fa62d9ac3e0ac33324799252/pydantic_core-2.49.0-cp311-cp311-win_amd64.whl | dc35dfc110dd744e709824ea56453ca2ff8e4f8175c950485d4916f19689b4c6 | MIT | 3 |
| pyinstaller | 6.22.2 | https://files.pythonhosted.org/packages/3f/53/8ba1d0f6159b490f700eac6161a4be5f0d4672608a6dae9fd73679f183ee/pyinstaller-6.22.2-py3-none-win_amd64.whl | 9b990fa6bbe143572f06644a984ad0d7aa2e2ccc6929d4916031343a5888e9a7 | GPLv2-or-later with a special exception which allows to use PyInstaller to build and distribute non-free programs (including commercial ones) | 7 |
| pyinstaller-hooks-contrib | 2026.11 | https://files.pythonhosted.org/packages/7d/4b/999373355238e75063445b3ac917c03047a4e9ced0e9d470180553a0c250/pyinstaller_hooks_contrib-2026.11-py3-none-any.whl | 20709535dc4e30d19b1767097ce622f40e12c3112b88d084a1289d01f1183f1b | Apache Software License, GNU General Public License v2 (GPLv2) | 3 |
| pypdfium2 | 5.14.0 | https://files.pythonhosted.org/packages/00/dc/ca7874924c9cfd701ad53f89529968523790e70473e0b71e834668316148/pypdfium2-5.14.0-py3-none-win_amd64.whl | 149fd5c6397b8df8bf7911a93506eff0be874f877afe7ac936cf5d37d21a6a06 | BSD-3-Clause, Apache-2.0, dependency licenses | 30 |
| python-dateutil | 2.9.0.post0 | https://files.pythonhosted.org/packages/ec/57/56b9bcc3c9c6a792fcbaf139543cee77261f3651ca9da0c93f5c1221264b/python_dateutil-2.9.0.post0-py2.py3-none-any.whl | a8b2bc7bffae282281c8140a97d3aa9c14da0b136dfe83f850eea9a5f7470427 | Dual License | 16 |
| python-docx | 1.2.0 | https://files.pythonhosted.org/packages/d0/00/1e03a4989fa5795da308cd774f05b704ace555a70f9bf9d3be057b680bcf/python_docx-1.2.0-py3-none-any.whl | 3fd478f3250fbbbfd3b94fe1e985955737c145627498896a8a6bf81f4baf66c7 | MIT | 119 |
| python-dotenv | 1.2.3 | https://files.pythonhosted.org/packages/0d/17/c5c6b53ddc18f297992099b3d9ec16c855c0ccc83263a21fe4d1c625ec6c/python_dotenv-1.2.3-py3-none-any.whl | 904552145e8bfed22162c09dab1c2b9b54fefa7b23ba780f4f26ca0316b0f0d9 | BSD-3-Clause | 17 |
| python-multipart | 0.0.32 | https://files.pythonhosted.org/packages/e1/04/e8135ebd1ad02c56ec633277529b2602ff99ff634be76cdba5744cf554fd/python_multipart-0.0.32-py3-none-any.whl | ff6d3f776f16878c894e52e107296ffc890e913c611b1a4ec6c44e2821fe2e23 | Apache-2.0 | 6 |
| pywin32 | 312 | https://files.pythonhosted.org/packages/35/c4/dcd2d62b5944b6d5db53413a5899016ccd57ffcb7278f3f81655d25d2027/pywin32-312-cp311-cp311-win_amd64.whl | d11417d84412f859b722fad0841b3614459ed0047f7542d8362e77884f6b6e8a | PSF | 12 |
| referencing | 0.37.0 | https://files.pythonhosted.org/packages/2c/58/ca301544e1fa93ed4f80d724bf5b194f6e4b945841c5bfd555878eea9fcb/referencing-0.37.0-py3-none-any.whl | 381329a9f99628c9069361716891d34ad94af76e461dcb0335825aecc7692231 | MIT | 6 |
| requests | 2.34.2 | https://files.pythonhosted.org/packages/a0/f4/c67b0b3f1b9245e8d266f0f112c500d50e5b4e83cb6f3b71b6528104182a/requests-2.34.2-py3-none-any.whl | 2a0d60c172f83ac6ab31e4554906c0f3b3588d37b5cb939b1c061f4907e278e0 | Apache-2.0 | 18 |
| rich | 15.0.0 | https://files.pythonhosted.org/packages/82/3b/64d4899d73f91ba49a8c18a8ff3f0ea8f1c1d75481760df8c68ef5235bf5/rich-15.0.0-py3-none-any.whl | 33bd4ef74232fb73fe9279a257718407f169c09b78a87ad3d296f548e27de0bb | MIT | 96 |
| rpds-py | 2026.6.3 | https://files.pythonhosted.org/packages/f2/b7/b7a1695d7af36f521fb11e80d6d3adbd744f73b921859bd3c2a2c0dc706f/rpds_py-2026.6.3-cp311-cp311-win_amd64.whl | 2c54a076ca4d370980ab57bc0e31df57bbe8d41340436a90ef8b1219a3cbb127 | MIT | 2 |
| setuptools | 65.5.0 | https://files.pythonhosted.org/packages/a3/dc/17031897dae0efacfea57dfd3a82fdd2a2aeb58e0ff71b77b87e44edc772/setuptools-80.9.0-py3-none-any.whl | 062d34222ad13e0cc312a4c02d73f059e86a4acbfbdea8f8f76b28c99f306922 | MIT License | 149 |
| setuptools | 80.9.0 | https://files.pythonhosted.org/packages/a3/dc/17031897dae0efacfea57dfd3a82fdd2a2aeb58e0ff71b77b87e44edc772/setuptools-80.9.0-py3-none-any.whl | 062d34222ad13e0cc312a4c02d73f059e86a4acbfbdea8f8f76b28c99f306922 | MIT | 225 |
| shellingham | 1.5.4 | https://files.pythonhosted.org/packages/e0/f9/0595336914c5619e5f28a1fb793285925a8cd4b432c9da0a987836c7f822/shellingham-1.5.4-py2.py3-none-any.whl | 7ecfff8f2fd72616f7481040475a65b2bf8af90a56c89140852d1120324e8686 | ISC License | 2 |
| six | 1.17.0 | https://files.pythonhosted.org/packages/b7/ce/149a00dd41f10bc29e5921b496af8b574d8413afcd5e30dfa0ed46c2cc5e/six-1.17.0-py2.py3-none-any.whl | 4721f391ed90541fddacab5acf947aa0d3dc7d27b2e1e8eda2be8970586c3274 | MIT | 1 |
| sniffio | 1.3.1 | https://files.pythonhosted.org/packages/e9/44/75a9c9421471a6c4805dbf2356f7c181a29c1879239abab1ea2cc8f38b40/sniffio-1.3.1-py3-none-any.whl | 2f6da418d1f1e0fddd844478f41680e794e6051915791a034ff65e5f100525a2 | MIT OR Apache-2.0 | 3 |
| sqlglot | 30.18.0 | https://files.pythonhosted.org/packages/08/9f/3dd2ec8dd84a33e0092f1c815267bc055073f9e833b93e389c59c10f62cc/sqlglot-30.18.0-py3-none-any.whl | ee0f9a9f3e2193e763c326e52dfb377b96fdb4292f6305c3ff2d9a220e71c601 | MIT | 191 |
| sse-starlette | 3.4.11 | https://files.pythonhosted.org/packages/98/6a/2ba3ed4a69babf3afdddf7d8314a48d87562c0a442206bbc2a1b50d5efc0/sse_starlette-3.4.11-py3-none-any.whl | c7b2244bdff016fe7f64e10075e89a3e6bbf899649cc89b0fe884b5545042453 | BSD-3-Clause | 4 |
| starlette | 1.6.0 | https://files.pythonhosted.org/packages/c8/cb/6a6a47d5b464bd08695d254f3da6e7986cc70c9fa5d778eda57538edfe56/starlette-1.6.0-py3-none-any.whl | a86dd39d14bb45f85a3d18525215a9ef0cfd1f192ac793220e72598c90335f0c | BSD-3-Clause | 42 |
| tenacity | 9.1.4 | https://files.pythonhosted.org/packages/d7/c1/eb8f9debc45d3b7918a32ab756658a0904732f75e555402972246b0b8e71/tenacity-9.1.4-py3-none-any.whl | 6095a360c919085f28c6527de529e76a06ad89b23659fa881ae0649b867a9d55 | Apache 2.0 | 12 |
| thrift | 0.24.0 | https://files.pythonhosted.org/packages/06/b1/4c5e8ac71390292a70c4d75d695a562b6d6c081316d37f6121e18e1878d9/thrift-0.24.0-cp311-cp311-win_amd64.whl | fbf461351940ddaa85bf8c2ee1754c9cfdd33bb78322e635e1ea5cd3947ae49a | Apache License 2.0 | 12 |
| thrift-sasl | 0.4.3 | https://files.pythonhosted.org/packages/c3/9e/636c24ce1c0d46ce3020c5836c5a375d8e862fa81a240e0e352cc991dcf8/thrift_sasl-0.4.3-py2.py3-none-any.whl | d24b49140115e6e2a96d08335cff225a27a28ea71866fb1b2bdb30ca5afca64e | Apache License, Version 2.0 | 1 |
| tokenizers | 0.23.2 | https://files.pythonhosted.org/packages/db/f7/0a69ac6b82dbccf3f71add938a161c497952749294b8dd6dfe03a819dc40/tokenizers-0.23.2-cp310-abi3-win_amd64.whl | 2e96f5699d5249c9c64aa8412e044f727aae3a4098cf830f9901ec1afc361cde | Apache Software License | 34 |
| tqdm | 4.70.1 | https://files.pythonhosted.org/packages/a7/03/921a3d3c75785aca9ebfbfcabfbc3a1be12e2ab5265deb026d55a5a3f83e/tqdm-4.70.1-py3-none-any.whl | c293e525e6fef9c20e8728fd4612df02a0aa31bb5fe91ecd93e123b1b7bffa73 | MPL-2.0 AND MIT | 22 |
| trino | 0.339.0 | https://files.pythonhosted.org/packages/5b/52/f1a4e4baa27c1f1b1ea68644b3800e319569ca74a21b6a759005c24d3a54/trino-0.339.0-py3-none-any.whl | effef3ffaec4c0b6519c78bab208b0d7e96f20caa7e779e91dba81c4298fefa7 | Apache 2.0 | 26 |
| truststore | 0.10.4 | https://files.pythonhosted.org/packages/19/97/56608b2249fe206a67cd573bc93cd9896e1efb9e98bce9c163bcdc704b88/truststore-0.10.4-py3-none-any.whl | adaeaecf1cbb5f4de3b1959b42d41f6fab57b2b1666adb59e89cb0b53361d981 | MIT | 6 |
| typer | 0.27.2 | https://files.pythonhosted.org/packages/dc/bf/205d0004930ede8f542fb58f601526fccf4ae7626075ca1e6c4de5d3d652/typer-0.27.2-py3-none-any.whl | b3a5fc4342d5fc8fda8fc3010b1cf117e9249aab7fae800c2eff62fd3842d97d | MIT | 29 |
| typing-inspection | 0.4.4 | https://files.pythonhosted.org/packages/67/81/4add07e5172b7ac40d8ed5ff580409a7801a4fe26d529bdd915401dabfbe/typing_inspection-0.4.4-py3-none-any.whl | 65b8397ba37ccbce054456aaccddfc91e6e3083c92824df348d96ca832f3f147 | MIT | 3 |
| typing_extensions | 4.16.0 | https://files.pythonhosted.org/packages/49/d3/b8441a820a491ddfc024b0b0cf0393375b75ea13866d9c66727e54c2fc80/typing_extensions-4.16.0-py3-none-any.whl | 481caa481374e813c1b176ada14e97f1f67a4539ce9cfeb3f350d78d6370c2e8 | PSF-2.0 | 1 |
| tzdata | 2026.3 | https://files.pythonhosted.org/packages/e5/6d/b53b99a9f2766d095985947a5782f1702cabb129a34f7a802d7197af832f/tzdata-2026.3-py2.py3-none-any.whl | dc096730c87af6cab1b171c9d532be840741ff5d459015e7f6947bd7d7e54931 | Apache-2.0 | 627 |
| tzlocal | 5.4.4 | https://files.pythonhosted.org/packages/9e/a4/017a7a6cbe387d961a688ec31364ae60a5c4e22c96ae9921b79a947c855d/tzlocal-5.4.4-py3-none-any.whl | aae09f0126a8a86fa736be266eb4a471380d26a0de3bc14844e7821fee3e2a15 | MIT | 5 |
| uncalled-for | 0.4.0 | https://files.pythonhosted.org/packages/a2/40/97cec87c077eb3291fc7905e6633e08b7ca593c57d30238444bcb6bb3d53/uncalled_for-0.4.0-py3-none-any.whl | 16c4bb3337532e4bd5569adc192285976f3ad5305402256d34c67a12b5c968bd | # Released under MIT License  Copyright (c) 2025 Chris Guidry.  Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated documentation files (the "Software"), to deal in the Software without restriction, including without limitation the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to permit persons to whom the Software is furnished to do so, subject to the following conditions:  The above copyright notice and this permission notice shall be included in all copies or substantial portions of the Software.  THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE. | 9 |
| urllib3 | 2.7.0 | https://files.pythonhosted.org/packages/7f/3e/5db95bcf282c52709639744ca2a8b149baccf648e39c8cc87553df9eae0c/urllib3-2.7.0-py3-none-any.whl | 9fb4c81ebbb1ce9531cce37674bbc6f1360472bc18ca9a553ede278ef7276897 | MIT | 36 |
| uvicorn | 0.52.4 | https://files.pythonhosted.org/packages/f1/79/4a20b54ab0491485ccd8c077db2d39187c7f12b3e15485d38a7be37c81b4/uvicorn-0.52.4-py3-none-any.whl | f86e41a149d7d05a9969337e3946a9c171c06a5d42680896daaba624aeac8da1 | BSD-3-Clause | 50 |
| watchfiles | 1.2.0 | https://files.pythonhosted.org/packages/cf/99/2b04981977fc2608afd60360d928c6aecf6b950292ca221d98f4005f6694/watchfiles-1.2.0-cp311-cp311-win_amd64.whl | dbd6c97045dad81227c8d040173da044c1de08de64a5ea8b555da4aee1d5fa22 | MIT | 6 |
| wcwidth | 0.8.3 | https://files.pythonhosted.org/packages/c4/0e/57f6bb3024a597b2e8ec4aee710ffe62ddc95af2e2bb1ee7a7abdc22c68c/wcwidth-0.8.3-py3-none-any.whl | d5b73dba6158a595ec9370350e7f2637bcac8d6c5e4fde34f30fcffb6103a5e4 | MIT | 30 |
| websockets | 17.1 | https://files.pythonhosted.org/packages/01/a2/cdf3b551f0b9177023afd3a45d3b431a0d4064951008c4321a8b42ac2288/websockets-17.1-cp311-cp311-win_amd64.whl | b1bc819c6db90e8f91a38250a1ab4c058261871aa52d2fe36382eddedf146dee | BSD-3-Clause | 61 |
| wheel | 0.45.1 | https://files.pythonhosted.org/packages/0b/2c/87f3254fd8ffd29e4c02732eee68a83a1d3c346ae39bc6822dcbcb697f2b/wheel-0.45.1-py3-none-any.whl | 708e7481cc80179af0e556bbf0cc00b8444c7321e2700b8d8580231d13017248 | MIT License | 24 |
| yarl | 1.24.5 | https://files.pythonhosted.org/packages/f5/46/d7bd3a8859d47dcfaffd7127af7076032a7da278a9a02e17b5f37bfb6712/yarl-1.24.5-cp311-cp311-win_amd64.whl | f4239bbec5a3577ddb49e4b50aeb32d8e5792098262ae2f63723f916a29b1a25 | Apache-2.0 | 9 |
| zipp | 4.1.0 | https://files.pythonhosted.org/packages/3a/13/547360d81e6d88d58492968ffda9f9542854f11310ee556fef14260cc886/zipp-4.1.0-py3-none-any.whl | 25ad4e16390cd314347dd8f1de67a2ac538ae658ed4ab9db16029c07c188e97f | MIT | 7 |
| zstandard | 0.25.0 | https://files.pythonhosted.org/packages/43/a3/c6155f5c1cce691cb80dfd38627046e50af3ee9ddc5d0b45b9b063bfb8c9/zstandard-0.25.0-cp311-cp311-win_amd64.whl | daab68faadb847063d0c56f361a289c4f268706b598afbf9ad113cbe5c38b6b2 | BSD-3-Clause | 4 |

### Other

| file | sourcePath | sha256 |
|---|---|---|
| api-ms-win-core-console-l1-1-0.dll | api-ms-win-core-console-l1-1-0.dll | 88ace577a9c51061cb7d1a36babbbefa48212fadc838ffde98fdfff60de18386 |
| api-ms-win-core-datetime-l1-1-0.dll | api-ms-win-core-datetime-l1-1-0.dll | 1bd81dfd19204b44662510d9054852fb77c9f25c1088d647881c9b976cc16818 |
| api-ms-win-core-debug-l1-1-0.dll | api-ms-win-core-debug-l1-1-0.dll | 591358eb4d1531e9563ee0813e4301c552ce364c912ce684d16576eabf195dc3 |
| api-ms-win-core-errorhandling-l1-1-0.dll | api-ms-win-core-errorhandling-l1-1-0.dll | d56ce7b1cd76108ad6c137326ec694a14c99d48c3d7b0ace8c3ff4d9bcee3ce8 |
| api-ms-win-core-fibers-l1-1-0.dll | api-ms-win-core-fibers-l1-1-0.dll | 91d249d7bc0e38ef6bcb17158b1fdc6dd8888dc086615c9b8b750b87e52a5fb3 |
| api-ms-win-core-fibers-l1-1-1.dll | api-ms-win-core-fibers-l1-1-1.dll | fc9d86cec621383eab636ebc87ddd3f5c19a3cb2a33d97be112c051d0b275429 |
| api-ms-win-core-file-l1-1-0.dll | api-ms-win-core-file-l1-1-0.dll | 1ca895aba4e7435563a6b43e85eba67a0f8c74aa6a6a94d0fc48fa35535e2585 |
| api-ms-win-core-file-l1-2-0.dll | api-ms-win-core-file-l1-2-0.dll | 4cadbc0c39da7c6722206fdcebd670abe5b8d261e7b041dd94f9397a89d1990d |
| api-ms-win-core-file-l2-1-0.dll | api-ms-win-core-file-l2-1-0.dll | 93c624b366ba16c643fc8933070a26f03b073ad0cf7f80173266d67536c61989 |
| api-ms-win-core-handle-l1-1-0.dll | api-ms-win-core-handle-l1-1-0.dll | 39095f59c41d76ec81bb2723d646fde4c148e7cc3402f4980d2ade95cb9c84f9 |
| api-ms-win-core-heap-l1-1-0.dll | api-ms-win-core-heap-l1-1-0.dll | 8f105771b236dbcb859de271f0a6822ce1cb79c36988dd42c9e3f6f55c5f7eb9 |
| api-ms-win-core-interlocked-l1-1-0.dll | api-ms-win-core-interlocked-l1-1-0.dll | 53b25e753ca785bf8b695d89dde5818a318890211dc992a89146f16658f0b606 |
| api-ms-win-core-kernel32-legacy-l1-1-1.dll | api-ms-win-core-kernel32-legacy-l1-1-1.dll | a9b13a1cd1b8c19b0c6b4afcd5bb0dd29c0e2288231ac9e6db8510094ce68ba6 |
| api-ms-win-core-libraryloader-l1-1-0.dll | api-ms-win-core-libraryloader-l1-1-0.dll | 7f39ba298b41e4963047341288cab36b6a241835ee11ba4ad70f44dacd40906c |
| api-ms-win-core-localization-l1-2-0.dll | api-ms-win-core-localization-l1-2-0.dll | 6ee44dd0d8510dc024c9f7c79b1b9fa88c987b26b6beb6653ddd11751c34e5dc |
| api-ms-win-core-memory-l1-1-0.dll | api-ms-win-core-memory-l1-1-0.dll | 0512a35316ec9180437f86696a84c5c06a7e4e82e050055a656e5bf9fca206f9 |
| api-ms-win-core-namedpipe-l1-1-0.dll | api-ms-win-core-namedpipe-l1-1-0.dll | c05f1fffe3b5a2738ea54ce9485cca026fb9635f982626fba1e1dcc531897273 |
| api-ms-win-core-processenvironment-l1-1-0.dll | api-ms-win-core-processenvironment-l1-1-0.dll | c4eca98c3c67b6395d5b005b00ac1eb0318b86b23aa71035a44c2b1602befba9 |
| api-ms-win-core-processthreads-l1-1-0.dll | api-ms-win-core-processthreads-l1-1-0.dll | 5ccb89e93d67bc3288d4e84649c5346e66e15e3d7cd65d989daf3f4cb584be9a |
| api-ms-win-core-processthreads-l1-1-1.dll | api-ms-win-core-processthreads-l1-1-1.dll | 4ad565a8ba3ef0ea8ab87221ad11f83ee0bc844ce236607958406663b407333e |
| api-ms-win-core-profile-l1-1-0.dll | api-ms-win-core-profile-l1-1-0.dll | 7809160932f44e59b021699f5bc68799eb7293ee1fa926d6fcca3c3445302e61 |
| api-ms-win-core-rtlsupport-l1-1-0.dll | api-ms-win-core-rtlsupport-l1-1-0.dll | 9dc1e91e71c7c054854bd1487cb4e6946d82c9f463430f1c4e8d1471005172b1 |
| api-ms-win-core-string-l1-1-0.dll | api-ms-win-core-string-l1-1-0.dll | 60fc31d2a0c634412f529dba76af3b9bf991352877c6dae528186d3935704cfd |
| api-ms-win-core-synch-l1-1-0.dll | api-ms-win-core-synch-l1-1-0.dll | 3a72b4f29f39a265d32ad12f0ce15dbf60129c840e10d84d427829ede45e78ad |
| api-ms-win-core-synch-l1-2-0.dll | api-ms-win-core-synch-l1-2-0.dll | efc1e4460984a73cf47a3def033af1c8f3b1dbc1a56cd27781d3aacf3e3330cb |
| api-ms-win-core-sysinfo-l1-1-0.dll | api-ms-win-core-sysinfo-l1-1-0.dll | b203d862ddef1dd62bf623fc866c7f7a9c317c1c2ae30d1f52cb41f955b5698e |
| api-ms-win-core-sysinfo-l1-2-0.dll | api-ms-win-core-sysinfo-l1-2-0.dll | 2703635d835396afd0f138d7c73751afe7e33a24f4225d08c1690b0a371932c0 |
| api-ms-win-core-timezone-l1-1-0.dll | api-ms-win-core-timezone-l1-1-0.dll | 33f4fddc181066fce06b2227bded813f95e94ed1f3d785e982c6b6b56c510c57 |
| api-ms-win-core-util-l1-1-0.dll | api-ms-win-core-util-l1-1-0.dll | 6eda016742a6171205a387a14b3c0b331841567740376f56768f8c151724207d |
| api-ms-win-crt-conio-l1-1-0.dll | api-ms-win-crt-conio-l1-1-0.dll | b762061b688aae679afe788904d2c9970f74a7dac98f3b42463d08f25e483d3f |
| api-ms-win-crt-convert-l1-1-0.dll | api-ms-win-crt-convert-l1-1-0.dll | ebb2ae5535a64f65daeab8235585114fc9dd2cf1a49f5852d446250b998b6ae4 |
| api-ms-win-crt-environment-l1-1-0.dll | api-ms-win-crt-environment-l1-1-0.dll | 17d63275d00bdd8670422b95bd264c532998e0a1b041079e54fce4b6b7a55819 |
| api-ms-win-crt-filesystem-l1-1-0.dll | api-ms-win-crt-filesystem-l1-1-0.dll | 9a9e2a65a281644e368d0f272b95ba5f6b445d1c35910d06056c5ebeb77402db |
| api-ms-win-crt-heap-l1-1-0.dll | api-ms-win-crt-heap-l1-1-0.dll | bab9ac3ec83e380ae51e4295ef3bf2c738627812d3a49d1e713661abbc8dc57a |
| api-ms-win-crt-locale-l1-1-0.dll | api-ms-win-crt-locale-l1-1-0.dll | bd14c67ea28e21d6257ad780a37122c9b5773f69e693f5db6bffaee4d839526e |
| api-ms-win-crt-math-l1-1-0.dll | api-ms-win-crt-math-l1-1-0.dll | 606d66d82db562ea7979179d06486a0f94d079941d26b80a1e2c49d29959df6f |
| api-ms-win-crt-private-l1-1-0.dll | api-ms-win-crt-private-l1-1-0.dll | 1bc82bed6143d2bf1b6b08a7809f4a5e29317d6fddd338a7da3c0223522e4bbf |
| api-ms-win-crt-process-l1-1-0.dll | api-ms-win-crt-process-l1-1-0.dll | f6156b1020380ec4f0e48577ebedaaef5fb1ab1f337d8b4e72e6a33a7567a9cc |
| api-ms-win-crt-runtime-l1-1-0.dll | api-ms-win-crt-runtime-l1-1-0.dll | c5902934d026d7e15fbe9917d474f3322846a41a25e66f4b2b1f758801879f4b |
| api-ms-win-crt-stdio-l1-1-0.dll | api-ms-win-crt-stdio-l1-1-0.dll | a9c5a153d8c0286f9b41a2b1c65854ad9e6471b8755b7de87bae4470e60bcab6 |
| api-ms-win-crt-string-l1-1-0.dll | api-ms-win-crt-string-l1-1-0.dll | 25b8f83a7767211b11132775a0e27a45aa4ec8ab4e6572599f9c172ae3606b40 |
| api-ms-win-crt-time-l1-1-0.dll | api-ms-win-crt-time-l1-1-0.dll | 7c7f6393f06de11750adb09cc5698ae55cd9fb27b2e51e207286feb1b5b2b156 |
| api-ms-win-crt-utility-l1-1-0.dll | api-ms-win-crt-utility-l1-1-0.dll | d8ba5f17b9ffcbf3aeaf3fa1da226832d2fa90f81acce0cd669464e76ce434ac |
| msvcp140.dll | msvcp140.dll | a4c2229bdc2a2a630acdc095b4d86008e5c3e3bc7773174354f3da4f5beb9cde |
| ucrtbase.dll | ucrtbase.dll | 2e5fb14b7bf8540278f3614a12f0226e56a7cc9e64b81cbd976c6fcf2f71cbfb |
| _asyncio.pyd | DLLs\_asyncio.pyd | 746bc8fa88282afe19dc60e426cc0a75bea3bd137cca06a0b57a30bd31459403 |
| _bz2.pyd | DLLs\_bz2.pyd | 00b8ca9a338d2b47285c9e56d6d893db2a999b47216756f18439997fb80a56e3 |
| _ctypes.pyd | DLLs\_ctypes.pyd | c148292328f0aab7863af82f54f613961e7cb95b7215f7a81cafaf45bd4c42b7 |
| _decimal.pyd | DLLs\_decimal.pyd | 980a63f2b39cf16910f44384398e25f24482346a482addb00de42555b17d4278 |
| _elementtree.pyd | DLLs\_elementtree.pyd | 02e30b6a2bee5be5336e40a9c89575603051bde86f9c9cdc78b7fa7d9b7bd1f0 |
| _hashlib.pyd | DLLs\_hashlib.pyd | 87dd0c858620287454fd6d31d52b6a48eddbb2a08e09e8b2d9fdb0b92200d766 |
| _lzma.pyd | DLLs\_lzma.pyd | f5e01b516c2c23035f7703e23569dec26c5616c05a929b2580ae474a5c6722c5 |
| _multiprocessing.pyd | DLLs\_multiprocessing.pyd | 975c1947798e3c39898c86675ca1eb68249f77361f41f172f9800275227213b9 |
| _overlapped.pyd | DLLs\_overlapped.pyd | ca106e4dfdeafeabf9e98956d3d8d0cb73e109f1a96f1a7e35bc47dbd7c7e164 |
| _queue.pyd | DLLs\_queue.pyd | 3f8e7e6aa13b417acc78b63434fb1144e6319a010a9fc376c54d6e69b638fe4c |
| _socket.pyd | DLLs\_socket.pyd | a19e3c7c03ef1b5625790b1c9c42594909311ab6df540fbf43c6aa93300ab166 |
| _sqlite3.pyd | DLLs\_sqlite3.pyd | ff6a2a2f38b21b7784f97d604c99961d8c07ef455f7908110a4e893835d42b76 |
| _ssl.pyd | DLLs\_ssl.pyd | ba5388d6a6557d431e086734a3323621dc447f63ba299b0a815e5837cf869678 |
| _testcapi.pyd | DLLs\_testcapi.pyd | 38a693ada9c95d17ed5094aa7d0ced9f648efab3a1bf4ec749688b16a656670c |
| _testinternalcapi.pyd | DLLs\_testinternalcapi.pyd | 6898ea4173c038d65e6c98f3aec28f404173c05c554bb81b3c7aa265785528c4 |
| _tkinter.pyd | DLLs\_tkinter.pyd | 6f7bdc2f60a1795b58ec7015ec262d6b234aa8d0f022185de0f52bac4adab449 |
| _uuid.pyd | DLLs\_uuid.pyd | e6aa7f1637e211251c9d6f467203b2b6d85e5bc2d901699f2a55af637fa89250 |
| _zoneinfo.pyd | DLLs\_zoneinfo.pyd | 7e7b4157e401f8281fd85b68f2e21c828bf739c91416b2824dd22cb385eef819 |
| libcrypto-3.dll | DLLs\libcrypto-3.dll | 05fe080eab7fc535c51e10c1bd76a2f3e6217f9c91a25034774588881c3f99de |
| libffi-8.dll | DLLs\libffi-8.dll | eff52743773eb550fcc6ce3efc37c85724502233b6b002a35496d828bd7b280a |
| libssl-3.dll | DLLs\libssl-3.dll | 2e9fbcd8f7fdc13a5179533239811456554f2b3aa2fb10e1b17be0df81c79006 |
| pyexpat.pyd | DLLs\pyexpat.pyd | c7c7564f7f874fb660a46384980a2cf28bc3e245ca83628a197ccf861eab5560 |
| select.pyd | DLLs\select.pyd | bae0974390945520eb99ab32486c6a964691f8f4a028ac408d98fa8fb0db7d90 |
| sqlite3.dll | DLLs\sqlite3.dll | 314bba62f4a1628b986afc94c09dc29cdaf08210eae469440fbf46bcdb86d3fd |
| tcl86t.dll | DLLs\tcl86t.dll | 4e699ff2d6d147d0586c8c77be5a18f20ca0758f432d7b0f489223f2fa4dd221 |
| tk86t.dll | DLLs\tk86t.dll | b6af038120f2b8644c7ce1e11917f410009848287622135d7e386f90d28a831c |
| unicodedata.pyd | DLLs\unicodedata.pyd | 37c68617fa02a2cadced17ef724e2d450ef12a8a37215da789a4679fde1c5c02 |
| python3.dll | python3.dll | db84bc052cfb121fe4db36242ba5f1d2c031b600ef5d8d752cf25b7c02b6bac6 |
| python311.dll | python311.dll | 0817a2a657a24c0d5fbb60df56960f42fc66b3039d522ec952dab83e2d869364 |
| vcruntime140.dll | vcruntime140.dll | 4d292623516f65c80482081e62d5dadb759dc16e851de5db24c3cbb57b87db83 |
| vcruntime140_1.dll | vcruntime140_1.dll | a113f192195f245f17389e6ecbed8005990bcb2476ddad33f7c4c6c86327afe5 |
| msvcp140_1.dll | msvcp140_1.dll | 456aebccb449fcba35f1109c259ba0aa10923e660f4de812a490d35f37f54fc9 |
| rubik.exe | rubik.exe | e97cb1ff585ef0edea2a9b27d8e9a76cfc638b7ea049217f3c189e2c76fc6890 |
