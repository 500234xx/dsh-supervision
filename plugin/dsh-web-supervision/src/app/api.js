// 督办服务 HTTP 客户端（封装 @dsh-web/ui platformFetch，自动探测全栈一体包托管反代与 compose 叠加双前缀）
import { platformFetch, warmSession } from '@dsh-web/ui';

export const OVERLAY_SUP_BASE = '/services/supervision';
export const MANAGED_SUP_BASE = '/services/platform/apps/supervision';
export let SUP_BASE = OVERLAY_SUP_BASE;

let _resolved = false;
let _probeInflight = null;

export async function resolveSupBase(force = false) {
    if (_resolved && !force) return SUP_BASE;
    if (_probeInflight && !force) return _probeInflight;
    _probeInflight = (async () => {
        try {
            await warmSession('/services/platform', force);
            const rOverlay = await fetch(`${OVERLAY_SUP_BASE}/healthz`, {
                credentials: 'include',
                cache: 'no-store',
            }).catch(() => null);
            if (rOverlay && rOverlay.ok) {
                const body = await rOverlay.json().catch(() => null);
                if (body && body.ok === true) {
                    SUP_BASE = OVERLAY_SUP_BASE;
                    _resolved = true;
                    return SUP_BASE;
                }
            }
            const rManaged = await fetch(`${MANAGED_SUP_BASE}/healthz`, {
                credentials: 'include',
                cache: 'no-store',
            }).catch(() => null);
            if (rManaged && rManaged.ok) {
                const body = await rManaged.json().catch(() => null);
                if (body && body.ok === true) {
                    SUP_BASE = MANAGED_SUP_BASE;
                    _resolved = true;
                    return SUP_BASE;
                }
            }
            return SUP_BASE;
        } finally {
            _probeInflight = null;
        }
    })();
    return _probeInflight;
}

export async function warmSupSession(force = false) {
    await resolveSupBase(force);
    return true;
}

export async function supApi(path, options = {}) {
    const base = await resolveSupBase();
    const fullPath = path.startsWith('/api/') ? path : `/api/supervision${path}`;
    const method = String(options.method || 'GET').toUpperCase();
    const merged = method === 'GET' ? { cache: 'no-store', ...options } : options;
    return platformFetch(base, fullPath, merged);
}

export async function rootApi(path, options = {}) {
    const base = await resolveSupBase();
    const fullPath = path.startsWith('/api/') ? path : `/api${path}`;
    const method = String(options.method || 'GET').toUpperCase();
    const merged = method === 'GET' ? { cache: 'no-store', ...options } : options;
    return platformFetch(base, fullPath, merged);
}

export function buildSupDownloadUrl(path) {
    const fullPath = path.startsWith('/api/') ? path : `/api/supervision${path}`;
    return `${SUP_BASE}${fullPath}`;
}

export function buildRootDownloadUrl(path) {
    const fullPath = path.startsWith('/api/') ? path : `/api${path}`;
    return `${SUP_BASE}${fullPath}`;
}
