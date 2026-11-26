// 智慧督办 2.0 驾驶舱图表组：主/协办分离横向履约榜、5类可配圆环图、12周双平滑面积趋势与迷你日历健康环
import React, { useMemo, useState } from 'react';
import { api } from '../api.js';
import { uName } from '../constants.js';
import { EChart, Pill } from '../components/primitives.jsx';

const PALETTE_LIGHT = ['#006B5B', '#2F7FA8', '#D98A2B', '#7A6BB0', '#B5A33A', '#4E9A7A'];
const PALETTE_DARK = ['#00E5C3', '#29B6F6', '#FFB74D', '#AB47BC', '#66BB6A', '#FF7043'];
const DARK_TOOLTIP = {
    backgroundColor: 'rgba(9, 23, 36, 0.95)',
    borderColor: '#1D4463',
    textStyle: { color: '#E2F1F8', fontSize: 12 },
};

export function CockpitRankingBox({
    isDeptScope, roleMode, setRoleMode, branches, deptNames,
    activeDeptId, activeExecutor, onToggleDept, onToggleExecutor, dark,
}) {
    const [showAll, setShowAll] = useState(false);

    // 严格按 roleMode ('resp' | 'coop') 切分统计，绝不混算主办与配合；支持展开全部部门不截断
    const allRows = useMemo(() => {
        const map = new Map();
        for (const b of branches || []) {
            if ((b.kind || 'resp') !== roleMode) continue;
            const key = isDeptScope ? (b.executor || '__unassigned__') : String(b.dept_id);
            const label = isDeptScope
                ? (b.executor ? uName(b.executor) : '待指派')
                : (deptNames?.[b.dept_id] || b.dept_name || `#${b.dept_id}`);
            if (!map.has(key)) {
                map.set(key, { key, label, codes: new Set(), done: new Set(), overdue: new Set() });
            }
            const g = map.get(key);
            g.codes.add(b.code);
            if (b.done) g.done.add(b.code);
            if (b.overdue) g.overdue.add(b.code);
        }
        return [...map.values()]
            .map((g) => ({
                key: g.key,
                label: g.label,
                total: g.codes.size,
                done: g.done.size,
                overdue: g.overdue.size,
                rate: g.codes.size ? Math.round((g.done.size * 100) / g.codes.size) : 0,
            }))
            .sort((a, b) => b.total - a.total || b.overdue - a.overdue);
    }, [branches, roleMode, isDeptScope, deptNames]);

    const rows = showAll ? allRows : allRows.slice(0, 8);
    const reversed = [...rows].reverse();
    const axisColor = dark ? '#9CC0D6' : '#4E5E5B';
    const splitColor = dark ? 'rgba(255,255,255,0.07)' : '#EEF2F1';

    const option = useMemo(() => ({
        grid: { left: 94, right: 34, top: 24, bottom: 20 },
        tooltip: {
            trigger: 'axis',
            axisPointer: { type: 'shadow' },
            ...(dark ? DARK_TOOLTIP : {}),
        },
        legend: {
            top: 0,
            right: 4,
            textStyle: { color: axisColor, fontSize: 11 },
            itemWidth: 10,
            itemHeight: 6,
        },
        xAxis: {
            type: 'value',
            minInterval: 1,
            axisLabel: { color: axisColor, fontSize: 11 },
            splitLine: { lineStyle: { color: splitColor } },
        },
        yAxis: {
            type: 'category',
            data: reversed.map((r) => r.label),
            axisLabel: { color: axisColor, fontSize: 11.5, width: 84, overflow: 'truncate' },
            axisTick: { show: false },
            axisLine: { lineStyle: { color: splitColor } },
        },
        series: [
            {
                name: roleMode === 'resp' ? '主办任务数' : '配合协同数',
                type: 'bar',
                barMaxWidth: 14,
                data: reversed.map((r) => ({
                    value: r.total,
                    rawKey: r.key,
                    itemStyle: {
                        borderRadius: [0, 4, 4, 0],
                        color: (isDeptScope ? activeExecutor === r.key : String(activeDeptId) === String(r.key))
                            ? (dark ? '#FFB74D' : '#D9822B')
                            : (roleMode === 'resp'
                                ? (dark ? '#00E5C3' : '#006B5B')
                                : (dark ? '#29B6F6' : '#2B7A9B')),
                    },
                })),
            },
            {
                name: roleMode === 'resp' ? '超期项' : '滞后项',
                type: 'bar',
                barMaxWidth: 10,
                data: reversed.map((r) => ({
                    value: r.overdue,
                    rawKey: r.key,
                    itemStyle: {
                        borderRadius: [0, 4, 4, 0],
                        color: dark ? '#FF6B6B' : '#C43228',
                    },
                })),
            },
        ],
    }), [reversed, roleMode, activeDeptId, activeExecutor, isDeptScope, dark, axisColor, splitColor]);

    return (
        <div className="dws-ck-box" data-testid="sup-ck-zone-rank">
            <div className="dws-ck-box-hd">
                <span className="dws-ck-box-t">
                    <span className="dws-ck-dot" />
                    {isDeptScope ? '本部门执行人履约排行' : '各部门履约排行（点击柱条联动全舱）'}
                </span>
                <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                    {allRows.length > 8 && (
                        <button type="button" className="dws-mini"
                            style={{ height: 24, fontSize: 11, padding: '0 8px' }}
                            data-testid="sup-ck-rank-expand"
                            onClick={() => setShowAll(!showAll)}>
                            {showAll ? '收起 Top 8' : `全部 (${allRows.length})`}
                        </button>
                    )}
                    <div className="dws-tabs-sm" data-testid="sup-ck-role-toggle">
                        <button type="button" className={roleMode === 'resp' ? 'on' : ''}
                            data-testid="sup-ck-role-resp"
                            onClick={() => setRoleMode('resp')}>
                            主办履约
                        </button>
                        <button type="button" className={roleMode === 'coop' ? 'on' : ''}
                            data-testid="sup-ck-role-coop"
                            onClick={() => setRoleMode('coop')}>
                            配合协同
                        </button>
                    </div>
                </div>
            </div>
            {rows.length === 0 ? (
                <div className="dws-empty" style={{ padding: '42px 12px' }}>
                    当前维度暂无{roleMode === 'resp' ? '主办' : '配合'}任务数据
                </div>
            ) : (
                <div style={{ maxHeight: 218, overflowY: showAll ? 'auto' : 'hidden' }}>
                    <EChart
                        height={Math.max(212, rows.length * 26)}
                        option={option}
                        onChartClick={(params) => {
                            const k = params?.data?.rawKey;
                            if (!k) return;
                            if (isDeptScope) onToggleExecutor(k);
                            else onToggleDept(k);
                        }} />
                </div>
            )}
        </div>
    );
}

