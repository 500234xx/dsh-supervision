// 智慧督办 2.0 两级高交互驾驶舱（公司/分管领导总览 + 部门执行人排行，一屏6区，<16ms 跨图联动，浅色+大屏双模式）
import React, { useEffect, useMemo, useRef, useState } from 'react';
import { api } from '../api.js';
import { uName } from '../constants.js';
import {
    CockpitCategoryDonut,
    CockpitRankingBox,
    CockpitTrendAndCalendar,
} from '../cockpit/CockpitCharts.jsx';
import {
    CockpitQA,
    PriorityActionCards,
    WeeklyDueDrawer,
} from '../cockpit/CockpitDock.jsx';
import { Pill } from '../components/primitives.jsx';

export function CockpitView({
    me, cats, stats, deptNames, scopeName, refreshTick = 0,
    setListModal, onPickTask, onRefreshGlobal,
}) {
    const isTopCompany = Boolean(me?.principal || me?.inspector || me?.sup_admin || me?.platform_admin);
    const isLeadLeader = Boolean(!isTopCompany && (me?.dept_leader_of || []).length > 0);
    const isDeptOnly = !isTopCompany && !isLeadLeader;

    const myManagedDepts = useMemo(() => [
        ...new Set([
            ...(me?.dept_head_of || []),
            ...(me?.dept_admin_of || []),
            ...(me?.supervisor_dept_ids || []),
            ...(me?.member_dept_ids || []),
        ]),
    ], [me]);

    const [viewMode, setViewMode] = useState(isLeadLeader ? 'mine' : 'all'); // 'mine' | 'all'
    const [lockedDeptId, setLockedDeptId] = useState(() => (myManagedDepts[0] ? String(myManagedDepts[0]) : ''));
    const [dark, setDark] = useState(() => {
        try {
            return window.localStorage.getItem('dsh_sup_cockpit_dark') === '1';
        } catch {
            return false;
        }
    });
    const toggleDark = () => {
        setDark((prev) => {
            const nxt = !prev;
            try { window.localStorage.setItem('dsh_sup_cockpit_dark', nxt ? '1' : '0'); } catch {}
            return nxt;
        });
    };
    const [weeklyDrawerOpen, setWeeklyDrawerOpen] = useState(false);

    // 全局毫秒级内存联动筛选器
    const [roleMode, setRoleMode] = useState('resp'); // 'resp' | 'coop'
    const [filter, setFilter] = useState({
        categoryId: null,
        deptId: null,
        executor: null,
        dueDate: null,
        kpiMode: null, // 'overdue' | 'coop_lag' | 'due_month'
    });

    // 环图类别显隐集合（默认取后台 category.in_cockpit_chart !== false，严格与顶部总数同源联动）
    const [visibleCatIds, setVisibleCatIds] = useState(() =>
        new Set((cats || []).filter((c) => c.enabled && c.in_cockpit_chart !== false).map((c) => c.id)),
    );
    useEffect(() => {
        setVisibleCatIds(new Set((cats || []).filter((c) => c.enabled && c.in_cockpit_chart !== false).map((c) => c.id)));
    }, [cats]);

    const [ds, setDs] = useState(null);
    const [loading, setLoading] = useState(true);
    const [err, setErr] = useState(null);

    const scopeParams = useMemo(() => {
        if (isDeptOnly) {
            return { scope: 'dept', view_mode: 'all', dept_id: lockedDeptId ? Number(lockedDeptId) : undefined };
        }
        return { scope: 'company', view_mode: isLeadLeader ? viewMode : 'all', dept_id: undefined };
    }, [isDeptOnly, isLeadLeader, viewMode, lockedDeptId]);

    const reqSeqRef = useRef(0);
    const abortRef = useRef(null);

    const loadDataset = () => {
        if (abortRef.current) {
            try { abortRef.current.abort(); } catch {}
        }
        const ctrl = typeof AbortController !== 'undefined' ? new AbortController() : null;
        abortRef.current = ctrl;
        const seq = ++reqSeqRef.current;

        setLoading(true);
        setErr(null);
        const qs = new URLSearchParams({
            scope: scopeParams.scope,
            view_mode: scopeParams.view_mode,
            ...(scopeParams.dept_id ? { dept_id: String(scopeParams.dept_id) } : {}),
        });
        api(`/cockpit/dataset?${qs.toString()}`, ctrl ? { signal: ctrl.signal } : undefined)
            .then((b) => {
                if (seq === reqSeqRef.current) setDs(b);
            })
            .catch((e) => {
                if (e?.name === 'AbortError' || seq !== reqSeqRef.current) return;
                setErr(e.message || '加载驾驶舱数据失败');
            })
            .finally(() => {
                if (seq === reqSeqRef.current) setLoading(false);
            });
    };

    useEffect(() => {
        loadDataset();
        return () => {
            if (abortRef.current) {
                try { abortRef.current.abort(); } catch {}
            }
        };
    }, [scopeParams.scope, scopeParams.view_mode, scopeParams.dept_id, refreshTick]);

    const rawTasks = ds?.tasks || [];
    const rawBranches = ds?.branches || [];
    const bounds = ds?.bounds || stats?.bounds || {};
    const today = bounds.today || '';
    const weekEnd = bounds.week_end || '';
    const monthEnd = bounds.month_end || '';

    const allTasksByCode = useMemo(
        () => new Map(rawTasks.map((t) => [t.code, t])),
        [rawTasks],
    );

    const hasEnabledCats = useMemo(
        () => (cats || []).some((c) => c.enabled),
        [cats],
    );

    // 1. 跨图联动过滤后的任务与支线切片（<1ms 纯内存，严格遵循 visibleCatIds 确保「顶部总数 === 环图之和」）
    const { filteredTasks, filteredBranches, fCodes } = useMemo(() => {
        const matchTask = (tk) => {
            if (tk.included === false) return false;
            if (hasEnabledCats && !visibleCatIds.has(tk.category_id)) return false;
            if (filter.categoryId && tk.category_id !== filter.categoryId) return false;
            if (filter.dueDate) {
                if (roleMode === 'coop') {
                    const hitCoopDue = (tk.coop_branches || []).some(
                        (b) => b.deadline === filter.dueDate
                            && (!filter.deptId || String(b.dept_id) === String(filter.deptId)),
                    );
                    if (!hitCoopDue) return false;
                } else if (tk.deadline !== filter.dueDate) {
                    return false;
                }
            }
            if (filter.kpiMode === 'overdue' && !(tk.overdue_resp_depts || []).length) return false;
            if (filter.kpiMode === 'coop_lag' && !(tk.lagging_coop_depts || []).length) return false;
            if (filter.kpiMode === 'due_month' && !(tk.deadline && tk.deadline >= today && tk.deadline <= monthEnd && tk.stage !== 'archived')) return false;
            return true;
        };

        const matchingCodesByBranch = new Set();
        for (const br of rawBranches) {
            if (filter.deptId && String(br.dept_id) !== String(filter.deptId)) continue;
            if (filter.executor) {
                const exKey = br.executor || '__unassigned__';
                if (exKey !== filter.executor) continue;
            }
            if ((filter.deptId || filter.executor) && (br.kind || 'resp') !== roleMode) continue;
            matchingCodesByBranch.add(br.code);
        }

        const fTasks = rawTasks.filter((tk) => {
            if (!matchTask(tk)) return false;
            if ((filter.deptId || filter.executor) && !matchingCodesByBranch.has(tk.code)) return false;
            return true;
        });
        const codeSet = new Set(fTasks.map((x) => x.code));
        const fBranches = rawBranches.filter((br) => codeSet.has(br.code));

        return { filteredTasks: fTasks, filteredBranches: fBranches, fCodes: codeSet };
    }, [rawTasks, rawBranches, filter, roleMode, today, monthEnd, hasEnabledCats, visibleCatIds]);

    // 2. 本周应办与待签批切片（随 fCodes + filter.deptId + roleMode 主协办切换 100% 闭合）
    const { filteredWeeklyReports, filteredPendingSteps } = useMemo(() => {
        const wReps = (ds?.weekly_due_reports || []).filter((r) => {
            if (!fCodes.has(r.code)) return false;
            if ((r.branch_kind || 'resp') !== roleMode) return false;
            if (filter.deptId && String(r.dept_id) !== String(filter.deptId)) return false;
            return true;
        });
        const pSteps = (ds?.pending_steps || []).filter((s) => {
            if (!fCodes.has(s.code)) return false;
            if (s.dept_id && (s.branch_kind || 'resp') !== roleMode) return false;
            if (filter.deptId && s.dept_id && String(s.dept_id) !== String(filter.deptId)) return false;
            return true;
        });
        return { filteredWeeklyReports: wReps, filteredPendingSteps: pSteps };
    }, [ds, fCodes, filter.deptId, roleMode]);

    // 3. 动态 12 周办结趋势（<1ms 纯内存重算，点击任意扇区/部门柱条/指标卡即时变形）
    const dynamicTrend = useMemo(() => {
        const weeks = ds?.bounds?.weeks_12;
        if (!Array.isArray(weeks) || !weeks.length) return ds?.trend || [];
        const seen = new Set();
        const uniq = [];
        for (const tk of filteredTasks) {
            if (!tk.code || seen.has(tk.code)) continue;
            seen.add(tk.code);
            uniq.push(tk);
        }
        return weeks.map((w) => {
            const ws = w.start;
            const we = w.end;
            let dueCnt = 0;
            let doneCnt = 0;
            for (const t of uniq) {
                const dl = t.deadline || '';
                if (dl && ws <= dl && dl <= we) {
                    dueCnt += 1;
                    const isDone = t.stage === 'archived' || Boolean(t.done);
                    const archD = String(t.archived_at || '').slice(0, 10);
                    if (isDone && (!archD || archD <= dl)) {
                        doneCnt += 1;
                    }
                }
            }
            return { week: w.label, due: dueCnt, done_on_time: doneCnt };
        });
    }, [filteredTasks, ds]);

    // 4. 严格按唯一任务编号 code 去重计算 6 格顶部核心指标（Top KPI 1 === Donut 总和）
    const kpi = useMemo(() => {
        const seen = new Set();
        let total = 0;
        let active = 0;
        let archived = 0;
        let respOverdue = 0;
        let coopLag = 0;
        let dueWeek = 0;
        let dueMonth = 0;
        let totalDoneOrDue = 0;
        let doneOnTime = 0;

        for (const tk of filteredTasks) {
            if (!tk.code || seen.has(tk.code)) continue;
            seen.add(tk.code);
            total += 1;
            if (tk.stage !== 'archived') {
                active += 1;
                if ((tk.overdue_resp_depts || []).length > 0) respOverdue += 1;
                if ((tk.lagging_coop_depts || []).length > 0) coopLag += 1;
                if (tk.deadline && tk.deadline >= today && tk.deadline <= weekEnd) dueWeek += 1;
                if (tk.deadline && tk.deadline >= today && tk.deadline <= monthEnd) dueMonth += 1;
                if (tk.deadline && tk.deadline < today) totalDoneOrDue += 1;
            } else {
                archived += 1;
                totalDoneOrDue += 1;
                const archDate = String(tk.archived_at || '').slice(0, 10);
                if (!tk.deadline || !archDate || archDate <= tk.deadline) {
                    doneOnTime += 1;
                }
            }
        }
        const onTimeRate = totalDoneOrDue > 0 ? Math.round((doneOnTime * 100) / totalDoneOrDue) : 100;
        const repDone = filteredWeeklyReports.filter(
            (r) => r.state === 'done' || r.state === 'flow' || Boolean(r.reported),
        ).length;
        const extraPending = filteredPendingSteps.filter((s) => s.stage !== 'report').length;
        const weeklyDone = repDone;
        const weeklyTotal = filteredWeeklyReports.length;
        return {
            total,
            active,
            archived,
            respOverdue,
            coopLag,
            dueWeek,
            dueMonth,
            weeklyDone,
            weeklyTotal,
            extraPending,
            onTimeRate,
        };
    }, [filteredTasks, filteredWeeklyReports, filteredPendingSteps, today, weekEnd, monthEnd]);

    const activeFilterLabels = useMemo(() => {
        const tags = [];
        if (filter.categoryId) {
            const cn = (cats || []).find((c) => c.id === filter.categoryId)?.name;
            if (cn) tags.push({ key: 'categoryId', label: `类别：${cn}` });
        }
        if (filter.deptId) {
            tags.push({
                key: 'deptId',
                label: `${roleMode === 'resp' ? '主办' : '配合'}部门：${deptNames?.[filter.deptId] || `#${filter.deptId}`}`,
            });
        }
        if (filter.executor) {
            tags.push({
                key: 'executor',
                label: `执行人：${filter.executor === '__unassigned__' ? '待指派' : uName(filter.executor)}`,
            });
        }
        if (filter.dueDate) {
            tags.push({ key: 'dueDate', label: `到期日：${filter.dueDate}` });
        }
        if (filter.kpiMode) {
            const map = { overdue: '主办超期预警', coop_lag: '协办滞后提醒', due_month: '临期事项' };
            tags.push({ key: 'kpiMode', label: map[filter.kpiMode] || filter.kpiMode });
        }
        return tags;
    }, [filter, cats, deptNames, roleMode]);

    const resetFilter = () => setFilter({
        categoryId: null, deptId: null, executor: null, dueDate: null, kpiMode: null,
    });

    const canPersistCat = Boolean(me?.inspector || me?.sup_admin || me?.platform_admin);

    return (
        <div className={`dws-cockpit ${dark ? 'dark' : ''}`} data-testid="sup-view-body-cockpit">
            {/* 顶部范围与大屏模式控制条 */}
            <div className="dws-ck-topbar">
                <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
                    <span style={{ fontWeight: 700, fontSize: 13.5 }}>
                        {isDeptOnly
                            ? `部门执行驾驶舱 · ${deptNames?.[lockedDeptId] || '本部门'}`
                            : (scopeName ? `${scopeName} · 督办指挥驾驶舱` : '全局督办指挥驾驶舱')}
                    </span>

                    {/* 分管领导专属双视角胶囊切换 */}
                    {isLeadLeader && (
                        <div className="dws-tabs-sm" data-testid="sup-ck-scope-toggle">
                            <button type="button" className={viewMode === 'mine' ? 'on' : ''}
                                data-testid="sup-ck-scope-mine"
                                onClick={() => { setViewMode('mine'); resetFilter(); }}>
                                我分管/牵头的
                            </button>
                            <button type="button" className={viewMode === 'all' ? 'on' : ''}
                                data-testid="sup-ck-scope-all"
                                onClick={() => { setViewMode('all'); resetFilter(); }}>
                                全公司总览
                            </button>
                        </div>
                    )}

                    {/* 部门负责人兼管多部门时可切换本部门 */}
                    {isDeptOnly && myManagedDepts.length > 1 && (
                        <select className="dws-in sm auto" value={lockedDeptId}
                            onChange={(e) => { setLockedDeptId(e.target.value); resetFilter(); }}>
                            {myManagedDepts.map((id) => (
                                <option key={id} value={id}>{deptNames?.[id] || `#${id}`}</option>
                            ))}
                        </select>
                    )}

                    {/* 当前联动筛选视角胶囊 */}
                    {activeFilterLabels.length > 0 && (
                        <div style={{ display: 'inline-flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}
                            data-testid="sup-ck-filter-bar">
                            {activeFilterLabels.map((tg) => (
                                <Pill key={tg.key} tone="info">
                                    <span>当前联动视角：{tg.label}</span>
                                    <button type="button" className="dws-chip-rm"
                                        onClick={() => setFilter({ ...filter, [tg.key]: null })}>×</button>
                                </Pill>
                            ))}
                            <button type="button" className="dws-mini" data-testid="sup-ck-reset"
                                onClick={resetFilter}>
                                重置全盘
                            </button>
                        </div>
                    )}
                </div>

                <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                    <button type="button" className="dws-mini" onClick={loadDataset} disabled={loading}>
                        {loading ? '同步中…' : '刷新数据'}
                    </button>
                    <button type="button"
                        data-testid="sup-ck-dark-toggle"
                        className={`dws-mini ${dark ? 'pri' : ''}`}
                        onClick={toggleDark}>
                        🖥️ {dark ? '退出大屏模式' : '大屏指挥舱模式'}
                    </button>
                </div>
            </div>

            {err && <div className="dws-err">{err}</div>}

            {/* Zone 1：顶部 6 格去重核心指标卡片（第1格总数严格恒等于五类环图之和） */}
            <div className="dws-ck-kpis" data-testid="sup-ck-kpis">
                <button type="button" className="dws-ck-kpi acc-brand" data-testid="sup-ck-kpi-active"
                    onClick={() => setListModal({
                        title: '督办事项明细（按唯一任务编号严格去重，与环图口径一致）',
                        tasks: filteredTasks,
                    })}>
                    <span className="dws-ck-kpi-lbl">督办事项总数</span>
                    <span className="dws-ck-kpi-val brand">{kpi.total}</span>
                    <span className="dws-ck-kpi-sub">在办 {kpi.active} · 已结项 {kpi.archived}</span>
                </button>

                <button type="button"
                    data-testid="sup-ck-kpi-overdue"
                    className={`dws-ck-kpi ${kpi.respOverdue > 0 ? 'acc-bad' : 'acc-idle'} ${filter.kpiMode === 'overdue' ? 'on' : ''}`}
                    onClick={() => setFilter({ ...filter, kpiMode: filter.kpiMode === 'overdue' ? null : 'overdue' })}>
                    <span className="dws-ck-kpi-lbl">主办超期预警</span>
                    <span className={`dws-ck-kpi-val ${kpi.respOverdue > 0 ? 'bad' : ''}`}>{kpi.respOverdue}</span>
                    <span className="dws-ck-kpi-sub">点击筛选红灯主办事项</span>
                </button>

                <button type="button"
                    data-testid="sup-ck-kpi-cooplag"
                    className={`dws-ck-kpi ${kpi.coopLag > 0 ? 'acc-warn' : 'acc-idle'} ${filter.kpiMode === 'coop_lag' ? 'on' : ''}`}
                    onClick={() => setFilter({ ...filter, kpiMode: filter.kpiMode === 'coop_lag' ? null : 'coop_lag' })}>
                    <span className="dws-ck-kpi-lbl">协办滞后提醒</span>
                    <span className={`dws-ck-kpi-val ${kpi.coopLag > 0 ? 'warn' : ''}`}>{kpi.coopLag}</span>
                    <span className="dws-ck-kpi-sub">独立监测不污染主办状态</span>
                </button>

                <button type="button"
                    data-testid="sup-ck-kpi-due"
                    className={`dws-ck-kpi acc-blue ${filter.kpiMode === 'due_month' ? 'on' : ''}`}
                    onClick={() => setFilter({ ...filter, kpiMode: filter.kpiMode === 'due_month' ? null : 'due_month' })}>
                    <span className="dws-ck-kpi-lbl">临期（本周 / 本月）</span>
                    <span className="dws-ck-kpi-val">{kpi.dueWeek} / {kpi.dueMonth}</span>
                    <span className="dws-ck-kpi-sub">近期主办到期窗口</span>
                </button>

                <button type="button" className="dws-ck-kpi acc-teal" data-testid="sup-ck-weekly-due"
                    onClick={() => setWeeklyDrawerOpen(true)}>
                    <span className="dws-ck-kpi-lbl">本周应办（已办/应办）</span>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
                        <span className="dws-ck-kpi-val brand">{kpi.weeklyDone}/{kpi.weeklyTotal}</span>
                        {kpi.extraPending > 0 && (
                            <Pill tone="info">待签批 {kpi.extraPending}</Pill>
                        )}
                    </div>
                    <span className="dws-ck-kpi-sub">
                        {roleMode === 'coop' ? '配合协同周期单' : '周部署逐审 · 月度折叠批审'}
                    </span>
                </button>

                <button type="button" className="dws-ck-kpi acc-ok" data-testid="sup-ck-kpi-rate"
                    onClick={() => setListModal({
                        title: '已办结归档事项',
                        tasks: filteredTasks.filter((t) => t.stage === 'archived'),
                    })}>
                    <span className="dws-ck-kpi-lbl">按期办结率</span>
                    <span className="dws-ck-kpi-val">{kpi.onTimeRate}%</span>
                    <span className="dws-ck-kpi-sub">已归档与到期综合达成</span>
                </button>
            </div>

            {/* Zone 2 + Zone 3 + Zone 4/5：中部三列可视化交互带 */}
            <div className="dws-ck-grid-mid">
                <CockpitRankingBox
                    isDeptScope={isDeptOnly}
                    roleMode={roleMode}
                    setRoleMode={(m) => setRoleMode(m)}
                    branches={filteredBranches}
                    deptNames={deptNames}
                    activeDeptId={filter.deptId}
                    activeExecutor={filter.executor}
                    onToggleDept={(did) => setFilter({
                        ...filter,
                        deptId: String(filter.deptId) === String(did) ? null : String(did),
                    })}
                    onToggleExecutor={(ex) => setFilter({
                        ...filter,
                        executor: filter.executor === ex ? null : ex,
                    })}
                    dark={dark} />

                <CockpitCategoryDonut
                    cats={cats}
                    tasks={filteredTasks}
                    visibleCatIds={visibleCatIds}
                    setVisibleCatIds={setVisibleCatIds}
                    activeCategoryId={filter.categoryId}
                    onToggleCategory={(cid) => setFilter({
                        ...filter,
                        categoryId: filter.categoryId === cid ? null : cid,
                    })}
                    canPersistCat={canPersistCat}
                    dark={dark} />

                <CockpitTrendAndCalendar
                    trend={dynamicTrend}
                    today={today}
                    tasks={filteredTasks}
                    roleMode={roleMode}
                    activeDeptId={filter.deptId}
                    activeDueDate={filter.dueDate}
                    onToggleDueDate={(dStr) => setFilter({
                        ...filter,
                        dueDate: filter.dueDate === dStr ? null : dStr,
                    })}
                    dark={dark} />
            </div>

            {/* Zone 6：底部左40%内嵌智能问答 + 右60%重点任务行动卡 */}
            <div className="dws-ck-dock">
                <CockpitQA
                    scopeParams={scopeParams}
                    filter={filter}
                    roleMode={roleMode}
                    visibleCatIds={visibleCatIds}
                    tasks={filteredTasks}
                    allTasksByCode={allTasksByCode}
                    onPickTask={onPickTask} />

                <PriorityActionCards
                    tasks={filteredTasks}
                    pendingSteps={filteredPendingSteps}
                    deptNames={deptNames}
                    me={me}
                    onPickTask={onPickTask}
                    onDirectiveSent={() => {
                        loadDataset();
                        if (onRefreshGlobal) onRefreshGlobal();
                    }} />
            </div>

            {weeklyDrawerOpen && (
                <WeeklyDueDrawer
                    cats={cats}
                    weeklyDueReports={filteredWeeklyReports}
                    pendingSteps={filteredPendingSteps}
                    tasksByCode={allTasksByCode}
                    rates={stats?.rates || {}}
                    deptNames={deptNames}
                    onClose={() => setWeeklyDrawerOpen(false)}
                    onPickTask={(tk) => {
                        setWeeklyDrawerOpen(false);
                        onPickTask(tk);
                    }}
                    onActed={() => {
                        loadDataset();
                        if (onRefreshGlobal) onRefreshGlobal();
                    }} />
            )}
        </div>
    );
}
