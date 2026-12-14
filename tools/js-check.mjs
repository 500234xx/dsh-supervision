#!/usr/bin/env node
/**
 * 重点工作督办 JS/JSX 静态语义与 Cordis 宿主挂载硬门禁（js-check.mjs）：
 * 1. Node --check 语法扫描（plugin/dsh-web-supervision 与 tools 下全部 .js / .mjs）
 * 2. Oxlint AST 语义检查（拦截 no-undef 未定义变量/漏 import、TDZ 声明前调用、React Hooks 条件调用、重复键等崩溃隐患）
 * 3. Cordis 4 严格 ctx Proxy 宿主挂载冒烟（真实 import plugin/dsh-web-supervision/host.js 并调用 apply(ctx)，校验 inject 声明完整性）
 */
import { spawnSync } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import vm from 'node:vm';
import { fileURLToPath, pathToFileURL } from 'node:url';

const REPO_ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const OXLINT_CONFIG = path.join(REPO_ROOT, '.oxlintrc.json');
const SCAN_ROOTS = ['plugin/dsh-web-supervision', 'tools'];
const SKIP_DIRS = new Set(['node_modules', '.git', '.venv', 'dist', 'lib', '__pycache__']);

const CORDIS_CORE_KEYS = new Set([
  'then', 'toJSON', 'valueOf', 'toString', Symbol.toStringTag, Symbol.iterator,
  'on', 'once', 'emit', 'serial', 'parallel', 'bail',
  'effect', 'plugin', 'inject', 'dispose', 'scope', 'root', 'state', 'events',
  'logger', 'get', 'set', 'provide', 'mixin', 'intercept', 'filter',
]);

function resolveOxlintBin() {
  const home = os.homedir();
  const candidates = [
    process.env.OXLINT_BIN,
    path.join(home, '.cache', 'dsh-oxlint', 'node_modules', '.bin', 'oxlint'),
    path.join(REPO_ROOT, 'node_modules', '.bin', 'oxlint'),
  ].filter(Boolean);
  for (const cand of candidates) {
    if (fs.existsSync(cand)) return cand;
  }
  const whichRes = spawnSync(process.platform === 'win32' ? 'where' : 'which', ['oxlint'], { encoding: 'utf8' });
  if (whichRes.status === 0 && whichRes.stdout.trim()) {
    return whichRes.stdout.trim().split(/\r?\n/)[0];
  }
  return null;
}

function collectNodeSyntaxFiles(targetDir, out = []) {
  if (!fs.existsSync(targetDir)) return out;
  const st = fs.statSync(targetDir);
  if (st.isFile()) {
    const ext = path.extname(targetDir);
    if (ext === '.js' || ext === '.mjs') out.push(targetDir);
    return out;
  }
  for (const ent of fs.readdirSync(targetDir, { withFileTypes: true })) {
    if (SKIP_DIRS.has(ent.name)) continue;
    collectNodeSyntaxFiles(path.join(targetDir, ent.name), out);
  }
  return out;
}

function parseInjectedServices(mod) {
  const raw = mod.inject ?? mod.default?.inject;
  const out = new Set();
  if (Array.isArray(raw)) {
    for (const item of raw) if (typeof item === 'string') out.add(item);
  } else if (raw && typeof raw === 'object') {
    if (Array.isArray(raw.required)) for (const k of raw.required) out.add(k);
    if (Array.isArray(raw.optional)) for (const k of raw.optional) out.add(k);
    for (const k of Object.keys(raw)) if (k !== 'required' && k !== 'optional') out.add(k);
  }
  return out;
}

function makeServiceStub() {
  const noop = () => () => {};
  return new Proxy(noop, {
    get(_t, prop) {
      if (prop === 'then') return undefined;
      if (prop === Symbol.iterator) return function* () {};
      return makeServiceStub();
    },
    apply() {
      return makeServiceStub();
    },
  });
}

