// 统一三层树形「待我处理」与「本周已办/应办」抽屉（无顶部类别横栏 · 周月会默认展开其余折叠 · 支持类别/部门一键处理）
import React, { useEffect, useMemo, useState } from 'react';
import { Button, CheckControl, Drawer, SearchInput, Segmented, StatusDot, Tag, useToast } from '@dsh-web/ui';
import { executeBatchTodos, supApi } from '../../app/api.js';
import { useSupData } from '../../app/DataProvider.jsx';
import { countUniqueExpiredTodoTasks, countUniqueTodoTasks, displayCode, getTodoBatchSpec, uName } from '../../lib/helpers.js';
import { ROLE_LABELS } from '../../lib/status.js';
import { ProgressBadge } from '../../shared/ProgressBadge.jsx';
import { UnifiedTaskTree } from './UnifiedTaskTreeDrawer.jsx';

const TODO_KIND_LABELS = {
    accept_approve: '完成标准审核',
    report_approve: '进展填报审核',
    completion_approve: '销项归档审批',
    change_approve: '任务变更签批',
    assess_approve: '任务考核审批',
    branch_assign: '指派执行人',
    branch_plan: '确认完成标准',
    branch_returned: '错派退回重派',
    report_fill: '填报工作进展',
    directive: '最新工作要求',
    return_notice: '退回知晓',
};

