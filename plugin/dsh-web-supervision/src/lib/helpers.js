// 督办前端纯函数工具：展示编号、人员姓名与串行顺位解析、附件读取、流转时间轴组装
import { fmtTime } from '@dsh-web/ui';
import { LINE_STATUS_LABELS, ROLE_LABELS } from './status.js';

let _userMap = {};

export const CIRCLED_NUMS = ['①', '②', '③', '④', '⑤', '⑥', '⑦', '⑧', '⑨', '⑩'];

export function rankGlyph(idx) {
    return CIRCLED_NUMS[idx] || `(${idx + 1})`;
}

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

export function uNames(list = []) {
    const arr = (Array.isArray(list) ? list : [list]).filter(Boolean);
    if (!arr.length) return '—';
    return arr.map((u) => uName(u)).join('、');
}

// 多人领导串行顺位格式化：单人显示「张三」，多人显示「① 张三 → ② 李四」
export function uSerialNames(list = []) {
    const arr = (Array.isArray(list) ? list : [list]).filter(Boolean);
    if (!arr.length) return '—';
    if (arr.length === 1) return uName(arr[0]);
    return arr.map((u, idx) => `${rankGlyph(idx)} ${uName(u)}`).join(' → ');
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
            const paths = [u.dept_path, ...(u.dept_paths || [])].filter(Boolean);
            for (const p of paths) {
                for (const seg of String(p).split('/')) {
                    const s = seg.trim();
                    if (s) nameSet.add(s);
                }
            }
            return {
                username: u.username,
                display_name: u.real_name || u.username,
                dept_name: String(u.dept_path || '').split('/').pop() || u.company_name || '',
                dept_names: [...nameSet],
                title: u.position_name || u.duty || '',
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

export function readFilesAsAttachments(files) {
    const list = Array.from(files || []);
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
        accept: '承接方案',
        report: '进展填报',
        completion: '销项评定',
        change: '任务变更',
        assess: '任务考核',
    };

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
        const names = String(task.held_by)
            .split('、')
            .map((u) => uName(u.trim()))
            .join('、');
        return `当前：${names}${task.held_label ? ` · ${task.held_label}` : ''}`;
    }
    if (task.stage === 'pending_accept') {
        return LINE_STATUS_LABELS.pending_accept;
    }
    return task.held_label || '';
}

export { fmtTime };
