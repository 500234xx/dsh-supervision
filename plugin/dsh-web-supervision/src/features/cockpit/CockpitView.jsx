// 指挥驾驶舱主场（先大后小 · 所见即所得：首格待我签批 + 实时重算按时反馈率 + 2x2 可视化图表 + 底部满宽联动明细表）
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
import { uName } from '../../lib/helpers.js';
import { getActiveCoopLagDepts, isTaskEffectivelyDone, isTaskRespOverdue } from '../../lib/status.js';
import { RankingPanel } from './RankingPanel.jsx';
import { CategoryDonutPanel } from './CategoryDonutPanel.jsx';
import { CalendarPanel, TrendPanel } from './TrendCalendarPanel.jsx';
import { CockpitTaskTable } from './CockpitTaskTable.jsx';
import { DueApprovalDrawer } from './DueApprovalDrawer.jsx';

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

    const [ds, setDs] = useState(null);
    const [loading, setLoading] = useState(true);
    const [err, setErr] = useState(null);

    const [roleMode, setRoleMode] = useState('resp'); // 'resp' | 'coop'
    const [drillDeptId, setDrillDeptId] = useState(null);
    const [dueDrawerState, setDueDrawerState] = useState(null); // null | 'approvals' | 'cycle'

    // 跨图表原地联动筛选状态
    const [hiddenCatIds, setHiddenCatIds] = useState(() => new Set());
    const [filter, setFilter] = useState({
        categoryId: null,
        deptId: null,
        executor: null,
        dueDate: null,
        kpiMode: null,
    });

    const loadDataset = useCallback(async () => {
        setLoading(true);
        setErr(null);
        try {
            const data = await supApi('/cockpit/dataset');
            setDs(data);
            if (!leaderScopeMode && data.default_leader_filter) {
                setLeaderScopeMode(data.default_leader_filter === 'mine' ? 'mine' : 'all');
            }
        } catch (e) {
            setErr(e.message || '加载驾驶舱数据失败');
        } finally {
            setLoading(false);
        }
    }, [leaderScopeMode, setLeaderScopeMode]);

    useEffect(() => {
        loadDataset();
    }, [loadDataset, refreshTick]);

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
        ds?.scope_type === 'leader' ? leaderScopeMode || ds?.default_leader_filter || 'mine' : 'all';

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
                ...filter,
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
        filter,
        visibleCatIds,
    ]);

    // 第一层基础视角过滤（兼顾「我分管/牵头」与「部门下钻」）
    const baseScopedTasks = useMemo(() => {
        const raw = ds?.tasks || [];
        return raw.filter((tk) => {
            if (!visibleCatIds.has(tk.category_id)) return false;
            if (effectiveViewMode === 'mine' && ds?.scope_type === 'leader' && !tk.is_my_lead) {
                return false;
            }
            if (drillDeptId != null) {
                const did = Number(drillDeptId);
                const inResp = (tk.resp_dept_ids || []).includes(did);
                const inCoop = (tk.coop_dept_ids || []).includes(did);
                if (!inResp && !inCoop) return false;
            }
            return true;
        });
    }, [ds?.tasks, ds?.scope_type, visibleCatIds, effectiveViewMode, drillDeptId]);

    // 排行面板数据源（保留所有部门/执行人对比横条，通过高亮区分选中项）
    const rankingScopedTasks = useMemo(() => {
        const today = ds?.bounds?.today || '';
        const monthEnd = ds?.bounds?.month_end || '';
        return baseScopedTasks.filter((tk) => {
            if (filter.categoryId != null && Number(tk.category_id) !== Number(filter.categoryId)) {
                return false;
            }
            if (filter.dueDate != null) {
                if (roleMode === 'coop') {
                    if (!(tk.coop_branches || []).some((b) => b.deadline === filter.dueDate)) return false;
                } else if (tk.deadline !== filter.dueDate) {
                    return false;
                }
            }
            if (filter.kpiMode === 'overdue' && !isTaskRespOverdue(tk, today)) return false;
            if (filter.kpiMode === 'coop_lag' && getActiveCoopLagDepts(tk).length === 0) return false;
            if (
                filter.kpiMode === 'due_month' &&
                (isTaskEffectivelyDone(tk) || !tk.deadline || tk.deadline < today || tk.deadline > monthEnd)
            ) {
                return false;
            }
            return true;
        });
    }, [baseScopedTasks, filter.categoryId, filter.dueDate, filter.kpiMode, roleMode, ds?.bounds]);

    // 交叉联动过滤后的最终任务集
    const filteredTasks = useMemo(() => {
        return rankingScopedTasks.filter((tk) => {
            if (filter.deptId != null) {
                const targetList = roleMode === 'coop' ? tk.coop_dept_ids || [] : tk.resp_dept_ids || [];
                if (!targetList.includes(Number(filter.deptId))) return false;
            }
            if (filter.executor != null) {
                const brs = roleMode === 'coop' ? tk.coop_branches || [] : tk.resp_branches || [];
                if (
                    !brs.some(
                        (b) =>
                            (effectiveScopeDeptId == null || Number(b.dept_id) === Number(effectiveScopeDeptId)) &&
                            (b.executor || '__unassigned__') === filter.executor,
                    )
                ) {
                    return false;
                }
            }
            return true;
        });
    }, [rankingScopedTasks, filter.deptId, filter.executor, roleMode, effectiveScopeDeptId]);

    const filteredTaskIds = useMemo(() => new Set(filteredTasks.map((t) => t.id)), [filteredTasks]);

    // 动态过滤本周期应办反馈清单（兼容 due_reps / due_this_week / weekly_due_reports）
    const matchedCycleItems = useMemo(() => {
        const rawDue = ds?.due_reps || ds?.due_this_week || ds?.weekly_due_reports || [];
        const activeDeptConstraint = filter.deptId ?? effectiveScopeDeptId;
        return rawDue.filter((r) => {
            if (!filteredTaskIds.has(r.task_id)) return false;
            if (activeDeptConstraint != null && Number(r.dept_id) !== Number(activeDeptConstraint)) {
                return false;
            }
            if (
                (filter.deptId != null || filter.executor != null) &&
                r.branch_kind &&
                r.branch_kind !== roleMode
            ) {
                return false;
            }
            if (filter.executor != null && r.executor !== undefined) {
                if ((r.executor || '__unassigned__') !== filter.executor) return false;
            }
            return true;
        });
    }, [ds, filteredTaskIds, filter.deptId, filter.executor, effectiveScopeDeptId, roleMode]);

    // 动态实时重算当前筛选子集的「按时反馈率」（优先消费后端 report_ledger，回退 due_reps）
    const dynamicHealth = useMemo(() => {
        const activeDeptConstraint = filter.deptId ?? effectiveScopeDeptId;
        const hasSubFilter = Boolean(
            (effectiveViewMode === 'mine' && ds?.scope_type === 'leader') ||
                drillDeptId != null ||
                filter.categoryId != null ||
                filter.deptId != null ||
                filter.executor != null ||
                filter.dueDate != null ||
                filter.kpiMode != null ||
                hiddenCatIds.size > 0,
        );

        if (Array.isArray(ds?.report_ledger)) {
            const subset = ds.report_ledger.filter((r) => {
                if (!filteredTaskIds.has(r.task_id)) return false;
                if (activeDeptConstraint != null && Number(r.dept_id) !== Number(activeDeptConstraint)) {
                    return false;
                }
                const rk = r.kind || r.branch_kind;
                if ((filter.deptId != null || filter.executor != null) && rk && rk !== roleMode) {
                    return false;
                }
                if (filter.executor != null && (r.executor || '__unassigned__') !== filter.executor) {
                    return false;
                }
                return true;
            });
            const total = subset.length;
            const onTime = subset.filter((r) => (r.on_time !== undefined ? Boolean(r.on_time) : !r.late)).length;
            const rate = total > 0 ? Math.round((onTime * 1000) / total) / 10 : null;
            return { total, rate };
        }

        if (!hasSubFilter && ds?.health) {
            return {
                total: Number(ds.health.total_reports || 0),
                rate: ds.health.on_time_rate_nullable ?? null,
            };
        }

        const total = matchedCycleItems.length;
        const onTime = matchedCycleItems.filter((r) => !r.late).length;
        const rate = total > 0 ? Math.round((onTime * 1000) / total) / 10 : null;
        return { total, rate };
    }, [
        ds,
        filteredTaskIds,
        matchedCycleItems,
        effectiveViewMode,
        drillDeptId,
        effectiveScopeDeptId,
        filter,
        roleMode,
        hiddenCatIds.size,
    ]);

    const pendingTodos = todos || ds?.todos || [];

    const kpi = useMemo(() => {
        const today = ds?.bounds?.today || '';
        const monthEnd = ds?.bounds?.month_end || '';
        const total = filteredTasks.length;
        const doneCnt = filteredTasks.filter((t) => isTaskEffectivelyDone(t)).length;
        const active = total - doneCnt;
        const overdue = filteredTasks.filter((t) => isTaskRespOverdue(t, today)).length;
        const coopLag = filteredTasks.filter((t) => getActiveCoopLagDepts(t).length > 0).length;
        const dueMonth = filteredTasks.filter(
            (t) => !isTaskEffectivelyDone(t) && t.deadline && today <= t.deadline && t.deadline <= monthEnd,
        ).length;
        const dueTotal = matchedCycleItems.length;
        const dueDone = matchedCycleItems.filter(
            (r) => r.reported || r.submitted || r.status === 'flow' || r.status === 'done',
        ).length;
        return {
            pendingSign: pendingTodos.length,
            total,
            active,
            archived: doneCnt,
            overdue,
            coopLag,
            dueMonth,
            dueTotal,
            dueDone,
            schedTotal: dynamicHealth.total,
            onTimeDisplay: dynamicHealth.rate == null ? '—' : `${dynamicHealth.rate}%`,
        };
    }, [filteredTasks, matchedCycleItems, pendingTodos.length, dynamicHealth, ds?.bounds]);

    const dynamicTrend = useMemo(() => {
        const weeks = ds?.bounds?.weeks_12 || [];
        return weeks.map((w) => {
            let due = 0;
            let doneOnTime = 0;
            for (const t of filteredTasks) {
                if (t.deadline && w.start <= t.deadline && t.deadline <= w.end) {
                    due += 1;
                    if (isTaskEffectivelyDone(t) && (!t.archived_at || t.archived_at <= t.deadline)) {
                        doneOnTime += 1;
                    }
                }
            }
            return { week: w.label, due, done_on_time: doneOnTime };
        });
    }, [ds?.bounds?.weeks_12, filteredTasks]);

    const metricItems = useMemo(
        () => [
            {
                key: 'pending_sign',
                label: '待我签批',
                value: kpi.pendingSign,
                tone: kpi.pendingSign > 0 ? 'warn' : 'brand',
                sub: kpi.pendingSign > 0 ? '点击集中签批' : '当前已全部审结',
                onClick: () => setDueDrawerState('approvals'),
                testId: 'sup-kpi-pending-sign',
            },
            {
                key: 'total',
                label: '督办事项总数',
                value: kpi.total,
                sub: `在办 ${kpi.active} · 办结 ${kpi.archived}`,
                onClick: () => setFilter((p) => ({ ...p, kpiMode: null })),
                testId: 'sup-kpi-total',
            },
            {
                key: 'overdue',
                label: '主办超期',
                value: kpi.overdue,
                tone: 'danger',
                sub: '点击筛选红灯事项',
                testId: 'sup-kpi-overdue',
            },
            {
                key: 'coop_lag',
                label: '配合滞后',
                value: kpi.coopLag,
                tone: 'warn',
                sub: '协办超期预警',
                testId: 'sup-kpi-coop-lag',
            },
            {
                key: 'due_month',
                label: '本月到期',
                value: kpi.dueMonth,
                sub: '在办临期跟进',
                testId: 'sup-kpi-due-month',
            },
            {
                key: 'weekly_due',
                label: '本周期反馈',
                value: `${kpi.dueDone}/${kpi.dueTotal}`,
                sub: '已办 / 应办 · 点击查阅',
                onClick: () => setDueDrawerState('cycle'),
                testId: 'sup-ck-weekly-due',
            },
            {
                key: 'on_time',
                label: '按时反馈率',
                value: kpi.onTimeDisplay,
                sub: kpi.schedTotal > 0 ? `当前口径 ${kpi.schedTotal} 期` : '暂无周期考核分母',
                filterable: false,
                testId: 'sup-kpi-ontime',
            },
        ],
        [kpi],
    );

    const drilledDeptName =
        drillDeptId != null
            ? (ds?.departments || []).find((d) => Number(d.id) === Number(drillDeptId))?.name || '所选部门'
            : null;

    const activeFilterTags = useMemo(() => {
        const list = [];
        if (drillDeptId != null) {
            list.push({
                key: 'drill',
                label: `下钻部门：${drilledDeptName}`,
                clear: () => {
                    setDrillDeptId(null);
                    setFilter((p) => ({ ...p, executor: null }));
                },
            });
        }
        if (filter.categoryId != null) {
            const c = (ds?.categories || []).find((x) => Number(x.id) === Number(filter.categoryId));
            list.push({
                key: 'cat',
                label: `类别：${c?.name || filter.categoryId}`,
                clear: () => setFilter((p) => ({ ...p, categoryId: null })),
            });
        }
        if (filter.deptId != null) {
            const d = (ds?.departments || []).find((x) => Number(x.id) === Number(filter.deptId));
            list.push({
                key: 'dept',
                label: `${roleMode === 'coop' ? '配合' : '主办'}：${d?.name || filter.deptId}`,
                clear: () => setFilter((p) => ({ ...p, deptId: null })),
            });
        }
        if (filter.executor != null) {
            list.push({
                key: 'exec',
                label: `执行人：${filter.executor === '__unassigned__' ? '待指派' : uName(filter.executor)}`,
                clear: () => setFilter((p) => ({ ...p, executor: null })),
            });
        }
        if (filter.dueDate != null) {
            list.push({
                key: 'due',
                label: `到期日：${filter.dueDate}`,
                clear: () => setFilter((p) => ({ ...p, dueDate: null })),
            });
        }
        if (filter.kpiMode != null) {
            const map = { overdue: '主办超期', coop_lag: '配合滞后', due_month: '本月到期' };
            list.push({
                key: 'kpi',
                label: `风险：${map[filter.kpiMode] || filter.kpiMode}`,
                clear: () => setFilter((p) => ({ ...p, kpiMode: null })),
            });
        }
        return list;
    }, [filter, drillDeptId, drilledDeptName, ds?.categories, ds?.departments, roleMode]);

    const clearAllFilters = () => {
        setDrillDeptId(null);
        setFilter({
            categoryId: null,
            deptId: null,
            executor: null,
            dueDate: null,
            kpiMode: null,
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
                            onClick={() => {
                                setDrillDeptId(null);
                                setFilter((p) => ({ ...p, executor: null }));
                            }}
                        >
                            {`返回全公司排行 · 当前下钻：${drilledDeptName}`}
                        </Button>
                    ) : (
                        <span className="q-subtle">
                            点击任意指标卡、部门横条、类别扇区或到期日历，下方满宽事项表实时联动过滤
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

            <MetricStrip
                items={metricItems}
                activeKey={filter.kpiMode}
                onSelect={(k) => setFilter((p) => ({ ...p, kpiMode: k }))}
                className="sup-metrics-compact"
                testId="sup-ck-kpis"
            />

            <div className="sup-ck-grid">
                <RankingPanel
                    tasks={rankingScopedTasks}
                    depts={ds?.departments || []}
                    roleMode={roleMode}
                    onRoleModeChange={(v) => {
                        setRoleMode(v);
                        setFilter((p) => ({ ...p, deptId: null, executor: null }));
                    }}
                    scopeDeptId={effectiveScopeDeptId}
                    drilledDeptName={drilledDeptName}
                    onExitDrill={
                        drillDeptId != null
                            ? () => {
                                  setDrillDeptId(null);
                                  setFilter((p) => ({ ...p, executor: null }));
                              }
                            : null
                    }
                    restrictToDepts={ds?.scope_type === 'dept'}
                    selectedDeptId={filter.deptId}
                    selectedExecutor={filter.executor}
                    onSelectDept={(did) => setFilter((p) => ({ ...p, deptId: did }))}
                    onDrillDept={(did) => {
                        setDrillDeptId(did);
                        setFilter((p) => ({ ...p, deptId: null, executor: null }));
                    }}
                    onSelectExecutor={(ex) => setFilter((p) => ({ ...p, executor: ex }))}
                />

                <CategoryDonutPanel
                    tasks={baseScopedTasks}
                    categories={ds?.categories || []}
                    selectedCategoryId={filter.categoryId}
                    onSelectCategory={(cid) => setFilter((p) => ({ ...p, categoryId: cid }))}
                    chartTheme={hostTheme}
                />

                <TrendPanel dynamicTrend={dynamicTrend} chartTheme={hostTheme} />

                <CalendarPanel
                    tasks={filteredTasks}
                    bounds={ds?.bounds || {}}
                    roleMode={roleMode}
                    selectedDueDate={filter.dueDate}
                    onSelectDueDate={(dt) => setFilter((p) => ({ ...p, dueDate: dt }))}
                />
            </div>

            <CockpitTaskTable
                tasks={filteredTasks}
                me={me}
                activeFilterTags={activeFilterTags}
                onClearAllFilters={clearAllFilters}
                onOpenTask={openTask}
                onDirectiveSent={async () => {
                    await Promise.all([loadDataset(), reload()]);
                }}
            />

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
        </div>
    );
}
