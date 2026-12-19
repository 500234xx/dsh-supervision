// 领导驾驶舱 / 全景驾驶舱主场（v2.5.15：模块化双视图［mode='leader'|'company'］+ 通讯录排序 + 周期/全量待办联动）
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
    Button,
    EmptyState,
    TableSkeleton,
    useHostTheme,
    useToast,
} from '@dsh-web/ui';
import { useSupData } from '../../app/DataProvider.jsx';
import { supApi } from '../../app/api.js';
import { countUniqueExpiredTodoTasks, countUniqueTodoTasks, taskMatchesDept, uName } from '../../lib/helpers.js';
import { isTaskEffectivelyDone, isTaskRespOverdue } from '../../lib/status.js';
import { CycleOverviewStrip } from '../../shared/CycleOverviewStrip.jsx';
import { RankingPanel } from './RankingPanel.jsx';
import { CycleDeptPanel } from './CycleDeptPanel.jsx';
import { CategoryDonutPanel } from './CategoryDonutPanel.jsx';
import { CalendarPanel, TrendPanel } from './TrendCalendarPanel.jsx';
import { DueApprovalDrawer } from './DueApprovalDrawer.jsx';
import { CockpitDrillDrawer } from './CockpitDrillDrawer.jsx';

const _cockpitCache = new Map();

