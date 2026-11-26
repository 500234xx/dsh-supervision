// 督办服务 HTTP 客户端（封装 @dsh-web/ui platformFetch，支持登录重定向与中文错误映射）
import { platformFetch, warmSession } from '@dsh-web/ui';

export const SUP_BASE = '/services/supervision';

export function warmSupSession(force = false) {
    return warmSession(SUP_BASE, force);
}

export async function supApi(path, options = {}) {
    const fullPath = path.startsWith('/api/') ? path : `/api/supervision${path}`;
    return platformFetch(SUP_BASE, fullPath, options);
}

export async function rootApi(path, options = {}) {
    const fullPath = path.startsWith('/api/') ? path : `/api${path}`;
    return platformFetch(SUP_BASE, fullPath, options);
}

export function buildSupDownloadUrl(path) {
    const fullPath = path.startsWith('/api/') ? path : `/api/supervision${path}`;
    return `${SUP_BASE}${fullPath}`;
}