export function CockpitCategoryDonut({
    cats, tasks, visibleCatIds, setVisibleCatIds, activeCategoryId, onToggleCategory, canPersistCat, dark,
}) {
    const [gearOpen, setGearOpen] = useState(false);
    const palette = dark ? PALETTE_DARK : PALETTE_LIGHT;

    // 按唯一任务编号 code 去重统计各类别任务量
    const slices = useMemo(() => {
        const countByCat = new Map();
        const seenCodes = new Set();
        for (const tk of tasks || []) {
            if (!tk.code || seenCodes.has(tk.code)) continue;
            seenCodes.add(tk.code);
            countByCat.set(tk.category_id, (countByCat.get(tk.category_id) || 0) + 1);
        }
        return (cats || [])
            .filter((c) => c.enabled && visibleCatIds.has(c.id))
            .map((c, idx) => ({
                id: c.id,
                name: c.name,
                value: countByCat.get(c.id) || 0,
                color: palette[idx % palette.length],
            }));
    }, [cats, tasks, visibleCatIds, palette]);

    const total = slices.reduce((acc, s) => acc + s.value, 0);

    const option = useMemo(() => ({
        tooltip: {
            trigger: 'item',
            formatter: '{b}: {c} 项 ({d}%)',
            ...(dark ? DARK_TOOLTIP : {}),
        },
        legend: {
            orient: 'vertical',
            right: 4,
            top: 'middle',
            textStyle: { color: dark ? '#B8D4E6' : '#4E5E5B', fontSize: 11 },
            itemWidth: 10,
            itemHeight: 10,
        },
        series: [
            {
                type: 'pie',
                radius: ['46%', '72%'],
                center: ['34%', '52%'],
                avoidLabelOverlap: true,
                label: {
                    show: true,
                    position: 'center',
                    formatter: () => `{num|${total}}\n{lbl|去重总项}`,
                    rich: {
                        num: { fontSize: 20, fontWeight: 700, color: dark ? '#F0F9FF' : '#111B19', lineHeight: 24 },
                        lbl: { fontSize: 11, color: dark ? '#8AB0C6' : '#687673' },
                    },
                },
                data: slices.map((s) => ({
                    value: s.value,
                    name: s.name,
                    catId: s.id,
                    itemStyle: {
                        color: s.color,
                        borderWidth: activeCategoryId === s.id ? 3 : 1,
                        borderColor: activeCategoryId === s.id ? (dark ? '#FFFFFF' : '#111B19') : (dark ? '#0D1F30' : '#FFFFFF'),
                    },
                })),
            },
        ],
    }), [slices, total, activeCategoryId, dark]);

    const toggleCatInChart = (cat) => {
        const next = new Set(visibleCatIds);
        const willShow = !next.has(cat.id);
        if (willShow) next.add(cat.id);
        else next.delete(cat.id);
        setVisibleCatIds(next);
    };

    return (
        <div className="dws-ck-box" data-testid="sup-ck-zone-donut">
            <div className="dws-ck-box-hd">
                <span className="dws-ck-box-t">
                    <span className="dws-ck-dot" />
                    任务类别占比（点击扇区筛选）
                </span>
                <button type="button" className="dws-mini" data-testid="sup-ck-cat-gear"
                    onClick={() => setGearOpen(!gearOpen)} title="勾选计入环图的任务类别">
                    ⚙️ 类别显隐
                </button>
            </div>
            {gearOpen && (
                <div style={{
                    padding: '6px 8px', marginBottom: 6, borderRadius: 7,
                    border: dark ? '1px solid #1E4464' : '1px solid #DCE7E4',
                    background: dark ? '#081521' : '#F7FBF9',
                    display: 'flex', gap: 6, flexWrap: 'wrap',
                }} data-testid="sup-ck-cat-checklist">
                    {(cats || []).filter((c) => c.enabled).map((c) => (
                        <label key={c.id} style={{ fontSize: 11.5, display: 'inline-flex', alignItems: 'center', gap: 4, cursor: 'pointer' }}>
                            <input type="checkbox" checked={visibleCatIds.has(c.id)}
                                data-testid={`sup-ck-cat-chk-${c.id}`}
                                onChange={() => toggleCatInChart(c)} />
                            <span>{c.name}</span>
                        </label>
                    ))}
                </div>
            )}
            <EChart
                height={gearOpen ? 168 : 212}
                option={option}
                onChartClick={(params) => {
                    const cid = params?.data?.catId;
                    if (cid) onToggleCategory(cid);
                }} />
        </div>
    );
}

