// 领导与巡检「待我处理」统一抽屉（多选勾选一键批量处理）与本周任务级应办穿透抽屉
import React, { useEffect, useMemo, useState } from 'react';
import { Button, CheckControl, CollapseBox, Drawer, EmptyState, Icon, Segmented, StatusDot, Tag, useToast } from '@dsh-web/ui';
import { supApi } from '../../app/api.js';
import { useSupData } from '../../app/DataProvider.jsx';
import { displayCode, getTodoBatchSpec, uName } from '../../lib/helpers.js';
import { ROLE_LABELS } from '../../lib/status.js';

const TODO_KIND_LABELS = {
    accept_approve: '完成标准审核',
    report_approve: '进展填报审核',
    completion_approve: '销项评定审批',
    change_approve: '任务变更签批',
    assess_approve: '专项考核签批',
    branch_assign: '指派执行人',
    coop_ack: '配合待知晓',
    branch_plan: '确认完成标准',
    branch_returned: '错派退回重派',
    report_fill: '填报工作进展',
    leader_report_review: '审阅阶段汇报',
    directive: '最新工作要求',
    mr_urge: '周月报催办',
    mreport_signoff: '周月报审签',
    mreport_input: '周月报素材',
};

export function DueApprovalDrawer({
    open,
    initialTab = 'approvals', // 'approvals' | 'cycle'
    todos = [],
    weeklyTasks = [],
    cycleItems = [],
    cats = [],
    onClose,
    onOpenTask,
    onRefresh,
}) {
    const toast = useToast();
    const {
        reload,
        openMReportEditor,
        openMReportInput,
        ackingDirectiveId,
        ackDirective,
        ackingCoopKey,
        ackCoopBranch,
    } = useSupData();
    const [tab, setTab] = useState(initialTab);
    const [busyId, setBusyId] = useState(null);
    const [batchBusy, setBatchBusy] = useState(false);
    const [expandedKeys, setExpandedKeys] = useState(() => new Set());
    const [selectedBatchKeys, setSelectedBatchKeys] = useState(() => new Set());

    useEffect(() => {
        if (open) {
            setTab(initialTab);
            setSelectedBatchKeys(new Set());
        }
    }, [open, initialTab]);

    const catById = useMemo(() => {
        const m = new Map();
        for (const c of cats || []) m.set(Number(c.id), c);
        return m;
    }, [cats]);

    const batchableSpecMap = useMemo(() => {
        const map = new Map();
        for (const td of todos || []) {
            const spec = getTodoBatchSpec(td);
            if (spec && !map.has(spec.key)) {
                map.set(spec.key, spec);
            }
        }
        return map;
    }, [todos]);

    const allBatchKeys = useMemo(() => [...batchableSpecMap.keys()], [batchableSpecMap]);

    const validSelectedSpecs = useMemo(
        () => [...selectedBatchKeys].map((k) => batchableSpecMap.get(k)).filter(Boolean),
        [batchableSpecMap, selectedBatchKeys],
    );

    const toggleSelectKey = (batchKey, checked) => {
        setSelectedBatchKeys((prev) => {
            const next = new Set(prev);
            if (checked) next.add(batchKey);
            else next.delete(batchKey);
            return next;
        });
    };

    const toggleSelectGroupKeys = (keys, checked) => {
        setSelectedBatchKeys((prev) => {
            const next = new Set(prev);
            for (const k of keys) {
                if (checked) next.add(k);
                else next.delete(k);
            }
            return next;
        });
    };

    // 立项/周部署/批示逐条展示，年度/月度/1388（cockpit_collapse=true）的周期进展聚合折叠批量处理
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
                        batchKeys: [],
                    });
                }
                const g = grpMap.get(key);
                g.rows.push(td);
                const spec = getTodoBatchSpec(td);
                if (spec) g.batchKeys.push(spec.key);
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
            toast?.('已处理通过');
            setSelectedBatchKeys((prev) => {
                const next = new Set(prev);
                next.delete(`step:${stepId}`);
                return next;
            });
            await reload();
            if (onRefresh) await onRefresh();
            if ((todos || []).length <= 1) {
                onClose?.();
            }
        } catch (err) {
            toast?.(err.message || '处理失败', 'danger');
        } finally {
            setBusyId(null);
        }
    };

    const handleReviewLeaderReport = async (e, reportId) => {
        e.stopPropagation();
        setBusyId(`lr-${reportId}`);
        try {
            await supApi(`/leader-reports/${reportId}/review`, {
                method: 'POST',
                body: { reply_comment: '已审阅知悉', sync_directive: false },
            });
            toast?.('已审阅阶段汇报');
            setSelectedBatchKeys((prev) => {
                const next = new Set(prev);
                next.delete(`leader_report_review:${reportId}`);
                return next;
            });
            await reload();
            if (onRefresh) await onRefresh();
            if ((todos || []).length <= 1) {
                onClose?.();
            }
        } catch (err) {
            toast?.(err.message || '审阅失败', 'danger');
        } finally {
            setBusyId(null);
        }
    };

    const runBatchHandle = async (specs) => {
        if (!specs.length) return;
        setBatchBusy(true);
        try {
            const res = await supApi('/todos/batch-handle', {
                method: 'POST',
                body: {
                    items: specs,
                    comment: '批量处理完成',
                },
            });
            toast?.(`已批量处理 ${res?.handled_count ?? specs.length} 项待办`);
            setSelectedBatchKeys(new Set());
            await reload();
            if (onRefresh) await onRefresh();
            if (specs.length >= (todos || []).length) {
                onClose?.();
            }
        } catch (err) {
            toast?.(err.message || '批量处理失败', 'danger');
        } finally {
            setBatchBusy(false);
        }
    };

    const handleOpenTodoTarget = (td) => {
        onClose?.();
        if ((td.kind === 'mr_urge' || td.kind === 'mreport_signoff') && td.mreport_id) {
            openMReportEditor?.(td.mreport_id);
        } else if (td.kind === 'mreport_input' && td.mreport_id) {
            openMReportInput?.(td);
        } else if (td.task_id) {
            onOpenTask?.(td.task_id);
        }
    };

    const renderTodoRow = (td, idx) => {
        const shownCode = displayCode(td);
        const kindLabel =
            td.kind === 'completion_approve' && td.score_required
                ? '销项四档评定'
                : TODO_KIND_LABELS[td.kind] || '待处理';
        const roleText = td.role ? ROLE_LABELS[td.role] || '' : '';
        const batchSpec = getTodoBatchSpec(td);
        const checked = Boolean(batchSpec && selectedBatchKeys.has(batchSpec.key));

        return (
            <div
                key={`${td.kind}-${td.step_id || td.report_id || td.directive_id || td.leader_report_id || td.input_id || td.mreport_id || td.task_id || idx}`}
                className="sup-todo-row sup-stagger-item"
                style={{ '--sup-i': idx }}
                onClick={() => handleOpenTodoTarget(td)}
            >
                <div
                    style={{ display: 'flex', alignItems: 'center', paddingRight: 4, flexShrink: 0 }}
                    onClick={(e) => e.stopPropagation()}
                >
                    <CheckControl
                        checked={checked}
                        disabled={!batchSpec}
                        title={batchSpec ? undefined : '该事项需选择对象或填写信息，请点击右侧按钮处理'}
                        label={batchSpec ? `勾选处理 ${td.title || ''}` : `需逐条处理 ${td.title || ''}`}
                        testId={td.step_id ? `sup-due-check-${td.step_id}` : batchSpec ? `sup-due-check-${batchSpec.key}` : undefined}
                        onChange={(val) => batchSpec && toggleSelectKey(batchSpec.key, val)}
                    />
                </div>
                <div style={{ minWidth: 0, flex: 1 }}>
                    <div className="q-cell-title">
                        {td.kind === 'mr_urge'
                            ? `${td.dept_name || ''} ${td.month || ''} 工作汇报待提交`
                            : td.kind === 'mreport_signoff'
                              ? td.title || `${td.dept_name || ''} ${td.period || td.month || ''} 汇报待您审签上报`
                              : td.kind === 'mreport_input'
                                ? td.title || `${td.dept_name || ''} 征集本期周月报进展与下期计划素材`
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
                            busy={ackingDirectiveId === td.directive_id}
                            onClick={() => ackDirective(td.directive_id, { onAfter: onRefresh })}
                        >
                            知晓
                        </Button>
                    ) : null}
                    {td.kind === 'coop_ack' && td.task_id && td.dept_id != null ? (
                        <Button
                            size="sm"
                            variant="primary"
                            busy={ackingCoopKey === `${td.task_id}-${td.dept_id}`}
                            onClick={() => ackCoopBranch(td.task_id, td.dept_id, { onAfter: onRefresh })}
                        >
                            已知晓
                        </Button>
                    ) : null}
                    {td.kind === 'leader_report_review' && td.leader_report_id ? (
                        <Button
                            size="sm"
                            variant="primary"
                            busy={busyId === `lr-${td.leader_report_id}`}
                            onClick={(e) => handleReviewLeaderReport(e, td.leader_report_id)}
                        >
                            已阅
                        </Button>
                    ) : null}
                    <Button
                        size="sm"
                        variant={
                            td.score_required || td.kind === 'mreport_signoff' || td.kind === 'mreport_input'
                                ? 'primary'
                                : 'secondary'
                        }
                        onClick={() => handleOpenTodoTarget(td)}
                    >
                        {td.score_required
                            ? '去评定'
                            : td.kind === 'mreport_signoff'
                              ? '去审签'
                              : td.kind === 'mreport_input'
                                ? '填报素材'
                                : '详情 / 处理'}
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
                        <span className="sup-meta-seg q-mono">{shownCode}</span>
                        <span className="sup-meta-seg">
                            <Tag>{r.branch_kind === 'coop' ? '配合' : '主办'}</Tag>
                            <span>{r.dept_name}</span>
                        </span>
                        {r.period_end ? <span className="sup-meta-seg">截止 {r.period_end}</span> : null}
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

    const renderWeeklyTaskRow = (wt) => {
        const shownCode = wt.display_code || wt.code;
        return (
            <div
                key={`wt-${wt.task_id}`}
                className="sup-todo-row"
                data-testid={`sup-weekly-task-row-${wt.task_id}`}
                onClick={() => {
                    onClose();
                    onOpenTask(wt.task_id);
                }}
            >
                <div style={{ minWidth: 0, flex: 1, display: 'flex', flexDirection: 'column', gap: 6 }}>
                    <div className="q-cell-title">{wt.title}</div>
                    <div className="q-cell-meta" style={{ flexWrap: 'wrap' }}>
                        {shownCode ? <span className="sup-meta-seg q-mono">{shownCode}</span> : null}
                        {wt.category_name ? <span className="sup-meta-seg">{wt.category_name}</span> : null}
                        {wt.resp_dept_label ? <span className="sup-meta-seg">{wt.resp_dept_label}</span> : null}
                        <span className="sup-meta-seg">
                            <StatusDot
                                tone={wt.done ? 'done' : 'warn'}
                                label={wt.done ? `本周已办（${wt.done_orders}/${wt.total_orders} 工单）` : `本周待办（已完成 ${wt.done_orders}/${wt.total_orders} 工单）`}
                            />
                        </span>
                    </div>
                    {(wt.orders || []).length > 0 ? (
                        <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                            {wt.orders.map((ord, oIdx) => (
                                <Tag key={`${ord.order_type}-${ord.dept_id}-${oIdx}`} tone={ord.done ? 'done' : 'warn'}>
                                    {`${ord.order_type}${ord.dept_name ? `·${ord.dept_name}` : ''}：${ord.status_label}`}
                                </Tag>
                            ))}
                        </div>
                    ) : null}
                </div>
                <Button
                    size="sm"
                    variant="secondary"
                    onClick={(e) => {
                        e.stopPropagation();
                        onClose();
                        onOpenTask(wt.task_id);
                    }}
                >
                    查看
                </Button>
            </div>
        );
    };

    const allSelected =
        allBatchKeys.length > 0 &&
        validSelectedSpecs.length === allBatchKeys.length;
    const weeklyDisplayCount = (weeklyTasks || []).length > 0 ? weeklyTasks.length : cycleItems.length;

    return (
        <Drawer
            open={open}
            size="m"
            title={tab === 'approvals' ? '待我处理' : '本周应办 / 已办任务清单'}
            onClose={onClose}
            testId="sup-due-approval-drawer"
            holdBar={
                <Segmented
                    items={[
                        { value: 'approvals', label: '待我处理', count: todos.length },
                        { value: 'cycle', label: '本周应办', count: weeklyDisplayCount },
                    ]}
                    value={tab}
                    onChange={setTab}
                    testId="sup-due-drawer-tabs"
                />
            }
            footer={
                tab === 'approvals' && todos.length > 0 ? (
                    <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', width: '100%', gap: 10 }}>
                        <span className="q-subtle">
                            {allBatchKeys.length === 0
                                ? '当前待办需选择对象或填写内容，请点击右侧按钮逐条处理'
                                : validSelectedSpecs.length > 0
                                  ? `已勾选 ${validSelectedSpecs.length} / ${allBatchKeys.length} 项待处理事项`
                                  : '请勾选左侧待办项后点击「批量处理」'}
                        </span>
                        <Button
                            variant="primary"
                            busy={batchBusy}
                            disabled={validSelectedSpecs.length === 0}
                            onClick={() => runBatchHandle(validSelectedSpecs)}
                            data-testid="sup-weekly-batch-approve"
                        >
                            {validSelectedSpecs.length > 0 ? `批量处理（${validSelectedSpecs.length}）` : '批量处理'}
                        </Button>
                    </div>
                ) : null
            }
        >
            {tab === 'approvals' ? (
                todos.length === 0 ? (
                    <EmptyState
                        icon="checkCircle"
                        title="当前没有待我处理的事项"
                        desc="立项确认、周期进展审核、销项四档评定、变更、最新工作要求、配合知晓等事项会实时汇集在此处。"
                    />
                ) : (
                    <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
                        {allBatchKeys.length > 0 ? (
                            <div
                                style={{
                                    display: 'flex',
                                    alignItems: 'center',
                                    justifyContent: 'space-between',
                                    padding: '8px 12px',
                                    borderRadius: 'var(--q-r-md)',
                                    background: 'var(--q-surface-1)',
                                }}
                            >
                                <span className="q-subtle">勾选左侧事项后，可点击右下角「批量处理」一键完成</span>
                                <div style={{ display: 'flex', gap: 8 }}>
                                    <Button
                                        size="sm"
                                        variant="secondary"
                                        onClick={() =>
                                            setSelectedBatchKeys(
                                                allSelected ? new Set() : new Set(allBatchKeys),
                                            )
                                        }
                                        data-testid="sup-due-select-all"
                                    >
                                        {allSelected ? '清空已选' : `全选（${allBatchKeys.length}）`}
                                    </Button>
                                </div>
                            </div>
                        ) : null}

                        {directTodos.length > 0 ? (
                            <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                                {collapsedTodoGroups.length > 0 ? (
                                    <div className="q-section-title">逐条处理事项 · {directTodos.length} 项</div>
                                ) : null}
                                <div className="sup-flat-list">{directTodos.map(renderTodoRow)}</div>
                            </div>
                        ) : null}

                        {collapsedTodoGroups.map((grp) => {
                            const expanded = expandedKeys.has(grp.key);
                            const grpAllChecked =
                                grp.batchKeys.length > 0 && grp.batchKeys.every((k) => selectedBatchKeys.has(k));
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
                                            <span className="sup-chevron-rot" data-expanded={expanded ? 'true' : undefined}>
                                                <Icon name="chevronRight" size={15} />
                                            </span>
                                            <span style={{ fontWeight: 600 }}>{grp.categoryName}</span>
                                            <span className="q-subtle">待处理 {grp.rows.length} 单</span>
                                        </div>
                                        <div
                                            style={{ display: 'flex', alignItems: 'center', gap: 8 }}
                                            onClick={(e) => e.stopPropagation()}
                                        >
                                            {grp.batchKeys.length > 0 ? (
                                                <Button
                                                    size="sm"
                                                    variant="secondary"
                                                    onClick={() => toggleSelectGroupKeys(grp.batchKeys, !grpAllChecked)}
                                                >
                                                    {grpAllChecked ? '取消本类勾选' : `勾选本类（${grp.batchKeys.length}）`}
                                                </Button>
                                            ) : null}
                                            <Button size="sm" variant="ghost" onClick={() => toggleGroup(grp.key)}>
                                                {expanded ? '收起' : '展开明细'}
                                            </Button>
                                        </div>
                                    </div>
                                    <CollapseBox open={expanded}>
                                        <div className="sup-flat-list" style={{ marginTop: 8 }}>
                                            {grp.rows.map(renderTodoRow)}
                                        </div>
                                    </CollapseBox>
                                </div>
                            );
                        })}
                    </div>
                )
            ) : (weeklyTasks || []).length > 0 ? (
                <div className="sup-flat-list" data-testid="sup-weekly-tasks-list">
                    {weeklyTasks.map(renderWeeklyTaskRow)}
                </div>
            ) : cycleItems.length === 0 ? (
                <EmptyState
                    icon="checkCircle"
                    title="本周暂无应办任务"
                    desc="按周任务每周计入，按月/按季任务在月末/季末自动计入，执行人主动填报时同步计入本周应办。"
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
                                        <span className="sup-chevron-rot" data-expanded={expanded ? 'true' : undefined}>
                                            <Icon name="chevronRight" size={15} />
                                        </span>
                                        <span style={{ fontWeight: 600 }}>{grp.categoryName}</span>
                                        <span className="q-subtle">
                                            已办 {grp.reportedCount}/{grp.rows.length} 单
                                        </span>
                                    </div>
                                    <div
                                        style={{ display: 'flex', alignItems: 'center', gap: 8 }}
                                        onClick={(e) => e.stopPropagation()}
                                    >
                                        <Button size="sm" variant="ghost" onClick={() => toggleGroup(grp.key)}>
                                            {expanded ? '收起' : '展开明细'}
                                        </Button>
                                    </div>
                                </div>
                                <CollapseBox open={expanded}>
                                    <div className="sup-flat-list" style={{ marginTop: 8 }}>
                                        {grp.rows.map(renderCycleRow)}
                                    </div>
                                </CollapseBox>
                            </div>
                        );
                    })}
                </div>
            )}
        </Drawer>
    );
}
