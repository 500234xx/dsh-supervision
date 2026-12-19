// 驾驶舱高频面板：本周各部门应办 / 已办 / 未办实时督导榜（按任务维度统计 · 琥珀橘色降噪）
import React, { useMemo } from 'react';
import { Button, EmptyState, Tag } from '@dsh-web/ui';

export function CycleDeptPanel({
    weeklyTasks = [],
    timeScope = 'week',
    depts = [],
    scopeDeptId = null,
    onInspectDeptCycle,
}) {
    const scopeLabel = timeScope === 'all' ? '全量' : '本周';
    const rows = useMemo(() => {
        const map = new Map();
        const ensureDept = (did, fallbackName, sortNo = null) => {
            if (!map.has(did)) {
                map.set(did, {
                    deptId: did,
                    deptName: fallbackName || (did === 0 ? '待分配归口' : `#${did}`),
                    sortNo: sortNo != null ? Number(sortNo) : did === 0 ? 999999 : 50000,
                    total: 0,
                    done: 0,
                    undue: 0,
                    taskIds: new Set(),
                    undueTaskIds: new Set(),
                });
            }
            return map.get(did);
        };
        for (const d of depts || []) {
            ensureDept(Number(d.id), d.name, d.sort_no != null ? Number(d.sort_no) : 1000);
        }

        for (const wt of weeklyTasks || []) {
            const byDept = new Map();
            let hasGlobalUndue = false;
            for (const ord of wt.orders || []) {
                const did = Number(ord.dept_id || 0);
                if (did === 0) {
                    if (!ord.done) hasGlobalUndue = true;
                    continue;
                }
                if (scopeDeptId != null && did !== Number(scopeDeptId)) continue;
                if (!byDept.has(did)) {
                    byDept.set(did, { name: ord.dept_name, allDone: true });
                }
                if (!ord.done) {
                    byDept.get(did).allDone = false;
                }
            }
            if (byDept.size === 0) {
                for (const didRaw of wt.resp_dept_ids || []) {
                    const did = Number(didRaw);
                    if (scopeDeptId != null && did !== Number(scopeDeptId)) continue;
                    byDept.set(did, { name: null, allDone: Boolean(wt.done) });
                }
            }
            if (hasGlobalUndue) {
                for (const st of byDept.values()) {
                    st.allDone = false;
                }
            }
            for (const [did, st] of byDept.entries()) {
                const rec = ensureDept(did, st.name);
                if (!rec.taskIds.has(wt.task_id)) {
                    rec.taskIds.add(wt.task_id);
                    rec.total += 1;
                    if (st.allDone) rec.done += 1;
                    else {
                        rec.undue += 1;
                        rec.undueTaskIds.add(wt.task_id);
                    }
                }
            }
        }
        return [...map.values()]
            .filter((r) => r.total > 0)
            .sort(
                (a, b) =>
                    (Number(a.deptId) === 0 ? 1 : 0) - (Number(b.deptId) === 0 ? 1 : 0) ||
                    a.sortNo - b.sortNo ||
                    Number(a.deptId) - Number(b.deptId),
            );
    }, [weeklyTasks, depts, scopeDeptId]);

    const summary = useMemo(() => {
        const total = (weeklyTasks || []).length;
        const done = (weeklyTasks || []).filter((wt) => Boolean(wt.done)).length;
        const undue = Math.max(0, total - done);
        const deptSum = rows.reduce((acc, r) => acc + r.total, 0);
        return { total, done, undue, deptSum };
    }, [weeklyTasks, rows]);

    return (
        <div className="sup-panel" data-testid="sup-ck-cycle-dept">
            <div className="sup-panel__head">
                <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                    <span className="sup-panel__title">{`${scopeLabel}应办 / 未办督导榜`}</span>
                    {summary.total > 0 && summary.undue === 0 ? <Tag>全部已办</Tag> : null}
                </div>
                <span className="q-subtle">点击部门或未办数直查明细</span>
            </div>

            <div className="q-cell-meta" style={{ justifyContent: 'space-between' }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
                    <span className="sup-legend-item">
                        <span className="sup-legend-swatch sup-legend-swatch--done" />
                        {`已办 ${summary.done}`}
                    </span>
                    <span className="sup-legend-item">
                        <span className="sup-legend-swatch sup-legend-swatch--overdue" />
                        {`未办 ${summary.undue}`}
                    </span>
                </div>
                <span className="q-subtle">
                    {summary.total > 0 && summary.deptSum > summary.total
                        ? `${scopeLabel}应办共 ${summary.total} 项任务（按任务去重，联合主办分部门列示）`
                        : `${scopeLabel}应办共 ${summary.total} 项任务`}
                </span>
            </div>

            {rows.length === 0 ? (
                <EmptyState
                    icon="checkCircle"
                    title={`当前暂无${scopeLabel}应办事项`}
                    desc="任务立项生效后将自动按周期或专责发起纳入应办监控。"
                />
            ) : (
                <>
                    <div className="sup-rank-list" style={{ maxHeight: 248, overflowY: 'auto' }}>
                    {rows.map((r) => {
                        const doneW = r.total > 0 ? (r.done / r.total) * 100 : 0;
                        const undueW = r.total > 0 ? (r.undue / r.total) * 100 : 0;
                        return (
                            <div
                                key={r.deptId}
                                className="sup-rank-row sup-rank-row--cycle"
                                onClick={() => onInspectDeptCycle?.(r, 'all')}
                                data-testid={`sup-ck-cycle-row-${r.deptId}`}
                            >
                                <span className="sup-rank-row__name" title={r.deptName}>
                                    {r.deptName}
                                </span>

                                <div style={{ minWidth: 0 }}>
                                    <div className="sup-rank-track" style={{ width: '100%' }}>
                                        {doneW > 0 ? (
                                            <div
                                                className="sup-rank-seg--done"
                                                style={{ width: `${doneW}%` }}
                                                title={`已办 ${r.done} 项（点击查看）`}
                                                onClick={(e) => {
                                                    e.stopPropagation();
                                                    onInspectDeptCycle?.(r, 'done');
                                                }}
                                            />
                                        ) : null}
                                        {undueW > 0 ? (
                                            <div
                                                className="sup-rank-seg--overdue"
                                                style={{ width: `${undueW}%` }}
                                                title={`未办 ${r.undue} 项（点击查看）`}
                                                onClick={(e) => {
                                                    e.stopPropagation();
                                                    onInspectDeptCycle?.(r, 'undue');
                                                }}
                                            />
                                        ) : null}
                                    </div>
                                </div>

                                <span className="q-mono q-subtle sup-rank-count">
                                    {`${r.done}/${r.total}`}
                                </span>

                                <div className="sup-rank-row__right">
                                    {r.undue > 0 ? (
                                        <Button
                                            size="sm"
                                            variant="secondary"
                                            className="sup-pill-btn sup-pill-btn--warn"
                                            onClick={(e) => {
                                                e.stopPropagation();
                                                onInspectDeptCycle?.(r, 'undue');
                                            }}
                                            data-testid={`sup-ck-cycle-undue-${r.deptId}`}
                                        >
                                            {`未办 ${r.undue}`}
                                        </Button>
                                    ) : (
                                        <span className="q-subtle" style={{ fontSize: 'var(--q-fs-caption)' }}>已清零</span>
                                    )}
                                </div>
                            </div>
                        );
                    })}
                    </div>
                    {rows.length > 5 ? (
                        <div className="sup-panel-scroll-hint">{`共 ${rows.length} 个部门（上下滚动查看全部）`}</div>
                    ) : null}
                </>
            )}
        </div>
    );
}