async function verifyCordisHost(hostFile) {
  const mod = await import(`${pathToFileURL(hostFile).href}?t=${Date.now()}`);
  const applyFn = mod.apply || mod.default?.apply || (typeof mod.default === 'function' ? mod.default : null);
  if (typeof applyFn !== 'function') {
    throw new Error(`${path.relative(REPO_ROOT, hostFile)}: 缺少 apply(ctx) 导出`);
  }
  const allowed = parseInjectedServices(mod);
  const disposers = [];
  const registeredRoutes = [];
  const connectionStub = {
    fetch: {
      register(spec) {
        if (!spec || typeof spec.path !== 'string' || !Array.isArray(spec.methods) || typeof spec.fetch !== 'function') {
          throw new Error(`${path.relative(REPO_ROOT, hostFile)}: connection.fetch.register 参数结构非法`);
        }
        for (const m of spec.methods) {
          if (String(m).toUpperCase() !== 'GET') {
            throw new Error(
              `${path.relative(REPO_ROOT, hostFile)}: 实例侧代理禁止注册写方法 ${m} (${spec.path})`,
            );
          }
        }
        registeredRoutes.push(spec);
        return () => {};
      },
    },
  };
  const baseCtx = {
    on: () => () => {},
    once: () => () => {},
    emit: () => {},
    effect(fn) {
      const clean = fn();
      if (typeof clean === 'function') disposers.push(clean);
      return () => {};
    },
    inject(deps, cb) {
      const extra = new Set(allowed);
      if (Array.isArray(deps)) for (const d of deps) extra.add(d);
      else if (deps && typeof deps === 'object') for (const d of Object.keys(deps)) extra.add(d);
      cb(createStrictCtx(extra));
      return { dispose: () => {} };
    },
    logger: () => ({ info() {}, warn() {}, error() {}, debug() {} }),
  };
  function createStrictCtx(allowedSet) {
    return new Proxy(baseCtx, {
      get(target, prop, receiver) {
        if (typeof prop === 'symbol' || CORDIS_CORE_KEYS.has(prop) || prop in target) {
          return Reflect.get(target, prop, receiver);
        }
        const name = String(prop);
        if (!allowedSet.has(name)) {
          throw new Error(`${path.relative(REPO_ROOT, hostFile)}: 访问了 ctx.${name} 但未在 export const inject 声明 "${name}"`);
        }
        if (name === 'connection') return connectionStub;
        return makeServiceStub();
      },
    });
  }
  try {
    await applyFn(createStrictCtx(allowed));
    if (registeredRoutes.length === 0) {
      throw new Error(`${path.relative(REPO_ROOT, hostFile)}: apply(ctx) 未注册任何路由`);
    }
  } finally {
    for (const d of disposers) {
      try { d(); } catch {}
    }
  }
}

function verifyClientBundle(clientFile) {
  if (!fs.existsSync(clientFile)) {
    throw new Error(`${path.relative(REPO_ROOT, clientFile)}: 缺少前端编译产物，请运行 python3 tools/pack_all_in_one.py`);
  }
  const code = fs.readFileSync(clientFile, 'utf8');
  let loaded = null;
  const sandbox = {
    window: {
      __ModuleLoader__: {
        load(spec) {
          loaded = spec;
        },
      },
    },
    console,
    setTimeout,
    clearTimeout,
    URL,
    URLSearchParams,
  };
  sandbox.globalThis = sandbox;
  vm.runInNewContext(code, sandbox, { filename: 'lib/client.js', timeout: 5000 });
  if (!loaded || loaded.id !== 'dsh-web-supervision' || typeof loaded.factory !== 'function') {
    throw new Error(`${path.relative(REPO_ROOT, clientFile)}: 未按 __ModuleLoader__.load({ id: "dsh-web-supervision", factory }) 协议注册`);
  }
}

function collectJsxFiles(targetPath, out = []) {
  if (!fs.existsSync(targetPath)) return out;
  const st = fs.statSync(targetPath);
  if (st.isFile()) {
    const ext = path.extname(targetPath);
    if (ext === '.js' || ext === '.jsx' || ext === '.mjs') out.push(targetPath);
    return out;
  }
  for (const ent of fs.readdirSync(targetPath, { withFileTypes: true })) {
    if (SKIP_DIRS.has(ent.name)) continue;
    collectJsxFiles(path.join(targetPath, ent.name), out);
  }
  return out;
}

/**
 * 规避 oxlint 1.51.0 在 .js/.jsx 上默认跳过 no-use-before-define 的上游限制：
 * 在临时目录将目标 .js/.jsx 镜像为 .ts/.tsx 后调用同一 oxlint 专检 TDZ（~30ms），杜绝 useCallback 声明前调用白屏。
 */
