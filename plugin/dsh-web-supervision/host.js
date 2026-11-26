// 督办业务应用宿主侧（Cordis 插件）：提供实例侧侧栏徽标（SideBadge）所需的只读代理路由。
// 所有全屏业务交互（1.1 交办抽取 → 1.2 承接审批 → 2.1 周期填报 → 2.2/2.3 动态管控 → 驾驶舱 → 周月报）
// 均经浏览器会话直连 /services/supervision/*；实例通道持 JUPYTERHUB_API_TOKEN 仅允许只读查询，写接口一律 403。
export const name = 'dsh-web-supervision';

function serviceUrl() {
    try {
        return (JSON.parse(process.env.DSH_SERVICE_URLS || '{}')
            .supervision) || 'http://supervision:8000';
    } catch {
        return 'http://supervision:8000';
    }
}

export const inject = ['connection'];

const ROUTES = [
    ['/api/dsh-web-supervision/categories', ['GET'], '/api/supervision/categories'],
    ['/api/dsh-web-supervision/dict', ['GET'], '/api/supervision/dict'],
    ['/api/dsh-web-supervision/me', ['GET'], '/api/supervision/me'],
    ['/api/dsh-web-supervision/depts', ['GET'], '/api/supervision/depts'],
    ['/api/dsh-web-supervision/org', ['GET'], '/api/org'],
    ['/api/dsh-web-supervision/directory', ['GET'], '/api/directory'],
    ['/api/dsh-web-supervision/tasks', ['GET'], '/api/supervision/tasks'],
    ['/api/dsh-web-supervision/task', ['GET'], '/api/supervision/tasks/'],
    ['/api/dsh-web-supervision/todos', ['GET'], '/api/supervision/todos'],
    ['/api/dsh-web-supervision/stats', ['GET'], '/api/supervision/stats'],
    ['/api/dsh-web-supervision/reports', ['GET'], '/api/supervision/reports'],
    ['/api/dsh-web-supervision/report', ['GET'], '/api/supervision/reports/'],
    // 审计安全门禁验证点：实例通道发起审批动作必被督办服务以 403 拒绝
    ['/api/dsh-web-supervision/step', ['POST'], '/api/supervision/steps/'],
];

async function proxy(request, platformPath) {
    const base = serviceUrl();
    const token = process.env.JUPYTERHUB_API_TOKEN || '';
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
