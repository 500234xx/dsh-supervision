// 指挥/督办驾驶舱主场（v2.5.8：顶部「本周（默认）| 全量」切换 + 统一 4 格总览卡 + 部门/领导排行与应办督导榜 + 类别/趋势/日历）
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
    Button,
    EmptyState,
    MetricStrip,
    Segmented,
    TableSkeleton,
} from '@dsh-web/ui';
import { useSupData } from '../../app/DataProvider.jsx';
import { supApi } from '../../app/api.js';
import { taskMatchesDept, uName } from '../../lib/helpers.js';
import { isTaskEffectivelyDone, isTaskRespOverdue } from '../../lib/status.js';
import { RankingPanel } from './RankingPanel.jsx';
import { CycleDeptPanel } from './CycleDeptPanel.jsx';
import { CategoryDonutPanel } from './CategoryDonutPanel.jsx';
import { CalendarPanel, TrendPanel } from './TrendCalendarPanel.jsx';
import { DueApprovalDrawer } from './DueApprovalDrawer.jsx';
import { CockpitDrillDrawer } from './CockpitDrillDrawer.jsx';

const _cockpitCache = new Map();

export function CockpitView() {
    const {
        me,
        refreshTick,
        reload,
        openTask,
        setCockpitQaCtx,
        canCompanyReadonlyView,
        companyViewMode,
        setCompanyViewMode,
    } = useSupData();
    const isCompanyReadonlyActive = Boolean(canCompanyReadonlyView && companyViewMode === 'company');
    const cacheKey = `${me?.username || '__anon__'}:${isCompanyReadonlyActive ? 'company' : 'mine'}`;

    const [ds, setDs] = useState(() => _cockpitCache.get(cacheKey) || null);
    const [loading, setLoading] = useState(() => !_cockpitCache.has(cacheKey));
    const [err, setErr] = useState(null);

    const roleMode = 'resp';
    const [timeScope, setTimeScope] = useState('week'); // 'week' | 'all'
    const [rankDim, setRankDim] = useState('dept'); // 'dept' | 'leader'
    const [drillLeader, setDrillLeader] = useState(null);
    const [drillDeptId, setDrillDeptId] = useState(null);
    const [dueDrawerState, setDueDrawerState] = useState(null); // null | 'approvals' | 'cycle'
    const [drillDrawer, setDrillDrawer] = useState(null);

    const loadDataset = useCallback(async ({ silent = false } = {}) => {
        if (!silent && !_cockpitCache.has(cacheKey)) {
            setLoading(true);
        }
        setErr(null);
        try {
            const data = await supApi(
                isCompanyReadonlyActive ? '/cockpit/dataset?view_mode=company' : '/cockpit/dataset',
            );
            _cockpitCache.set(cacheKey, data);
            setDs(data);
        } catch (e) {
            setErr(e.message || '加载驾驶舱数据失败');
        } finally {
            setLoading(false);
        }
    }, [cacheKey, isCompanyReadonlyActive]);

    useEffect(() => {
        if (_cockpitCache.has(cacheKey)) {
            setDs(_cockpitCache.get(cacheKey));
        }
        loadDataset({ silent: _cockpitCache.has(cacheKey) });
    }, [loadDataset, refreshTick, cacheKey]);

    const effectiveViewMode = isCompanyReadonlyActive
        ? 'all'
        : ds?.scope_type === 'leader'
          ? 'mine'
          : 'all';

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
        });
        return () => setCockpitQaCtx(null);
    }, [
        setCockpitQaCtx,
        effectiveViewMode,
        isCompanyReadonlyActive,
        roleMode,
        drillDeptId,
        ds?.scope_type,
        effectiveScopeDeptId,
    ]);

    const baseScopedTasks = useMemo(() => {
        const raw = ds?.tasks || [];
        return raw.filter((tk) => {
            if (effectiveViewMode === 'mine' && ds?.scope_type === 'leader' && !tk.is_my_lead) {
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
        const raw = Array.isArray(ds?.todos) ? ds.todos : [];
        return raw.filter((td) => {
            if (td.task_id != null) return scopedTaskIds.has(Number(td.task_id));
            return true;
        });
    }, [ds?.todos, scopedTaskIds]);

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
        return {
            pendingSign: pendingTodos.length,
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

    const chartTheme = useMemo(() => {
        if (typeof document === 'undefined') return 'light';
        const dt =
            document.documentElement.getAttribute('data-theme') ||
            document.body?.getAttribute('data-theme') ||
            '';
        return dt === 'dark' || document.documentElement.classList.contains('dark') ? 'dark' : 'light';
    }, [ds]);

    const openDrill = (payload) => {
        setDrillDrawer({
            initialStatusTab: 'all',
            focusDeptId: null,
            ...payload,
        });
    };

    const scopePrefix = timeScope === 'all' ? '全量' : '本周';

    const metricItems = useMemo(
        () => [
            {
                key: 'pending_sign',
                label: '待我处理',
                value: summary.pendingSign,
                tone: summary.pendingSign > 0 ? 'warn' : 'brand',
                sub: summary.pendingSign > 0 ? '按类别与部门一键批量处理' : '当前已全部清零',
                filterable: false,
                onClick: () => setDueDrawerState('approvals'),
                testId: 'sup-kpi-pending-sign',
            },
            {
                key: 'weekly_due',
                label: `${scopePrefix}已办 / 应办`,
                value: `${summary.dueTaskDone}/${summary.dueTaskTotal}`,
                tone: summary.dueTaskUndue > 0 ? 'warn' : 'brand',
                sub:
                    summary.dueTaskTotal === 0
                        ? `${scopePrefix}暂无应办事项`
                        : summary.dueTaskUndue > 0
                          ? summary.pendingInDue > 0
                              ? `未办 ${summary.dueTaskUndue} 项（含待我处理 ${summary.pendingInDue}）`
                              : `未办 ${summary.dueTaskUndue} 项`
                          : `${scopePrefix}应办任务全部已办`,
                filterable: false,
                onClick: () => setDueDrawerState('cycle'),
                testId: 'sup-ck-weekly-due',
            },
            {
                key: 'overdue',
                label: '超期任务',
                value: summary.overdue,
                tone: summary.overdue > 0 ? 'warn' : undefined,
                sub: '主办超期未完结事项',
                filterable: false,
                onClick: () =>
                    openDrill({
                        title: '超期任务',
                        subtitle: `当前视野共 ${summary.overdue} 项主办超期未完结事项`,
                        tasks: summary.overdueTasks,
                        initialStatusTab: 'overdue',
                        defaultArchiveStatus: 'unarchived',
                    }),
                testId: 'sup-kpi-overdue',
            },
            {
                key: 'total',
                label: '全部任务',
                value: summary.total,
                sub: `未归档 ${summary.active} · 已归档 ${summary.archived}`,
                filterable: false,
                onClick: () =>
                    openDrill({
                        title: '全部任务',
                        subtitle: `当前视野共 ${summary.total} 项任务`,
                        tasks: baseScopedTasks,
                        defaultArchiveStatus: 'unarchived',
                    }),
                testId: 'sup-kpi-total',
            },
        ],
        [summary, scopePrefix, baseScopedTasks],
    );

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
                focusDeptId: effectiveScopeDeptId,
            });
            return;
        }

        const matched = baseScopedTasks.filter((tk) => taskMatchesDept(tk, Number(row.key), 'resp'));
        openDrill({
            title: `${row.name} · 主办事项${segTxt}`,
            subtitle: `部门中心主办事项共 ${matched.length} 项`,
            tasks: matched,
            initialStatusTab: segStatus,
            focusDeptId: Number(row.key) > 0 ? Number(row.key) : null,
        });
    };

    const handleInspectDeptCycle = (deptRow, filterMode = 'all') => {
        if (!deptRow) return;
        const targetIds =
            filterMode === 'undue'
                ? deptRow.undueTaskIds
                : filterMode === 'done'
                  ? new Set([...deptRow.taskIds].filter((id) => !deptRow.undueTaskIds.has(id)))
                  : deptRow.taskIds;
        const matched = baseScopedTasks.filter((tk) => targetIds.has(tk.id));
        const modeLabel =
            filterMode === 'undue' ? `${scopePrefix}未办` : filterMode === 'done' ? `${scopePrefix}已办` : `${scopePrefix}应办`;
        openDrill({
            title: `${deptRow.deptName} · ${modeLabel}`,
            subtitle: `${modeLabel}事项共 ${matched.length} 项`,
            tasks: matched,
            defaultArchiveStatus: 'all',
            focusDeptId: Number(deptRow.deptId) > 0 ? Number(deptRow.deptId) : null,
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
            });
            return;
        }
        const catObj = (ds?.categories || []).find((c) => Number(c.id) === Number(catId));
        const matched = baseScopedTasks.filter((tk) => Number(tk.category_id) === Number(catId));
        openDrill({
            title: `${catObj?.name || '所选类别'} · 督办事项`,
            subtitle: `该类别当前视野共 ${matched.length} 项任务`,
            tasks: matched,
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
                action={<Button size="sm" onClick={loadDataset}>重试</Button>}
            />
        );
    }

    return (
        <div className="sup-cockpit" data-testid="sup-view-body-cockpit">
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 10, flexWrap: 'wrap' }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
                    {drillDeptId != null ? (
                        <Button
                            size="sm"
                            variant="secondary"
                            icon="arrowLeft"
                            onClick={() => setDrillDeptId(null)}
                        >
                            {`返回上级排行 · 当前下钻：${drilledDeptName}`}
                        </Button>
                    ) : drillLeader != null ? (
                        <Button
                            size="sm"
                            variant="secondary"
                            icon="arrowLeft"
                            onClick={() => setDrillLeader(null)}
                        >
                            {`返回领导排行 · 当前下钻：${drilledLeaderName}`}
                        </Button>
                    ) : null}
                    <Segmented
                        size="sm"
                        items={[
                            { value: 'week', label: '本周', testId: 'sup-ck-scope-week' },
                            { value: 'all', label: '全量', testId: 'sup-ck-scope-all' },
                        ]}
                        value={timeScope}
                        onChange={setTimeScope}
                        testId="sup-ck-time-scope"
                    />
                </div>

                {canCompanyReadonlyView ? (
                    <Segmented
                        items={[
                            { value: 'mine', label: '我的分管与下达', testId: 'sup-company-scope-mine' },
                            { value: 'company', label: '全公司总览（只读）', testId: 'sup-company-scope-all' },
                        ]}
                        value={companyViewMode}
                        onChange={(next) => {
                            setDrillLeader(null);
                            setDrillDeptId(null);
                            setCompanyViewMode(next);
                        }}
                        testId="sup-company-scope-switch"
                    />
                ) : null}
            </div>

            <div className="sup-metrics-cockpit-wrap">
                <MetricStrip
                    items={metricItems}
                    className="sup-metrics-compact sup-metrics-cockpit"
                    testId="sup-ck-kpis"
                />
            </div>

            <div className="sup-ck-grid sup-stagger-item" style={{ '--sup-i': 1 }}>
                <RankingPanel
                    tasks={baseScopedTasks}
                    depts={ds?.departments || []}
                    leaders={ds?.leaders || []}
                    today={ds?.bounds?.today || ''}
                    canSwitchDim={Boolean((ds?.scope_type === 'company' || isCompanyReadonlyActive) && hasMultipleLeaders)}
                    rankDim={rankDim}
                    onRankDimChange={(v) => {
                        setRankDim(v);
                        setDrillLeader(null);
                        setDrillDeptId(null);
                    }}
                    drillLeader={drillLeader}
                    drilledLeaderName={drilledLeaderName}
                    onExitLeaderDrill={
                        drillLeader != null
                            ? () => {
                                  setDrillLeader(null);
                                  setDrillDeptId(null);
                              }
                            : null
                    }
                    scopeDeptId={effectiveScopeDeptId}
                    drilledDeptName={drilledDeptName}
                    onExitDrill={drillDeptId != null ? () => setDrillDeptId(null) : null}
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
                    scopeCompany={isCompanyReadonlyActive}
                    view={isCompanyReadonlyActive ? 'company' : 'cockpit'}
                    onOpenTask={openTask}
                />
            </div>

            <DueApprovalDrawer
                open={Boolean(dueDrawerState)}
                initialTab={dueDrawerState || 'approvals'}
                timeScope={timeScope}
                todos={pendingTodos}
                weeklyTasks={matchedDueTasks}
                cats={ds?.categories || []}
                onClose={() => setDueDrawerState(null)}
                onOpenTask={openTask}
                onRefresh={loadDataset}
            />

            <CockpitDrillDrawer
                open={Boolean(drillDrawer)}
                title={drillDrawer?.title || '督办事项明细'}
                subtitle={drillDrawer?.subtitle || ''}
                tasks={drillDrawer?.tasks || []}
                cats={ds?.categories || []}
                initialStatusTab={drillDrawer?.initialStatusTab || 'all'}
                defaultArchiveStatus={drillDrawer?.defaultArchiveStatus || (drillDrawer?.initialStatusTab === 'done' ? 'archived' : 'unarchived')}
                focusDeptId={drillDrawer?.focusDeptId ?? null}
                me={me}
                onClose={() => setDrillDrawer(null)}
                onOpenTask={openTask}
                onDirectiveSent={async () => {
                    await Promise.all([loadDataset(), reload()]);
                }}
            />
        </div>
    );
}
