// 督办服务 HTTP 客户端（双模同源网关自动探测回退 + 非 JSON/HTML 门户响应净化，零硬编码主机端口）
import { getInspectContext, warmSession } from '@dsh-web/ui';

export const OVERLAY_SUP_BASE = '/services/supervision';
export const MANAGED_SUP_BASE = '/services/platform/apps/supervision';
export const SUP_BASE_CANDIDATES = [MANAGED_SUP_BASE, OVERLAY_SUP_BASE];
export let SUP_BASE = MANAGED_SUP_BASE;

const SUPERVISION_BUSINESS_CODES = new Set([
    'BROWSER_SESSION_REQUIRED',
    'SUPERVISION_SCOPE_DENIED',
    'ORIGIN_FORBIDDEN',
    'ADMIN_FORBIDDEN',
    'INSPECTOR_REQUIRED',
    'forbidden_scope',
    'inspect_readonly',
    'conflict',
]);

let _resolved = false;
let _probeInflight = null;

function setActiveSupBase(nextBase) {
    if (nextBase && SUP_BASE_CANDIDATES.includes(nextBase)) {
        SUP_BASE = nextBase;
    }
    return SUP_BASE;
}

export function resetSupBaseCache() {
    SUP_BASE = MANAGED_SUP_BASE;
    _resolved = false;
    _probeInflight = null;
}

export function isHtmlPayload(contentType = '', rawText = '') {
    const ct = String(contentType || '').toLowerCase();
    if (ct.includes('text/html') || ct.includes('application/xhtml+xml')) {
        return true;
    }
    const trimmed = String(rawText || '').trimStart();
    if (!trimmed) return false;
    return /^<(?:!doctype\b|html\b|head\b|body\b|meta\b|title\b|style\b|script\b|div\b|section\b|main\b|h[1-6]\b|p\b|\?xml\b)/i.test(
        trimmed,
    );
}

function containsHtmlSourceFragment(text = '') {
    const s = String(text || '');
    if (!s) return false;
    return (
        isHtmlPayload('', s) ||
        /<!doctype\s+html|<html[\s>]|<\/html>|<head[\s>]|<style[\s>]/i.test(s)
    );
}

function parseJsonObject(rawText) {
    if (typeof rawText !== 'string') return null;
    const trimmed = rawText.trim();
    if (!trimmed || (!trimmed.startsWith('{') && !trimmed.startsWith('['))) {
        return null;
    }
    try {
        const parsed = JSON.parse(trimmed);
        return parsed && typeof parsed === 'object' ? parsed : null;
    } catch {
        return null;
    }
}

