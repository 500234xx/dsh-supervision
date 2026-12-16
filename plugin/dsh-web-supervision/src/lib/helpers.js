// 督办前端纯函数工具：展示编号、人员姓名并排格式化、关联关系字典、附件读取、流转时间轴组装
import { fmtTime } from '@dsh-web/ui';
import { LINE_STATUS_LABELS, ROLE_LABELS } from './status.js';

let _userMap = {};

export const LINK_RELATION_LABELS = {
    equal: '等于',
    contains: '包含',
    contained_by: '被包含',
};

export const LINK_RELATION_OPTIONS = [
    { value: 'equal', label: '等于（同项同步）' },
    { value: 'contains', label: '包含（对方为子任务）' },
    { value: 'contained_by', label: '被包含（对方为上位任务）' },
];

// 统一优先展示人类易读编号 DB-YYYY-NNN，兜底底层不可变 code
export function displayCode(taskOrItem) {
    if (!taskOrItem) return '';
    if (typeof taskOrItem === 'string') return taskOrItem;
    return taskOrItem.display_code || taskOrItem.code || '';
}

export function setDirectoryUsers(users = []) {
    const next = {};
    for (const u of users || []) {
        if (u && u.username) {
            next[u.username] = u.real_name || u.display_name || u.username;
        }
    }
    _userMap = next;
}

export function uName(username) {
    if (!username) return '—';
    return _userMap[username] || username;
}

// 多位领导并排纯姓名展示（去序号与箭头，如「谢禄江、戴诚、郑元兵」）
export function uSerialNames(list = []) {
    const arr = (Array.isArray(list) ? list : [list]).filter(Boolean);
    if (!arr.length) return '—';
    return arr.map((u) => uName(u)).join('、');
}

export function buildPersonOptions(users = [], depts = [], { respectScope = true } = {}) {
    const memberDeptsByUser = new Map();
    for (const d of depts || []) {
        if (!d?.name) continue;
        for (const un of d.members || []) {
            if (!memberDeptsByUser.has(un)) memberDeptsByUser.set(un, new Set());
            memberDeptsByUser.get(un).add(d.name);
        }
    }
    return (users || [])
        .filter((u) => u.authorized !== false && (!respectScope || u.in_scope !== false))
        .map((u) => {
            const nameSet = new Set(memberDeptsByUser.get(u.username) || []);
            if (u.dept_tag) nameSet.add(String(u.dept_tag).trim());
            const paths = [u.dept_path, ...(u.dept_paths || [])].filter(Boolean);
            for (const p of paths) {
                for (const seg of String(p).split('/')) {
                    const s = seg.trim();
                    if (s) nameSet.add(s);
                }
            }
            const deptTag = String(u.dept_tag || '').trim();
            const deptLabel =
                deptTag ||
                String(u.dept_path || '').split('/').pop() ||
                '';
            return {
                username: u.username,
                display_name: u.display_name || u.real_name || u.username,
                dept_tag: deptTag,
                dept_name: deptLabel,
                dept_names: [...nameSet],
                title: u.position_name || u.duty || (Array.isArray(u.roles_zh) ? u.roles_zh.join('、') : ''),
            };
        });
}

export function formatBytes(bytes) {
    const n = Number(bytes || 0);
    if (!n) return '';
    if (n < 1024) return `${n} B`;
    if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
    return `${(n / (1024 * 1024)).toFixed(1)} MB`;
}

export const MAX_ATTACHMENT_FILE_BYTES = 10 * 1024 * 1024;
export const MAX_ATTACHMENT_TOTAL_BYTES = 30 * 1024 * 1024;

