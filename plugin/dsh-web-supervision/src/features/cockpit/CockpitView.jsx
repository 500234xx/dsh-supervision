import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
    Button,
    DropdownMenu,
    EmptyState,
    MetricStrip,
    Segmented,
    TableSkeleton,
    Tag,
    useHostTheme,
} from '@dsh-web/ui';
import { useSupData } from '../../app/DataProvider.jsx';
import { supApi } from '../../app/api.js';
import { uName } from '../../lib/helpers.js';
import { RankingPanel } from './RankingPanel.jsx';
import { CategoryDonutPanel } from './CategoryDonutPanel.jsx';
import { TrendCalendarPanel } from './TrendCalendarPanel.jsx';
import { PriorityPanel } from './PriorityPanel.jsx';
import { WeeklyDueDrawer } from './WeeklyDueDrawer.jsx';

export function CockpitView() {
    const { me, refreshTick, reload, openTask, openTaskList, setCockpitQaCtx } = useSupData();
    const hostTheme = useHostTheme();

    const [ds, setDs] = useState(null);
    const [loading, setLoading] = useState(true);
    const [err, setErr] = useState(null);

    const [viewMode, setViewMode] = useState(null); // 'mine' | 'all'
    const [roleMode, setRoleMode] = useState('resp'); // 'resp' | 'coop'
    const [drillDeptId, setDrillDeptId] = useState(null);
    const [weeklyDrawerOpen, setWeeklyDrawerOpen] = useState(false);

    // 跨图表联动筛选状态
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
            const params = new URLSearchParams();
            if (drillDeptId) {
                params.set('scope', 'dept');
                params.set('dept_id', String(drillDeptId));
            }
            const data = await supApi(`/cockpit/dataset?${params.toString()}`);
            setDs(data);
            setViewMode((prev) => prev || data.default_leader_filter || 'all');
        } catch (e) {
            setErr(e.message || '加载驾驶舱数据失败');
        } finally {
            setLoading(false);
        }
    }, [drillDeptId]);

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

    const effectiveViewMode = viewMode || ds?.default_leader_filter || 'all';
    const effectiveScopeDeptId =
        drillDeptId ||
        (ds?.scope_type === 'dept' && (ds?.my_dept_ids || []).length === 1 ? ds.my_dept_ids[0] : null);

    useEffect(() => {
        if (!setCockpitQaCtx) return undefined;
        setCockpitQaCtx({
            viewMode: effectiveViewMode,
            roleMode,
            scope: drillDeptId ? 'dept' : ds?.scope,
            deptId: effectiveScopeDeptId,
            filter: {
                ...filter,
                roleMode,
                visibleCatIds: [...visibleCatIds],
            },
        });
        return () => setCockpitQaCtx(null);
    }, [setCockpitQaCtx, effectiveViewMode, roleMode, drillDeptId, ds?.scope, effectiveScopeDeptId, filter, visibleCatIds]);

    // 第一层基础范围过滤（与环图同源，保证顶部第 1 格督办事项总数 === 类别环图扇区之和）
    const baseScopedTasks = useMemo(() => {
        const raw = ds?.tasks || [];
        return raw.filter((tk) => {
            if (!visibleCatIds.has(tk.category_id)) return false;
            if (effectiveViewMode === 'mine' && ds?.scope_type === 'leader' && !tk.is_my_lead) {
                return false;
            }
            return true;
        });
    }, [ds?.tasks, ds?.scope_type, visibleCatIds, effectiveViewMode]);

    // 排行面板数据源：应用除部门/执行人自身点击外的联动条件，保持全部对比柱条可见并通过透明度高亮选中柱条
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
            if (filter.kpiMode === 'overdue' && (tk.done || !tk.overdue)) return false;
            if (filter.kpiMode === 'coop_lag' && (tk.done || !(tk.coop_lag_depts || []).length)) return false;
            if (
                filter.kpiMode === 'due_month' &&
                (tk.done || !tk.deadline || tk.deadline < today || tk.deadline > monthEnd)
            ) {
                return false;
            }
            return true;
        });
    }, [baseScopedTasks, filter.categoryId, filter.dueDate, filter.kpiMode, roleMode, ds?.bounds]);

    // 交叉图表联动过滤后的最终任务集
    const filteredTasks = useMemo(() => {
        return rankingScopedTasks.filter((tk) => {
            if (filter.deptId != null) {
                const targetList = roleMode === 'coop' ? tk.coop_dept_ids || [] : tk.resp_dept_ids || [];
                if (!targetList.includes(Number(filter.deptId))) return false;
            }
            if (filter.executor != null) {
                const brs = roleMode === 'coop' ? tk.coop_branches || [] : tk.resp_branches || [];
                if (!brs.some((b) => (b.executor || '__unassigned__') === filter.executor)) return false;
            }
            return true;
        });
    }, [rankingScopedTasks, filter.deptId, filter.executor, roleMode]);

    const filteredTaskIds = useMemo(() => new Set(filteredTasks.map((t) => t.id)), [filteredTasks]);

    const weeklyItems = useMemo(() => {
        return (ds?.weekly_due_reports || []).filter((r) => filteredTaskIds.has(r.task_id));
    }, [ds?.weekly_due_reports, filteredTaskIds]);

    const kpi = useMemo(() => {
        const today = ds?.bounds?.today || '';
        const monthEnd = ds?.bounds?.month_end || '';
        const total = filteredTasks.length;
        const archived = filteredTasks.filter((t) => t.done).length;
        const active = total - archived;
        const overdue = filteredTasks.filter((t) => !t.done && t.overdue).length;
        const coopLag = filteredTasks.filter((t) => !t.done && (t.coop_lag_depts || []).length > 0).length;
        const dueMonth = filteredTasks.filter(
            (t) => !t.done && t.deadline && today <= t.deadline && t.deadline <= monthEnd,
        ).length;
        const weeklyTotal = weeklyItems.length;
        const weeklyDone = weeklyItems.filter((r) => r.reported).length;
        const onTimeNullable = ds?.health?.on_time_rate_nullable;
        return {
            total,
            active,
            archived,
            overdue,
            coopLag,
            dueMonth,
            weeklyTotal,
            weeklyDone,
            onTimeDisplay: onTimeNullable == null ? '—' : `${onTimeNullable}%`,
        };
    }, [filteredTasks, weeklyItems, ds?.bounds, ds?.health]);

    const dynamicTrend = useMemo(() => {
        const weeks = ds?.bounds?.weeks_12 || [];
        return weeks.map((w) => {
            let due = 0;
            let doneOnTime = 0;
            for (const t of filteredTasks) {
                if (t.deadline && w.start <= t.deadline && t.deadline <= w.end) {
                    due += 1;
                    if (t.done && (!t.archived_at || t.archived_at <= t.deadline)) {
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
                key: 'total',
                label: '督办事项总数',
                value: kpi.total,
                sub: `在办 ${kpi.active} · 归档 ${kpi.archived}`,
                filterable: false,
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
                label: '本周应办反馈',
                value: `${kpi.weeklyDone}/${kpi.weeklyTotal}`,
                sub: '点击查看周期单',
                onClick: () => setWeeklyDrawerOpen(true),
                testId: 'sup-ck-weekly-due',
            },
            {
                key: 'on_time',
                label: '按时反馈率',
                value: kpi.onTimeDisplay,
                sub: ds?.health?.total_reports ? `共 ${ds.health.total_reports} 期周期单` : '暂无周期考核分母',
                filterable: false,
                testId: 'sup-kpi-ontime',
            },
        ],
        [kpi, ds?.health?.total_reports],
    );

    const activeFilterTags = useMemo(() => {
        const list = [];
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
                label: `状态：${map[filter.kpiMode] || filter.kpiMode}`,
                clear: () => setFilter((p) => ({ ...p, kpiMode: null })),
            });
        }
        return list;
    }, [filter, ds?.categories, ds?.departments, roleMode]);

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

    const drilledDeptName =
        drillDeptId != null
            ? (ds?.departments || []).find((d) => Number(d.id) === Number(drillDeptId))?.name || '部门视图'
            : null;
    const drillBackPrefix = ds?.scope_type === 'dept' ? '返回所辖部门' : '返回全公司';

    return (
        <div className="sup-cockpit" data-testid="sup-view-body-cockpit">
            <div className="sup-subhead">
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
                            {drillBackPrefix} · 当前：{drilledDeptName}
                        </Button>
                    ) : ds?.scope_type === 'leader' ? (
                        <Segmented
                            items={[
                                { value: 'mine', label: '我分管 / 牵头' },
                                { value: 'all', label: '全公司总览' },
                            ]}
                            value={effectiveViewMode}
                            onChange={setViewMode}
                            testId="sup-ck-leader-scope"
                        />
                    ) : null}
                </div>

                <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                    <DropdownMenu
                        align="right"
                        trigger={
                            <Button size="sm" variant="secondary" icon="filter">
                                统计类别（{visibleCatIds.size}）
                            </Button>
                        }
                        items={catToggleMenu}
                    />
                </div>
            </div>

            <MetricStrip
                items={metricItems}
                activeKey={filter.kpiMode}
                onSelect={(k) => setFilter((p) => ({ ...p, kpiMode: k }))}
                testId="sup-ck-kpis"
            />

            {activeFilterTags.length > 0 ? (
                <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                    <span className="q-subtle">联动筛选：</span>
                    {activeFilterTags.map((tg) => (
                        <Tag key={tg.key} onRemove={tg.clear}>{tg.label}</Tag>
                    ))}
                    <Button
                        size="sm"
                        variant="ghost"
                        onClick={() =>
                            setFilter({
                                categoryId: null,
                                deptId: null,
                                executor: null,
                                dueDate: null,
                                kpiMode: null,
                            })
                        }
                    >
                        清空全部
                    </Button>
                </div>
            ) : null}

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
                    restrictToDepts={ds?.scope_type === 'dept'}
                    selectedDeptId={filter.deptId}
                    selectedExecutor={filter.executor}
                    onSelectDept={(did) => setFilter((p) => ({ ...p, deptId: did }))}
                    onDrillDept={(did) => {
                        setDrillDeptId(did);
                        setFilter((p) => ({ ...p, deptId: null, executor: null }));
                    }}
                    onSelectExecutor={(ex) => setFilter((p) => ({ ...p, executor: ex }))}
                    chartTheme={hostTheme}
                />

                <CategoryDonutPanel
                    tasks={baseScopedTasks}
                    categories={ds?.categories || []}
                    selectedCategoryId={filter.categoryId}
                    onSelectCategory={(cid) => setFilter((p) => ({ ...p, categoryId: cid }))}
                    chartTheme={hostTheme}
                />

                <TrendCalendarPanel
                    dynamicTrend={dynamicTrend}
                    tasks={filteredTasks}
                    bounds={ds?.bounds || {}}
                    roleMode={roleMode}
                    selectedDueDate={filter.dueDate}
                    onSelectDueDate={(dt) => setFilter((p) => ({ ...p, dueDate: dt }))}
                    chartTheme={hostTheme}
                />

                <PriorityPanel
                    tasks={filteredTasks}
                    me={me}
                    onOpenTask={openTask}
                    onOpenAll={openTaskList}
                    onDirectiveSent={async () => {
                        await Promise.all([loadDataset(), reload()]);
                    }}
                />
            </div>

            <WeeklyDueDrawer
                open={weeklyDrawerOpen}
                items={weeklyItems}
                onClose={() => setWeeklyDrawerOpen(false)}
                onOpenTask={openTask}
                onRefresh={loadDataset}
            />
        </div>
    );
}
