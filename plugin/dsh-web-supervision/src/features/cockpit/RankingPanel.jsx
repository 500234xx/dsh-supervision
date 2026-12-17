// 履约排行面板：默认按部门中心履约排行，支持切换「按部门中心 | 按牵头领导」与逐级下钻（牵头领导 → 部门中心 → 执行人）
import React, { useMemo } from 'react';
import { Button, EmptyState, Segmented, StatusDot } from '@dsh-web/ui';
import { uName } from '../../lib/helpers.js';
import { isBranchEffectivelyDone, isTaskEffectivelyDone, isTaskRespOverdue } from '../../lib/status.js';

function isBranchDone(b, taskDone) {
    return taskDone || isBranchEffectivelyDone(b);
}

export function RankingPanel({
    tasks = [],
    depts = [],
    leaders = [],
    today = '',
    canSwitchDim = false,
    rankDim = 'dept', // 'leader' | 'dept'
    onRankDimChange,
    drillLeader = null,
    drilledLeaderName = null,
    onExitLeaderDrill,
    scopeDeptId = null,
    drilledDeptName = null,
    onExitDrill,
    restrictToDepts = false,
    selectedLeadLeader = null,
    selectedDeptId = null,
    selectedExecutor = null,
    onSelectLeadLeader,
    onDrillLeader,
    onSelectDept,
    onDrillDept,
    onSelectExecutor,
    onInspectRow,
}) {
    const effectiveMode =
        scopeDeptId != null && Number(scopeDeptId) > 0
            ? 'exec'
            : canSwitchDim && rankDim === 'leader' && !drillLeader
              ? 'leader'
              : 'dept';

    const rows = useMemo(() => {
        if (effectiveMode === 'exec') {
            const byExec = new Map();
            for (const t of tasks) {
                const tDone = isTaskEffectivelyDone(t);
                const brs = t.resp_branches || [];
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

        if (effectiveMode === 'leader') {
            const byLdr = new Map();
            for (const ldr of leaders) {
                if (ldr.username) {
                    byLdr.set(ldr.username, {
                        key: ldr.username,
                        name: ldr.name || uName(ldr.username),
                        sortNo: ldr.sort_no != null ? Number(ldr.sort_no) : 1000,
                        done: 0,
                        normal: 0,
                        overdue: 0,
                        total: 0,
                    });
                }
            }
            for (const t of tasks) {
                const tDone = isTaskEffectivelyDone(t);
                const tOver = isTaskRespOverdue(t, today);
                const brs = t.resp_branches || [];
                const effSet = new Set();
                for (const b of brs) {
                    const bls = (b.effective_leaders && b.effective_leaders.length > 0)
                        ? b.effective_leaders
                        : (b.lead_leaders && b.lead_leaders.length > 0 ? b.lead_leaders : (t.issue_leaders || []));
                    for (const u of bls) {
                        if (u) effSet.add(u);
                    }
                }
                if (effSet.size === 0) {
                    for (const u of (t.effective_leaders?.length ? t.effective_leaders : (t.lead_leaders?.length ? t.lead_leaders : (t.issue_leaders || [])))) {
                        if (u) effSet.add(u);
                    }
                }
                const lls = effSet.size > 0 ? [...effSet] : ['__unassigned__'];
                for (const u of lls) {
                    if (!byLdr.has(u)) {
                        byLdr.set(u, {
                            key: u,
                            name: u === '__unassigned__' ? '未指定牵头领导' : uName(u),
                            sortNo: u === '__unassigned__' ? 999999 : 50000,
                            done: 0,
                            normal: 0,
                            overdue: 0,
                            total: 0,
                        });
                    }
                    const rec = byLdr.get(u);
                    rec.total += 1;
                    if (tDone) rec.done += 1;
                    else if (tOver) rec.overdue += 1;
                    else rec.normal += 1;
                }
            }
            return [...byLdr.values()]
                .filter((r) => r.total > 0)
                .sort(
                    (a, b) =>
                        (a.key === '__unassigned__' ? 1 : 0) - (b.key === '__unassigned__' ? 1 : 0) ||
                        a.sortNo - b.sortNo ||
                        String(a.name || '').localeCompare(String(b.name || ''), 'zh-CN'),
                );
        }

        const byDept = new Map();
        for (const d of depts) {
            byDept.set(d.id, {
                key: d.id,
                name: d.name,
                sortNo: d.sort_no != null ? Number(d.sort_no) : 1000,
                done: 0,
                normal: 0,
                overdue: 0,
                total: 0,
            });
        }
        for (const t of tasks) {
            const tDone = isTaskEffectivelyDone(t);
            const respBrs = t.resp_branches || [];
            if (respBrs.length === 0) {
                if (drillLeader || restrictToDepts) continue;
                if (!byDept.has(0)) {
                    byDept.set(0, { key: 0, name: '待分配归口', sortNo: 999999, done: 0, normal: 0, overdue: 0, total: 0 });
                }
                const rec0 = byDept.get(0);
                rec0.total += 1;
                if (tDone) rec0.done += 1;
                else if (isTaskRespOverdue(t, today)) rec0.overdue += 1;
                else rec0.normal += 1;
                continue;
            }
            const brs = respBrs;
            for (const b of brs) {
                const effBrsLdrs = b.effective_leaders?.length
                    ? b.effective_leaders
                    : (b.lead_leaders?.length ? b.lead_leaders : (t.issue_leaders || []));
                if (drillLeader && !effBrsLdrs.includes(drillLeader)) {
                    continue;
                }
                const did = Number(b.dept_id || 0);
                if (!byDept.has(did)) {
                    if (restrictToDepts) continue;
                    byDept.set(did, {
                        key: did,
                        name: b.dept_name || '待分配归口',
                        sortNo: did === 0 ? 999999 : 50000,
                        done: 0,
                        normal: 0,
                        overdue: 0,
                        total: 0,
                    });
                }
                const rec = byDept.get(did);
                rec.total += 1;
                if (isBranchDone(b, tDone)) rec.done += 1;
                else if (b.overdue) rec.overdue += 1;
                else rec.normal += 1;
            }
        }
        return [...byDept.values()]
            .filter((r) => r.total > 0)
            .sort(
                (a, b) =>
                    (Number(a.key) === 0 ? 1 : 0) - (Number(b.key) === 0 ? 1 : 0) ||
                    a.sortNo - b.sortNo ||
                    Number(a.key) - Number(b.key),
            );
    }, [tasks, depts, leaders, today, effectiveMode, scopeDeptId, drillLeader, restrictToDepts]);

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
                                {drillLeader ? drilledLeaderName || '返回部门' : '返回排行'}
                            </Button>
                            <span className="q-sep">/</span>
                            <span className="sup-panel__title">{`${drilledDeptName || '部门'} · 执行人履约明细`}</span>
                        </>
                    ) : drillLeader && onExitLeaderDrill ? (
                        <>
                            <Button
                                size="sm"
                                variant="ghost"
                                icon="arrowLeft"
                                onClick={onExitLeaderDrill}
                                data-testid="sup-ck-leader-drill-back"
                            >
                                牵头领导排行
                            </Button>
                            <span className="q-sep">/</span>
                            <span className="sup-panel__title">{`${drilledLeaderName || uName(drillLeader)} · 分管部门履约`}</span>
                        </>
                    ) : canSwitchDim && onRankDimChange ? (
                        <>
                            <span className="sup-panel__title">履约排行</span>
                            <Segmented
                                items={[
                                    { value: 'dept', label: '按部门中心' },
                                    { value: 'leader', label: '按牵头领导' },
                                ]}
                                value={rankDim}
                                onChange={onRankDimChange}
                                testId="sup-ck-rank-dim"
                            />
                        </>
                    ) : (
                        <span className="sup-panel__title">
                            {scopeDeptId ? '部门中心执行人承接分布' : '部门中心履约排行'}
                        </span>
                    )}
                </div>
            </div>

            <div className="q-cell-meta" style={{ justifyContent: 'space-between' }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
                    <StatusDot tone="active" label="已完成" />
                    <StatusDot tone="done" label="推进中" />
                    <StatusDot tone="warn" label="超期滞后" />
                </div>
                <span className="q-subtle">
                    {effectiveMode === 'exec'
                        ? '点击横条或色段查看该执行人事项'
                        : effectiveMode === 'leader'
                          ? '点击横条或色段弹出事项，点「下钻」查所辖部门'
                          : '点击横条或色段弹出事项，点「下钻」查执行人'}
                </span>
            </div>

            {rows.length === 0 ? (
                <EmptyState
                    icon="inbox"
                    title="当前范围暂无履约数据"
                    desc={
                        canSwitchDim && onRankDimChange
                            ? '可切换「按部门中心 / 按牵头领导」维度查看。'
                            : '当前分管或下达范围内暂无部门履约记录。'
                    }
                />
            ) : (
                <>
                    <div className="sup-rank-list" style={{ maxHeight: 210, overflowY: 'auto' }}>
                    {rows.map((r) => {
                        const isSel =
                            effectiveMode === 'exec'
                                ? selectedExecutor === r.key
                                : effectiveMode === 'leader'
                                  ? selectedLeadLeader === r.key
                                  : selectedDeptId != null && Number(selectedDeptId) === Number(r.key);
                        const hasAnySel =
                            effectiveMode === 'exec'
                                ? selectedExecutor != null
                                : effectiveMode === 'leader'
                                  ? selectedLeadLeader != null
                                  : selectedDeptId != null;
                        const pctScale = Math.max(8, Math.round((r.total / maxTotal) * 100));
                        const doneW = r.total > 0 ? (r.done / r.total) * 100 : 0;
                        const normW = r.total > 0 ? (r.normal / r.total) * 100 : 0;
                        const overW = r.total > 0 ? (r.overdue / r.total) * 100 : 0;

                        const hasDrillCol =
                            (effectiveMode === 'leader' && Boolean(onDrillLeader)) ||
                            (effectiveMode === 'dept' && Boolean(onDrillDept));

                        return (
                            <div
                                key={String(r.key)}
                                className={`sup-rank-row ${hasDrillCol ? '' : 'sup-rank-row--plain'}`.trim()}
                                data-selected={isSel ? 'true' : undefined}
                                data-dimmed={hasAnySel && !isSel ? 'true' : undefined}
                                onClick={() => {
                                    if (onInspectRow) {
                                        onInspectRow(effectiveMode, r, 'all');
                                        return;
                                    }
                                    if (effectiveMode === 'exec') {
                                        onSelectExecutor?.(isSel ? null : r.key);
                                    } else if (effectiveMode === 'leader') {
                                        onSelectLeadLeader?.(isSel ? null : String(r.key));
                                    } else {
                                        onSelectDept?.(isSel ? null : Number(r.key));
                                    }
                                }}
                            >
                                <span
                                    className="sup-rank-row__name"
                                    title={r.name}
                                >
                                    {r.name}
                                </span>

                                <div style={{ minWidth: 0 }}>
                                    <div className="sup-rank-track" style={{ width: `${pctScale}%` }}>
                                        {doneW > 0 ? (
                                            <div
                                                className="sup-rank-seg--done"
                                                style={{ width: `${doneW}%` }}
                                                title={`已完成 ${r.done} 项（点击查看）`}
                                                onClick={(e) => {
                                                    if (!onInspectRow) return;
                                                    e.stopPropagation();
                                                    onInspectRow(effectiveMode, r, 'done');
                                                }}
                                            />
                                        ) : null}
                                        {normW > 0 ? (
                                            <div
                                                className="sup-rank-seg--normal"
                                                style={{ width: `${normW}%` }}
                                                title={`推进中 ${r.normal} 项（点击查看）`}
                                                onClick={(e) => {
                                                    if (!onInspectRow) return;
                                                    e.stopPropagation();
                                                    onInspectRow(effectiveMode, r, 'normal');
                                                }}
                                            />
                                        ) : null}
                                        {overW > 0 ? (
                                            <div
                                                className="sup-rank-seg--overdue"
                                                style={{ width: `${overW}%` }}
                                                title={`超期滞后 ${r.overdue} 项（点击查看）`}
                                                onClick={(e) => {
                                                    if (!onInspectRow) return;
                                                    e.stopPropagation();
                                                    onInspectRow(effectiveMode, r, 'overdue');
                                                }}
                                            />
                                        ) : null}
                                    </div>
                                </div>

                                <span className="q-mono q-subtle sup-rank-count">
                                    <span>{`${r.total}项`}</span>
                                    {r.overdue > 0 ? (
                                        <Button
                                            size="sm"
                                            variant="secondary"
                                            className="sup-pill-btn sup-pill-btn--warn"
                                            onClick={(e) => {
                                                if (!onInspectRow) return;
                                                e.stopPropagation();
                                                onInspectRow(effectiveMode, r, 'overdue');
                                            }}
                                        >
                                            {`超${r.overdue}`}
                                        </Button>
                                    ) : null}
                                </span>

                                {hasDrillCol ? (
                                    <div className="sup-rank-row__right" onClick={(e) => e.stopPropagation()}>
                                        {effectiveMode === 'leader' && r.key !== '__unassigned__' && onDrillLeader ? (
                                            <Button
                                                size="sm"
                                                variant="ghost"
                                                onClick={() => onDrillLeader(String(r.key))}
                                                data-testid={`sup-ck-drill-leader-${r.key}`}
                                            >
                                                下钻 ›
                                            </Button>
                                        ) : effectiveMode === 'dept' && Number(r.key) > 0 && onDrillDept ? (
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
                                ) : null}
                            </div>
                        );
                    })}
                    </div>
                    {rows.length > 5 ? (
                        <div className="sup-panel-scroll-hint">{`共 ${rows.length} 项（上下滚动查看全部）`}</div>
                    ) : null}
                </>
            )}
        </div>
    );
}
