import React, { useMemo } from 'react';
import { Button, CheckControl, DataTable, StatusDot, Tag } from '@dsh-web/ui';
import {
    daysUntil,
    getActiveCoopLagDepts,
    isTaskEffectivelyDone,
    resolveTaskStatusMeta,
    STAGE_LABELS,
    todayIsoCn,
} from '../../lib/status.js';
import { displayCode, formatHoldSummary } from '../../lib/helpers.js';

export function LedgerTable({
    rows,
    loading,
    error,
    onRetry,
    isInspector = true,
    canBatchSelect = false,
    selectedIds,
    onToggleSelect,
    onToggleSelectAll,
    deptNames,
    todoTaskIds,
    onOpenTask,
    emptyAction,
}) {
    const today = todayIsoCn();
    const rowIds = useMemo(() => (rows || []).map((r) => r.id), [rows]);
    const allSelected = Boolean(
        canBatchSelect &&
            rowIds.length > 0 &&
            selectedIds &&
            rowIds.every((id) => selectedIds.has(id)),
    );
    const someSelected = Boolean(
        canBatchSelect &&
            rowIds.length > 0 &&
            selectedIds &&
            rowIds.some((id) => selectedIds.has(id)),
    );

    const columns = useMemo(() => {
        const base = [];
        if (canBatchSelect) {
            base.push({
                key: 'select',
                className: 'q-col-check',
                title: (
                    <div
                        className="sup-check-cell"
                        onClick={(e) => e.stopPropagation()}
                        title="全选当前筛选结果"
                    >
                        <CheckControl
                            checked={allSelected}
                            indeterminate={someSelected && !allSelected}
                            onChange={(val) => onToggleSelectAll?.(val, rowIds)}
                            label="全选当前列表任务"
                            testId="sup-ledger-select-all"
                        />
                    </div>
                ),
                width: 40,
                render: (row) => {
                    const checked = Boolean(selectedIds?.has(row.id));
                    return (
                        <div
                            className="sup-check-cell"
                            onClick={(e) => e.stopPropagation()}
                        >
                            <CheckControl
                                checked={checked}
                                onChange={(val) => onToggleSelect?.(row.id, val)}
                                label={`选择任务 ${displayCode(row)}`}
                                testId={`sup-ledger-sel-${row.id}`}
                            />
                        </div>
                    );
                },
            });
        }
        base.push(
            {
                key: 'title',
                title: '事项',
                className: 'q-col-main',
                minWidth: 280,
                render: (row) => {
                    const shown = displayCode(row);
                    const cls = isInspector
                        ? [row.l1_name, row.l2_name, row.l3_name].filter(Boolean).join(' / ')
                        : '';
                    return (
                        <div>
                            <div className="q-cell-title">{row.title}</div>
                            <div className="q-cell-meta">
                                <span className="sup-meta-seg q-mono">{shown}</span>
                                {row.category_name ? (
                                    <span className="sup-meta-seg">{row.category_name}</span>
                                ) : null}
                                {cls ? (
                                    <span className="sup-meta-seg">{cls}</span>
                                ) : null}
                                {row.included === false ? (
                                    <span className="sup-meta-seg">未纳入督办</span>
                                ) : null}
                            </div>
                        </div>
                    );
                },
            },
            {
                key: 'depts',
                title: '主办 / 配合',
                priority: 2,
                width: '20%',
                render: (row) => {
                    const respNames = (row.dept_ids || []).map((id) => deptNames[id] || `#${id}`).join('、');
                    const coopNames = (row.coop_ids || []).map((id) => deptNames[id] || `#${id}`).join('、');
                    return (
                        <div>
                            <div style={{ color: 'var(--q-text-1)' }}>{respNames || '—'}</div>
                            {coopNames ? (
                                <div className="q-cell-meta">
                                    <span>配合：{coopNames}</span>
                                </div>
                            ) : null}
                        </div>
                    );
                },
            },
            {
                key: 'deadline',
                title: '完成时限',
                className: 'sup-col-date',
                priority: 3,
                width: '13%',
                render: (row) => {
                    if (!row.deadline) return <span className="q-muted">—</span>;
                    const done = isTaskEffectivelyDone(row);
                    const diff = done ? null : daysUntil(row.deadline, today);
                    let sub = STAGE_LABELS[row.stage] || '';
                    if (!done && diff != null) {
                        if (diff < 0) sub = `超期 ${Math.abs(diff)} 天`;
                        else if (diff === 0) sub = '今日到期';
                        else if (diff <= 7) sub = `剩 ${diff} 天`;
                    }
                    return (
                        <div>
                            <div className="q-mono q-nowrap">{row.deadline}</div>
                            {sub ? <div className="q-cell-meta q-nowrap">{sub}</div> : null}
                        </div>
                    );
                },
            },
            {
                key: 'status',
                title: '状态与当前责任',
                className: 'sup-col-status',
                width: '22%',
                render: (row) => {
                    const stMeta = resolveTaskStatusMeta(row, today);
                    const holdText = formatHoldSummary(row);
                    const coopLag = getActiveCoopLagDepts(row);
                    const pct =
                        row.progress_pct != null
                            ? Math.max(0, Math.min(100, Math.round(Number(row.progress_pct) || 0)))
                            : null;
                    const msTotal =
                        Number(
                            row.milestone_total_count ??
                                (Array.isArray(row.milestones) ? row.milestones.length : 0),
                        ) || 0;
                    const msDone =
                        Number(
                            row.milestone_done_count ??
                                (Array.isArray(row.milestones)
                                    ? row.milestones.filter((m) => m?.done).length
                                    : 0),
                        ) || 0;
                    const msOverdue = Boolean(row.milestone_overdue);
                    return (
                        <div style={{ display: 'flex', flexDirection: 'column', gap: 3 }}>
                            <div className="sup-status-line">
                                <StatusDot tone={stMeta.tone} label={stMeta.label} />
                                {pct != null && row.stage !== 'archived' ? (
                                    <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                                        <span
                                            className="sup-mr-mini-track"
                                            style={{ display: 'block', width: 56 }}
                                            aria-hidden="true"
                                        >
                                            <span
                                                className="sup-mr-mini-fill"
                                                style={{ display: 'block', width: `${pct}%` }}
                                            />
                                        </span>
                                        <span className="q-subtle q-mono">{pct}%</span>
                                    </span>
                                ) : null}
                                {msTotal > 0 ? (
                                    <Tag
                                        className="sup-milestone-badge"
                                        tone={msOverdue ? 'warn' : msDone >= msTotal ? 'ok' : undefined}
                                    >
                                        {`节点 ${msDone}/${msTotal}`}
                                    </Tag>
                                ) : null}
                            </div>
                            {msOverdue && stMeta.label !== '里程碑滞后' ? (
                                <div>
                                    <StatusDot tone="warn" label="里程碑滞后" />
                                </div>
                            ) : null}
                            {holdText ? <div className="q-cell-meta">{holdText}</div> : null}
                            {coopLag.length > 0 ? (
                                <div>
                                    <StatusDot
                                        tone="warn"
                                        label={
                                            coopLag.length > 2
                                                ? `配合滞后：${coopLag.slice(0, 2).join('、')}等${coopLag.length}个部门`
                                                : `配合滞后：${coopLag.join('、')}`
                                        }
                                    />
                                </div>
                            ) : null}
                        </div>
                    );
                },
            },
            {
                key: 'actions',
                title: '操作',
                width: 92,
                isActions: true,
                alwaysShowActions: true,
                render: (row) => {
                    const isMine = todoTaskIds.has(row.id) || Boolean(row.held_info?.is_me);
                    return (
                        <div className="q-actions" onClick={(e) => e.stopPropagation()}>
                            {isMine ? (
                                <Button
                                    size="sm"
                                    variant="secondary"
                                    data-testid={`sup-act-${row.id}`}
                                    onClick={() => onOpenTask(row.id)}
                                >
                                    处理
                                </Button>
                            ) : (
                                <Button
                                    size="sm"
                                    variant="ghost"
                                    data-testid={`sup-view-${row.id}`}
                                    onClick={() => onOpenTask(row.id)}
                                >
                                    查看
                                </Button>
                            )}
                        </div>
                    );
                },
            },
        );
        return base;
    }, [allSelected, canBatchSelect, deptNames, isInspector, onOpenTask, onToggleSelect, onToggleSelectAll, rowIds, selectedIds, someSelected, today, todoTaskIds]);

    return (
        <DataTable
            columns={columns}
            rows={rows}
            rowKey="id"
            loading={loading}
            error={error}
            onRetry={onRetry}
            onRowClick={(row) => onOpenTask(row.id)}
            emptyTitle="当前筛选下暂无督办事项"
            emptyDesc="可切换上方状态总览卡片，或点击右上角新建与导入督办任务。"
            emptyAction={emptyAction}
            ariaLabel="督办事项台账"
            testId="sup-ledger-table"
        />
    );
}