function cleanServerMessage(status, rawMsg) {
    const msg = String(rawMsg || '')
        .replace(/[\u0000-\u0008\u000b\u000c\u000e-\u001f]/g, ' ')
        .trim();
    if (!msg) return '';
    if (
        containsHtmlSourceFragment(msg) ||
        /Unexpected token\s*['"`]?<|is not valid JSON/i.test(msg)
    ) {
        return '';
    }
    if (msg.startsWith('业务应用后端暂不可达')) {
        return `督办后端服务暂时不可达或正在启动中（HTTP ${status || 502}），请稍后点击重试，或联系平台管理员检查服务状态。`;
    }
    if (status >= 500) {
        if (
            !/[\u4e00-\u9fa5]/.test(msg) ||
            /Traceback|Errno|httpx\.|sqlalchemy\.|psycopg/i.test(msg)
        ) {
            return '';
        }
    }
    return msg.length > 260 ? `${msg.slice(0, 260)}…` : msg;
}

export function formatSupApiError(
    status,
    { contentType = '', rawText = '', payload = null } = {},
) {
    const obj = payload && typeof payload === 'object' ? payload : parseJsonObject(rawText);
    const rawErr = obj?.error;
    const code = String(
        (typeof rawErr === 'object' && rawErr?.code) ||
            obj?.code ||
            obj?.error_code ||
            '',
    ).trim();
    const detailText = Array.isArray(obj?.detail)
        ? obj.detail
              .map((item) => (typeof item === 'string' ? item : item?.msg || ''))
              .filter(Boolean)
              .join('；')
        : typeof obj?.detail === 'string'
          ? obj.detail
          : '';
    const candidateMsg =
        (typeof rawErr === 'object' ? rawErr?.message : rawErr) ||
        detailText ||
        obj?.message ||
        (!obj && !isHtmlPayload(contentType, rawText) ? rawText : '') ||
        '';
    const cleanMsg = cleanServerMessage(status, candidateMsg);

    if (status === 401) {
        return {
            code: code || 'unauthorized',
            status: 401,
            message: '登录状态已过期或尚未完成统一身份认证，请重新登录后再试。',
        };
    }
    if (status === 403) {
        if (
            code === 'SUPERVISION_SCOPE_DENIED' ||
            code === 'forbidden_scope' ||
            cleanMsg.includes('成员准入名单') ||
            cleanMsg.includes('接入组织')
        ) {
            return {
                code: code || 'forbidden_scope',
                status: 403,
                message:
                    cleanMsg ||
                    '当前账号未在督办成员准入名单内，请联系督办管理员开通权限。',
            };
        }
        return {
            code: code || 'forbidden',
            status: 403,
            message:
                cleanMsg ||
                '当前账号暂无访问权限，或登录会话需要重新认证（HTTP 403）。请刷新重试或联系管理员核实授权。',
        };
    }
    if (status === 404) {
        return {
            code: code || 'not_found',
            status: 404,
            message:
                cleanMsg ||
                '督办服务路由暂未就绪或请求内容不存在（HTTP 404），请点击重试或联系平台管理员检查督办服务挂载状态。',
        };
    }
    if (status === 409) {
        return {
            code: code || 'conflict',
            status: 409,
            message:
                cleanMsg ||
                '数据已被更新或任务状态已变化（HTTP 409），请刷新后再试。',
        };
    }
    if (status === 413) {
        return {
            code: code || 'payload_too_large',
            status: 413,
            message: cleanMsg || '上传文件内容超出限制（HTTP 413），请精简附件后重试。',
        };
    }
    if (status === 400 || status === 422) {
        return {
            code: code || 'invalid',
            status,
            message: cleanMsg || '提交内容未通过校验，请核对必填项后重试。',
        };
    }
    if (status === 502 || status === 503 || status === 504) {
        return {
            code: code || 'upstream_unavailable',
            status,
            message:
                cleanMsg ||
                `督办后端服务暂时不可达或正在重启中（HTTP ${status}），请稍后点击重试。`,
        };
    }
    if (status >= 500) {
        return {
            code: code || 'server_error',
            status,
            message: cleanMsg || `督办服务处理异常（HTTP ${status}），请稍后重试。`,
        };
    }
    return {
        code: code || 'network_error',
        status: status || 0,
        message:
            cleanMsg ||
            `督办服务请求未成功${status ? `（HTTP ${status}）` : ''}，请稍后点击重试。`,
    };
}

export function sanitizeErrorMessage(
    err,
    fallback = '加载督办数据失败，请点击重试',
) {
    if (!err) return fallback;
    const status = typeof err === 'object' ? Number(err?.status || 0) : 0;
    const raw = typeof err === 'string' ? err : String(err?.message ?? '');
    if (!raw.trim()) {
        return status ? formatSupApiError(status).message : fallback;
    }
    if (
        containsHtmlSourceFragment(raw) ||
        /Unexpected token\s*['"`]?<|is not valid JSON/i.test(raw)
    ) {
        return formatSupApiError(status || 502, {
            contentType: 'text/html',
            rawText: raw,
        }).message;
    }
    const cleaned = cleanServerMessage(status, raw);
    return cleaned || (status ? formatSupApiError(status).message : fallback);
}

function buildApiError(status, info = {}) {
    const mapped = formatSupApiError(status, info);
    const err = new Error(mapped.message);
    err.status = mapped.status;
    err.code = mapped.code;
    err.payload = info.payload ?? null;
    return err;
}

function isHubUnmountedGatewayPayload(payload) {
    if (!payload || typeof payload !== 'object') return false;
    const rawErr = payload.error;
    const msg = String(
        (typeof rawErr === 'object' ? rawErr?.message : rawErr) ||
            payload.detail ||
            payload.message ||
            '',
    );
    return (
        msg.includes('暂未挂载') ||
        msg.includes('未注册') ||
        msg.includes('未在能力目录上架') ||
        msg.includes('切换同源应用网关')
    );
}

function isSupervisionBusiness403(payload) {
    if (!payload || typeof payload !== 'object') return false;
    if (isHubUnmountedGatewayPayload(payload)) return false;
    const rawErr = payload.error;
    const code = String(
        (typeof rawErr === 'object' && rawErr?.code) ||
            payload.code ||
            payload.error_code ||
            '',
    );
    if (code && SUPERVISION_BUSINESS_CODES.has(code)) return true;
    const msg = String(
        (typeof rawErr === 'object' ? rawErr?.message : rawErr) ||
            payload.detail ||
            payload.message ||
            '',
    ).trim();
    return Boolean(msg);
}

function isGatewayRouteMiss404(payload) {
    if (!payload || typeof payload !== 'object') return true;
    if (isHubUnmountedGatewayPayload(payload)) return true;
    if (payload.detail === 'Not Found') return true;
    const msg = String(
        (typeof payload.error === 'object'
            ? payload.error?.message
            : payload.error) ||
            payload.detail ||
            payload.message ||
            '',
    );
    return !msg || msg.toLowerCase() === 'not found';
}

export function shouldFallbackGateway(
    status,
    { isHtml = false, payload = null, method = 'GET' } = {},
) {
    if (isHtml) return true;
    const upperMethod = String(method || 'GET').toUpperCase();
    const isWrite = upperMethod !== 'GET' && upperMethod !== 'HEAD';
    const hasJsonObj = Boolean(payload && typeof payload === 'object');

    if (hasJsonObj && isHubUnmountedGatewayPayload(payload)) {
        return true;
    }
    if (status === 404) {
        return isGatewayRouteMiss404(payload);
    }
    if (isWrite && hasJsonObj) {
        return false;
    }
    if (hasJsonObj) {
        if (status === 403) {
            return !isSupervisionBusiness403(payload);
        }
        return false;
    }
    if (status === 401 || status === 403 || status === 502 || status === 503 || status === 504) {
        return true;
    }
    return false;
}

export function scoreFallbackCandidate(entry) {
    if (!entry) return 0;
    if (entry.networkError) return 5;
    const { status, isHtml, payload } = entry;
    const hasJsonObj = Boolean(!isHtml && payload && typeof payload === 'object');
    if (hasJsonObj && isHubUnmountedGatewayPayload(payload)) return 12;
    if (hasJsonObj && status >= 500) return 85;
    if (!isHtml && status === 403 && isSupervisionBusiness403(payload)) return 75;
    if (hasJsonObj && status >= 400 && status !== 404) return 65;
    if (!isHtml && (status === 502 || status === 503 || status === 504)) return 45;
    if (status === 401) return 40;
    if (status === 502 || status === 503 || status === 504) return 25;
    if (status === 403 || status === 404) return 15;
    return 10;
}

function rejectIfInspectWrite(method) {
    const active = Boolean(
        getInspectContext()?.active || globalThis.__dshInspectContext?.active,
    );
    if (active && method !== 'GET' && method !== 'HEAD') {
        const err = new Error(
            '管理员只读巡检模式下禁止执行写操作，已拦截对督办数据的修改',
        );
        err.status = 403;
        err.code = 'inspect_readonly';
        throw err;
    }
}

async function probeCandidateBase(base) {
    try {
        const rWho = await fetch(`${base}/api/whoami?probe=1`, {
            credentials: 'include',
            cache: 'no-store',
            headers: { Accept: 'application/json' },
        });
        const ctWho = rWho.headers?.get?.('content-type') || '';
        const txtWho = await rWho.text().catch(() => '');
        if (!isHtmlPayload(ctWho, txtWho)) {
            const body = parseJsonObject(txtWho);
            if (rWho.ok && body && body.authenticated === true) {
                return { base, state: 'authenticated' };
            }
            if (rWho.status === 401 && body) {
                return { base, state: 'unauth_live' };
            }
            if (rWho.ok && body && 'authenticated' in body) {
                return { base, state: 'reachable_unauth' };
            }
        }
    } catch {
        // ignore probe network error and try healthz or next candidate
    }
    try {
        const rHealth = await fetch(`${base}/healthz`, {
            credentials: 'include',
            cache: 'no-store',
            headers: { Accept: 'application/json' },
        });
        const ctHealth = rHealth.headers?.get?.('content-type') || '';
        const txtHealth = await rHealth.text().catch(() => '');
        if (rHealth.ok && !isHtmlPayload(ctHealth, txtHealth)) {
            const body = parseJsonObject(txtHealth);
            if (body && body.ok === true) {
                return { base, state: 'healthy' };
            }
        }
    } catch {
        // ignore healthz probe failure
    }
    return { base, state: 'unreachable' };
}

export async function resolveSupBase(force = false) {
    if (_resolved && !force) return SUP_BASE;
    if (_probeInflight && !force) return _probeInflight;
    _probeInflight = (async () => {
        try {
            await warmSession('/services/platform', force);
            const ordered = [
                SUP_BASE,
                ...SUP_BASE_CANDIDATES.filter((c) => c !== SUP_BASE),
            ];
            let fallbackLive = '';
            for (const cand of ordered) {
                const res = await probeCandidateBase(cand);
                if (res.state === 'authenticated') {
                    setActiveSupBase(cand);
                    _resolved = true;
                    return SUP_BASE;
                }
                if (
                    !fallbackLive &&
                    (res.state === 'unauth_live' ||
                        res.state === 'reachable_unauth' ||
                        res.state === 'healthy')
                ) {
                    fallbackLive = cand;
                } else if (
                    res.state === 'unauth_live' &&
                    cand === OVERLAY_SUP_BASE
                ) {
                    fallbackLive = cand;
                }
            }
            if (fallbackLive) {
                setActiveSupBase(fallbackLive);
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

function buildOrderedBases(preferred) {
    const start = SUP_BASE_CANDIDATES.includes(preferred) ? preferred : SUP_BASE;
    return [start, ...SUP_BASE_CANDIDATES.filter((c) => c !== start)];
}

async function requestAcrossSupGateways(fullPath, options = {}, { expectBinary = false } = {}) {
    const method = String(options.method || 'GET').toUpperCase();
    rejectIfInspectWrite(method);
    const initialBase = await resolveSupBase();
    rejectIfInspectWrite(method);

    const headers = new Headers(options.headers || {});
    if (!expectBinary && !headers.has('Accept')) {
        headers.set('Accept', 'application/json');
    }
    let body = options.body;
    if (
        body &&
        typeof body === 'object' &&
        !(body instanceof FormData) &&
        !(body instanceof Blob) &&
        !(body instanceof ArrayBuffer) &&
        !ArrayBuffer.isView(body) &&
        !(body instanceof URLSearchParams)
    ) {
        if (!headers.has('Content-Type')) {
            headers.set('Content-Type', 'application/json');
        }
        body = JSON.stringify(body);
    }

    const fetchOpts = {
        credentials: 'include',
        ...(method === 'GET' ? { cache: 'no-store' } : {}),
        ...options,
        method,
        headers,
        body,
    };

    const candidates = buildOrderedBases(initialBase);
    let rewarmed = false;
    let bestFailure = null;

    const recordFailure = (entry) => {
        if (scoreFallbackCandidate(entry) > scoreFallbackCandidate(bestFailure)) {
            bestFailure = entry;
        }
    };

    for (const base of candidates) {
        try {
            let res = await fetch(`${base}${fullPath}`, fetchOpts);
            if (res.status === 401 && !rewarmed) {
                rewarmed = true;
                await warmSession('/services/platform', true);
                res = await fetch(`${base}${fullPath}`, fetchOpts);
            }
            const contentType = res.headers?.get?.('content-type') || '';

            if (expectBinary && res.ok) {
                const ctLow = contentType.toLowerCase();
                if (ctLow.includes('text/html') || ctLow.includes('application/xhtml+xml')) {
                    const htmlTxt = await res.text().catch(() => '');
                    recordFailure({
                        base,
                        status: 502,
                        contentType,
                        rawText: htmlTxt,
                        payload: null,
                        isHtml: true,
                    });
                    continue;
                }
                const buf = await res.arrayBuffer();
                const bytes = new Uint8Array(buf);
                if (bytes.length > 0 && bytes[0] === 0x3c) {
                    const headPreview = new TextDecoder('utf-8', { fatal: false }).decode(
                        bytes.subarray(0, Math.min(bytes.length, 256)),
                    );
                    if (isHtmlPayload(contentType, headPreview)) {
                        recordFailure({
                            base,
                            status: 502,
                            contentType: 'text/html',
                            rawText: headPreview,
                            payload: null,
                            isHtml: true,
                        });
                        continue;
                    }
                }
                setActiveSupBase(base);
                _resolved = true;
                return bytes;
            }

            const rawText = await res.text().catch(() => '');
            const isHtml = isHtmlPayload(contentType, rawText);
            const payload = isHtml ? null : parseJsonObject(rawText);

            if (res.ok && isHtml) {
                const looksLikeLogin = /登录|认证|oauth|sign\s*in/i.test(
                    rawText.slice(0, 1200),
                );
                recordFailure({
                    base,
                    status: looksLikeLogin ? 401 : 502,
                    contentType,
                    rawText,
                    payload: null,
                    isHtml: true,
                });
                continue;
            }

            if (
                !res.ok &&
                shouldFallbackGateway(res.status, {
                    isHtml,
                    payload,
                    method,
                })
            ) {
                recordFailure({
                    base,
                    status: res.status,
                    contentType,
                    rawText,
                    payload,
                    isHtml,
                });
                continue;
            }

            if (!res.ok) {
                // 严禁在失败响应（尤其回退候选的 403/404）上改写或锁定 SUP_BASE，防止未挂载网关污染整个会话
                if (
                    res.status < 500 &&
                    base === SUP_BASE &&
                    !isHubUnmountedGatewayPayload(payload)
                ) {
                    _resolved = true;
                }
                throw buildApiError(res.status, { contentType, rawText, payload });
            }
            setActiveSupBase(base);
            _resolved = true;
            return payload !== null ? payload : {};
        } catch (err) {
            if (err?.name === 'AbortError' || options?.signal?.aborted) {
                throw err;
            }
            if (err && typeof err.status === 'number' && err.code) {
                throw err;
            }
            recordFailure({
                base,
                status: 0,
                networkError: err,
                contentType: '',
                rawText: '',
                payload: null,
                isHtml: false,
            });
        }
    }

    _resolved = false;
    if (bestFailure && !bestFailure.networkError) {
        throw buildApiError(bestFailure.status, {
            contentType: bestFailure.contentType,
            rawText: bestFailure.rawText,
            payload: bestFailure.payload,
        });
    }
    throw buildApiError(502, {
        rawText: '督办服务网络连接中断，请检查网络或稍后点击重试。',
    });
}

export async function supApi(path, options = {}) {
    const fullPath = path.startsWith('/api/') ? path : `/api/supervision${path}`;
    return requestAcrossSupGateways(fullPath, options, { expectBinary: false });
}

export async function rootApi(path, options = {}) {
    const fullPath = path.startsWith('/api/') ? path : `/api${path}`;
    return requestAcrossSupGateways(fullPath, options, { expectBinary: false });
}

export async function supFetchBytes(path, options = {}) {
    const clean = String(path || '').trim();
    const fullPath = clean.startsWith('/api/') ? clean : `/api/supervision${clean}`;
    return requestAcrossSupGateways(fullPath, options, { expectBinary: true });
}

export function rewriteSupGatewayUrl(rawUrl) {
    const s = String(rawUrl || '').trim();
    if (!s) return '';
    for (const prefix of SUP_BASE_CANDIDATES) {
        if (s === prefix || s.startsWith(`${prefix}/`)) {
            return `${SUP_BASE}${s.slice(prefix.length)}`;
        }
    }
    if (s.startsWith('/api/')) {
        return `${SUP_BASE}${s}`;
    }
    return s;
}

export function buildSupDownloadUrl(path) {
    const fullPath = path.startsWith('/api/') ? path : `/api/supervision${path}`;
    return `${SUP_BASE}${fullPath}`;
}

export async function executeBatchTodos(specs, { comment = '批量处理完成' } = {}) {
    return supApi('/todos/batch-handle', {
        method: 'POST',
        body: { items: specs, comment },
    });
}

export function buildRootDownloadUrl(path) {
    const fullPath = path.startsWith('/api/') ? path : `/api${path}`;
    return `${SUP_BASE}${fullPath}`;
}
