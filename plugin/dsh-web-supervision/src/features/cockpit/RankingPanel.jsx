// 部门履约排行面板：标题内聚「主办履约 | 配合协同」切换，每行右侧配显式「下钻 ›」按钮，下钻态支持一键面包屑返回全公司排行
import React, { useMemo } from 'react';
import { Button, EmptyState, Segmented, StatusDot } from '@dsh-web/ui';
import { isTaskEffectivelyDone } from '../../lib/status.js';

function isBranchDone(b, taskDone) {
    if (taskDone || b.done) return true;
    if (b.line_status === 'line_completed' || b.line_status === 'archived') return true;
    if (b.progress_pct != null && Number(b.progress_pct) >= 100) return true;
    return false;
}

export function RankingPanel({
    tasks = [],
    depts = [],
    roleMode = 'resp',
    onRoleModeChange,
    scopeDeptId = null,
    drilledDeptName = null,
    onExitDrill,
    restrictToDepts = false,
    selectedDeptId = null,
    selectedExecutor = null,
    onSelectDept,
    onDrillDept,
    onSelectExecutor,
}) {
    const rows = useMemo(() => {
        if (scopeDeptId) {
            const byExec = new Map();
            for (const t of tasks) {
                const tDone = isTaskEffectivelyDone(t);
                const brs = roleMode === 'coop' ? t.coop_branches || [] : t.resp_branches || [];
                for (const b of brs) {
                    if (Number(b.dept_id) !== Number(scopeDeptId)) continue;
                    const key = b.executor || '__unassigned__';
                    const name = b.executor_name || '待指派';
                    if (!byExec.has(key)) {
                        byExec.set(key, { key, name, done: 0, normal: 0, overdue: 0, total: 0 });
                    }
                    const rec = byExec.get(key);
                    rec.total += 1;
                    if (isBranchDone(b, tDone)) rec.done += 1;
                    else if (b.overdue) rec.overdue += 1;
                    else rec.normal += 1;
                }
            }
            return [...byExec.values()].sort((a, b) => b.total - a.total || b.overdue - a.overdue);
        }

        const byDept = new Map();
        for (const d of depts) {
            byDept.set(d.id, { key: d.id, name: d.name, done: 0, normal: 0, overdue: 0, total: 0 });
        }
        for (const t of tasks) {
            const tDone = isTaskEffectivelyDone(t);
            const brs = roleMode === 'coop' ? t.coop_branches || [] : t.resp_branches || [];
            for (const b of brs) {
                if (!byDept.has(b.dept_id)) {
                    if (restrictToDepts) continue;
                    byDept.set(b.dept_id, { key: b.dept_id, name: b.dept_name, done: 0, normal: 0, overdue: 0, total: 0 });
                }
                const rec = byDept.get(b.dept_id);
                rec.total += 1;
                if (isBranchDone(b, tDone)) rec.done += 1;
                else if (b.overdue) rec.overdue += 1;
                else rec.normal += 1;
            }
        }
        return [...byDept.values()]
            .filter((r) => r.total > 0)
            .sort((a, b) => b.total - a.total || b.overdue - a.overdue);
    }, [tasks, depts, roleMode, scopeDeptId, restrictToDepts]);

    const maxTotal = useMemo(
        () => rows.reduce((acc, r) => Math.max(acc, r.total), 1),
        [rows],
    );

    return (
        <div className="sup-panel" data-testid="sup-ck-ranking">
            <div className="sup-panel__head">
                <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                    {scopeDeptId && onExitDrill ? (
                        <>
                            <Button
                                size="sm"
                                variant="ghost"
                                icon="arrowLeft"
                                onClick={onExitDrill}
                                data-testid="sup-ck-drill-back"
                            >
                                全公司排行
                            </Button>
                            <span className="q-sep">/</span>
                            <span className="sup-panel__title">{`${drilledDeptName || '部门'} · 执行人履约明细`}</span>
                        </>
                    ) : (
                        <span className="sup-panel__title">
                            {scopeDeptId ? '部门执行人承接分布' : '部门履约排行'}
                        </span>
                    )}
                </div>

                {onRoleModeChange ? (
                    <Segmented
                        items={[
                            { value: 'resp', label: '主办履约' },
                            { value: 'coop', label: '配合协同' },
                        ]}
                        value={roleMode}
                        onChange={onRoleModeChange}
                        testId="sup-ck-role-mode"
                    />
                ) : null}
            </div>

            <div className="q-cell-meta" style={{ justifyContent: 'space-between' }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
                    <StatusDot tone="active" label="已完成" />
                    <StatusDot tone="done" label="推进中" />
                    <StatusDot tone="danger" label="超期滞后" />
                </div>
                <span className="q-subtle">
                    {scopeDeptId ? '点击执行人筛选下方明细表' : '点击部门筛选下方表格，点「下钻」查看执行人'}
                </span>
            </div>

            {rows.length === 0 ? (
                <EmptyState
                    icon="inbox"
                    title="当前范围暂无支线数据"
                    desc="可切换「主办履约 / 配合协同」或调整上方筛选条件。"
                />
            ) : (
                <div className="sup-rank-list" style={{ maxHeight: 210, overflowY: 'auto' }}>
                    {rows.map((r) => {
                        const isSel = scopeDeptId
                            ? selectedExecutor === r.key
                            : selectedDeptId != null && Number(selectedDeptId) === Number(r.key);
                        const hasAnySel = scopeDeptId ? selectedExecutor != null : selectedDeptId != null;
                        const pctScale = Math.max(8, Math.round((r.total / maxTotal) * 100));
                        const doneW = r.total > 0 ? (r.done / r.total) * 100 : 0;
                        const normW = r.total > 0 ? (r.normal / r.total) * 100 : 0;
                        const overW = r.total > 0 ? (r.overdue / r.total) * 100 : 0;

                        return (
                            <div
                                key={String(r.key)}
                                className="sup-rank-row"
                                data-selected={isSel ? 'true' : undefined}
                                data-dimmed={hasAnySel && !isSel ? 'true' : undefined}
                                onClick={() => {
                                    if (scopeDeptId) {
                                        onSelectExecutor?.(isSel ? null : r.key);
                                    } else {
                                        onSelectDept?.(isSel ? null : Number(r.key));
                                    }
                                }}
                            >
                                <span className="sup-rank-row__name" title={r.name}>
                                    {r.name}
                                </span>

                                <div style={{ display: 'flex', alignItems: 'center', gap: 8, minWidth: 0 }}>
                                    <div style={{ flex: 1, minWidth: 0 }}>
                                        <div className="sup-rank-track" style={{ width: `${pctScale}%` }}>
                                            {doneW > 0 ? (
                                                <div className="sup-rank-seg--done" style={{ width: `${doneW}%` }} />
                                            ) : null}
                                            {normW > 0 ? (
                                                <div className="sup-rank-seg--normal" style={{ width: `${normW}%` }} />
                                            ) : null}
                                            {overW > 0 ? (
                                                <div className="sup-rank-seg--overdue" style={{ width: `${overW}%` }} />
                                            ) : null}
                                        </div>
                                    </div>
                                    <span className="q-mono q-subtle" style={{ fontSize: 'var(--q-fs-caption)', flexShrink: 0 }}>
                                        {`${r.total}项`}
                                        {r.overdue > 0 ? (
                                            <span style={{ color: 'var(--q-danger)', marginLeft: 4 }}>
                                                {`超${r.overdue}`}
                                            </span>
                                        ) : null}
                                    </span>
                                </div>

                                <div className="sup-rank-row__right" onClick={(e) => e.stopPropagation()}>
                                    {!scopeDeptId && onDrillDept ? (
                                        <Button
                                            size="sm"
                                            variant="ghost"
                                            onClick={() => onDrillDept(Number(r.key))}
                                            data-testid={`sup-ck-drill-${r.key}`}
                                        >
                                            下钻 ›
                                        </Button>
                                    ) : null}
                                </div>
                            </div>
                        );
                    })}
                </div>
            )}
        </div>
    );
}
