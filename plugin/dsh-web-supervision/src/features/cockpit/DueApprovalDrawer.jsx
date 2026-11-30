// 领导集中签批与本周期反馈抽屉：覆盖立项承接、周期填报（支持长周期分类折叠批量审）、销项评定、任务变更、专项考核与要求签收
import React, { useEffect, useMemo, useState } from 'react';
import { Button, Drawer, EmptyState, Icon, Segmented, StatusDot, Tag, useToast } from '@dsh-web/ui';
import { supApi } from '../../app/api.js';
import { useSupData } from '../../app/DataProvider.jsx';
import { displayCode, uName } from '../../lib/helpers.js';
import { ROLE_LABELS } from '../../lib/status.js';

const TODO_KIND_LABELS = {
    accept_approve: '立项方案审批',
    report_approve: '进展填报审核',
    completion_approve: '销项评定审批',
    change_approve: '任务变更签批',
    assess_approve: '专项考核签批',
    branch_assign: '指派执行人',
    branch_plan: '拟定承接方案',
    report_fill: '填报工作进展',
    directive: '最新工作要求',
    mr_urge: '周月报催办',
};

export function DueApprovalDrawer({
    open,
    initialTab = 'approvals', // 'approvals' | 'cycle'
    todos = [],
    cycleItems = [],
    cats = [],
    onClose,
    onOpenTask,
    onRefresh,
}) {
    const toast = useToast();
    const { reload, openMReportEditor } = useSupData();
    const [tab, setTab] = useState(initialTab);
    const [busyId, setBusyId] = useState(null);
    const [batchBusy, setBatchBusy] = useState(false);
    const [expandedKeys, setExpandedKeys] = useState(() => new Set());

    useEffect(() => {
        if (open) setTab(initialTab);
    }, [open, initialTab]);

    const catById = useMemo(() => {
        const m = new Map();
        for (const c of cats || []) m.set(Number(c.id), c);
        return m;
    }, [cats]);

    const batchApprovableStepIds = useMemo(
        () =>
            (todos || [])
                .filter((td) => td.step_id && !td.score_required)
                .map((td) => td.step_id),
        [todos],
    );

    // 立项/周部署/批示逐条审，年度/月度/1388（cockpit_collapse=true）的周期进展聚合折叠批量审
    const { directTodos, collapsedTodoGroups } = useMemo(() => {
        const direct = [];
        const grpMap = new Map();
        for (const td of todos || []) {
            const cat = catById.get(Number(td.category_id));
            const shouldCollapse =
                td.kind === 'report_approve' && Boolean(td.cockpit_collapse ?? cat?.cockpit_collapse);
            if (shouldCollapse) {
                const key = `todo-cat-${td.category_id || 'other'}`;
                if (!grpMap.has(key)) {
                    grpMap.set(key, {
                        key,
                        categoryName: cat?.name || td.category_name || '长周期重点任务',
                        rows: [],
                        stepIds: [],
                    });
                }
                const g = grpMap.get(key);
                g.rows.push(td);
                if (td.step_id && !td.score_required) g.stepIds.push(td.step_id);
            } else {
                direct.push(td);
            }
        }
        return { directTodos: direct, collapsedTodoGroups: [...grpMap.values()] };
    }, [todos, catById]);

    const { directCycle, collapsedCycleGroups } = useMemo(() => {
        const direct = [];
        const grpMap = new Map();
        for (const r of cycleItems || []) {
            if (r.cockpit_collapse) {
                const key = `cyc-cat-${r.category_id || r.category_name || 'group'}`;
                if (!grpMap.has(key)) {
                    grpMap.set(key, {
                        key,
                        categoryName: r.category_name || '长周期督办任务',
                        rows: [],
                        reportedCount: 0,
                        approvableIds: [],
                    });
                }
                const g = grpMap.get(key);
                g.rows.push(r);
                if (r.reported) g.reportedCount += 1;
                if (r.my_step_id) g.approvableIds.push(r.my_step_id);
            } else {
                direct.push(r);
            }
        }
        return { directCycle: direct, collapsedCycleGroups: [...grpMap.values()] };
    }, [cycleItems]);

    const toggleGroup = (key) => {
        setExpandedKeys((prev) => {
            const next = new Set(prev);
            if (next.has(key)) next.delete(key);
            else next.add(key);
            return next;
        });
    };

    const handleApproveStep = async (e, stepId) => {
        e.stopPropagation();
        setBusyId(`step-${stepId}`);
        try {
            await supApi(`/steps/${stepId}`, {
                method: 'POST',
                body: { action: 'approve', comment: '同意' },
            });
            toast?.('已签批通过');
            await reload();
            if (onRefresh) await onRefresh();
        } catch (err) {
            toast?.(err.message || '签批失败', 'danger');
        } finally {
            setBusyId(null);
        }
    };

    const handleAckDirective = async (e, directiveId) => {
        e.stopPropagation();
        setBusyId(`dir-${directiveId}`);
        try {
            await supApi(`/directives/${directiveId}/ack`, { method: 'POST', body: {} });
            toast?.('已确认知晓最新要求');
            await reload();
            if (onRefresh) await onRefresh();
        } catch (err) {
            toast?.(err.message || '操作失败', 'danger');
        } finally {
            setBusyId(null);
        }
    };

    const runBatchSteps = async (stepIds) => {
        if (!stepIds.length) return;
        setBatchBusy(true);
        try {
            const res = await supApi('/steps/batch-approve', {
                method: 'POST',
                body: {
                    step_ids: stepIds,
                    comment: '批量审阅同意',
                },
            });
            toast?.(`已批量签批 ${res?.approved_count ?? stepIds.length} 项待办步骤`);
            await reload();
            if (onRefresh) await onRefresh();
        } catch (err) {
            toast?.(err.message || '批量签批失败', 'danger');
        } finally {
            setBatchBusy(false);
        }
    };

    const renderTodoRow = (td, idx) => {
        const shownCode = displayCode(td);
        const kindLabel =
            td.kind === 'completion_approve' && td.score_required
                ? '销项四档评定'
                : TODO_KIND_LABELS[td.kind] || '待处理';
        const roleText = td.role ? ROLE_LABELS[td.role] || '' : '';

        return (
            <div
                key={`${td.kind}-${td.step_id || td.report_id || td.directive_id || td.task_id || idx}`}
                className="sup-todo-row"
                onClick={() => {
                    onClose();
                    if (td.kind === 'mr_urge' && td.mreport_id) {
                        openMReportEditor(td.mreport_id);
                    } else if (td.task_id) {
                        onOpenTask(td.task_id);
                    }
                }}
            >
                <div style={{ minWidth: 0, flex: 1 }}>
                    <div className="q-cell-title">
                        {td.kind === 'mr_urge'
                            ? `${td.dept_name || ''} ${td.month || ''} 工作汇报待提交`
                            : td.title}
                    </div>
                    <div className="q-cell-meta">
                        {shownCode ? <span className="q-mono">{shownCode}</span> : null}
                        <Tag>{kindLabel}</Tag>
                        {td.branch_kind === 'resp' ? <Tag>主办</Tag> : td.branch_kind === 'coop' ? <Tag>配合</Tag> : null}
                        {td.dept_name ? <span>{td.dept_name}</span> : null}
                        {roleText ? <span>· {roleText}</span> : null}
                    </div>
                    {td.kind === 'directive' && td.text ? (
                        <div className="q-subtle">{`${uName(td.author)}：${td.text}`}</div>
                    ) : null}
                </div>
                <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexShrink: 0 }} onClick={(e) => e.stopPropagation()}>
                    {td.step_id && !td.score_required ? (
                        <Button
                            size="sm"
                            variant="primary"
                            busy={busyId === `step-${td.step_id}`}
                            onClick={(e) => handleApproveStep(e, td.step_id)}
                            data-testid={`sup-due-pass-${td.step_id}`}
                        >
                            通过
                        </Button>
                    ) : null}
                    {td.kind === 'directive' && td.directive_id ? (
                        <Button
                            size="sm"
                            variant="primary"
                            busy={busyId === `dir-${td.directive_id}`}
                            onClick={(e) => handleAckDirective(e, td.directive_id)}
                        >
                            知晓
                        </Button>
                    ) : null}
                    <Button
                        size="sm"
                        variant={td.score_required ? 'primary' : 'secondary'}
                        onClick={() => {
                            onClose();
                            if (td.kind === 'mr_urge' && td.mreport_id) openMReportEditor(td.mreport_id);
                            else if (td.task_id) onOpenTask(td.task_id);
                        }}
                    >
                        {td.score_required ? '去四档评定' : '详情 / 审批'}
                    </Button>
                </div>
            </div>
        );
    };

    const renderCycleRow = (r) => {
        const shownCode = displayCode(r);
        const statusText =
            r.status === 'done'
                ? '本期已审结'
                : r.status === 'flow'
                  ? '签批审核中'
                  : r.late
                    ? '逾期未填报'
                    : '待执行人填报';
        const tone =
            r.status === 'done'
                ? 'done'
                : r.late
                  ? 'danger'
                  : r.status === 'flow'
                    ? 'active'
                    : 'warn';
        return (
            <div
                key={r.report_id}
                className="sup-todo-row"
                onClick={() => {
                    onClose();
                    onOpenTask(r.task_id);
                }}
            >
                <div style={{ minWidth: 0, flex: 1 }}>
                    <div className="q-cell-title">{r.title}</div>
                    <div className="q-cell-meta">
                        <span className="q-mono">{shownCode}</span>
                        <span>·</span>
                        <Tag>{r.branch_kind === 'coop' ? '配合' : '主办'}</Tag>
                        <span>{r.dept_name}</span>
                        {r.period_end ? <span>· 截止 {r.period_end}</span> : null}
                    </div>
                    {r.progress_note ? <div className="q-subtle">{r.progress_note}</div> : null}
                </div>
                <div style={{ display: 'flex', alignItems: 'center', gap: 8 }} onClick={(e) => e.stopPropagation()}>
                    <StatusDot tone={tone} label={statusText} />
                    {r.my_step_id ? (
                        <Button
                            size="sm"
                            variant="secondary"
                            busy={busyId === `step-${r.my_step_id}`}
                            onClick={(e) => handleApproveStep(e, r.my_step_id)}
                        >
                            通过
                        </Button>
                    ) : null}
                    <Button
                        size="sm"
                        variant="ghost"
                        onClick={() => {
                            onClose();
                            onOpenTask(r.task_id);
                        }}
                    >
                        查看
                    </Button>
                </div>
            </div>
        );
    };

    const cycleApprovableIds = useMemo(
        () => (cycleItems || []).filter((r) => r.my_step_id).map((r) => r.my_step_id),
        [cycleItems],
    );

    const footerStepIds = tab === 'approvals' ? batchApprovableStepIds : cycleApprovableIds;

    return (
        <Drawer
            open={open}
            size="m"
            title={tab === 'approvals' ? '待我签批与督办事项' : '本周期应办反馈清单'}
            onClose={onClose}
            testId="sup-due-approval-drawer"
            holdBar={
                <Segmented
                    items={[
                        { value: 'approvals', label: '待我签批', count: todos.length },
                        { value: 'cycle', label: '本周期反馈', count: cycleItems.length },
                    ]}
                    value={tab}
                    onChange={setTab}
                    testId="sup-due-drawer-tabs"
                />
            }
            footer={
                footerStepIds.length > 0 ? (
                    <Button
                        variant="primary"
                        busy={batchBusy}
                        onClick={() => runBatchSteps(footerStepIds)}
                        data-testid="sup-weekly-batch-approve"
                    >
                        {`批量签批常规项（${footerStepIds.length}）`}
                    </Button>
                ) : null
            }
        >
            {tab === 'approvals' ? (
                todos.length === 0 ? (
                    <EmptyState
                        icon="checkCircle"
                        title="当前没有待您签批的事项"
                        desc="立项汇总、周期进展审核、销项四档评定、变更及专项考核步骤会实时汇集在此处。"
                    />
                ) : (
                    <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
                        {directTodos.length > 0 ? (
                            <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                                {collapsedTodoGroups.length > 0 ? (
                                    <div className="q-section-title">逐条审阅事项 · {directTodos.length} 项</div>
                                ) : null}
                                <div className="sup-flat-list">{directTodos.map(renderTodoRow)}</div>
                            </div>
                        ) : null}

                        {collapsedTodoGroups.map((grp) => {
                            const expanded = expandedKeys.has(grp.key);
                            return (
                                <div key={grp.key} className="sup-branch-card">
                                    <div
                                        style={{
                                            display: 'flex',
                                            alignItems: 'center',
                                            justifyContent: 'space-between',
                                            gap: 12,
                                            cursor: 'pointer',
                                        }}
                                        onClick={() => toggleGroup(grp.key)}
                                    >
                                        <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                                            <Icon name={expanded ? 'chevronDown' : 'chevronRight'} size={15} />
                                            <span style={{ fontWeight: 600 }}>{grp.categoryName}</span>
                                            <span className="q-subtle">待签批 {grp.rows.length} 单</span>
                                        </div>
                                        <div
                                            style={{ display: 'flex', alignItems: 'center', gap: 8 }}
                                            onClick={(e) => e.stopPropagation()}
                                        >
                                            {grp.stepIds.length > 0 ? (
                                                <Button
                                                    size="sm"
                                                    variant="secondary"
                                                    busy={batchBusy}
                                                    onClick={() => runBatchSteps(grp.stepIds)}
                                                >
                                                    {`本类批量签批（${grp.stepIds.length}）`}
                                                </Button>
                                            ) : null}
                                            <Button size="sm" variant="ghost" onClick={() => toggleGroup(grp.key)}>
                                                {expanded ? '收起' : '展开明细'}
                                            </Button>
                                        </div>
                                    </div>
                                    {expanded ? <div className="sup-flat-list">{grp.rows.map(renderTodoRow)}</div> : null}
                                </div>
                            );
                        })}
                    </div>
                )
            ) : cycleItems.length === 0 ? (
                <EmptyState
                    icon="checkCircle"
                    title="当前筛选下暂无周期考核单"
                    desc="当期在办支线暂无待填报或待审阅的周期反馈记录。"
                />
            ) : (
                <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
                    {directCycle.length > 0 ? (
                        <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                            {collapsedCycleGroups.length > 0 ? (
                                <div className="q-section-title">重点部署与批示事项 · {directCycle.length} 单</div>
                            ) : null}
                            <div className="sup-flat-list">{directCycle.map(renderCycleRow)}</div>
                        </div>
                    ) : null}

                    {collapsedCycleGroups.map((grp) => {
                        const expanded = expandedKeys.has(grp.key);
                        return (
                            <div key={grp.key} className="sup-branch-card">
                                <div
                                    style={{
                                        display: 'flex',
                                        alignItems: 'center',
                                        justifyContent: 'space-between',
                                        gap: 12,
                                        cursor: 'pointer',
                                    }}
                                    onClick={() => toggleGroup(grp.key)}
                                >
                                    <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                                        <Icon name={expanded ? 'chevronDown' : 'chevronRight'} size={15} />
                                        <span style={{ fontWeight: 600 }}>{grp.categoryName}</span>
                                        <span className="q-subtle">
                                            已办 {grp.reportedCount}/{grp.rows.length} 单
                                        </span>
                                    </div>
                                    <div
                                        style={{ display: 'flex', alignItems: 'center', gap: 8 }}
                                        onClick={(e) => e.stopPropagation()}
                                    >
                                        {grp.approvableIds.length > 0 ? (
                                            <Button
                                                size="sm"
                                                variant="secondary"
                                                busy={batchBusy}
                                                onClick={() => runBatchSteps(grp.approvableIds)}
                                            >
                                                {`本类批量签批（${grp.approvableIds.length}）`}
                                            </Button>
                                        ) : null}
                                        <Button size="sm" variant="ghost" onClick={() => toggleGroup(grp.key)}>
                                            {expanded ? '收起' : '展开明细'}
                                        </Button>
                                    </div>
                                </div>
                                {expanded ? <div className="sup-flat-list">{grp.rows.map(renderCycleRow)}</div> : null}
                            </div>
                        );
                    })}
                </div>
            )}
        </Drawer>
    );
}
