// 智慧督办 2.0 接口通信、平台会话静默预热与文件 Base64 编码助手
import { API, PBASE } from './constants.js';

export function warmPlatformSession() {
    const m = location.pathname.match(/^\/user\/([^/]+)(?:\/|$)/);
    const expected = m ? decodeURIComponent(m[1]) : '';
    if (!window.__dshPlatformWarm) {
        window.__dshPlatformWarm = fetch('/services/supervision/api/whoami?probe=1', {
            credentials: 'same-origin',
        })
            .then((r) => (r.ok ? r.json() : null))
            .catch(() => null)
            .then((me) => {
                if (me && me.authenticated !== false && me.username && (!expected || me.username === expected)) {
                    return me;
                }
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
                        encodeURIComponent('/services/supervision/api/whoami?probe=1');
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

export function fetchOrg(setDeptNames, setOrgUsers, setOrgDepts) {
    fetch('/services/supervision/api/org', { credentials: 'same-origin' })
        .then((r) => (r.ok ? r.json() : null))
        .then((b) => {
            if (!b) return;
            const depts = b.departments || [];
            setDeptNames(Object.fromEntries(depts.map((d) => [d.id, d.name])));
            if (setOrgDepts) setOrgDepts(depts);
            const s = new Set();
            for (const d of depts) {
                for (const u of d.members || []) s.add(u);
                for (const u of Object.values(d.roles || {})) if (u) s.add(u);
            }
            if (b.principal) s.add(b.principal);
            for (const u of b.inspectors || []) s.add(u);
            if (setOrgUsers) setOrgUsers([...s].sort());
        })
        .catch(() => {});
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
            new Error(body.error || body.detail || `HTTP ${r.status}`),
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
            new Error(body.error || body.detail || `HTTP ${r.status}`),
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

export function fileToAttachmentPayload(file) {
    return new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => {
            const raw = String(reader.result || '');
            const idx = raw.indexOf(',');
            const b64 = idx >= 0 ? raw.slice(idx + 1) : raw;
            resolve({
                filename: file.name,
                content_type: file.type || 'application/octet-stream',
                data_base64: b64,
            });
        };
        reader.onerror = () => reject(new Error(`读取文件失败：${file.name}`));
        reader.readAsDataURL(file);
    });
}
