// 指挥驾驶舱主场（首页零任务长表 · 高频前置 · 全要素点击滑出联动快览抽屉）
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
    Button,
    DropdownMenu,
    EmptyState,
    MetricStrip,
    Segmented,
    TableSkeleton,
    useHostTheme,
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

// 督办指挥驾驶舱 SWR 内存缓存（按登录账号隔离，切页返回 0ms 秒出，后台静默刷新）
const _cockpitCache = new Map();

export function CockpitView() {
    const {
        me,
        todos,
        refreshTick,
        reload,
        openTask,
        setCockpitQaCtx,
        canCompanyReadonlyView,
        companyViewMode,
        setCompanyViewMode,
    } = useSupData();
    const hostTheme = useHostTheme();
    const isCompanyReadonlyActive = Boolean(canCompanyReadonlyView && companyViewMode === 'company');
    const cacheKey = `${me?.username || '__anon__'}:${isCompanyReadonlyActive ? 'company' : 'mine'}`;

    const [ds, setDs] = useState(() => _cockpitCache.get(cacheKey) || null);
    const [loading, setLoading] = useState(() => !_cockpitCache.has(cacheKey));
    const [err, setErr] = useState(null);

    const roleMode = 'resp';
    const [rankDim, setRankDim] = useState('dept'); // 'dept' | 'leader'
    const [drillLeader, setDrillLeader] = useState(null);
    const [drillDeptId, setDrillDeptId] = useState(null);
    const [dueDrawerState, setDueDrawerState] = useState(null); // null | 'approvals' | 'cycle'
    const [drillDrawer, setDrillDrawer] = useState(null); // { title, subtitle, tasks, initialStatusTab, focusDeptId }

    const [hiddenCatIds, setHiddenCatIds] = useState(() => new Set());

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

    const visibleCatIds = useMemo(() => {
        const set = new Set();
        for (const c of ds?.categories || []) {
            if (c.enabled !== false && !hiddenCatIds.has(c.id)) {
                set.add(c.id);
            }
        }
        return set;
    }, [ds?.categories, hiddenCatIds]);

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
            filter: {
                roleMode,
                visibleCatIds: [...visibleCatIds],
            },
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
        visibleCatIds,
    ]);

    const baseScopedTasks = useMemo(() => {
        const raw = ds?.tasks || [];
        return raw.filter((tk) => {
            if (!visibleCatIds.has(tk.category_id)) return false;
            if (effectiveViewMode === 'mine' && ds?.scope_type === 'leader' && !tk.is_my_lead) {
                return false;
            }
            if (drillLeader != null) {
                const lls = roleMode === 'coop' ? tk.coop_lead_leaders || [] : tk.lead_leaders || [];
                if (!lls.includes(drillLeader)) return false;
            }
            if (drillDeptId != null && !taskMatchesDept(tk, drillDeptId)) return false;
            return true;
        });
    }, [ds?.tasks, ds?.scope_type, visibleCatIds, effectiveViewMode, drillLeader, roleMode, drillDeptId]);

    const scopedTaskIds = useMemo(() => new Set(baseScopedTasks.map((t) => t.id)), [baseScopedTasks]);

    const matchedCycleItems = useMemo(() => {
        const rawDue = ds?.due_reps || ds?.due_this_week || [];
        return rawDue.filter((r) => {
            if (!scopedTaskIds.has(r.task_id)) return false;
            if (effectiveScopeDeptId != null && Number(r.dept_id) !== Number(effectiveScopeDeptId)) {
                return false;
            }
            return true;
        });
    }, [ds, scopedTaskIds, effectiveScopeDeptId]);

    const matchedWeeklyTasks = useMemo(() => {
        const rawWeekly = ds?.weekly_tasks || [];
        return rawWeekly.filter((wt) => {
            if (!scopedTaskIds.has(wt.task_id)) return false;
            const dIds = (wt.resp_dept_ids || wt.dept_ids || []).map(Number);
            if (effectiveScopeDeptId != null && !dIds.includes(Number(effectiveScopeDeptId))) {
                return false;
            }
            return true;
        });
    }, [ds?.weekly_tasks, scopedTaskIds, effectiveScopeDeptId]);

    const pendingTodos = todos || ds?.todos || [];

    const kpi = useMemo(() => {
        const total = baseScopedTasks.length;
        const doneCnt = baseScopedTasks.filter((t) => isTaskEffectivelyDone(t)).length;
        const active = total - doneCnt;
        const overdueTasks = baseScopedTasks.filter((t) => isTaskRespOverdue(t));
        const weekTaskTotal = matchedWeeklyTasks.length;
        const weekTaskDone = matchedWeeklyTasks.filter((wt) => wt.done).length;
        return {
            pendingSign: pendingTodos.length,
            total,
            active,
            archived: doneCnt,
            overdue: overdueTasks.length,
            overdueTasks,
            weekTaskTotal,
            weekTaskDone,
            weekTaskUndue: Math.max(0, weekTaskTotal - weekTaskDone),
        };
    }, [baseScopedTasks, matchedWeeklyTasks, pendingTodos.length]);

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

    const openDrill = (payload) => {
        setDrillDrawer({
            initialStatusTab: 'all',
            focusDeptId: null,
            ...payload,
        });
    };

    // 统一收敛为 4 项核心指标（全部可点击弹出联动抽屉）
    const metricItems = useMemo(
        () => [
            {
                key: 'pending_sign',
                label: '待我处理',
                value: kpi.pendingSign,
                tone: kpi.pendingSign > 0 ? 'warn' : 'brand',
                sub: kpi.pendingSign > 0 ? '点击勾选批量处理' : '当前已全部清零',
                filterable: false,
                onClick: () => setDueDrawerState('approvals'),
                testId: 'sup-kpi-pending-sign',
            },
            {
                key: 'weekly_due',
                label: '本周已办 / 应办',
                value: `${kpi.weekTaskDone}/${kpi.weekTaskTotal}`,
                tone: kpi.weekTaskUndue > 0 ? 'warn' : 'brand',
                sub: kpi.weekTaskUndue > 0 ? `未办 ${kpi.weekTaskUndue} 项 · 按任务计` : '本周任务全部已办',
                filterable: false,
                onClick: () => setDueDrawerState('cycle'),
                testId: 'sup-ck-weekly-due',
            },
            {
                key: 'total',
                label: '全部任务',
                value: kpi.total,
                sub: `在办 ${kpi.active} · 已办结 ${kpi.archived}（默认在办+近30天完结）`,
                filterable: false,
                onClick: () =>
                    openDrill({
                        title: '全部任务',
                        subtitle: `当前视野共 ${kpi.total} 项任务（默认展示在办与近 30 天完结）`,
                        tasks: baseScopedTasks,
                        defaultWindowMode: 'recent30',
                    }),
                testId: 'sup-kpi-total',
            },
            {
                key: 'overdue',
                label: '超期任务',
                value: kpi.overdue,
                tone: 'danger',
                sub: '点击查看超期未完结事项',
                filterable: false,
                onClick: () =>
                    openDrill({
                        title: '超期任务',
                        subtitle: `当前视野共 ${kpi.overdue} 项主办超期未完结事项`,
                        tasks: kpi.overdueTasks,
                        initialStatusTab: 'overdue',
                        defaultWindowMode: 'all',
                    }),
                testId: 'sup-kpi-overdue',
            },
        ],
        [kpi, baseScopedTasks],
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
        const roleTxt = roleMode === 'coop' ? '配合协同' : '主办履约';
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
                const lls =
                    roleMode === 'coop'
                        ? tk.coop_lead_leaders || []
                        : tk.lead_leaders?.length
                          ? tk.lead_leaders
                          : ['__unassigned__'];
                return lls.includes(String(row.key));
            });
            openDrill({
                title: `${row.name} · ${roleTxt}事项${segTxt}`,
                subtitle: `分管/牵头事项共 ${matched.length} 项`,
                tasks: matched,
                initialStatusTab: segStatus,
            });
            return;
        }

        if (mode === 'exec') {
            const matched = baseScopedTasks.filter((tk) => {
                const brs = roleMode === 'coop' ? tk.coop_branches || [] : tk.resp_branches || [];
                return brs.some(
                    (b) =>
                        (effectiveScopeDeptId == null || Number(b.dept_id) === Number(effectiveScopeDeptId)) &&
                        (b.executor || '__unassigned__') === row.key,
                );
            });
            openDrill({
                title: `${row.name} · ${roleTxt}事项${segTxt}`,
                subtitle: `${drilledDeptName ? `${drilledDeptName} · ` : ''}承接事项共 ${matched.length} 项`,
                tasks: matched,
                initialStatusTab: segStatus,
                focusDeptId: effectiveScopeDeptId,
            });
            return;
        }

        const matched = baseScopedTasks.filter((tk) => taskMatchesDept(tk, Number(row.key), roleMode));
        openDrill({
            title: `${row.name} · ${roleTxt}事项${segTxt}`,
            subtitle: `部门中心主办事项共 ${matched.length} 项`,
            tasks: matched,
            initialStatusTab: segStatus,
            focusDeptId: Number(row.key) > 0 ? Number(row.key) : null,
        });
    };

    const handleInspectDeptCycle = (deptRow, filterMode = 'all') => {
        const targetIds = filterMode === 'undue'
            ? deptRow.undueTaskIds
            : filterMode === 'done'
              ? new Set([...deptRow.taskIds].filter((id) => !deptRow.undueTaskIds.has(id)))
              : deptRow.taskIds;
        const matched = baseScopedTasks.filter((tk) => targetIds.has(tk.id));
        const modeTxt = filterMode === 'undue' ? '本周期未办事项' : filterMode === 'done' ? '本周期已办事项' : '本周期应办事项';
        openDrill({
            title: `${deptRow.deptName} · ${modeTxt}`,
            subtitle: `本周期已办 ${deptRow.done} / 应办 ${deptRow.total}（未办 ${deptRow.undue}）`,
            tasks: matched,
            focusDeptId: deptRow.deptId,
        });
    };

    const handleSelectCategory = (cid) => {
        if (cid == null) return;
        const cat = (ds?.categories || []).find((c) => Number(c.id) === Number(cid));
        const matched = baseScopedTasks.filter((tk) => Number(tk.category_id) === Number(cid));
        openDrill({
            title: `${cat?.name || '指定类别'} · 督办事项`,
            subtitle: `该类别共 ${matched.length} 项事项`,
            tasks: matched,
        });
    };

    const handleSelectWeek = (wk) => {
        if (!wk) return;
        const matched = baseScopedTasks.filter(
            (tk) => tk.deadline && wk.start <= tk.deadline && tk.deadline <= wk.end,
        );
        openDrill({
            title: `周度到期事项（${wk.start} ~ ${wk.end}）`,
            subtitle: `当周应到期 ${matched.length} 项`,
            tasks: matched,
        });
    };

    const handleSelectDueDate = (isoDate) => {
        if (!isoDate) return;
        const matched = baseScopedTasks.filter((tk) => {
            if (roleMode === 'coop') {
                return (tk.coop_branches || []).some((b) => b.deadline === isoDate);
            }
            return tk.deadline === isoDate;
        });
        openDrill({
            title: `${isoDate} 到期督办事项`,
            subtitle: `当日到期共 ${matched.length} 项`,
            tasks: matched,
        });
    };

    const catToggleMenu = useMemo(() => {
        return (ds?.categories || [])
            .filter((c) => c.enabled !== false)
            .map((c) => {
                const visible = !hiddenCatIds.has(c.id);
                return {
                    key: `cat-${c.id}`,
                    icon: visible ? 'check' : undefined,
                    label: c.name,
                    onClick: () => {
                        setHiddenCatIds((prev) => {
                            const next = new Set(prev);
                            if (next.has(c.id)) next.delete(c.id);
                            else if (visibleCatIds.size > 1) next.add(c.id);
                            return next;
                        });
                    },
                };
            });
    }, [ds?.categories, hiddenCatIds, visibleCatIds.size]);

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
                    ) : (
                        <span className="q-subtle" data-testid="sup-ck-caliber">
                            点击下方任意指标数字、排行横条或图表分块即可滑出事项快览与待我处理抽屉；右上角可打开「督办助手」对话问数。（仅统计已纳入督办事项，在办不含已归档）
                        </span>
                    )}
                </div>

                <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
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

                    <DropdownMenu
                        align="right"
                        trigger={
                            <Button size="sm" variant="secondary" icon="filter">
                                {`统计类别（${visibleCatIds.size}）`}
                            </Button>
                        }
                        items={catToggleMenu}
                    />
                </div>
            </div>

            <div className="sup-metrics-cockpit-wrap">
                <MetricStrip
                    items={metricItems}
                    className="sup-metrics-compact sup-metrics-cockpit"
                    testId="sup-ck-kpis"
                />
            </div>

            {/* 第一主视觉区：最高频使用的「领导/部门履约排行」+「本周期应办/未办督导榜」 */}
            <div className="sup-ck-grid sup-stagger-item" style={{ '--sup-i': 1 }}>
                <RankingPanel
                    tasks={baseScopedTasks}
                    depts={ds?.departments || []}
                    leaders={ds?.leaders || []}
                    today={ds?.bounds?.today || ''}
                    canSwitchDim={ds?.scope_type === 'company' || isCompanyReadonlyActive}
                    rankDim={rankDim}
                    onRankDimChange={(v) => {
                        setRankDim(v);
                        setDrillLeader(null);
                        setDrillDeptId(null);
                    }}
                    roleMode="resp"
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
                    weeklyTasks={matchedWeeklyTasks}
                    cycleItems={matchedCycleItems}
                    depts={ds?.departments || []}
                    onInspectDeptCycle={handleInspectDeptCycle}
                />
            </div>

            {/* 第二分析区：任务类别构成 + 近 12 周办结趋势 + 本月到期日历（每一项均可点击弹出明细） */}
            <div className="sup-ck-grid-3 sup-stagger-item" style={{ '--sup-i': 2 }}>
                <CategoryDonutPanel
                    tasks={baseScopedTasks}
                    categories={ds?.categories || []}
                    onSelectCategory={handleSelectCategory}
                    chartTheme={hostTheme}
                />

                <TrendPanel
                    dynamicTrend={dynamicTrend}
                    chartTheme={hostTheme}
                    onSelectWeek={handleSelectWeek}
                />

                <CalendarPanel
                    tasks={baseScopedTasks}
                    bounds={ds?.bounds || {}}
                    roleMode={roleMode}
                    onSelectDueDate={handleSelectDueDate}
                />
            </div>

            <DueApprovalDrawer
                open={Boolean(dueDrawerState)}
                initialTab={dueDrawerState || 'approvals'}
                todos={pendingTodos}
                weeklyTasks={matchedWeeklyTasks}
                cycleItems={matchedCycleItems}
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
                initialStatusTab={drillDrawer?.initialStatusTab || 'all'}
                defaultWindowMode={drillDrawer?.defaultWindowMode || 'all'}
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