export function CockpitTrendAndCalendar({
    trend, today, tasks, roleMode = 'resp', activeDeptId = null, activeDueDate, onToggleDueDate, dark,
}) {
    const [tab, setTab] = useState('trend'); // 'trend' | 'cal'
    const axisColor = dark ? '#9CC0D6' : '#5E6D6A';
    const splitColor = dark ? 'rgba(255,255,255,0.07)' : '#EEF2F1';

    // 健康度环与到期日历计算（配合协同模式下使用协办支线时限，按唯一编号去重）
    const { totalActive, healthyCount, dueMap } = useMemo(() => {
        const seen = new Set();
        let act = 0;
        let ok = 0;
        const dmSets = {};
        const ym = (today || '').slice(0, 7);
        for (const tk of tasks || []) {
            if (!tk.code || seen.has(tk.code)) continue;
            seen.add(tk.code);
            if (tk.stage !== 'archived') {
                act += 1;
                if (roleMode === 'coop') {
                    if (!(tk.lagging_coop_depts || []).length) ok += 1;
                    for (const b of tk.coop_branches || []) {
                        if (b.done) continue;
                        if (activeDeptId && String(b.dept_id) !== String(activeDeptId)) continue;
                        if (b.deadline && b.deadline.startsWith(ym)) {
                            if (!dmSets[b.deadline]) dmSets[b.deadline] = new Set();
                            dmSets[b.deadline].add(tk.code);
                        }
                    }
                } else {
                    if (!(tk.overdue_resp_depts || []).length) ok += 1;
                    if (tk.deadline && tk.deadline.startsWith(ym)) {
                        if (!dmSets[tk.deadline]) dmSets[tk.deadline] = new Set();
                        dmSets[tk.deadline].add(tk.code);
                    }
                }
            }
        }
        const dm = {};
        for (const [k, s] of Object.entries(dmSets)) dm[k] = s.size;
        return { totalActive: act, healthyCount: ok, dueMap: dm };
    }, [tasks, today, roleMode, activeDeptId]);

    const healthPct = totalActive > 0 ? Math.round((healthyCount * 100) / totalActive) : 100;

    const trendOpt = useMemo(() => {
        const list = Array.isArray(trend) ? trend : [];
        return {
            grid: { left: 32, right: 12, top: 24, bottom: 22 },
            tooltip: { trigger: 'axis', ...(dark ? DARK_TOOLTIP : {}) },
            legend: {
                top: 0,
                right: 4,
                textStyle: { color: axisColor, fontSize: 11 },
                itemWidth: 10,
                itemHeight: 6,
            },
            xAxis: {
                type: 'category',
                boundaryGap: false,
                data: list.map((x) => x.week),
                axisLabel: { color: axisColor, fontSize: 10.5 },
                axisLine: { lineStyle: { color: splitColor } },
            },
            yAxis: {
                type: 'value',
                minInterval: 1,
                axisLabel: { color: axisColor, fontSize: 10.5 },
                splitLine: { lineStyle: { color: splitColor } },
            },
            series: [
                {
                    name: '应办结',
                    type: 'line',
                    smooth: true,
                    symbol: 'none',
                    lineStyle: { width: 2, color: dark ? '#29B6F6' : '#688682' },
                    areaStyle: { color: dark ? 'rgba(41,182,246,0.16)' : 'rgba(104,134,130,0.14)' },
                    data: list.map((x) => x.due),
                },
                {
                    name: '按期办结',
                    type: 'line',
                    smooth: true,
                    symbol: 'circle',
                    symbolSize: 5,
                    lineStyle: { width: 2.2, color: dark ? '#00E5C3' : '#006B5B' },
                    itemStyle: { color: dark ? '#00E5C3' : '#006B5B' },
                    areaStyle: { color: dark ? 'rgba(0,229,195,0.22)' : 'rgba(0,107,91,0.16)' },
                    data: list.map((x) => x.done_on_time),
                },
            ],
        };
    }, [trend, dark, axisColor, splitColor]);

    // 构建当月紧凑日历网格
    const calCells = useMemo(() => {
        const base = today ? new Date(`${today}T00:00:00`) : new Date();
        const y = base.getFullYear();
        const m = base.getMonth();
        const firstDow = (new Date(y, m, 1).getDay() + 6) % 7;
        const daysInMonth = new Date(y, m + 1, 0).getDate();
        const cells = [];
        for (let i = 0; i < firstDow; i += 1) cells.push(null);
        for (let d = 1; d <= daysInMonth; d += 1) {
            const ds = `${y}-${String(m + 1).padStart(2, '0')}-${String(d).padStart(2, '0')}`;
            cells.push({ d, ds, count: dueMap[ds] || 0 });
        }
        return cells;
    }, [today, dueMap]);

    return (
        <div className="dws-ck-box" data-testid="sup-ck-zone-trend-cal">
            <div className="dws-ck-box-hd">
                <div className="dws-tabs-sm">
                    <button type="button" className={tab === 'trend' ? 'on' : ''}
                        data-testid="sup-ck-tab-trend"
                        onClick={() => setTab('trend')}>
                        12周办结趋势
                    </button>
                    <button type="button" className={tab === 'cal' ? 'on' : ''}
                        data-testid="sup-ck-tab-cal"
                        onClick={() => setTab('cal')}>
                        本月到期日历
                    </button>
                </div>
                <Pill tone={healthPct >= 85 ? 'ok' : healthPct >= 60 ? 'warn' : 'danger'}>
                    全盘健康度 {healthPct}%
                </Pill>
            </div>

            {tab === 'trend' ? (
                <EChart height={212} option={trendOpt} />
            ) : (
                <div style={{ paddingTop: 2 }} data-testid="sup-ck-calendar">
                    <div className="dws-cal">
                        {['一', '二', '三', '四', '五', '六', '日'].map((w) => (
                            <div key={w} className="dws-cal-h">{w}</div>
                        ))}
                        {calCells.map((c, idx) => {
                            if (!c) return <div key={`e-${idx}`} />;
                            const isToday = c.ds === today;
                            const isSel = activeDueDate === c.ds;
                            return (
                                <div key={c.ds}
                                    data-testid={c.count > 0 ? `sup-cal-${c.ds}` : undefined}
                                    className={`dws-cal-d ${isToday ? 'today' : ''} ${c.count > 0 ? 'has' : ''} ${isSel ? 'on' : ''}`}
                                    onClick={() => c.count > 0 && onToggleDueDate(c.ds)}>
                                    <span>{c.d}</span>
                                    {c.count > 0 && <span className="dws-cal-n">·{c.count}</span>}
                                </div>
                            );
                        })}
                    </div>
                    <div className="dws-muted" style={{ fontSize: 11, marginTop: 6, textAlign: 'center' }}>
                        点击标红日期可联动筛选当日到期事项
                    </div>
                </div>
            )}
        </div>
    );
}
