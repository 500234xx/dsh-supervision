// 督办场景接口通信与平台会话静默预热
import { API, PBASE } from './constants.js';

export function warmPlatformSession() {
    const m = location.pathname.match(/^\/user\/([^/]+)(?:\/|$)/);
    const expected = m ? decodeURIComponent(m[1]) : '';
    if (!window.__dshPlatformWarm) {
        window.__dshPlatformWarm = fetch(`${PBASE}/api/whoami`, {
            credentials: 'same-origin',
        })
            .then((r) => (r.ok ? r.json() : null))
            .catch(() => null)
            .then((me) => {
                if (me && (!expected || me.username === expected)) return me;
                return new Promise((resolve) => {
                    const f = document.createElement('iframe');
                    f.style.display = 'none';
                    const done = () => {
                        setTimeout(() => {
                            try { f.remove(); } catch {}
                            resolve(null);
                        }, 250);
                    };
                    f.onload = done;
                    f.onerror = done;
                    f.src =
                        `${PBASE}/oauth_login?next=` +
                        encodeURIComponent(`${PBASE}/api/whoami`);
                    document.body.appendChild(f);
                    setTimeout(done, 8000);
                });
            })
            .finally(() => {
                setTimeout(() => {
                    window.__dshPlatformWarm = null;
                }, 15000);
            });
    }
    return window.__dshPlatformWarm;
}

export function fetchOrg(setDeptNames, setOrgUsers) {
    fetch('/services/supervision/api/org', { credentials: 'same-origin' })
        .then((r) => (r.ok ? r.json() : null))
        .then((b) => {
            if (!b) return
            setDeptNames(Object.fromEntries(
                (b.departments || []).map((d) => [d.id, d.name])))
            const s = new Set()
            for (const d of b.departments || []) {
                for (const u of d.members || []) s.add(u)
                for (const u of Object.values(d.roles || {})) if (u) s.add(u)
            }
            if (b.principal) s.add(b.principal)
            for (const u of b.inspectors || []) s.add(u)
            setOrgUsers([...s].sort())
        })
        .catch(() => {})
}

export async function aapi(path, opts) {
    const r = await fetch(`/services/supervision/api${path}`, {
        credentials: 'same-origin',
        headers: { 'content-type': 'application/json' },
        ...opts,
    });
    const body = await r.json().catch(() => ({}));
    if (!r.ok) {
        throw Object.assign(
            new Error(body.error || `HTTP ${r.status}`),
            { status: r.status },
        );
    }
    return body;
}

export async function api(path, opts) {
    const r = await fetch(`${API}${path}`, {
        credentials: 'same-origin',
        headers: { 'content-type': 'application/json' },
        ...opts,
    });
    const body = await r.json().catch(() => ({}));
    if (!r.ok) {
        throw Object.assign(
            new Error(body.error || `HTTP ${r.status}`),
            {
                status: r.status,
                loginUrl: r.status === 401
                    ? body.login_url || '/services/supervision/oauth_login'
                    : body.login_url,
            },
        );
    }
    return body;
}

