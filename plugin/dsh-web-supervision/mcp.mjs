// dsh-web-supervision/mcp.mjs：headless 通道的督办 MCP 补位。
// host.js 的 fetch 代理依赖 connection 服务（web 专属），headless
// 会话加载不了完整插件——本文件补这一段。职责与 web 同口径
// （ADR 0001）：本人声明了 sup-mcp 才注册督办 MCP；未声明、或
// 声明清单取不到（平台短暂不可达）都不装（fail-closed）。
export const name = 'dsh-web-supervision-mcp'

// 服务地址来自底座实例环境里的通用服务表（hub 按服务接入注册表
// 下发 DSH_SERVICE_URLS）；底座不提供任何场景专属 env。
function serviceUrl() {
    try {
        return (JSON.parse(process.env.DSH_SERVICE_URLS || '{}')
            .supervision) || 'http://supervision:8000'
    } catch {
        return 'http://supervision:8000'
    }
}

const PLATFORM = process.env.DSH_PLATFORM_URL || 'http://platform:8000'
const TOKEN = process.env.JUPYTERHUB_API_TOKEN || ''

async function declaredSupMcp() {
    if (!TOKEN) return false
    try {
        const r = await fetch(`${PLATFORM}/api/instance/market`, {
            headers: { authorization: `token ${TOKEN}` },
            signal: AbortSignal.timeout(10_000),
        })
        if (!r.ok) return false
        return ((await r.json()).items || [])
            .some((row) => row.kind === 'mcp' && row.item === 'sup-mcp')
    } catch {
        return false
    }
}

export const inject = ['mcpManager']

export async function apply(ctx) {
    if (!(await declaredSupMcp())) {
        ctx.logger.info(
            'dsh-web-supervision-mcp: 未声明 sup-mcp，headless 不注册督办 MCP')
        return
    }
    const base = serviceUrl()
    const manager = ctx.mcpManager
    manager.register('sup-mcp', {
        transport: 'streamable-http',
        url: `${base}/mcp`,
        headers: {
            authorization: `token ${process.env.JUPYTERHUB_API_TOKEN || ''}`,
        },
    })
    // 与 dsh-web-mcp 同款：headless 一发即跑，必须等到 connected，
    // 不然提示词先到、工具还没在注册表里
    const ac = new AbortController()
    const timer = setTimeout(() => ac.abort(), 30_000)
    const wait = (async () => {
        try {
            for await (const list of manager.watch(ac.signal)) {
                const status = list.find((e) => e.name === 'sup-mcp')?.status
                if (status?.state === 'connected') return
                if (status?.state === 'failed') {
                    ctx.logger.warn(
                        `dsh-web-supervision-mcp: sup-mcp failed: ` +
                        JSON.stringify(status))
                    return
                }
            }
        } catch (error) {
            if (!ac.signal.aborted) {
                ctx.logger.warn(`dsh-web-supervision-mcp: watch failed: ${error}`)
            } else {
                ctx.logger.warn(
                    'dsh-web-supervision-mcp: sup-mcp connect ' +
                    'timed out; sup tools unavailable this run')
            }
        } finally {
            clearTimeout(timer)
        }
    })()
    if (process.argv.includes('headless')) await wait
}