export function DueApprovalDrawer({
    open,
    initialTab = 'approvals', // 'approvals' | 'cycle'
    filterDeptId = null,
    filterDeptName = '',
    filterCycleMode = 'all', // 'all' | 'undue' | 'done'
    timeScope = 'week',
    todos = [],
    weeklyTasks = [],
    cats = [],
    onClose,
    onOpenTask,
}) {
    const scopeLabel = timeScope === 'all' ? '全量' : '本周';
    const toast = useToast();
    const {
        reload,
        ackingDirectiveId,
        ackDirective,
        ackingNoticeId,
        ackNotice,
    } = useSupData();
    const [tab, setTab] = useState(initialTab);
    const [kw, setKw] = useState('');
    const [onlyExpired, setOnlyExpired] = useState(false);
    const [scopedDeptId, setScopedDeptId] = useState(filterDeptId);
    const [scopedDeptName, setScopedDeptName] = useState(filterDeptName);
    const [cycleMode, setCycleMode] = useState(filterCycleMode);
    const [busyId, setBusyId] = useState(null);
    const [batchBusy, setBatchBusy] = useState(false);
    const [selectedBatchKeys, setSelectedBatchKeys] = useState(() => new Set());

    useEffect(() => {
        if (open) {
            setTab(initialTab);
            setKw('');
            setOnlyExpired(false);
            setScopedDeptId(filterDeptId);
            setScopedDeptName(filterDeptName);
            setCycleMode(filterCycleMode || 'all');
            setSelectedBatchKeys(new Set());
        }
    }, [open, initialTab, filterDeptId, filterDeptName, filterCycleMode]);

    const catById = useMemo(() => {
        const m = new Map();
        for (const c of cats || []) m.set(Number(c.id), c);
        return m;
    }, [cats]);

    const qLower = kw.trim().toLowerCase();
    const expiredTodoCount = useMemo(() => countUniqueExpiredTodoTasks(todos), [todos]);
    const effectiveOnlyExpired = Boolean(onlyExpired && expiredTodoCount > 0);

    const approvalTreeSections = useMemo(() => {
        const items = (todos || [])
            .filter((td) => {
                if (effectiveOnlyExpired && !td.is_expired) return false;
                if (!qLower) return true;
                const hay = `${td.display_code || ''} ${td.code || ''} ${td.title || ''} ${td.dept_name || ''} ${td.category_name || ''}`.toLowerCase();
                return hay.includes(qLower);
            })
            .map((td) => {
                const cat = catById.get(Number(td.category_id));
                const spec = getTodoBatchSpec(td);
                return {
                    ...td,
                    categoryKey: String(td.category_id || cat?.id || td.category_name || 'other'),
                    categoryCode: td.category_code || cat?.code || '',
                    categoryName: td.category_name || cat?.name || '综合督办事项',
                    deptKey: String(td.dept_id || td.dept_name || '0'),
                    deptName: td.dept_name || '主办归口',
                    batchSpec: spec,
                };
            });
        return [{ key: 'undone', hideHeader: true, items }];
    }, [todos, catById, qLower, effectiveOnlyExpired]);

    const visibleApprovalItems = approvalTreeSections[0]?.items || [];

    const batchableSpecMap = useMemo(() => {
        const map = new Map();
        for (const td of visibleApprovalItems) {
            const spec = td.batchSpec || getTodoBatchSpec(td);
            if (spec && !map.has(spec.key)) {
                map.set(spec.key, spec);
            }
        }
        return map;
    }, [visibleApprovalItems]);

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
            if ((todos || []).length <= 1) {
                onClose?.();
            }
        } catch (err) {
            toast?.(err.message || '处理失败', 'danger');
        } finally {
            setBusyId(null);
        }
    };

    const runBatchHandle = async (specs, scopeLabel = '') => {
        if (!specs || !specs.length) return;
        setBatchBusy(true);
        try {
            const res = await executeBatchTodos(specs);
            const cnt = res?.handled_count ?? specs.length;
            toast?.(scopeLabel ? `已一键处理「${scopeLabel}」${cnt} 项待办` : `已批量处理 ${cnt} 项待办`);
            setSelectedBatchKeys(new Set());
            await reload();
            if (cnt >= (todos || []).length && tab === 'approvals') {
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
        if (td.task_id) {
            onOpenTask?.(td.task_id);
        }
    };

    const weeklyTreeSections = useMemo(() => {
        const undone = [];
        const done = [];
        for (const wt of Array.isArray(weeklyTasks) ? weeklyTasks : []) {
            const deptIds = (wt.resp_dept_ids || wt.dept_ids || []).map(Number);
            const rawOrders = Array.isArray(wt.orders) ? wt.orders : [];
            if (scopedDeptId != null) {
                const matchOrders = rawOrders.filter(
                    (o) => Number(o.dept_id || 0) === 0 || Number(o.dept_id) === Number(scopedDeptId),
                );
                if (!deptIds.includes(Number(scopedDeptId)) && matchOrders.length === 0) continue;
            }
            const effOrders =
                scopedDeptId != null
                    ? rawOrders.filter((o) => Number(o.dept_id || 0) === 0 || Number(o.dept_id) === Number(scopedDeptId))
                    : rawOrders;
            const effDone =
                scopedDeptId != null && effOrders.length > 0 ? effOrders.every((o) => o.done) : Boolean(wt.done);
            if (cycleMode === 'undue' && effDone) continue;
            if (cycleMode === 'done' && !effDone) continue;
            if (qLower) {
                const hay = `${wt.display_code || ''} ${wt.code || ''} ${wt.title || ''} ${wt.category_name || ''} ${wt.resp_dept_label || ''}`.toLowerCase();
                if (!hay.includes(qLower)) continue;
            }
            const cat = catById.get(Number(wt.category_id));
            const deptName =
                scopedDeptId != null
                    ? scopedDeptName || effOrders.find((o) => Number(o.dept_id) === Number(scopedDeptId))?.dept_name || wt.resp_dept_label || '主办归口'
                    : wt.resp_dept_label || rawOrders[0]?.dept_name || '主办归口';
            const deptKey =
                scopedDeptId != null
                    ? String(scopedDeptId)
                    : deptIds.length > 0
                      ? deptIds.join('-')
                      : deptName;
            const mapped = {
                ...wt,
                done: effDone,
                orders: effOrders,
                done_orders: effOrders.filter((o) => o.done).length,
                total_orders: effOrders.length || wt.total_orders,
                categoryKey: String(wt.category_id || cat?.id || wt.category_name || 'other'),
                categoryCode: wt.category_code || cat?.code || '',
                categoryName: wt.category_name || cat?.name || '综合督办事项',
                deptKey,
                deptName,
            };
            if (effDone) done.push(mapped);
            else undone.push(mapped);
        }
        return [
            { key: 'undone', label: `${scopeLabel}未办`, items: undone },
            { key: 'done', label: `${scopeLabel}已办`, items: done },
        ];
    }, [weeklyTasks, catById, qLower, scopeLabel, scopedDeptId, scopedDeptName, cycleMode]);

    const renderTodoRow = (td, idx) => {
        const shownCode = displayCode(td);
        const kindLabel =
            td.kind === 'return_notice'
                ? td.ref_stage_label || '退回知晓'
                : td.is_returned
                  ? `${TODO_KIND_LABELS[td.kind] || '待处理'}（已退回）`
                  : TODO_KIND_LABELS[td.kind] || '待处理';
        const roleText = td.role ? ROLE_LABELS[td.role] || '' : '';
        const batchSpec = td.batchSpec;
        const checked = Boolean(batchSpec && selectedBatchKeys.has(batchSpec.key));

        return (
            <div
                key={`${td.kind}-${td.notice_id || td.step_id || td.report_id || td.directive_id || td.task_id || idx}`}
                className={`sup-todo-row${td.is_expired ? ' sup-todo-row--expired' : ''}`}
                style={{ paddingLeft: 10, paddingRight: 10 }}
                onClick={() => handleOpenTodoTarget(td)}
            >
                {allBatchKeys.length > 0 ? (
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
                ) : null}
                <div style={{ minWidth: 0, flex: 1 }}>
                    <div className="q-cell-title">{td.title}</div>
                    <div className="q-cell-meta" style={{ flexWrap: 'wrap' }}>
                        {shownCode ? <span className="sup-meta-seg q-mono">{shownCode}</span> : null}
                        {td.is_expired ? (
                            <span className="sup-meta-seg">
                                <span className="sup-expired-badge" data-testid={`sup-due-expired-${td.step_id || td.task_id}`}>
                                    {td.expired_label || '上周未办 · 已过期'}
                                </span>
                            </span>
                        ) : null}
                        {td.is_first_report ? (
                            <span className="sup-meta-seg">
                                <span className="sup-first-badge" data-testid={`sup-due-first-${td.step_id || td.task_id}`}>
                                    首次 · 请重点核定完成标准
                                </span>
                            </span>
                        ) : null}
                        <span className="sup-meta-seg">
                            <Tag tone={td.kind === 'return_notice' || td.is_returned ? 'warn' : undefined}>{kindLabel}</Tag>
                        </span>
                        {td.kind === 'report_fill' && td.period_end ? (
                            <span className="sup-meta-seg q-mono">{`截止 ${td.period_end}`}</span>
                        ) : null}
                        {roleText ? <span className="sup-meta-seg">{roleText}</span> : null}
                        {td.progress_pct != null ? (
                            <span className="sup-meta-seg">
                                <ProgressBadge pct={td.progress_pct} size="sm" showTrack={false} />
                            </span>
                        ) : null}
                    </div>
                    {td.kind === 'accept_approve' && (td.branch_standard || td.progress_note) ? (
                        <div style={{ display: 'flex', flexDirection: 'column', gap: 3, marginTop: 4 }}>
                            {td.branch_standard ? (
                                <div className="q-subtle">
                                    {`拟定标准：${td.branch_standard.length > 80 ? `${td.branch_standard.slice(0, 80)}…` : td.branch_standard}`}
                                </div>
                            ) : null}
                            {td.progress_note ? (
                                <div className="q-subtle">
                                    {`首次进展：${td.progress_note.length > 72 ? `${td.progress_note.slice(0, 72)}…` : td.progress_note}`}
                                </div>
                            ) : null}
                        </div>
                    ) : null}
                    {(td.kind === 'report_approve' || td.kind === 'completion_approve') &&
                    (td.report_status || td.progress_note) ? (
                        <div className="q-subtle">
                            {[
                                td.report_status || null,
                                td.progress_note
                                    ? td.progress_note.length > 72
                                        ? `${td.progress_note.slice(0, 72)}…`
                                        : td.progress_note
                                    : null,
                            ]
                                .filter(Boolean)
                                .join(' · ')}
                        </div>
                    ) : null}
                    {(td.kind === 'change_approve' || td.kind === 'assess_approve') &&
                    (td.reason || td.detail || td.comment || td.progress_note) ? (
                        <div className="q-subtle">
                            {`${td.kind === 'change_approve' ? '变更说明：' : '考核说明：'}${String(
                                td.reason || td.detail || td.comment || td.progress_note,
                            ).slice(0, 88)}`}
                        </div>
                    ) : null}
                    {td.kind === 'directive' && td.text ? (
                        <div className="q-subtle">{`${uName(td.author)}：${td.text}`}</div>
                    ) : null}
                    {td.kind === 'return_notice' ? (
                        <div className="q-subtle" style={{ color: 'var(--q-warning)' }}>
                            {`${td.actor_name || uName(td.actor)}退回：${td.comment || '请及时关注整改进展'}`}
                        </div>
                    ) : null}
                    {td.kind !== 'return_notice' && td.bounced_comment ? (
                        <div className="q-subtle" style={{ color: 'var(--q-warning)' }}>
                            {`${td.bounced_by ? `${uName(td.bounced_by)}退回：` : '退回意见：'}${td.bounced_comment}`}
                        </div>
                    ) : null}
                </div>
                <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexShrink: 0 }} onClick={(e) => e.stopPropagation()}>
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
                    {td.kind === 'return_notice' && td.notice_id ? (
                        <Button
                            size="sm"
                            variant="primary"
                            busy={ackingNoticeId === td.notice_id}
                            data-testid={`sup-due-notice-ack-${td.notice_id}`}
                            onClick={async () => {
                                await ackNotice(td.notice_id);
                                if ((todos || []).length <= 1) onClose?.();
                            }}
                        >
                            知晓
                        </Button>
                    ) : null}
                    {td.kind === 'directive' && td.directive_id ? (
                        <Button
                            size="sm"
                            variant="primary"
                            busy={ackingDirectiveId === td.directive_id}
                            onClick={async () => {
                                await ackDirective(td.directive_id);
                                if ((todos || []).length <= 1) onClose?.();
                            }}
                        >
                            知晓
                        </Button>
                    ) : null}
                    <Button
                        size="sm"
                        variant="secondary"
                        onClick={() => handleOpenTodoTarget(td)}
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
                style={{ paddingLeft: 10, paddingRight: 10 }}
                data-testid={`sup-weekly-task-row-${wt.task_id}`}
                onClick={() => {
                    onClose?.();
                    onOpenTask?.(wt.task_id);
                }}
            >
                <div style={{ minWidth: 0, flex: 1, display: 'flex', flexDirection: 'column', gap: 6 }}>
                    <div className="q-cell-title">{wt.title}</div>
                    <div className="q-cell-meta" style={{ flexWrap: 'wrap' }}>
                        {shownCode ? <span className="sup-meta-seg q-mono">{shownCode}</span> : null}
                        <span className="sup-meta-seg">
                            <StatusDot
                                tone={wt.done ? 'done' : 'warn'}
                                label={
                                    wt.done
                                        ? `${scopeLabel}已办（${wt.done_orders}/${wt.total_orders} 支线）`
                                        : `${scopeLabel}未办（已完成 ${wt.done_orders}/${wt.total_orders} 支线）`
                                }
                            />
                        </span>
                    </div>
                    {(wt.orders || []).length > 0 ? (
                        <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                            {wt.orders.map((ord, oIdx) => (
                                <Tag key={`${ord.order_type}-${ord.dept_id}-${oIdx}`} tone={ord.done ? 'ok' : 'warn'}>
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
                        onClose?.();
                        onOpenTask?.(wt.task_id);
                    }}
                >
                    查看
                </Button>
            </div>
        );
    };

    const allSelected =
        allBatchKeys.length > 0 && validSelectedSpecs.length === allBatchKeys.length;
    const weeklyDisplayCount = weeklyTreeSections.reduce((acc, s) => acc + (s.items?.length || 0), 0);
    const todoTaskCount = countUniqueTodoTasks(todos);

    return (
        <Drawer
            open={open}
            size="l"
            title={
                tab === 'approvals'
                    ? '待我处理'
                    : scopedDeptName
                      ? `${scopedDeptName} · ${scopeLabel}${cycleMode === 'undue' ? '未办' : cycleMode === 'done' ? '已办' : '应办'}`
                      : `${scopeLabel}已办 / 应办`
            }
            onClose={onClose}
            testId="sup-due-approval-drawer"
            holdBar={
                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 10, flexWrap: 'wrap', width: '100%' }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                        <Segmented
                            items={[
                                { value: 'approvals', label: '待我处理', count: todoTaskCount },
                                { value: 'cycle', label: `${scopeLabel}应办`, count: weeklyDisplayCount },
                            ]}
                            value={tab}
                            onChange={setTab}
                            testId="sup-due-drawer-tabs"
                        />
                        {tab === 'cycle' && (scopedDeptId != null || cycleMode !== 'all') ? (
                            <Tag
                                tone="brand"
                                onRemove={() => {
                                    setScopedDeptId(null);
                                    setScopedDeptName('');
                                    setCycleMode('all');
                                }}
                            >
                                {[
                                    scopedDeptName || '',
                                    cycleMode === 'undue' ? `仅看${scopeLabel}未办` : cycleMode === 'done' ? `仅看${scopeLabel}已办` : '',
                                ]
                                    .filter(Boolean)
                                    .join(' · ')}
                            </Tag>
                        ) : null}
                        {tab === 'approvals' && expiredTodoCount > 0 ? (
                            <Button
                                size="sm"
                                variant={effectiveOnlyExpired ? 'primary' : 'secondary'}
                                onClick={() => setOnlyExpired((v) => !v)}
                                data-testid="sup-due-only-expired-btn"
                            >
                                {`仅看已过期（${expiredTodoCount}）`}
                            </Button>
                        ) : null}
                    </div>
                    <SearchInput
                        value={kw}
                        onChange={setKw}
                        placeholder="搜索任务或部门…"
                        className="sup-search"
                        data-testid="sup-due-search"
                    />
                </div>
            }
            footer={
                tab === 'approvals' && visibleApprovalItems.length > 0 && allBatchKeys.length > 0 ? (
                    <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', width: '100%', gap: 10, flexWrap: 'wrap' }}>
                        <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                            <Button
                                size="sm"
                                variant="secondary"
                                onClick={() =>
                                    setSelectedBatchKeys(allSelected ? new Set() : new Set(allBatchKeys))
                                }
                                data-testid="sup-due-select-all"
                            >
                                {allSelected
                                    ? '清空已选'
                                    : allBatchKeys.length < visibleApprovalItems.length
                                      ? `全选可批量项（${allBatchKeys.length}）`
                                      : `全选（${allBatchKeys.length}）`}
                            </Button>
                            <span className="q-subtle">
                                {validSelectedSpecs.length > 0
                                    ? `已勾选 ${validSelectedSpecs.length} / ${allBatchKeys.length} 项`
                                    : allBatchKeys.length > 1
                                      ? '可勾选左侧复选框，或直接在类别/部门行点击「一键处理」'
                                      : '勾选左侧复选框后点击右侧按钮一键处理'}
                            </span>
                        </div>
                        <Button
                            variant="primary"
                            busy={batchBusy}
                            disabled={validSelectedSpecs.length === 0}
                            onClick={() => runBatchHandle(validSelectedSpecs)}
                            data-testid="sup-weekly-batch-approve"
                        >
                            {validSelectedSpecs.length > 0
                                ? `批量处理已选（${validSelectedSpecs.length}）`
                                : '批量处理已选'}
                        </Button>
                    </div>
                ) : null
            }
        >
            {tab === 'approvals' ? (
                <UnifiedTaskTree
                    key="approvals"
                    sections={approvalTreeSections}
                    forceExpandAll={Boolean(qLower || effectiveOnlyExpired)}
                    selectedBatchKeys={selectedBatchKeys}
                    onToggleBatchKeys={toggleSelectGroupKeys}
                    onQuickBatchHandle={runBatchHandle}
                    batchBusy={batchBusy}
                    renderRow={renderTodoRow}
                    emptyTitle="当前没有待我处理的事项"
                    emptyDesc="完成标准审核、进展审核、销项归档、变更签批及最新要求等事项会实时汇集在此处。"
                    testId="sup-due-approvals-tree"
                />
            ) : (
                <UnifiedTaskTree
                    key="cycle"
                    sections={weeklyTreeSections}
                    forceExpandAll={Boolean(qLower || scopedDeptId != null)}
                    renderRow={renderWeeklyTaskRow}
                    emptyTitle={`${scopeLabel}暂无应办任务`}
                    emptyDesc="当前筛选口径下没有需要跟进或审签的督办事项。"
                    testId="sup-due-weekly-tree"
                />
            )}
        </Drawer>
    );
}