export function readFilesAsAttachments(
    files,
    { maxFileBytes = MAX_ATTACHMENT_FILE_BYTES, maxTotalBytes = MAX_ATTACHMENT_TOTAL_BYTES } = {},
) {
    const list = Array.from(files || []);
    let totalBytes = 0;
    for (const file of list) {
        const sz = Number(file?.size || 0);
        if (maxFileBytes > 0 && sz > maxFileBytes) {
            const limitMb = Math.max(1, Math.round(maxFileBytes / (1024 * 1024)));
            return Promise.reject(
                new Error(
                    `文件「${file?.name || '附件'}」超过单文件 ${limitMb} MB 限制（当前 ${formatBytes(sz)}），请压缩后重试`,
                ),
            );
        }
        totalBytes += sz;
    }
    if (maxTotalBytes > 0 && totalBytes > maxTotalBytes) {
        const totalLimitMb = Math.max(1, Math.round(maxTotalBytes / (1024 * 1024)));
        return Promise.reject(
            new Error(
                `本次所选附件总大小超过 ${totalLimitMb} MB 限制（当前 ${formatBytes(totalBytes)}），请减少文件数量或压缩后重试`,
            ),
        );
    }
    return Promise.all(
        list.map(
            (file) =>
                new Promise((resolve, reject) => {
                    const reader = new FileReader();
                    reader.onload = () => {
                        const raw = String(reader.result || '');
                        const base64 = raw.includes(',') ? raw.split(',', 2)[1] : raw;
                        resolve({
                            file_name: file.name,
                            mime_type: file.type || 'application/octet-stream',
                            file_size: file.size || 0,
                            file_data: base64,
                        });
                    };
                    reader.onerror = () => reject(new Error(`读取文件失败：${file.name}`));
                    reader.readAsDataURL(file);
                }),
        ),
    );
}

export function buildTaskTimeline(detail) {
    if (!detail) return [];
    const events = [];

    if (detail.created_at) {
        events.push({
            id: `create-${detail.id}`,
            time: detail.created_at,
            actor: uName(detail.created_by),
            summary: '立项发布任务',
            tone: 'done',
        });
    }

    for (const rep of detail.reports || []) {
        if (rep.submitted_at && rep.status !== 'voided') {
            events.push({
                id: `rep-${rep.id}`,
                time: rep.submitted_at,
                actor: uName(rep.submitted_by),
                summary: `提交${rep.dept_name ? `「${rep.dept_name}」` : ''}进展填报（${rep.report_status || '推进中'}${rep.progress_pct != null ? ` · ${Math.round(rep.progress_pct)}%` : ''}）`,
                comment: rep.progress_note || '',
                tone: 'active',
            });
        }
    }

    const stageZh = {
        accept: '完成标准',
        report: '进展填报',
        completion: '销项评定',
        change: '任务变更',
        assess: '任务考核',
    };

    for (const ev of detail.branch_events || []) {
        if (ev.action === 'return_inspector') {
            events.push({
                id: `brev-${ev.id}`,
                time: ev.created_at,
                actor: uName(ev.actor),
                summary: `${ev.from_dept_name ? `「${ev.from_dept_name}」` : ''}退回督办专责重派`,
                comment: ev.comment || '',
                tone: 'danger',
            });
        } else if (ev.action === 'transfer_dept') {
            events.push({
                id: `brev-${ev.id}`,
                time: ev.created_at,
                actor: uName(ev.actor),
                summary: `派单由「${ev.from_dept_name || '原部门'}」转发至「${ev.to_dept_name || '目标部门'}」`,
                comment: ev.comment || '',
                tone: 'active',
            });
        } else if (ev.action === 'mreport_sync') {
            events.push({
                id: `brev-${ev.id}`,
                time: ev.created_at,
                actor: uName(ev.actor),
                summary: `${ev.from_dept_name ? `「${ev.from_dept_name}」` : ''}月报统稿校准`,
                comment: ev.comment || '',
                tone: 'active',
            });
        } else if (ev.action === 'coop_note') {
            events.push({
                id: `brev-${ev.id}`,
                time: ev.created_at,
                actor: uName(ev.actor),
                summary: `${ev.from_dept_name ? `「${ev.from_dept_name}」` : ''}更新配合协同记录`,
                comment: ev.comment || '',
                tone: 'active',
            });
        } else if (ev.action === 'batch_reassign') {
            events.push({
                id: `brev-${ev.id}`,
                time: ev.created_at,
                actor: uName(ev.actor),
                summary: `${ev.from_dept_name ? `「${ev.from_dept_name}」` : ''}批量移交执行人`,
                comment: ev.comment || '',
                tone: 'active',
            });
        }
    }

    for (const st of detail.steps || []) {
        if (!st.acted_at && st.status !== 'merged') continue;
        if (st.status === 'pending' || st.status === 'active' || st.status === 'voided') continue;
        const rLbl = ROLE_LABELS[st.role] || st.role || '';
        const stgLbl = stageZh[st.stage] || st.stage;
        const deptPrefix = st.dept_name ? `${st.dept_name} · ` : '';
        if (st.status === 'merged') {
            events.push({
                id: `step-${st.id}`,
                time: st.acted_at || st.created_at,
                actor: uName(st.approver),
                summary: `${deptPrefix}${rLbl}节点同人后置合并`,
                comment: st.comment || '',
                tone: 'done',
            });
        } else if (st.status === 'rejected') {
            events.push({
                id: `step-${st.id}`,
                time: st.acted_at,
                actor: uName(st.approver),
                summary: `退回${deptPrefix}${stgLbl}`,
                comment: st.comment || '',
                tone: 'danger',
            });
        } else if (st.status === 'approved') {
            events.push({
                id: `step-${st.id}`,
                time: st.acted_at,
                actor: uName(st.approver),
                summary: `签批通过${deptPrefix}${stgLbl}${st.score ? `（评定：${st.score}）` : ''}`,
                comment: st.comment || '',
                tone: 'done',
            });
        }
    }

    for (const lr of detail.leader_reports || []) {
        events.push({
            id: `lr-${lr.id}`,
            time: lr.created_at,
            actor: lr.author_name || uName(lr.author),
            summary: '牵头领导向任务下达领导提交阶段汇报',
            comment: lr.summary || '',
            tone: 'active',
        });
        if (lr.status === 'reviewed' && lr.replied_at) {
            events.push({
                id: `lr-rev-${lr.id}`,
                time: lr.replied_at,
                actor: lr.replied_by_name || uName(lr.replied_by),
                summary: '审阅批复牵头领导阶段汇报',
                comment: lr.reply_comment || '',
                tone: 'done',
            });
        }
    }

    for (const d of detail.directives || []) {
        events.push({
            id: `dir-${d.id}`,
            time: d.created_at,
            actor: uName(d.author),
            summary: '下达最新工作要求',
            comment: d.text || d.note || '',
            tone: 'active',
        });
    }

    return events.sort((a, b) => String(b.time || '').localeCompare(String(a.time || '')));
}

