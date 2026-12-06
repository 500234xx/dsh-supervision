// 督办业务应用宿主侧（Cordis 插件）：仅保留实例侧侧栏徽标（SideBadge）只读代理。
// 全屏业务交互经浏览器同源直连 /services/platform/apps/supervision/* 或 /services/supervision/*；实例通道写操作一律 403。
import fs from 'node:fs';

export const name = 'dsh-web-supervision';

const HOST_TOK_SYM = Symbol.for('dsh.hostHubToken');
const SUPERVISION_BUSINESS_CODES = new Set([
    'BROWSER_SESSION_REQUIRED',
    'SUPERVISION_SCOPE_DENIED',
    'ORIGIN_FORBIDDEN',
    'ADMIN_FORBIDDEN',
    'INSPECTOR_REQUIRED',
    'forbidden_scope',
]);

let _cachedUpstream = '';
let _cachedUpstreamAt = 0;

function readPositiveIntEnv(key, fallback) {
    const raw = String(process.env[key] || '').trim();
    if (!raw) return fallback;
    const val = Number.parseInt(raw, 10);
    return Number.isFinite(val) && val > 0 ? val : fallback;
}

export function resetUpstreamCache() {
    _cachedUpstream = '';
    _cachedUpstreamAt = 0;
}

export function readHostHubToken() {
    if (typeof globalThis[HOST_TOK_SYM] === 'string' && globalThis[HOST_TOK_SYM]) {
        return globalThis[HOST_TOK_SYM];
    }
    let tok = '';
    const tokFile = process.env.DSH_HOST_HUB_TOKEN_FILE || '/tmp/.dsh-host-hub.tok';
    try {
        if (fs.existsSync(tokFile)) {
            tok = fs.readFileSync(tokFile, 'utf8').trim();
            try { fs.unlinkSync(tokFile); } catch {}
        }
    } catch {}
    if (!tok && process.env.JUPYTERHUB_API_TOKEN) {
        tok = String(process.env.JUPYTERHUB_API_TOKEN).trim();
        delete process.env.JUPYTERHUB_API_TOKEN;
    }
    if (tok) {
        try {
            Object.defineProperty(globalThis, HOST_TOK_SYM, {
                value: tok,
                writable: false,
                enumerable: false,
                configurable: false,
            });
        } catch {}
    }
    return tok;
}

export function candidateServiceUrls() {
    const explicit = String(
        process.env.DSH_SUPERVISION_URL || process.env.DSH_SUPERVISION_SERVICE_URL || '',
    )
        .trim()
        .replace(/\/+$/, '');
    if (explicit) {
        return [explicit];
    }
    const candidates = [];
    const pushUnique = (u) => {
        const clean = String(u || '').trim().replace(/\/+$/, '');
        if (clean && !candidates.includes(clean)) {
            candidates.push(clean);
        }
    };
    try {
        const urls = JSON.parse(process.env.DSH_SERVICE_URLS || '{}');
        if (urls && urls.supervision) {
            pushUnique(urls.supervision);
        }
    } catch {}
    const overlayDefault = String(
        process.env.DSH_SUPERVISION_OVERLAY_URL ?? 'http://supervision:8000',
    )
        .trim()
        .replace(/\/+$/, '');
    if (overlayDefault && overlayDefault.toLowerCase() !== 'off') {
        pushUnique(overlayDefault);
    }
    const platUrl = String(process.env.DSH_PLATFORM_URL || '').trim().replace(/\/+$/, '');
    if (platUrl) {
        pushUnique(`${platUrl}/apps/supervision`);
    }
    return candidates;
}

function looksLikeHtmlBody(bodyText = '', contentType = '') {
    const ct = String(contentType || '').toLowerCase();
    if (ct.includes('text/html') || ct.includes('application/xhtml+xml')) {
        return true;
    }
    const trimmed = String(bodyText || '').trimStart();
    if (!trimmed) return false;
    return /^<(?:!doctype\b|html\b|head\b|body\b|meta\b|title\b|style\b|script\b|div\b|h[1-6]\b|p\b|\?xml\b)/i.test(
        trimmed,
    );
}

function isSupervisionBusinessResponse(status, bodyText, contentType = '') {
    if (looksLikeHtmlBody(bodyText, contentType)) return false;
    if (status >= 200 && status < 300) return true;
    if ((status === 400 || status === 403 || status === 409) && typeof bodyText === 'string' && bodyText.trim()) {
        try {
            const parsed = JSON.parse(bodyText);
            if (parsed && typeof parsed === 'object') {
                const code = String(parsed.code || parsed.error_code || '');
                if (code && SUPERVISION_BUSINESS_CODES.has(code)) {
                    return true;
                }
            }
        } catch {}
    }
    return false;
}

