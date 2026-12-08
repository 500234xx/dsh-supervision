// 督办业务阶段、支线状态、角色文案与状态点语义映射（零协议号，零硬编码颜色）

export const STAGE_LABELS = {
    pending_accept: '待承接',
    active: '推进中',
    archived: '已归档',
};

export const FLOW_STAGE_LABELS = {
    draft: '立项派单',
    confirm_change: '标准确认/变更',
    active: '常态推进',
    archived: '销项归档',
};

export const LINE_STATUS_LABELS = {
    pending_assign: '待指派执行人',
    pending_ack: '待配合知晓',
    coop_acked: '已知晓',
    pending_plan: '待确认完成标准',
    pending_accept: '完成标准审核中',
    branch_approved: '待汇总终审',
    returned_inspector: '已退回专责',
    rejected: '已退回修改',
    active: '推进中',
    line_completed: '本部门已结项',
    archived: '已归档',
};

export function resolveFlowStage(task) {
    if (!task) return 'active';
    const raw = String(task.flow_stage || '').trim();
    if (raw && FLOW_STAGE_LABELS[raw]) return raw;
    if (isTaskEffectivelyDone(task) || task.stage === 'archived' || task.has_completion_step) {
        return 'archived';
    }
    if (task.stage === 'pending_accept' || task.has_pending_change) {
        return 'confirm_change';
    }
    return 'active';
}

export const ROLE_LABELS = {
    executor: '具体执行人',
    dept_admin: '部门管理员',
    supervisor_head: '任务监管主任',
    dept_head: '部门负责人',
    lead_leader: '牵头领导',
    issue_leader: '任务下达领导',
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
    pending_head: { label: '待主任签发', tone: 'warn' },
    submitted: { label: '已提交', tone: 'done' },
    merged: { label: '已合并', tone: 'done' },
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

// 唯一状态口径：严格消费后端权威状态机输出的 done / overdue / coop_lag（严禁前端按 progress_pct 或中文文案私自推断）
export function isTaskEffectivelyDone(task) {
    if (!task) return false;
    if (typeof task.done === 'boolean') return task.done;
    return task.stage === 'archived';
}

export function isBranchEffectivelyDone(branch, task = null) {
    if (task && isTaskEffectivelyDone(task)) return true;
    if (!branch) return false;
    if (typeof branch.done === 'boolean') return branch.done;
    return branch.line_status === 'line_completed' || branch.line_status === 'archived';
}

export function isTaskCoopLag(task) {
    if (!task || isTaskEffectivelyDone(task)) return false;
    if (typeof task.coop_lag === 'boolean') return task.coop_lag;
    return (task.coop_lag_depts || []).length > 0;
}

export function getActiveCoopLagDepts(task) {
    if (!isTaskCoopLag(task)) return [];
    return task.coop_lag_depts || [];
}

export function isTaskRespOverdue(task) {
    if (!task || isTaskEffectivelyDone(task)) return false;
    if (typeof task.overdue === 'boolean') return task.overdue;
    return (task.overdue_resp_depts || []).length > 0;
}

export function isTaskDueSoon(task, refToday = todayIsoCn()) {
    if (!task || isTaskEffectivelyDone(task) || isTaskRespOverdue(task)) return false;
    const diff = daysUntil(task.deadline, refToday);
    return diff != null && diff >= 0 && diff <= 7;
}

export function resolveTaskStatusMeta(task, refToday = todayIsoCn()) {
    if (!task) return { tone: 'idle', label: '—' };
    if (isTaskEffectivelyDone(task)) {
        return { tone: 'done', label: task.score ? `已归档 · ${task.score}` : '已归档' };
    }
    if (isTaskRespOverdue(task)) {
        const list = (task.overdue_resp_depts || []).filter(Boolean);
        const depts =
            list.length > 2
                ? `${list.slice(0, 2).join('、')}等${list.length}个部门`
                : list.join('、');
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
    if (task.milestone_overdue === true) {
        return { tone: 'warn', label: '里程碑滞后' };
    }
    if (isTaskDueSoon(task, refToday)) {
        return { tone: 'warn', label: '临期推进' };
    }
    return { tone: 'active', label: task.status || '推进中' };
}

export function resolveBranchStatusMeta(branch, taskStage) {
    if (branch.kind === 'coop') {
        if (taskStage === 'archived' || branch.line_status === 'archived') {
            return { tone: 'done', label: '已知晓 · 已归档' };
        }
        if (branch.line_status === 'returned_inspector') {
            return { tone: 'danger', label: '已退回专责' };
        }
        if (branch.line_status === 'coop_acked') {
            return { tone: 'done', label: '已知晓' };
        }
        if (branch.line_status === 'pending_ack') {
            return { tone: 'active', label: '待配合知晓' };
        }
        return { tone: 'idle', label: '待指派配合人' };
    }
    if (taskStage === 'archived' || branch.line_status === 'archived') {
        return { tone: 'done', label: branch.score ? `已归档 · ${branch.score}` : '已归档' };
    }
    if (isBranchEffectivelyDone(branch)) {
        return { tone: 'done', label: branch.score ? `已结项 · ${branch.score}` : '本部门已结项' };
    }
    if (branch.line_status === 'returned_inspector') {
        return { tone: 'danger', label: '已退回专责' };
    }
    if (branch.score === '未完成' || branch.bounced_comment) {
        return { tone: 'danger', label: '退回整改中' };
    }
    if (branch.overdue === true) {
        return branch.kind === 'coop'
            ? { tone: 'warn', label: '配合滞后' }
            : { tone: 'danger', label: '超期未结' };
    }
    if (branch.milestone_overdue === true) {
        return { tone: 'warn', label: '里程碑滞后' };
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