export function formatHoldSummary(task) {
    if (!task) return '';
    const hi = task.held_info;
    if (hi && hi.display_name) {
        return `当前：${hi.display_name}${hi.action ? ` · ${hi.action}` : ''}`;
    }
    if (task.held_by) {
        const list = String(task.held_by)
            .split('、')
            .map((u) => uName(u.trim()))
            .filter(Boolean);
        const names =
            list.length > 3 ? `${list.slice(0, 3).join('、')}等${list.length}人` : list.join('、');
        return `当前：${names}${task.held_label ? ` · ${task.held_label}` : ''}`;
    }
    if (task.stage === 'pending_accept') {
        return LINE_STATUS_LABELS.pending_accept;
    }
    return task.held_label || '';
}

// 统一判定事项在指定业务归口部门下的主办/配合归属（含 deptId=0「待分配归口」兜底）
export function getTaskDeptRoleFlags(task, deptId) {
    const did = Number(deptId);
    if (!task || !Number.isFinite(did)) return { inResp: false, inCoop: false };
    const respIds = task.resp_dept_ids || task.dept_ids || [];
    const coopIds = task.coop_dept_ids || task.coop_ids || [];
    if (did === 0) {
        const hasNoBranches = respIds.length === 0 && coopIds.length === 0;
        return {
            inResp: hasNoBranches || respIds.some((id) => Number(id) === 0),
            inCoop: coopIds.some((id) => Number(id) === 0),
        };
    }
    return {
        inResp: respIds.some((id) => Number(id) === did),
        inCoop: coopIds.some((id) => Number(id) === did),
    };
}