function shouldFallbackStatus(status, bodyText, contentType = '') {
    if (looksLikeHtmlBody(bodyText, contentType)) {
        return true;
    }
    if (status === 401 || status === 404 || status === 502 || status === 503 || status === 504) {
        return true;
    }
    if (status === 403 && !isSupervisionBusinessResponse(status, bodyText, contentType)) {
        return true;
    }
    return false;
}

function ensureSafeJsonBody(status, bodyText, contentType = '') {
    if (!looksLikeHtmlBody(bodyText, contentType) && typeof bodyText === 'string' && bodyText.trim()) {
        try {
            JSON.parse(bodyText);
            return bodyText;
        } catch {}
    }
    const msg =
        status === 401
            ? '督办服务身份凭证未就绪或已过期'
            : status === 403
              ? '当前账号暂无督办服务访问权限'
              : status === 404
                ? '督办服务路由暂未就绪'
                : `督办服务暂时不可用（HTTP ${status || 502}）`;
    return JSON.stringify({ error: msg, status: status || 502 });
}

export const inject = ['connection'];

export const ROUTES = [
    ['/api/dsh-web-supervision/todos', ['GET'], '/api/supervision/todos'],
];

export async function proxy(request, platformPath) {
    const candidates = candidateServiceUrls();
    const ttlMs = readPositiveIntEnv('DSH_SUPERVISION_CACHE_TTL_MS', 60_000);
    const timeoutMs = readPositiveIntEnv('DSH_SUPERVISION_TIMEOUT_MS', 8_000);
    const now = Date.now();
    const hasFreshCache =
        _cachedUpstream &&
        now - _cachedUpstreamAt < ttlMs &&
        candidates.includes(_cachedUpstream);
    const ordered = hasFreshCache
        ? [_cachedUpstream, ...candidates.filter((c) => c !== _cachedUpstream)]
        : candidates;

    const token = readHostHubToken();
    const url = new URL(request.url);
    const suffix = platformPath + url.search;
    const isGet = request.method === 'GET';
    const bodyPayload = isGet ? undefined : await request.text();
    const headers = { accept: 'application/json' };
    if (token) {
        headers.authorization = `token ${token}`;
    }
    if (!isGet) {
        headers['content-type'] = 'application/json';
    }

    let firstFallbackResp = null;
    let lastErr = null;

    for (const base of ordered) {
        try {
            const r = await fetch(base + suffix, {
                method: request.method,
                headers,
                body: bodyPayload,
                signal: AbortSignal.timeout(timeoutMs),
            });
            const contentType = r.headers?.get?.('content-type') || '';
            const text = await r.text();
            if (!shouldFallbackStatus(r.status, text, contentType)) {
                if (isSupervisionBusinessResponse(r.status, text, contentType)) {
                    _cachedUpstream = base;
                    _cachedUpstreamAt = Date.now();
                }
                return new Response(ensureSafeJsonBody(r.status, text, contentType), {
                    status: r.status,
                    headers: { 'content-type': 'application/json' },
                });
            }
            if (_cachedUpstream === base) {
                resetUpstreamCache();
            }
            if (!firstFallbackResp) {
                firstFallbackResp = { status: r.status, text, contentType };
            }
        } catch (e) {
            if (_cachedUpstream === base) {
                resetUpstreamCache();
            }
            lastErr = e;
        }
    }

    if (firstFallbackResp) {
        return new Response(
            ensureSafeJsonBody(
                firstFallbackResp.status,
                firstFallbackResp.text,
                firstFallbackResp.contentType,
            ),
            {
                status: firstFallbackResp.status,
                headers: { 'content-type': 'application/json' },
            },
        );
    }
    return new Response(JSON.stringify({ error: String(lastErr || 'upstream unreachable') }), {
        status: 502,
        headers: { 'content-type': 'application/json' },
    });
}

export function apply(ctx) {
    readHostHubToken();
    for (const [path, methods, target] of ROUTES) {
        ctx.effect(
            () =>
                ctx.connection.fetch.register({
                    path,
                    methods,
                    requestBody: 'buffered',
                    fetch: (request) => proxy(request, target),
                }),
            `${name}: ${methods.join('+')} ${path}`,
        );
    }
}
