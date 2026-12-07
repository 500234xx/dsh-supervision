// 指挥驾驶舱主场（首页零任务长表 · 高频前置 · 全要素点击滑出联动快览抽屉）
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
    Button,
    DropdownMenu,
    EmptyState,
    MetricStrip,
    TableSkeleton,
    useHostTheme,
} from '@dsh-web/ui';
import { useSupData } from '../../app/DataProvider.jsx';
import { supApi } from '../../app/api.js';
import { taskMatchesDept, uName } from '../../lib/helpers.js';
import { isTaskCoopLag, isTaskEffectivelyDone, isTaskRespOverdue } from '../../lib/status.js';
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
        leaderScopeMode,
        setLeaderScopeMode,
    } = useSupData();
    const hostTheme = useHostTheme();
    const cacheKey = me?.username || '__anon__';

    const [ds, setDs] = useState(() => _cockpitCache.get(cacheKey) || null);
    const [loading, setLoading] = useState(() => !_cockpitCache.has(cacheKey));
    const [err, setErr] = useState(null);

    const [roleMode, setRoleMode] = useState('resp'); // 'resp' | 'coop'
    const [rankDim, setRankDim] = useState('leader'); // 'leader' | 'dept' | 'unit'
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
            const data = await supApi('/cockpit/dataset');
            _cockpitCache.set(cacheKey, data);
            setDs(data);
            if (!leaderScopeMode && data.default_leader_filter) {
                setLeaderScopeMode(data.default_leader_filter === 'mine' ? 'mine' : 'all');
            }
        } catch (e) {
            setErr(e.message || '加载驾驶舱数据失败');
        } finally {
            setLoading(false);
        }
    }, [cacheKey, leaderScopeMode, setLeaderScopeMode]);

    useEffect(() => {
        loadDataset({ silent: _cockpitCache.has(cacheKey) });
    }, [loadDataset, refreshTick, cacheKey]);

    const visibleCatIds = useMemo(() => {
        const set = new Set();
        for (const c of ds?.categories || []) {
            if (c.enabled !== false && c.in_cockpit_chart !== false && !hiddenCatIds.has(c.id)) {
                set.add(c.id);
            }
        }
        return set;
    }, [ds?.categories, hiddenCatIds]);

    const effectiveViewMode =
        ds?.scope_type === 'leader'
            ? ds?.allow_leader_company_switch
                ? leaderScopeMode || ds?.default_leader_filter || 'mine'
                : 'mine'
            : 'all';

    const effectiveScopeDeptId =
        drillDeptId ||
        (ds?.scope_type === 'dept' && (ds?.my_dept_ids || []).length === 1 ? ds.my_dept_ids[0] : null);

    useEffect(() => {
        if (!setCockpitQaCtx) return undefined;
        setCockpitQaCtx({
            viewMode: effectiveViewMode,
            roleMode,
            scope: drillDeptId ? 'dept' : ds?.scope_type,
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

    const dynamicHealth = useMemo(() => {
        if (Array.isArray(ds?.report_ledger)) {
            const subset = ds.report_ledger.filter((r) => {
                if (!scopedTaskIds.has(r.task_id)) return false;
                if (effectiveScopeDeptId != null && Number(r.dept_id) !== Number(effectiveScopeDeptId)) {
                    return false;
                }
                return true;
            });
            const total = subset.length;
            const onTime = subset.filter((r) => (r.on_time !== undefined ? Boolean(r.on_time) : !r.late)).length;
            const rate = total > 0 ? Math.round((onTime * 1000) / total) / 10 : null;
            return { total, rate };
        }
        const total = matchedCycleItems.length;
        const onTime = matchedCycleItems.filter((r) => !r.late).length;
        const rate = total > 0 ? Math.round((onTime * 1000) / total) / 10 : null;
        return { total, rate };
    }, [ds, scopedTaskIds, matchedCycleItems, effectiveScopeDeptId]);

    const pendingTodos = todos || ds?.todos || [];

    const kpi = useMemo(() => {
        const today = ds?.bounds?.today || '';
        const monthEnd = ds?.bounds?.month_end || '';
        const total = baseScopedTasks.length;
        const doneCnt = baseScopedTasks.filter((t) => isTaskEffectivelyDone(t)).length;
        const active = total - doneCnt;
        const overdueTasks = baseScopedTasks.filter((t) => isTaskRespOverdue(t));
        const coopLagTasks = baseScopedTasks.filter((t) => isTaskCoopLag(t));
        const dueMonthTasks = baseScopedTasks.filter(
            (t) => !isTaskEffectivelyDone(t) && t.deadline && today <= t.deadline && t.deadline <= monthEnd,
        );
        const dueTotal = matchedCycleItems.length;
        const dueDone = matchedCycleItems.filter(
            (r) => r.reported || r.submitted || r.status === 'flow' || r.status === 'done',
        ).length;
        return {
            pendingSign: pendingTodos.length,
            total,
            active,
            archived: doneCnt,
            overdue: overdueTasks.length,
            overdueTasks,
            coopLag: coopLagTasks.length,
            coopLagTasks,
            dueMonth: dueMonthTasks.length,
            dueMonthTasks,
            dueTotal,
            dueDone,
            dueUndue: Math.max(0, dueTotal - dueDone),
            schedTotal: dynamicHealth.total,
            onTimeDisplay: dynamicHealth.rate == null ? '—' : `${dynamicHealth.rate}%`,
        };
    }, [baseScopedTasks, matchedCycleItems, pendingTodos.length, dynamicHealth, ds?.bounds]);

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

    // 最常使用的核心动作与风险指标置前，且每一个指标格均可点击滑出对应视图
    const metricItems = useMemo(
        () => [
            {
                key: 'pending_sign',
                label: '待我签批 / 处理',
                value: kpi.pendingSign,
                tone: kpi.pendingSign > 0 ? 'warn' : 'brand',
                sub: kpi.pendingSign > 0 ? '点击集中签批办理' : '当前已全部清零',
                filterable: false,
                onClick: () => setDueDrawerState('approvals'),
                testId: 'sup-kpi-pending-sign',
            },
            {
                key: 'weekly_due',
                label: '本周期应办 / 未办',
                value: `${kpi.dueDone}/${kpi.dueTotal}`,
                tone: kpi.dueUndue > 0 ? 'warn' : 'brand',
                sub: kpi.dueUndue > 0 ? `未办 ${kpi.dueUndue} 项 · 点击查阅` : '已办 / 应办 · 全部完成',
                filterable: false,
                onClick: () => setDueDrawerState('cycle'),
                testId: 'sup-ck-weekly-due',
            },
            {
                key: 'overdue',
                label: '主办超期',
                value: kpi.overdue,
                tone: 'danger',
                sub: '点击弹出红灯事项',
                filterable: false,
                onClick: () =>
                    openDrill({
                        title: '主办超期红灯事项',
                        subtitle: `当前视野共 ${kpi.overdue} 项主办超期未完结事项`,
                        tasks: kpi.overdueTasks,
                        initialStatusTab: 'overdue',
                    }),
                testId: 'sup-kpi-overdue',
            },
            {
                key: 'coop_lag',
                label: '配合滞后',
                value: kpi.coopLag,
                tone: 'warn',
                sub: '点击弹出协办滞后事项',
                filterable: false,
                onClick: () =>
                    openDrill({
                        title: '配合部门滞后事项',
                        subtitle: `当前视野共 ${kpi.coopLag} 项配合滞后事项`,
                        tasks: kpi.coopLagTasks,
                        initialStatusTab: 'overdue',
                    }),
                testId: 'sup-kpi-coop-lag',
            },
            {
                key: 'due_month',
                label: '本月临期',
                value: kpi.dueMonth,
                sub: '点击查看本月到期在办',
                filterable: false,
                onClick: () =>
                    openDrill({
                        title: '本月临期在办事项',
                        subtitle: `本月内即将到期且尚未办结共 ${kpi.dueMonth} 项`,
                        tasks: kpi.dueMonthTasks,
                    }),
                testId: 'sup-kpi-due-month',
            },
            {
                key: 'total',
                label: '计入驾驶舱统计',
                value: kpi.total,
                sub: [
                    effectiveViewMode === 'mine' && ds?.scope_type === 'leader'
                        ? '我分管 / 牵头视野'
                        : ds?.scope_type === 'dept'
                          ? '本部门视野'
                          : '当前视野',
                    `在办 ${kpi.active}（不含已归档）`,
                    `已办结 ${kpi.archived}`,
                    (ds?.excluded_count || 0) > 0
                        ? `另 ${ds.excluded_count} 项未纳入督办`
                        : '不含未纳入督办',
                ].join(' · '),
                filterable: false,
                onClick: () =>
                    openDrill({
                        title: '计入驾驶舱统计的事项',
                        subtitle: `已计入统计 ${kpi.total} 项（在办 ${kpi.active}，不含已归档 · 已办结 ${kpi.archived}）`,
                        tasks: baseScopedTasks,
                    }),
                testId: 'sup-kpi-total',
            },
            {
                key: 'on_time',
                label: '按时反馈率',
                value: kpi.onTimeDisplay,
                sub: kpi.schedTotal > 0 ? `考核 ${kpi.schedTotal} 期 · 点击查明细` : '点击查看周期履约',
                filterable: false,
                onClick: () => setDueDrawerState('cycle'),
                testId: 'sup-kpi-ontime',
            },
        ],
        [kpi, baseScopedTasks, ds?.excluded_count, ds?.scope_type, effectiveViewMode],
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

        if (mode === 'unit') {
            const matched = baseScopedTasks.filter((tk) => {
                const brs = roleMode === 'coop' ? tk.coop_branches || [] : tk.resp_branches || [];
                if (brs.length === 0) {
                    return roleMode === 'resp' && String(row.key) === '待分配归口';
                }
                return brs.some((b) => {
                    const uk = b.unit_tag || (b.dept_name === '待分配归口' || Number(b.dept_id) === 0 ? '待分配归口' : '本单位');
                    return uk === String(row.key);
                });
            });
            openDrill({
                title: `${row.name} · ${roleTxt}事项${segTxt}`,
                subtitle: `所属单位关联事项共 ${matched.length} 项`,
                tasks: matched,
                initialStatusTab: segStatus,
            });
            return;
        }

        const matched = baseScopedTasks.filter((tk) => taskMatchesDept(tk, Number(row.key), roleMode));
        openDrill({
            title: `${row.name} · ${roleTxt}事项${segTxt}`,
            subtitle: `归口承办事项共 ${matched.length} 项`,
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
            .filter((c) => c.enabled !== false && c.in_cockpit_chart !== false)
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
                            点击下方任意指标数字、排行横条或图表分块即可滑出事项快览与集中签批抽屉；右上角可打开「督办助手」对话问数。（仅统计已纳入督办事项，在办不含已归档）
                        </span>
                    )}
                </div>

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

            <div className="sup-metrics-cockpit-wrap">
                <MetricStrip
                    items={metricItems}
                    className="sup-metrics-compact sup-metrics-cockpit"
                    testId="sup-ck-kpis"
                />
            </div>

            {/* 第一主视觉区：最高频使用的「领导/部门履约排行」+「本周期应办/未办督导榜」 */}
            <div className="sup-ck-grid">
                <RankingPanel
                    tasks={baseScopedTasks}
                    depts={ds?.departments || []}
                    leaders={ds?.leaders || []}
                    today={ds?.bounds?.today || ''}
                    canSwitchDim={ds?.scope_type === 'company'}
                    rankDim={rankDim}
                    onRankDimChange={(v) => {
                        setRankDim(v);
                        setDrillLeader(null);
                        setDrillDeptId(null);
                    }}
                    roleMode={roleMode}
                    onRoleModeChange={setRoleMode}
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
                    cycleItems={matchedCycleItems}
                    depts={ds?.departments || []}
                    onInspectDeptCycle={handleInspectDeptCycle}
                />
            </div>

            {/* 第二分析区：任务类别构成 + 近 12 周办结趋势 + 本月到期日历（每一项均可点击弹出明细） */}
            <div className="sup-ck-grid-3">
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