export function taskMatchesDept(task, deptId, roleMode = 'any') {
    const { inResp, inCoop } = getTaskDeptRoleFlags(task, deptId);
    if (roleMode === 'resp') return inResp;
    if (roleMode === 'coop') return inCoop;
    return inResp || inCoop;
}

// 统一提取并去重导入候选条中的未知主办/配合单位清单
export function extractUnresolvedDepts(cand) {
    const badResp = (cand?.unresolved_resp_depts || []).filter(Boolean);
    const badCoop = (cand?.unresolved_coop_depts || []).filter(Boolean);
    const badAll = [...badResp, ...badCoop.filter((u) => !badResp.includes(u))];
    return { badResp, badCoop, badAll };
}

export function downloadBytesAsFile(
    bytes,
    fileName,
    mimeType = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
) {
    const blob = new Blob([bytes], { type: mimeType });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = fileName;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 30000);
}

export async function confirmDiscardDirty(dirty, confirm, onConfirmed) {
    if (dirty && confirm) {
        const ok = await confirm({
            title: '放弃未保存的修改？',
            body: '当前表单存在尚未保存的内容，关闭后修改将丢失。',
            confirmText: '放弃修改',
            cancelText: '继续编辑',
            tone: 'danger',
        });
        if (!ok) return false;
    }
    onConfirmed?.();
    return true;
}

// 去除完成标准文案前导重复的「完成标准：」前缀，避免与界面标签叠字
export function stripStandardPrefix(text) {
    return String(text || '').trim().replace(/^完成标准[：:]\s*/, '');
}

// 统一按唯一任务数统计待我处理数量（单任务多支线仅计 1 个任务，无 task_id 的条目单独计 1）
export function countUniqueTodoTasks(todos) {
    const taskIds = new Set();
    let nonTask = 0;
    for (const td of todos || []) {
        if (td && td.task_id != null && td.task_id !== '') {
            taskIds.add(Number(td.task_id));
        } else if (td) {
            nonTask += 1;
        }
    }
    return taskIds.size + nonTask;
}

// 将周起止日期格式化为紧凑锚点（如 12/14–20 或 12/29–01/04）；缺省按东八区当前自然周推算
export function formatWeekRangeLabel(weekStart, weekEnd) {
    let ws = String(weekStart || '').slice(0, 10);
    let we = String(weekEnd || '').slice(0, 10);
    if (!ws || !we) {
        const now = new Date(Date.now() + 8 * 3600 * 1000);
        const day = now.getUTCDay() || 7;
        const mon = new Date(now.getTime() - (day - 1) * 86400000);
        const sun = new Date(mon.getTime() + 6 * 86400000);
        ws = mon.toISOString().slice(0, 10);
        we = sun.toISOString().slice(0, 10);
    }
    const [, sm, sd] = ws.split('-');
    const [, em, ed] = we.split('-');
    if (!sm || !sd || !em || !ed) return '';
    return sm === em ? `${Number(sm)}/${Number(sd)}–${Number(ed)}` : `${Number(sm)}/${Number(sd)}–${Number(em)}/${Number(ed)}`;
}

// 判定「待我处理」单条是否支持复选框勾选一键批量处理，并返回标准批处理描述符
export function getTodoBatchSpec(td) {
    if (!td) return null;
    if (td.step_id && !td.score_required) {
        return { key: `step:${td.step_id}`, kind: 'step', step_id: Number(td.step_id) };
    }
    if (td.kind === 'directive' && td.directive_id) {
        return { key: `directive:${td.directive_id}`, kind: 'directive', directive_id: Number(td.directive_id) };
    }
    if (td.kind === 'return_notice' && td.notice_id) {
        return {
            key: `return_notice:${td.notice_id}`,
            kind: 'return_notice',
            notice_id: Number(td.notice_id),
        };
    }
    return null;
}

export { fmtTime };