function verifyTdzWithOxlint(oxlintBin, baseRoot, targetPaths) {
  const files = [];
  for (const p of targetPaths) collectJsxFiles(p, files);
  if (files.length === 0) return;
  const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), 'dsh-sup-tdz-'));
  try {
    const tdzCfg = {
      plugins: ['react', 'typescript'],
      categories: { correctness: 'off' },
      rules: {
        'no-use-before-define': ['error', { functions: false, classes: true, variables: true }],
      },
    };
    fs.writeFileSync(path.join(tmpDir, '.oxlintrc.json'), JSON.stringify(tdzCfg), 'utf8');
    const relMap = new Map();
    for (const f of files) {
      const rel = path.relative(baseRoot, f);
      const ext = path.extname(f);
      const shadowRel = rel.slice(0, -ext.length) + (ext === '.jsx' ? '.tsx' : '.ts');
      const dst = path.join(tmpDir, shadowRel);
      fs.mkdirSync(path.dirname(dst), { recursive: true });
      fs.copyFileSync(f, dst);
      relMap.set(shadowRel, rel);
    }
    const res = spawnSync(oxlintBin, ['-c', '.oxlintrc.json', '.'], { cwd: tmpDir, encoding: 'utf8' });
    if (res.status !== 0) {
      let msg = `${res.stdout}\n${res.stderr}`;
      for (const [shadowRel, origRel] of relMap.entries()) {
        msg = msg.replaceAll(shadowRel, origRel);
      }
      console.error(`[js-check] TDZ 声明前引用门禁未通过:\n${msg}`);
      process.exit(1);
    }
  } finally {
    fs.rmSync(tmpDir, { recursive: true, force: true });
  }
}

async function main() {
  const args = process.argv.slice(2);
  const strict = args.includes('--strict');
  const targetIdx = args.indexOf('--target');
  const hostIdx = args.indexOf('--host');
  const customTarget = targetIdx !== -1 && args[targetIdx + 1] ? path.resolve(args[targetIdx + 1]) : null;
  const customHost = hostIdx !== -1 && args[hostIdx + 1] ? path.resolve(args[hostIdx + 1]) : null;

  if (customHost) {
    await verifyCordisHost(customHost);
    console.log(`[js-check] PASSED (Cordis host verified: ${path.basename(customHost)})`);
    return;
  }

  const scanAbsPaths = customTarget ? [customTarget] : SCAN_ROOTS.map((r) => path.join(REPO_ROOT, r));
  const scanBaseRoot = customTarget
    ? (fs.statSync(customTarget).isFile() ? path.dirname(customTarget) : customTarget)
    : REPO_ROOT;

  const syntaxFiles = [];
  for (const p of scanAbsPaths) collectNodeSyntaxFiles(p, syntaxFiles);
  for (const file of syntaxFiles) {
    const chk = spawnSync(process.execPath, ['--check', file], { encoding: 'utf8' });
    if (chk.status !== 0) {
      console.error(`[js-check] Node 语法错误 (${path.relative(scanBaseRoot, file)}):\n${chk.stderr}`);
      process.exit(1);
    }
  }

  const oxlintBin = resolveOxlintBin();
  let oxNote = 'oxlint skipped (non-strict)';
  if (!oxlintBin) {
    if (strict) {
      console.error('[js-check] 未找到 oxlint（请执行 npm install --prefix ~/.cache/dsh-oxlint --no-save oxlint@1.51.0）');
      process.exit(1);
    }
  } else {
    const oxTargets = customTarget
      ? [path.relative(scanBaseRoot, customTarget) || '.']
      : SCAN_ROOTS;
    const oxRes = spawnSync(oxlintBin, ['-c', OXLINT_CONFIG, ...oxTargets], {
      cwd: scanBaseRoot,
      encoding: 'utf8',
    });
    if (oxRes.status !== 0) {
      console.error(`[js-check] JS/JSX 语义门禁未通过:\n${oxRes.stdout}\n${oxRes.stderr}`);
      process.exit(1);
    }
    verifyTdzWithOxlint(oxlintBin, scanBaseRoot, scanAbsPaths);
    oxNote = 'oxlint AST + TDZ clean';
  }

  if (customTarget) {
    console.log(`[js-check] PASSED (${oxNote})`);
    return;
  }

  const hostFile = path.join(REPO_ROOT, 'plugin', 'dsh-web-supervision', 'host.js');
  const clientFile = path.join(REPO_ROOT, 'plugin', 'dsh-web-supervision', 'lib', 'client.js');
  await verifyCordisHost(hostFile);
  verifyClientBundle(clientFile);
  console.log(`[js-check] PASSED (${syntaxFiles.length} syntax files, ${oxNote}, Cordis host.js + client.js verified)`);
}

main().catch((err) => {
  console.error(`[js-check] FAILED: ${err?.stack || err?.message || err}`);
  process.exit(1);
});
