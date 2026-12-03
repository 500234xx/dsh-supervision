// 督办业务应用宿主侧（Cordis 插件）：仅保留实例侧侧栏徽标（SideBadge）只读代理与安全审计探针。
// 全屏业务交互经浏览器同源直连 /services/platform/apps/supervision/* 或 /services/supervision/*；实例通道写操作一律 403。
import fs from 'node:fs';

export const name = 'dsh-web-supervision';

const HOST_TOK_SYM = Symbol.for('dsh.hostHubToken');
function readHostHubToken() {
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
        Object.defineProperty(globalThis, HOST_TOK_SYM, {
            value: tok,
            writable: false,
            enumerable: false,
            configurable: false,
        });
    }
    return tok;
}

function serviceUrl() {
    try {
        const urls = JSON.parse(process.env.DSH_SERVICE_URLS || '{}');
        if (urls && urls.supervision) {
            return String(urls.supervision).replace(/\/+$/, '');
        }
    } catch {}
    const platUrl = String(process.env.DSH_PLATFORM_URL || '').trim().replace(/\/+$/, '');
    if (platUrl) {
        return `${platUrl}/apps/supervision`;
    }
    return 'http://supervision:8000';
}

export const inject = ['connection'];

const ROUTES = [
    ['/api/dsh-web-supervision/todos', ['GET'], '/api/supervision/todos'],
    // 审计安全门禁验证点：实例通道发起审批动作必被督办服务以 403 拒绝
    ['/api/dsh-web-supervision/step', ['POST'], '/api/supervision/steps/'],
];

async function proxy(request, platformPath) {
    const base = serviceUrl();
    const token = readHostHubToken();
    const url = new URL(request.url);
    let target = base + platformPath;
    if (platformPath.endsWith('/')) {
        target += encodeURIComponent(url.searchParams.get('id') || '');
    } else {
        target += url.search;
    }
    try {
        const r = await fetch(target, {
            method: request.method,
            headers: {
                authorization: `token ${token}`,
                'content-type': 'application/json',
            },
            body: request.method === 'GET' ? undefined : await request.text(),
        });
        return new Response(await r.text(), {
            status: r.status,
            headers: { 'content-type': 'application/json' },
        });
    } catch (e) {
        return new Response(JSON.stringify({ error: String(e) }), {
            status: 502,
            headers: { 'content-type': 'application/json' },
        });
    }
}

export function apply(ctx) {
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
