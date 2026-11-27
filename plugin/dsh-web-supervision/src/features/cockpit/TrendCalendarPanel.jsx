import React, { useMemo, useState } from 'react';
import { Segmented, StatusDot, getChartTokens } from '@dsh-web/ui';
import { EChartBox } from './EChartBox.jsx';

export function TrendCalendarPanel({
    dynamicTrend = [],
    tasks = [],
    bounds = {},
    roleMode = 'resp',
    selectedDueDate = null,
    onSelectDueDate,
    chartTheme = 'light',
}) {
    const [tab, setTab] = useState('trend');
    const tokens = getChartTokens(chartTheme);

    const trendOption = useMemo(
        () => ({
            animationDuration: 220,
            grid: { top: 24, right: 16, bottom: 24, left: 36 },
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
                axisLabel: { color: tokens.text3, fontSize: 11 },
            },
            yAxis: {
                type: 'value',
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
                    smooth: true,
                    symbolSize: 6,
                    itemStyle: { color: tokens.brand },
                    lineStyle: { width: 2, color: tokens.brand },
                    data: dynamicTrend.map((w) => w.done_on_time),
                },
            ],
        }),
        [dynamicTrend, tokens],
    );

    const calendarCells = useMemo(() => {
        const baseStr = bounds.month_start || `${String(bounds.today || '2026-11-01').slice(0, 7)}-01`;
        const [yy, mm] = baseStr.split('-').map(Number);
        const daysInMonth = new Date(yy, mm, 0).getDate();
        const firstDow = (new Date(yy, mm - 1, 1).getDay() + 6) % 7; // 周一为 0

        const byDate = {};
        for (const t of tasks) {
            if (roleMode === 'coop') {
                for (const b of t.coop_branches || []) {
                    if (b.deadline) {
                        byDate[b.deadline] = byDate[b.deadline] || { total: 0, overdue: 0 };
                        byDate[b.deadline].total += 1;
                        if (b.overdue) byDate[b.deadline].overdue += 1;
                    }
                }
            } else if (t.deadline) {
                byDate[t.deadline] = byDate[t.deadline] || { total: 0, overdue: 0 };
                byDate[t.deadline].total += 1;
                if (t.overdue) byDate[t.deadline].overdue += 1;
            }
        }

        const cells = [];
        for (let i = 0; i < firstDow; i += 1) {
            cells.push({ empty: true, key: `pad-${i}` });
        }
        for (let d = 1; d <= daysInMonth; d += 1) {
            const iso = `${yy}-${String(mm).padStart(2, '0')}-${String(d).padStart(2, '0')}`;
            const hit = byDate[iso] || { total: 0, overdue: 0 };
            cells.push({ empty: false, key: iso, iso, day: d, ...hit });
        }
        return cells;
    }, [bounds.month_start, bounds.today, tasks, roleMode]);

    return (
        <div className="sup-panel" data-testid="sup-ck-trend-cal">
            <div className="sup-panel__head">
                <span className="sup-panel__title">{tab === 'trend' ? '近 12 周到期与办结趋势' : '本月到期日历'}</span>
                <Segmented
                    items={[
                        { value: 'trend', label: '办结趋势' },
                        { value: 'calendar', label: '到期日历' },
                    ]}
                    value={tab}
                    onChange={setTab}
                    testId="sup-ck-trend-switch"
                />
            </div>

            {tab === 'trend' ? (
                <EChartBox height={220} option={trendOption} />
            ) : (
                <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                    <div className="sup-cal-grid">
                        {['一', '二', '三', '四', '五', '六', '日'].map((w) => (
                            <div key={w} className="q-subtle" style={{ textAlign: 'center' }}>周{w}</div>
                        ))}
                        {calendarCells.map((c) =>
                            c.empty ? (
                                <div key={c.key} />
                            ) : (
                                <button
                                    key={c.key}
                                    type="button"
                                    className="sup-cal-cell"
                                    data-active={selectedDueDate === c.iso ? 'true' : undefined}
                                    onClick={() => onSelectDueDate?.(selectedDueDate === c.iso ? null : c.iso)}
                                >
                                    <span className="q-mono">{c.day}</span>
                                    {c.total > 0 ? (
                                        <StatusDot
                                            tone={c.overdue > 0 ? 'danger' : 'active'}
                                            label={`${c.total}项`}
                                        />
                                    ) : null}
                                </button>
                            ),
                        )}
                    </div>
                </div>
            )}
        </div>
    );
}
