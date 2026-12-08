// 驾驶舱高频面板：本周各部门应办 / 已办 / 未办实时督导榜（按任务维度统计）
import React, { useMemo } from 'react';
import { Button, EmptyState, StatusDot, Tag } from '@dsh-web/ui';

export function CycleDeptPanel({
    weeklyTasks = [],
    cycleItems = [],
    depts = [],
    onInspectDeptCycle,
}) {
    const rows = useMemo(() => {
        const map = new Map();
        const ensureDept = (did, fallbackName) => {
            if (!map.has(did)) {
                map.set(did, {
                    deptId: did,
                    deptName: fallbackName || (did === 0 ? '待分配归口' : `#${did}`),
                    total: 0,
                    done: 0,
                    undue: 0,
                    late: 0,
                    taskIds: new Set(),
                    undueTaskIds: new Set(),
                });
            }
            return map.get(did);
        };
        for (const d of depts || []) {
            ensureDept(Number(d.id), d.name);
        }

        if ((weeklyTasks || []).length > 0) {
            for (const wt of weeklyTasks) {
                const byDept = new Map();
                for (const ord of wt.orders || []) {
                    const did = Number(ord.dept_id || 0);
                    if (did === 0) continue;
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
                        byDept.set(did, { name: null, allDone: Boolean(wt.done) });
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
        } else {
            for (const item of cycleItems || []) {
                const did = Number(item.dept_id);
                const rec = ensureDept(did, item.dept_name);
                if (!rec.taskIds.has(item.task_id)) {
                    rec.total += 1;
                    rec.taskIds.add(item.task_id);
                    if (item.reported || item.submitted) {
                        rec.done += 1;
                    } else {
                        rec.undue += 1;
                        rec.undueTaskIds.add(item.task_id);
                        if (item.late) rec.late += 1;
                    }
                }
            }
        }
        return [...map.values()]
            .filter((r) => r.total > 0)
            .sort((a, b) => b.undue - a.undue || b.total - a.total);
    }, [weeklyTasks, cycleItems, depts]);

    const summary = useMemo(() => {
        let total = 0;
        let done = 0;
        let undue = 0;
        for (const r of rows) {
            total += r.total;
            done += r.done;
            undue += r.undue;
        }
        return { total, done, undue };
    }, [rows]);

    return (
        <div className="sup-panel" data-testid="sup-ck-cycle-dept">
            <div className="sup-panel__head">
                <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                    <span className="sup-panel__title">本周应办 / 未办督导榜</span>
                    {summary.undue > 0 ? (
                        <Tag>{`未办 ${summary.undue}`}</Tag>
                    ) : summary.total > 0 ? (
                        <Tag>全部已办</Tag>
                    ) : null}
                </div>
                <span className="q-subtle">点击部门或未办数直查明细</span>
            </div>

            <div className="q-cell-meta" style={{ justifyContent: 'space-between' }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
                    <StatusDot tone="active" label={`已办 ${summary.done}`} />
                    <StatusDot tone={summary.undue > 0 ? 'warn' : 'done'} label={`未办 ${summary.undue}`} />
                </div>
                <span className="q-subtle">{`本周应办共 ${summary.total} 项任务`}</span>
            </div>

            {rows.length === 0 ? (
                <EmptyState
                    icon="checkCircle"
                    title="当前暂无在办周期填报事项"
                    desc="任务立项审批生效后将自动按周/月/季纳入本周期应办监控。"
                />
            ) : (
                <div className="sup-rank-list" style={{ maxHeight: 230, overflowY: 'auto' }}>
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
            )}
        </div>
    );
}
