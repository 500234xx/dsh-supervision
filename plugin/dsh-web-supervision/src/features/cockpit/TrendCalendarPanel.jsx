// 驾驶舱近 12 周办结趋势 + 通用可选月紧凑工作与到期日历面板（内嵌于驾驶舱，亦向无驾驶舱一线角色开放抽屉）
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Button, Drawer, EmptyState, IconButton, Modal, StatusDot, Tag, getChartTokens, useToast } from '@dsh-web/ui';
import { supApi } from '../../app/api.js';
import { displayCode } from '../../lib/helpers.js';
import { todayIsoCn } from '../../lib/status.js';
import { EChartBox } from './EChartBox.jsx';

export function TrendPanel({ dynamicTrend = [], chartTheme = 'light', onSelectWeek }) {
    const tokens = useMemo(() => getChartTokens(chartTheme), [chartTheme]);

    const trendOption = useMemo(
        () => ({
            animationDuration: 220,
            grid: { top: 28, right: 20, bottom: 24, left: 34 },
            tooltip: {
                trigger: 'axis',
                backgroundColor: tokens.tooltipBg,
                borderColor: tokens.grid,
                textStyle: { color: tokens.text1, fontSize: 12 },
            },
            legend: {
                top: 0,
                right: 0,
                textStyle: { color: tokens.text2, fontSize: 11 },
                itemWidth: 10,
                itemHeight: 8,
            },
            xAxis: {
                type: 'category',
                data: dynamicTrend.map((w) => w.week),
                axisLine: { lineStyle: { color: tokens.grid } },
                axisTick: { show: false },
                axisLabel: {
                    color: tokens.text3,
                    fontSize: 11,
                    interval: (idx) => (dynamicTrend.length - 1 - idx) % 2 === 0,
                },
            },
            yAxis: {
                type: 'value',
                min: 0,
                minInterval: 1,
                splitLine: { lineStyle: { color: tokens.grid } },
                axisLabel: { color: tokens.text3, fontSize: 11 },
            },
            series: [
                {
                    name: '应到期',
                    type: 'bar',
                    barMaxWidth: 14,
                    itemStyle: { color: tokens.coop },
                    data: dynamicTrend.map((w) => w.due),
                },
                {
                    name: '按期办结',
                    type: 'line',
                    smooth: false,
                    symbol: 'circle',
                    symbolSize: 5,
                    itemStyle: { color: tokens.brand },
                    lineStyle: { width: 2, color: tokens.brand },
                    data: dynamicTrend.map((w) => w.done_on_time),
                },
            ],
        }),
        [dynamicTrend, tokens],
    );

    return (
        <div className="sup-panel" data-testid="sup-ck-trend">
            <div className="sup-panel__head">
                <span className="sup-panel__title">近 12 周办结趋势</span>
                <span className="q-subtle">点击周柱查看当周到期</span>
            </div>
            <EChartBox
                height={248}
                option={trendOption}
                onBarOrSliceClick={(params) => {
                    const idx = params?.dataIndex;
                    if (idx == null || !dynamicTrend[idx]) return;
                    onSelectWeek?.(dynamicTrend[idx]);
                }}
            />
        </div>
    );
}

function shiftYearMonth(ym, deltaMonths) {
    const m = /^(\d{4})-(\d{2})$/.exec(String(ym || ''));
    const y = m ? Number(m[1]) : Number(todayIsoCn().slice(0, 4));
    const mo = m ? Number(m[2]) : Number(todayIsoCn().slice(5, 7));
    const d = new Date(Date.UTC(y, mo - 1 + deltaMonths, 1));
    return `${d.getUTCFullYear()}-${String(d.getUTCMonth() + 1).padStart(2, '0')}`;
}