export function CockpitView({ mode = 'company' }) {
    const {
        me,
        refreshTick,
        reload,
        openTask,
        setCockpitQaCtx,
    } = useSupData();
    const toast = useToast();
    const hostTheme = useHostTheme();
    const isCompanyMode = mode === 'company';
    const isCompanyReadonlyActive = Boolean(isCompanyMode && !me?.inspector);
    const cacheKey = `${me?.username || '__anon__'}:${mode}`;

    const [ds, setDs] = useState(() => _cockpitCache.get(cacheKey) || null);
    const [loading, setLoading] = useState(() => !_cockpitCache.has(cacheKey));
    const [err, setErr] = useState(null);

    const roleMode = 'resp';
    const [timeScope, setTimeScope] = useState('week'); // 'week' | 'all'
    const [rankDim, setRankDim] = useState('dept'); // 'dept' | 'leader'
    const [drillLeader, setDrillLeader] = useState(null);
    const [drillDeptId, setDrillDeptId] = useState(null);
    const [dueDrawerState, setDueDrawerState] = useState(null); // null | { tab, filterDeptId?, filterDeptName?, filterCycleMode? }
    const [drillDrawer, setDrillDrawer] = useState(null);

    const loadDataset = useCallback(async ({ silent = false } = {}) => {
        if (!silent && !_cockpitCache.has(cacheKey)) {
            setLoading(true);
        }
        setErr(null);
        try {
            const data = await supApi(`/cockpit/dataset?view_mode=${encodeURIComponent(mode)}`);
            _cockpitCache.set(cacheKey, data);
            setDs(data);
        } catch (e) {
            const msg = e.message || '加载驾驶舱数据失败';
            setErr(msg);
            if (_cockpitCache.has(cacheKey)) {
                toast?.(msg, 'danger');
            }
        } finally {
            setLoading(false);
        }
    }, [cacheKey, mode, toast]);

    useEffect(() => {
        if (_cockpitCache.has(cacheKey)) {
            setDs(_cockpitCache.get(cacheKey));
        }
        loadDataset({ silent: _cockpitCache.has(cacheKey) });
    }, [loadDataset, refreshTick, cacheKey]);

    const effectiveViewMode = isCompanyMode
        ? 'company'
        : 'leader';

    const effectiveScopeDeptId =
        drillDeptId ||
        (ds?.scope_type === 'dept' && (ds?.my_dept_ids || []).length === 1 ? ds.my_dept_ids[0] : null);

    useEffect(() => {
        if (!setCockpitQaCtx) return undefined;
        setCockpitQaCtx({
            viewMode: effectiveViewMode,
            roleMode,
            scope: drillDeptId ? 'dept' : isCompanyReadonlyActive ? 'company' : ds?.scope_type,
            deptId: effectiveScopeDeptId,
            filter: drillLeader ? { lead_leader: drillLeader } : undefined,
        });
        return () => setCockpitQaCtx(null);
    }, [
        setCockpitQaCtx,
        effectiveViewMode,
        isCompanyReadonlyActive,
        roleMode,
        drillDeptId,
        drillLeader,
        ds?.scope_type,
        effectiveScopeDeptId,
    ]);

    const baseScopedTasks = useMemo(() => {
        const raw = ds?.tasks || [];
        return raw.filter((tk) => {
            if (effectiveViewMode === 'leader' && ds?.scope_type === 'leader' && !tk.is_my_lead) {
                return false;
            }
            if (drillLeader != null) {
                const effSet = new Set();
                for (const b of tk.resp_branches || []) {
                    const bls = b.effective_leaders?.length
                        ? b.effective_leaders
                        : b.lead_leaders?.length
                          ? b.lead_leaders
                          : tk.issue_leaders || [];
                    for (const u of bls) if (u) effSet.add(u);
                }
                if (effSet.size === 0) {
                    const fallback = tk.effective_leaders?.length
                        ? tk.effective_leaders
                        : tk.lead_leaders?.length
                          ? tk.lead_leaders
                          : tk.issue_leaders || [];
                    for (const u of fallback) if (u) effSet.add(u);
                }
                if (!effSet.has(drillLeader)) return false;
            }
            if (drillDeptId != null && !taskMatchesDept(tk, drillDeptId, 'resp')) return false;
            return true;
        });
    }, [ds?.tasks, ds?.scope_type, effectiveViewMode, drillLeader, drillDeptId]);

    const scopedTaskIds = useMemo(() => new Set(baseScopedTasks.map((t) => t.id)), [baseScopedTasks]);

    const hasMultipleLeaders = useMemo(() => {
        const ldrSet = new Set();
        for (const tk of baseScopedTasks) {
            let added = false;
            for (const b of tk.resp_branches || []) {
                const bls = b.effective_leaders?.length
                    ? b.effective_leaders
                    : b.lead_leaders?.length
                      ? b.lead_leaders
                      : tk.issue_leaders || [];
                for (const u of bls) {
                    if (u) {
                        ldrSet.add(u);
                        added = true;
                    }
                }
            }
            if (!added) {
                const fallback = tk.effective_leaders?.length
                    ? tk.effective_leaders
                    : tk.lead_leaders?.length
                      ? tk.lead_leaders
                      : tk.issue_leaders || [];
                for (const u of fallback) if (u) ldrSet.add(u);
            }
            if (ldrSet.size > 1) return true;
        }
        return false;
    }, [baseScopedTasks]);

    const matchedDueTasks = useMemo(() => {
        const rawDue =
            timeScope === 'all'
                ? ds?.all_due_tasks || ds?.weekly_tasks || []
                : ds?.week_due_tasks || ds?.weekly_tasks || [];
        return rawDue.filter((wt) => {
            if (!scopedTaskIds.has(wt.task_id)) return false;
            const dIds = (wt.resp_dept_ids || wt.dept_ids || []).map(Number);
            if (effectiveScopeDeptId != null && !dIds.includes(Number(effectiveScopeDeptId))) {
                return false;
            }
            return true;
        });
    }, [ds?.all_due_tasks, ds?.week_due_tasks, ds?.weekly_tasks, timeScope, scopedTaskIds, effectiveScopeDeptId]);

    const pendingTodos = useMemo(() => {
        const raw =
            timeScope === 'all'
                ? Array.isArray(ds?.all_todos)
                    ? ds.all_todos
                    : Array.isArray(ds?.todos)
                      ? ds.todos
                      : []
                : Array.isArray(ds?.week_todos)
                  ? ds.week_todos
                  : Array.isArray(ds?.todos)
                    ? ds.todos
                    : [];
        return raw.filter((td) => {
            if (effectiveScopeDeptId != null && td.dept_id && Number(td.dept_id) !== Number(effectiveScopeDeptId)) {
                return false;
            }
            if (td.task_id != null) return scopedTaskIds.has(Number(td.task_id));
            return true;
        });
    }, [ds?.all_todos, ds?.week_todos, ds?.todos, timeScope, scopedTaskIds, effectiveScopeDeptId]);

    const summary = useMemo(() => {
        const total = baseScopedTasks.length;
        const doneCnt = baseScopedTasks.filter((t) => isTaskEffectivelyDone(t)).length;
        const active = total - doneCnt;
        const overdueTasks = baseScopedTasks.filter((t) => isTaskRespOverdue(t));
        const dueTaskTotal = matchedDueTasks.length;
        const dueTaskDone = matchedDueTasks.filter((wt) => wt.done).length;
        const undueTaskIds = new Set(matchedDueTasks.filter((wt) => !wt.done).map((wt) => Number(wt.task_id)));
        const pendingInDue = new Set(
            pendingTodos
                .filter((td) => td.task_id != null && undueTaskIds.has(Number(td.task_id)))
                .map((td) => Number(td.task_id)),
        ).size;
        const pendingTaskCount = countUniqueTodoTasks(pendingTodos);
        const expiredTaskCount = countUniqueExpiredTodoTasks(pendingTodos);
        const pendingItemCount = pendingTodos.length;
        return {
            pendingSign: pendingTaskCount,
            expiredTaskCount,
            pendingItemCount,
            total,
            active,
            archived: doneCnt,
            overdue: overdueTasks.length,
            overdueTasks,
            dueTaskTotal,
            dueTaskDone,
            dueTaskUndue: Math.max(0, dueTaskTotal - dueTaskDone),
            pendingInDue,
        };
    }, [baseScopedTasks, matchedDueTasks, pendingTodos]);

    const dynamicTrend = useMemo(() => {
        const weeks = ds?.bounds?.weeks_12 || [];
        return weeks.map((w) => {
            let due = 0;
            let doneOnTime = 0;
            for (const t of baseScopedTasks) {
                if (t.deadline && w.start <= t.deadline && t.deadline <= w.end) {
                    due += 1;
                    if (isTaskEffectivelyDone(t) && (!t.archived_at || t.archived_at <= t.deadline)) {
                        doneOnTime += 1;
                    }
                }
            }
            return { week: w.label, start: w.start, end: w.end, due, done_on_time: doneOnTime };
        });
    }, [ds?.bounds?.weeks_12, baseScopedTasks]);

    const chartTheme = hostTheme === 'dark' ? 'dark' : 'light';

    const openDrill = (payload) => {
        const list = Array.isArray(payload.tasks) ? payload.tasks : [];
        setDrillDrawer({
            initialStatusTab: 'all',
            defaultArchiveStatus: 'all',
            focusDeptId: null,
            focusExecutor: null,
            ...payload,
            taskIds: new Set(list.map((t) => Number(t.id))),
        });
    };

    const liveDrillTasks = useMemo(() => {
        if (!drillDrawer) return [];
        if (drillDrawer.taskIds instanceof Set) {
            return baseScopedTasks.filter((t) => drillDrawer.taskIds.has(Number(t.id)));
        }
        return drillDrawer.tasks || [];
    }, [drillDrawer, baseScopedTasks]);

    const scopePrefix = timeScope === 'all' ? '全量' : '本周';

    const drilledLeaderName =
        drillLeader != null
            ? (ds?.leaders || []).find((l) => l.username === drillLeader)?.name || uName(drillLeader)
            : null;
    const drilledDeptName =
        drillDeptId != null
            ? (ds?.departments || []).find((d) => Number(d.id) === Number(drillDeptId))?.name || '所选部门'
            : null;

    const handleInspectRankingRow = (mode, row, segStatus = 'all') => {
        const segTxt =
            segStatus === 'overdue'
                ? ' · 超期滞后'
                : segStatus === 'done'
                  ? ' · 已完成'
                  : segStatus === 'normal'
                    ? ' · 推进中'
                    : '';

        if (mode === 'leader') {
            const matched = baseScopedTasks.filter((tk) => {
                const effSet = new Set();
                for (const b of tk.resp_branches || []) {
                    const bls = b.effective_leaders?.length
                        ? b.effective_leaders
                        : b.lead_leaders?.length
                          ? b.lead_leaders
                          : tk.issue_leaders || [];
                    for (const u of bls) if (u) effSet.add(u);
                }
                if (effSet.size === 0) {
                    const fallback = tk.effective_leaders?.length
                        ? tk.effective_leaders
                        : tk.lead_leaders?.length
                          ? tk.lead_leaders
                          : tk.issue_leaders || [];
                    for (const u of fallback) if (u) effSet.add(u);
                }
                const lls = effSet.size > 0 ? [...effSet] : ['__unassigned__'];
                return lls.includes(String(row.key));
            });
            openDrill({
                title: `${row.name} · 牵头事项${segTxt}`,
                subtitle: `分管/牵头事项共 ${matched.length} 项`,
                tasks: matched,
                initialStatusTab: segStatus,
                defaultArchiveStatus:
                    segStatus === 'done' ? 'archived' : segStatus === 'all' ? 'all' : 'unarchived',
            });
            return;
        }

        if (mode === 'exec') {
            const matched = baseScopedTasks.filter((tk) =>
                (tk.resp_branches || []).some(
                    (b) =>
                        (effectiveScopeDeptId == null || Number(b.dept_id) === Number(effectiveScopeDeptId)) &&
                        (b.executor || '__unassigned__') === row.key,
                ),
            );
            openDrill({
                title: `${row.name} · 承办事项${segTxt}`,
                subtitle: `${drilledDeptName ? `${drilledDeptName} · ` : ''}承接事项共 ${matched.length} 项`,
                tasks: matched,
                initialStatusTab: segStatus,
                defaultArchiveStatus:
                    segStatus === 'done' ? 'archived' : segStatus === 'all' ? 'all' : 'unarchived',
                focusDeptId: effectiveScopeDeptId,
                focusExecutor: row.key,
            });
            return;
        }

        const matched = baseScopedTasks.filter((tk) => taskMatchesDept(tk, Number(row.key), 'resp'));
        openDrill({
            title: `${row.name} · 主办事项${segTxt}`,
            subtitle: `部门中心主办事项共 ${matched.length} 项`,
            tasks: matched,
            initialStatusTab: segStatus,
            defaultArchiveStatus:
                segStatus === 'done' ? 'archived' : segStatus === 'all' ? 'all' : 'unarchived',
            focusDeptId: Number(row.key) > 0 ? Number(row.key) : null,
        });
    };

    const handleInspectDeptCycle = (deptRow, filterMode = 'all') => {
        if (!deptRow) return;
        setDueDrawerState({
            tab: 'cycle',
            filterDeptId: Number(deptRow.deptId) > 0 ? Number(deptRow.deptId) : null,
            filterDeptName: deptRow.deptName || '',
            filterCycleMode: filterMode,
        });
    };

    const handleSelectCategory = (catId) => {
        if (catId === '__other__') {
            const knownCatIds = new Set(
                (ds?.categories || []).filter((c) => c.enabled !== false).map((c) => Number(c.id)),
            );
            const matched = baseScopedTasks.filter((tk) => !knownCatIds.has(Number(tk.category_id)));
            openDrill({
                title: '其他类别 · 督办事项',
                subtitle: `该类别当前视野共 ${matched.length} 项任务`,
                tasks: matched,
                defaultArchiveStatus: 'all',
            });
            return;
        }
        const catObj = (ds?.categories || []).find((c) => Number(c.id) === Number(catId));
        const matched = baseScopedTasks.filter((tk) => Number(tk.category_id) === Number(catId));
        openDrill({
            title: `${catObj?.name || '所选类别'} · 督办事项`,
            subtitle: `该类别当前视野共 ${matched.length} 项任务`,
            tasks: matched,
            defaultArchiveStatus: 'all',
        });
    };

    const handleSelectWeek = (wk) => {
        if (!wk) return;
        const matched = baseScopedTasks.filter(
            (tk) => tk.deadline && wk.start <= tk.deadline && tk.deadline <= wk.end,
        );
        openDrill({
            title: `${wk.week} 到期事项`,
            subtitle: `${wk.start} 至 ${wk.end} 应到期任务共 ${matched.length} 项`,
            tasks: matched,
            defaultArchiveStatus: 'all',
        });
    };

    if (loading && !ds) {
        return <TableSkeleton rows={6} />;
    }
    if (err && !ds) {
        return (
            <EmptyState
                icon="alert"
                title="驾驶舱加载失败"
                desc={err}
                action={<Button size="sm" onClick={() => loadDataset()}>重试</Button>}
            />
        );
    }

    return (
        <div className="sup-cockpit" data-testid={`sup-view-body-${isCompanyMode ? 'company-cockpit' : 'leader-cockpit'}`}>
            {drillDeptId != null || drillLeader != null ? (
                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 10, flexWrap: 'wrap' }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
                        <Button
                            size="sm"
                            variant="secondary"
                            icon="arrowLeft"
                            onClick={() => {
                                if (drillDeptId != null) setDrillDeptId(null);
                                else setDrillLeader(null);
                            }}
                            data-testid={drillDeptId != null ? 'sup-ck-drill-back' : 'sup-ck-leader-drill-back'}
                        >
                            {drillDeptId != null && drillLeader != null
                                ? `返回 ${drilledLeaderName}`
                                : '返回全局排行'}
                        </Button>
                        <span className="q-subtle">{isCompanyMode ? '全公司' : '我牵头/下达'}</span>
                        {drillLeader != null ? (
                            <>
                                <span className="q-sep">/</span>
                                {drillDeptId != null ? (
                                    <Button
                                        size="sm"
                                        variant="ghost"
                                        onClick={() => setDrillDeptId(null)}
                                    >
                                        {drilledLeaderName}
                                    </Button>
                                ) : (
                                    <span style={{ fontWeight: 600 }}>{drilledLeaderName}</span>
                                )}
                            </>
                        ) : null}
                        {drillDeptId != null ? (
                            <>
                                <span className="q-sep">/</span>
                                <span style={{ fontWeight: 600 }}>{drilledDeptName}</span>
                            </>
                        ) : null}
                    </div>
                    {drillDeptId != null && drillLeader != null ? (
                        <Button
                            size="sm"
                            variant="ghost"
                            onClick={() => {
                                setDrillLeader(null);
                                setDrillDeptId(null);
                            }}
                        >
                            重置全部下钻
                        </Button>
                    ) : null}
                </div>
            ) : null}

            <CycleOverviewStrip
                timeScope={timeScope}
                onTimeScopeChange={setTimeScope}
                weekStart={ds?.bounds?.week_start}
                weekEnd={ds?.bounds?.week_end}
                pendingTaskCount={summary.pendingSign}
                pendingItemCount={summary.pendingItemCount}
                expiredTaskCount={summary.expiredTaskCount}
                pendingSub={summary.pendingSign > 0 ? '按类别与部门一键批量处理' : '当前已全部清零'}
                dueDone={summary.dueTaskDone}
                dueTotal={summary.dueTaskTotal}
                duePendingInDue={summary.pendingInDue}
                dueLoaded={Boolean(ds)}
                overdueCount={summary.overdue}
                overdueSub="主办超期未完结"
                totalCount={summary.total}
                totalSub={`在办 ${summary.active} · 已归档 ${summary.archived}`}
                onSelectPending={() => setDueDrawerState({ tab: 'approvals' })}
                onSelectDue={() => setDueDrawerState({ tab: 'cycle' })}
                onSelectOverdue={() =>
                    openDrill({
                        title: '超期任务',
                        subtitle: `当前视野共 ${summary.overdue} 项主办超期未完结事项`,
                        tasks: summary.overdueTasks,
                        initialStatusTab: 'overdue',
                        defaultArchiveStatus: 'unarchived',
                    })
                }
                onSelectTotal={() =>
                    openDrill({
                        title: '全部任务',
                        subtitle: `当前视野共 ${summary.total} 项任务`,
                        tasks: baseScopedTasks,
                        defaultArchiveStatus: 'all',
                    })
                }
                testIds={{
                    strip: 'sup-ck-kpis',
                    scope: 'sup-ck-time-scope',
                    scopeWeek: 'sup-ck-scope-week',
                    scopeAll: 'sup-ck-scope-all',
                    pending: 'sup-kpi-pending-sign',
                    due: 'sup-ck-weekly-due',
                    overdue: 'sup-kpi-overdue',
                    total: 'sup-kpi-total',
                }}
            />

            <div className="sup-ck-grid sup-stagger-item" style={{ '--sup-i': 1 }}>
                <RankingPanel
                    tasks={baseScopedTasks}
                    depts={ds?.departments || []}
                    leaders={ds?.leaders || []}
                    today={ds?.bounds?.today || ''}
                    canSwitchDim={Boolean(hasMultipleLeaders)}
                    rankDim={rankDim}
                    onRankDimChange={(v) => {
                        setRankDim(v);
                        setDrillLeader(null);
                        setDrillDeptId(null);
                    }}
                    drillLeader={drillLeader}
                    drilledLeaderName={drilledLeaderName}
                    scopeDeptId={effectiveScopeDeptId}
                    drilledDeptName={drilledDeptName}
                    restrictToDepts={ds?.scope_type === 'dept'}
                    onDrillLeader={(u) => {
                        setDrillLeader(u);
                        setDrillDeptId(null);
                    }}
                    onDrillDept={(did) => setDrillDeptId(did)}
                    onInspectRow={handleInspectRankingRow}
                />

                <CycleDeptPanel
                    weeklyTasks={matchedDueTasks}
                    timeScope={timeScope}
                    depts={ds?.departments || []}
                    scopeDeptId={effectiveScopeDeptId}
                    onInspectDeptCycle={handleInspectDeptCycle}
                />
            </div>

            <div className="sup-ck-grid sup-ck-grid--triple sup-stagger-item" style={{ '--sup-i': 2 }}>
                <CategoryDonutPanel
                    tasks={baseScopedTasks}
                    categories={ds?.categories || []}
                    chartTheme={chartTheme}
                    onSelectCategory={handleSelectCategory}
                />

                <TrendPanel
                    dynamicTrend={dynamicTrend}
                    chartTheme={chartTheme}
                    onSelectWeek={handleSelectWeek}
                />

                <CalendarPanel
                    scopeCompany={isCompanyMode}
                    view={isCompanyMode ? 'company' : 'cockpit'}
                    deptId={effectiveScopeDeptId}
                    refreshTick={refreshTick}
                    onOpenTask={openTask}
                />
            </div>

            <DueApprovalDrawer
                open={Boolean(dueDrawerState)}
                initialTab={dueDrawerState?.tab || 'approvals'}
                filterDeptId={dueDrawerState?.filterDeptId ?? null}
                filterDeptName={dueDrawerState?.filterDeptName || ''}
                filterCycleMode={dueDrawerState?.filterCycleMode || 'all'}
                timeScope={timeScope}
                todos={pendingTodos}
                weeklyTasks={matchedDueTasks}
                cats={ds?.categories || []}
                onClose={() => setDueDrawerState(null)}
                onOpenTask={openTask}
            />

            <CockpitDrillDrawer
                open={Boolean(drillDrawer)}
                title={drillDrawer?.title || '督办事项明细'}
                subtitle={drillDrawer?.subtitle || ''}
                tasks={liveDrillTasks}
                cats={ds?.categories || []}
                initialStatusTab={drillDrawer?.initialStatusTab || 'all'}
                defaultArchiveStatus={drillDrawer?.defaultArchiveStatus || (drillDrawer?.initialStatusTab === 'done' ? 'archived' : 'all')}
                focusDeptId={drillDrawer?.focusDeptId ?? null}
                focusExecutor={drillDrawer?.focusExecutor ?? null}
                me={me}
                onClose={() => setDrillDrawer(null)}
                onOpenTask={openTask}
                onDirectiveSent={async () => {
                    await reload();
                }}
            />
        </div>
    );
}
