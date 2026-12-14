# Platform Packaging & Integration Specification

## Purpose

定义「重点工作督办」作为独立业务应用与平台底座的双模装载契约、开放能力网关单一档位寻址、前端双前缀探活禁写重放、青衡 2.0 组件同源同步与离线纯度红线。

## Requirements

### Requirement: Dual-Mode Packaging and Single Latest Tarball Invariant
The repository SHALL support Mode A All-in-One packaging (`python3 tools/pack_all_in_one.py` declaring `dsh.kind="plugin"`, `dsh.appKind="business-app"`, `dsh.backend`, and `requiresHostBoot: true`, passing base 7-item offline preflight) and Mode B `compose.yml` overlay; `tools/toolbox/` MUST contain strictly ONE `.tgz` matching `package.json` version and `CHANGELOG.md`.

#### Scenario: Version is bumped for a new release
- **WHEN** `plugin/dsh-web-supervision/package.json` version increments and `python3 tools/pack_all_in_one.py` runs
- **THEN** obsolete `.tgz` files are removed from `tools/toolbox/`, the single new `.tgz` includes `package/package.json`, `package/lib/client.js`, and `package/service/{Dockerfile,start.sh,app/main.py}`, and `tools/repo-check.py` `R5` passes

### Requirement: Open Capability Gateway Addressing and Zero Base Coupling
LLM inference SHALL resolve `DSH_LLM_BASE_URL` / `DSH_LLM_GATEWAY_URL` → `${DSH_OPEN_API_URL}/llm/v1` using `DSH_LLM_API_KEY` → `DSH_SERVICE_TOKEN` against a single configured model tier without hardcoded `"dsh-default"` fallback; backend code MUST NOT query base platform tables directly, call `/hub/api-ext/*`, or write supervision events into base `action_log`.

#### Scenario: Managed container runs with only DSH_OPEN_API_URL and DSH_SERVICE_TOKEN
- **WHEN** the container starts in Mode A with only `DSH_OPEN_API_URL` and `DSH_SERVICE_TOKEN` injected by the base platform
- **THEN** LLM calls, `/doc/extract`, `/doc/convert`, `/vision/ocr`, and `/collab/*` resolve cleanly through `${DSH_OPEN_API_URL}` using `Bearer ${DSH_SERVICE_TOKEN}`

### Requirement: Dual-Gateway Probing and No Write Replay on Structured Errors
Frontend `api.js` SHALL probe `/services/supervision` and `/services/platform/apps/supervision` via `/api/whoami?probe=1` with fallback on unmounted `404`, `502`/`503`/`504`, or portal HTML, and MUST stop cross-gateway replay immediately on structured non-HTML JSON errors (except unmounted `404`) or write-request JSON responses; `host.js` SHALL use `Symbol.for('dsh.hostHubToken')` with 60s caching.

#### Scenario: Primary gateway returns a structured 400 or 403 JSON error on a POST request
- **WHEN** a browser submits a `POST` request and the active gateway prefix returns a non-HTML JSON error response
- **THEN** `api.js` does NOT replay the write against the secondary prefix and immediately surfaces the real backend JSON error message

### Requirement: Qingheng 2.0 UI Kit Sync and Offline Purity
Frontend builds SHALL compile directly against sibling base `@dsh-web/ui` (verified by `ui-kit-sync`), pass `tools/ui-lint.mjs` (zero raw colors, zero Emoji, zero spec section numbers, zero raw native file/checkbox/number/confirm controls, amber-orange alerts), contain zero public `http(s)://` URLs (`P-CHECK-5`), and declare zero forbidden client inject modules (`P-CHECK-2`).

#### Scenario: Base @dsh-web/ui style version increments
- **WHEN** `QINGHENG_STYLE_VERSION` in `../dsh-web-intranet/deploy/instance/ui-kit/src/utils.js` differs from bundled `plugin/dsh-web-supervision/lib/client.js`
- **THEN** `python3 tools/verify.py fast --strict` fails on `ui-kit-sync` until the frontend bundle is rebuilt