export function CalendarPanel({
    scopeCompany = false,
    view = '',
    deptId = null,
    refreshTick = 0,
    onOpenTask,
    titlePrefix = '到期与计划日历',
    showMonthlyList = false,
    inlineDayDetail = false,
}) {
    const toast = useToast();
    const today = todayIsoCn();
    const currentYm = today.slice(0, 7);
    const [month, setMonth] = useState(currentYm);
    const [calData, setCalData] = useState(null);
    const [loading, setLoading] = useState(false);
    const [selectedIso, setSelectedIso] = useState(null);
    const [planModalOpen, setPlanModalOpen] = useState(false);
    const reqSeqRef = useRef(0);

    const loadCalendar = useCallback(async () => {
        const seq = ++reqSeqRef.current;
        setLoading(true);
        try {
            const qs = new URLSearchParams({ month });
            if (scopeCompany) qs.set('scope', 'company');
            if (view) qs.set('view', view);
            if (deptId != null && Number(deptId) > 0) qs.set('dept_id', String(deptId));
            const res = await supApi(`/calendar?${qs.toString()}`);
            if (seq !== reqSeqRef.current) return;
            setCalData(res);
        } catch (err) {
            if (seq !== reqSeqRef.current) return;
            toast?.(err.message || '加载工作日历失败', 'danger');
        } finally {
            if (seq === reqSeqRef.current) setLoading(false);
        }
    }, [month, scopeCompany, view, deptId, toast]);

    useEffect(() => {
        setSelectedIso(null);
        loadCalendar();
    }, [loadCalendar, refreshTick]);

    const [yy, mm] = useMemo(() => {
        const m = /^(\d{4})-(\d{2})$/.exec(String(month || currentYm));
        return m ? [Number(m[1]), Number(m[2])] : [Number(today.slice(0, 4)), Number(today.slice(5, 7))];
    }, [month, currentYm, today]);

    const byDate = useMemo(() => {
        if (calData?.by_date && typeof calData.by_date === 'object') {
            return calData.by_date;
        }
        return {};
    }, [calData]);

    const calendarCells = useMemo(() => {
        const daysInMonth = new Date(Date.UTC(yy, mm, 0)).getUTCDate();
        const firstDow = (new Date(Date.UTC(yy, mm - 1, 1)).getUTCDay() + 6) % 7;
        const cells = [];
        for (let i = 0; i < firstDow; i += 1) {
            cells.push({ empty: true, key: `pad-${i}` });
        }
        for (let d = 1; d <= daysInMonth; d += 1) {
            const iso = `${yy}-${String(mm).padStart(2, '0')}-${String(d).padStart(2, '0')}`;
            const dayEvents = Array.isArray(byDate[iso]) ? byDate[iso] : [];
            const dueCount = dayEvents.filter((e) => e.type === 'due').length;
            const msCount = dayEvents.filter((e) => e.type !== 'due').length;
            const total = dayEvents.length;
            const hasWarn = dayEvents.some((x) => !x.done && (x.overdue || iso < today));
            cells.push({
                empty: false,
                key: iso,
                iso,
                day: d,
                total,
                taskCount: dueCount,
                msCount,
                hasWarn,
            });
        }
        return cells;
    }, [yy, mm, byDate, today]);

    const prevPlanObj = calData?.prev_month_plan || null;
    const planDepts = Array.isArray(prevPlanObj?.depts) ? prevPlanObj.depts : [];
    const planSummaryText = useMemo(() => {
        if (!prevPlanObj || !planDepts.length) {
            return '本月工作计划：暂无上月月报转入计划';
        }
        const prefix =
            planDepts.length > 1
                ? `本月工作计划（${planDepts.length} 个部门）：`
                : `本月工作计划（${planDepts[0].dept_name || '本部门'}）：`;
        return `${prefix}${prevPlanObj.summary || planDepts[0].text || ''}`;
    }, [prevPlanObj, planDepts]);

    const selectedDay = useMemo(() => {
        if (!selectedIso) return null;
        const evs = Array.isArray(byDate[selectedIso]) ? byDate[selectedIso] : [];
        return {
            date: selectedIso,
            tasks: evs.filter((e) => e.type === 'due'),
            milestones: evs.filter((e) => e.type !== 'due'),
        };
    }, [selectedIso, byDate]);

    const monthlyEvents = useMemo(() => {
        if (!showMonthlyList) return [];
        const rows = [];
        for (const iso of Object.keys(byDate).sort()) {
            const evs = Array.isArray(byDate[iso]) ? byDate[iso] : [];
            for (const ev of evs) {
                rows.push({ ...ev, iso });
            }
        }
        return rows;
    }, [showMonthlyList, byDate]);

    return (
        <>
            <div className="sup-panel" data-testid="sup-ck-calendar">
                <div className="sup-panel__head">
                    <span className="sup-panel__title">{titlePrefix}</span>
                    <div style={{ display: 'inline-flex', alignItems: 'center', gap: 4 }}>
                        <IconButton
                            size="sm"
                            icon="chevronLeft"
                            label="上一月"
                            onClick={() => setMonth((m) => shiftYearMonth(m, -1))}
                            data-testid="sup-cal-prev-month"
                        />
                        <span className="q-mono" style={{ fontWeight: 600, minWidth: 82, textAlign: 'center' }} data-testid="sup-cal-month-label">
                            {`${yy}年${mm}月`}
                        </span>
                        <IconButton
                            size="sm"
                            icon="chevronRight"
                            label="下一月"
                            onClick={() => setMonth((m) => shiftYearMonth(m, 1))}
                            data-testid="sup-cal-next-month"
                        />
                        {month !== currentYm ? (
                            <Button size="sm" variant="ghost" onClick={() => setMonth(currentYm)} data-testid="sup-cal-today-btn">
                                本月
                            </Button>
                        ) : null}
                    </div>
                </div>

                {planDepts.length > 0 ? (
                    <button
                        type="button"
                        className="sup-cal-plan-bar"
                        onClick={() => setPlanModalOpen(true)}
                        data-testid="sup-cal-plan-bar"
                    >
                        <span className="sup-cal-plan-bar__text">{planSummaryText}</span>
                        <span className="q-subtle" style={{ flexShrink: 0 }}>展开 ›</span>
                    </button>
                ) : (
                    <div
                        className="sup-cal-plan-bar sup-cal-plan-bar--empty"
                        data-testid="sup-cal-plan-bar"
                    >
                        <span className="sup-cal-plan-bar__text">{planSummaryText}</span>
                    </div>
                )}

                <div className="sup-cal-legend" aria-label="日历色点图例">
                    <span className="sup-cal-legend__item">
                        <span className="sup-cal-dot-brand" />
                        到期/节点
                    </span>
                    <span className="sup-cal-legend__item">
                        <span className="sup-cal-dot-warn" />
                        超期未完
                    </span>
                </div>

                <div className="sup-cal-grid" aria-busy={loading ? 'true' : undefined}>
                    {['一', '二', '三', '四', '五', '六', '日'].map((w) => (
                        <div key={w} className="q-subtle" style={{ textAlign: 'center' }}>{w}</div>
                    ))}
                    {calendarCells.map((c) =>
                        c.empty ? (
                            <div key={c.key} />
                        ) : (
                            <button
                                key={c.key}
                                type="button"
                                className="sup-cal-cell"
                                disabled={!inlineDayDetail && c.total === 0}
                                data-active={selectedIso === c.iso ? 'true' : undefined}
                                data-today={today === c.iso ? 'true' : undefined}
                                data-testid={`sup-cal-day-${c.iso}`}
                                onClick={() => {
                                    if (inlineDayDetail) {
                                        setSelectedIso((prev) => (prev === c.iso ? null : c.iso));
                                    } else if (c.total > 0) {
                                        setSelectedIso(c.iso);
                                    }
                                }}
                            >
                                <span className="q-mono">{c.day}</span>
                                {c.total > 0 ? (
                                    <span className="sup-cal-dots">
                                        <span className={c.hasWarn ? 'sup-cal-dot-warn' : 'sup-cal-dot-brand'} />
                                        <span className="q-mono">{`${c.total}`}</span>
                                    </span>
                                ) : null}
                            </button>
                        ),
                    )}
                </div>
            </div>

            {showMonthlyList ? (
                (() => {
                    const listEvents =
                        inlineDayDetail && selectedIso
                            ? monthlyEvents.filter((ev) => ev.iso === selectedIso)
                            : monthlyEvents;
                    return (
                        <div className="sup-panel" style={{ marginTop: 12 }} data-testid="sup-cal-month-list">
                            <div className="sup-panel__head">
                                <span className="sup-panel__title">
                                    {inlineDayDetail && selectedIso
                                        ? `${selectedIso} 到期与节点明细（${listEvents.length} 项）`
                                        : `${yy}年${mm}月到期与节点明细（${listEvents.length} 项）`}
                                </span>
                                {inlineDayDetail && selectedIso ? (
                                    <Button size="sm" variant="ghost" onClick={() => setSelectedIso(null)}>
                                        查看全月
                                    </Button>
                                ) : (
                                    <span className="q-subtle">点击直接进入任务详情</span>
                                )}
                            </div>
                            {listEvents.length === 0 ? (
                                <EmptyState
                                    icon="checkCircle"
                                    title={
                                        inlineDayDetail && selectedIso
                                            ? `${selectedIso} 暂无到期事项或阶段节点`
                                            : `${yy}年${mm}月暂无到期事项或阶段节点`
                                    }
                                    desc={
                                        planDepts.length > 0
                                            ? '可点击上方日期/左右箭头切换查看，或点击上方月度计划「展开 ›」查看上月月报转入计划。'
                                            : '可点击上方日期或左右箭头切换其他月份查看到期与节点安排。'
                                    }
                                />
                            ) : (
                                <div className="sup-flat-list">
                                    {listEvents.map((ev, idx) => (
                                        <div
                                            key={`ml-${ev.iso}-${ev.task_id}-${idx}`}
                                            className="sup-todo-row"
                                            onClick={() => onOpenTask?.(ev.task_id)}
                                        >
                                            <div style={{ minWidth: 0, flex: 1 }}>
                                                <div className="q-cell-title">
                                                    {ev.type === 'due' ? ev.title : ev.detail || ev.title}
                                                </div>
                                                <div className="q-cell-meta">
                                                    <span className="sup-meta-seg q-mono">{ev.iso}</span>
                                                    <span className="sup-meta-seg">
                                                        <Tag tone={ev.type === 'due' ? 'brand' : 'neutral'}>
                                                            {ev.type === 'due' ? '任务到期' : '阶段节点'}
                                                        </Tag>
                                                    </span>
                                                    {ev.type !== 'due' && ev.title ? (
                                                        <span className="sup-meta-seg sup-cal-ev-parent-clamp" title={ev.title}>
                                                            {ev.title}
                                                        </span>
                                                    ) : null}
                                                    <span className="sup-meta-seg">
                                                        <StatusDot
                                                            tone={ev.done ? 'done' : ev.overdue || ev.iso < today ? 'warn' : 'active'}
                                                            label={ev.done ? '已完成' : ev.overdue || ev.iso < today ? '超期提醒' : '按期推进'}
                                                        />
                                                    </span>
                                                </div>
                                            </div>
                                            <Button size="sm" variant="secondary">查看</Button>
                                        </div>
                                    ))}
                                </div>
                            )}
                        </div>
                    );
                })()
            ) : null}

            <Drawer
                open={!inlineDayDetail && Boolean(selectedDay)}
                size="m"
                title={selectedDay ? `${selectedDay.date} 到期与节点提醒` : '当日提醒'}
                onClose={() => setSelectedIso(null)}
                testId="sup-cal-day-drawer"
            >
                {selectedDay &&
                (selectedDay.tasks?.length || 0) === 0 &&
                (selectedDay.milestones?.length || 0) === 0 ? (
                    <EmptyState
                        icon="checkCircle"
                        title="当日无到期督办事项或阶段节点"
                        desc="可切换其他日期或点击上方月度计划查看本月重点安排。"
                    />
                ) : selectedDay ? (
                    <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
                        {(selectedDay.tasks || []).length > 0 ? (
                            <section style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                                <div className="q-section-title">{`任务完成时限到期（${selectedDay.tasks.length} 项）`}</div>
                                <div className="sup-flat-list">
                                    {selectedDay.tasks.map((tk) => (
                                        <div
                                            key={`cal-tk-${tk.task_id}`}
                                            className="sup-todo-row"
                                            onClick={() => {
                                                setSelectedIso(null);
                                                onOpenTask?.(tk.task_id);
                                            }}
                                        >
                                            <div style={{ minWidth: 0, flex: 1 }}>
                                                <div className="q-cell-title">{tk.title}</div>
                                                <div className="q-cell-meta">
                                                    <span className="sup-meta-seg q-mono">{displayCode(tk)}</span>
                                                    {tk.category_name ? <span className="sup-meta-seg">{tk.category_name}</span> : null}
                                                    {(tk.dept_names || []).length > 0 ? (
                                                        <span className="sup-meta-seg">{tk.dept_names.join('、')}</span>
                                                    ) : null}
                                                    <span className="sup-meta-seg">
                                                        <StatusDot
                                                            tone={tk.done ? 'done' : tk.overdue ? 'warn' : 'active'}
                                                            label={tk.done ? '已归档' : tk.overdue ? '超期推进' : '到期提醒'}
                                                        />
                                                    </span>
                                                </div>
                                            </div>
                                            <Button size="sm" variant="secondary">查看</Button>
                                        </div>
                                    ))}
                                </div>
                            </section>
                        ) : null}

                        {(selectedDay.milestones || []).length > 0 ? (
                            <section style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                                <div className="q-section-title">{`完成标准隐式阶段节点（${selectedDay.milestones.length} 项）`}</div>
                                <div className="sup-flat-list">
                                    {selectedDay.milestones.map((ms, idx) => (
                                        <div
                                            key={`cal-ms-${ms.task_id}-${idx}`}
                                            className="sup-todo-row"
                                            onClick={() => {
                                                setSelectedIso(null);
                                                onOpenTask?.(ms.task_id);
                                            }}
                                        >
                                            <div style={{ minWidth: 0, flex: 1 }}>
                                                <div className="q-cell-title">{ms.detail || '阶段节点'}</div>
                                                <div className="q-cell-meta">
                                                    <span className="sup-meta-seg">{ms.title}</span>
                                                    {(ms.dept_names || []).length > 0 ? (
                                                        <span className="sup-meta-seg">{ms.dept_names.join('、')}</span>
                                                    ) : null}
                                                    <span className="sup-meta-seg">
                                                        <Tag tone={ms.done ? 'ok' : 'warn'}>
                                                            {ms.done ? '已达成' : '节点到期'}
                                                        </Tag>
                                                    </span>
                                                </div>
                                            </div>
                                            <Button size="sm" variant="secondary">查看任务</Button>
                                        </div>
                                    ))}
                                </div>
                            </section>
                        ) : null}
                    </div>
                ) : null}
            </Drawer>

            <Modal
                open={planModalOpen}
                size="m"
                title={`${yy}年${mm}月工作计划（源自上月月报）`}
                onClose={() => setPlanModalOpen(false)}
                testId="sup-cal-plan-modal"
                footer={
                    <Button variant="primary" onClick={() => setPlanModalOpen(false)}>
                        关闭
                    </Button>
                }
            >
                {planDepts.length === 0 ? (
                    <EmptyState
                        icon="fileText"
                        title="暂未汇总到上月月报的下月工作计划"
                        desc="各部门在上月月报「下月工作计划」章节填写并保存后，系统将自动提取并展示在此处。"
                    />
                ) : (
                    <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
                        {planDepts.map((p, idx) => (
                            <div key={`${p.dept_id || idx}`} className="sup-branch-card">
                                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
                                    <span style={{ fontWeight: 600 }}>{p.dept_name || '本部门'}</span>
                                    {prevPlanObj?.source_period ? (
                                        <Tag>{`源自 ${prevPlanObj.source_period} 月报`}</Tag>
                                    ) : null}
                                </div>
                                <div className="q-prose" style={{ whiteSpace: 'pre-wrap' }}>
                                    {p.text}
                                </div>
                            </div>
                        ))}
                    </div>
                )}
            </Modal>
        </>
    );
}

export function WorkCalendarDrawer({ open, onClose, onOpenTask, view = '' }) {
    return (
        <Drawer
            open={open}
            size="m"
            title="工作日历与本月计划"
            onClose={onClose}
            testId="sup-work-calendar-drawer"
        >
            {open ? (
                <CalendarPanel
                    titlePrefix="月度到期与节点日历"
                    view={view}
                    showMonthlyList
                    inlineDayDetail
                    onOpenTask={(id) => {
                        onClose?.();
                        onOpenTask?.(id);
                    }}
                />
            ) : null}
        </Drawer>
    );
}
