// 督办业务阶段、支线状态、角色文案与状态点语义映射（零协议号，零硬编码颜色）

export const STAGE_LABELS = {
    pending_accept: '待承接',
    active: '推进中',
    archived: '已归档',
};

export const LINE_STATUS_LABELS = {
    pending_assign: '待指派执行人',
    pending_plan: '待确认完成标准',
    pending_accept: '完成标准审核中',
    branch_approved: '待汇总终审',
    returned_inspector: '已退回专责',
    rejected: '已退回修改',
    active: '推进中',
    line_completed: '本部门已结项',
    archived: '已归档',
};

export const ROLE_LABELS = {
    executor: '具体执行人',
    dept_admin: '部门管理员',
    supervisor_head: '任务监管主任',
    dept_head: '部门负责人',
    lead_leader: '牵头领导',
    issue_leader: '任务下达领导',
    principal: '主要负责人',
    inspector: '督办专责',
};

export const FREQ_LABELS = {
    weekly: '按周',
    monthly: '按月',
    quarterly: '按季',
};

export const FREQ_OPTIONS = [
    { value: 'weekly', label: '按周（自然周内至少填报 1 次）' },
    { value: 'monthly', label: '按月（自然月内至少填报 1 次）' },
    { value: 'quarterly', label: '按季（自然季内至少填报 1 次）' },
];

export const REPORT_STATUS_OPTIONS = ['推进中', '已完成', '延期', '滞后'];
export const SCORE_TIERS = ['优秀', '良好', '合格', '未完成'];

export const MREPORT_STATUS_META = {
    draft: { label: '草稿待编', tone: 'idle' },
    editing: { label: '编写中', tone: 'active' },
    submitted: { label: '已提交', tone: 'done' },
    rejected: { label: '已退回', tone: 'danger' },
};

export function todayIsoCn() {
    return new Intl.DateTimeFormat('en-CA', {
        timeZone: 'Asia/Shanghai',
        year: 'numeric',
        month: '2-digit',
        day: '2-digit',
    }).format(new Date());
}

export function daysUntil(deadline, refToday = todayIsoCn()) {
    if (!deadline || !/^\d{4}-\d{2}-\d{2}$/.test(String(deadline))) return null;
    const d1 = new Date(`${deadline}T00:00:00+08:00`);
    const d0 = new Date(`${refToday}T00:00:00+08:00`);
    return Math.round((d1.getTime() - d0.getTime()) / 86400000);
}

// 判定整单是否已归档或已 100% 办结（已办结事项绝不打超期/滞后预警标，也不弹催办要求）
export function isTaskEffectivelyDone(task) {
    if (!task) return false;
    if (task.done || task.stage === 'archived') return true;
    if (task.status === '已完成') return true;
    if (task.progress_pct != null && Number(task.progress_pct) >= 100) return true;
    return false;
}

export function getActiveCoopLagDepts(task) {
    if (!task || isTaskEffectivelyDone(task)) return [];
    const raw = task.coop_lag_depts || [];
    if (!raw.length) return [];
    const coopBranches = task.coop_branches || (task.branches_summary || []).filter((b) => b.kind === 'coop');
    if (!coopBranches.length) return raw;
    const doneDeptNames = new Set(
        coopBranches
            .filter(
                (b) =>
                    b.done ||
                    b.line_status === 'line_completed' ||
                    b.line_status === 'archived' ||
                    (b.progress_pct != null && Number(b.progress_pct) >= 100),
            )
            .map((b) => b.dept_name)
            .filter(Boolean),
    );
    if (!doneDeptNames.size) return raw;
    return raw.filter((nm) => !doneDeptNames.has(nm));
}

export function isTaskRespOverdue(task, refToday = todayIsoCn()) {
    if (!task || isTaskEffectivelyDone(task)) return false;
    if (task.overdue === true) return true;
    if ((task.overdue_resp_depts || []).length > 0) return true;
    return Boolean(task.deadline && task.deadline < refToday);
}

export function isTaskDueSoon(task, refToday = todayIsoCn()) {
    if (!task || isTaskEffectivelyDone(task) || isTaskRespOverdue(task, refToday)) return false;
    const diff = daysUntil(task.deadline, refToday);
    return diff != null && diff >= 0 && diff <= 7;
}

export function resolveTaskStatusMeta(task, refToday = todayIsoCn()) {
    if (!task) return { tone: 'idle', label: '—' };
    if (task.stage === 'archived') {
        return { tone: 'done', label: task.score ? `已归档 · ${task.score}` : '已归档' };
    }
    if (isTaskEffectivelyDone(task)) {
        return { tone: 'done', label: task.status === '已完成' ? '已完成' : '已办结（100%）' };
    }
    if (isTaskRespOverdue(task, refToday)) {
        const depts = (task.overdue_resp_depts || []).join('、');
        return { tone: 'danger', label: depts ? `超期 · ${depts}` : '主办超期' };
    }
    if (task.status === '延期') {
        return { tone: 'warn', label: '延期推进' };
    }
    if (task.status === '滞后') {
        return { tone: 'danger', label: '推进滞后' };
    }
    if (task.stage === 'pending_accept') {
        return { tone: 'idle', label: task.held_label || '待承接' };
    }
    if (isTaskDueSoon(task, refToday)) {
        return { tone: 'warn', label: '临期推进' };
    }
    return { tone: 'active', label: task.status || '推进中' };
}

export function resolveBranchStatusMeta(branch, taskStage, refToday = todayIsoCn()) {
    if (taskStage === 'archived' || branch.line_status === 'archived') {
        return { tone: 'done', label: branch.score ? `已归档 · ${branch.score}` : '已归档' };
    }
    if (branch.line_status === 'line_completed' || (branch.progress_pct != null && Number(branch.progress_pct) >= 100 && branch.report_status === '已完成')) {
        return { tone: 'done', label: branch.score ? `已结项 · ${branch.score}` : '本部门已结项' };
    }
    if (branch.line_status === 'returned_inspector') {
        return { tone: 'danger', label: '已退回专责' };
    }
    if (branch.score === '未完成' || branch.bounced_comment) {
        return { tone: 'danger', label: '退回整改中' };
    }
    if (branch.deadline && branch.deadline < refToday) {
        return branch.kind === 'coop'
            ? { tone: 'warn', label: '配合滞后' }
            : { tone: 'danger', label: '超期未结' };
    }
    if (branch.report_status === '延期') {
        return { tone: 'warn', label: '延期' };
    }
    if (branch.line_status === 'active') {
        return { tone: 'active', label: branch.report_status || '推进中' };
    }
    return {
        tone: 'idle',
        label: LINE_STATUS_LABELS[branch.line_status] || branch.line_status || '待处理',
    };
}
