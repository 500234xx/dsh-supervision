import React, { useMemo } from 'react';
import { Button, DataTable, StatusDot } from '@dsh-web/ui';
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

    const columns = useMemo(() => {
        const base = [];
        if (canBatchSelect) {
            base.push({
                key: 'select',
                title: (
                    <label
                        className="q-check"
                        onClick={(e) => e.stopPropagation()}
                        title="全选当前筛选结果"
                    >
                        <input
                            type="checkbox"
                            checked={allSelected}
                            onChange={(e) => onToggleSelectAll?.(e.target.checked, rowIds)}
                            aria-label="全选当前列表任务"
                            data-testid="sup-ledger-select-all"
                        />
                    </label>
                ),
                width: 40,
                render: (row) => {
                    const checked = Boolean(selectedIds?.has(row.id));
                    return (
                        <label
                            className="q-check"
                            onClick={(e) => e.stopPropagation()}
                        >
                            <input
                                type="checkbox"
                                checked={checked}
                                onChange={(e) => onToggleSelect?.(row.id, e.target.checked)}
                                aria-label={`选择任务 ${displayCode(row)}`}
                                data-testid={`sup-ledger-sel-${row.id}`}
                            />
                        </label>
                    );
                },
            });
        }
        base.push(
            {
                key: 'title',
                title: '事项',
                render: (row) => {
                    const shown = displayCode(row);
                    const cls = isInspector
                        ? [row.l1_name, row.l2_name, row.l3_name].filter(Boolean).join(' / ')
                        : '';
                    return (
                        <div>
                            <div className="q-cell-title">{row.title}</div>
                            <div className="q-cell-meta">
                                <span className="q-mono">{shown}</span>
                                {row.category_name ? (
                                    <>
                                        <span>·</span>
                                        <span>{row.category_name}</span>
                                    </>
                                ) : null}
                                {cls ? (
                                    <>
                                        <span>·</span>
                                        <span>{cls}</span>
                                    </>
                                ) : null}
                                {row.included === false ? (
                                    <>
                                        <span>·</span>
                                        <span>未计入统计</span>
                                    </>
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
                width: '21%',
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
                priority: 3,
                width: '14%',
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
                            <div className="q-mono">{row.deadline}</div>
                            {sub ? <div className="q-cell-meta">{sub}</div> : null}
                        </div>
                    );
                },
            },
            {
                key: 'status',
                title: '状态与当前责任',
                width: '22%',
                render: (row) => {
                    const stMeta = resolveTaskStatusMeta(row, today);
                    const holdText = formatHoldSummary(row);
                    const coopLag = getActiveCoopLagDepts(row);
                    return (
                        <div style={{ display: 'flex', flexDirection: 'column', gap: 3 }}>
                            <div>
                                <StatusDot tone={stMeta.tone} label={stMeta.label} />
                                {row.progress_pct != null && row.stage !== 'archived' ? (
                                    <span className="q-subtle" style={{ marginLeft: 8 }}>
                                        {Math.round(row.progress_pct)}%
                                    </span>
                                ) : null}
                            </div>
                            {holdText ? <div className="q-cell-meta">{holdText}</div> : null}
                            {coopLag.length > 0 ? (
                                <div>
                                    <StatusDot tone="warn" label={`配合滞后：${coopLag.join('、')}`} />
                                </div>
                            ) : null}
                        </div>
                    );
                },
            },
            {
                key: 'actions',
                title: '',
                isActions: true,
                alwaysShowActions: (row) => todoTaskIds.has(row.id) || Boolean(row.held_info?.is_me),
                render: (row) => {
                    const isMine = todoTaskIds.has(row.id) || Boolean(row.held_info?.is_me);
                    return (
                        <div onClick={(e) => e.stopPropagation()}>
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
    }, [allSelected, canBatchSelect, deptNames, isInspector, onOpenTask, onToggleSelect, onToggleSelectAll, rowIds, selectedIds, today, todoTaskIds]);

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
