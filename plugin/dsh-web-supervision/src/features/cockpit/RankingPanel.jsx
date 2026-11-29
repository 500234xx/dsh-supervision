import React, { useMemo } from 'react';
import { Button, EmptyState, Segmented, getChartTokens } from '@dsh-web/ui';
import { EChartBox } from './EChartBox.jsx';

export function RankingPanel({
    tasks = [],
    depts = [],
    roleMode = 'resp',
    onRoleModeChange,
    scopeDeptId = null,
    restrictToDepts = false,
    selectedDeptId = null,
    selectedExecutor = null,
    onSelectDept,
    onDrillDept,
    onSelectExecutor,
    chartTheme = 'light',
}) {
    const tokens = getChartTokens(chartTheme);

    const rows = useMemo(() => {
        if (scopeDeptId) {
            const byExec = new Map();
            for (const t of tasks) {
                const brs = roleMode === 'coop' ? t.coop_branches || [] : t.resp_branches || [];
                for (const b of brs) {
                    if (b.dept_id !== Number(scopeDeptId)) continue;
                    const key = b.executor || '__unassigned__';
                    const name = b.executor_name || '待指派';
                    if (!byExec.has(key)) {
                        byExec.set(key, { key, name, done: 0, normal: 0, overdue: 0, total: 0 });
                    }
                    const rec = byExec.get(key);
                    rec.total += 1;
                    if (b.done) rec.done += 1;
                    else if (b.overdue) rec.overdue += 1;
                    else rec.normal += 1;
                }
            }
            return [...byExec.values()].sort((a, b) => b.total - a.total).slice(0, 8);
        }

        const byDept = new Map();
        for (const d of depts) {
            byDept.set(d.id, { key: d.id, name: d.name, done: 0, normal: 0, overdue: 0, total: 0 });
        }
        for (const t of tasks) {
            const brs = roleMode === 'coop' ? t.coop_branches || [] : t.resp_branches || [];
            for (const b of brs) {
                if (!byDept.has(b.dept_id)) {
                    if (restrictToDepts) continue;
                    byDept.set(b.dept_id, { key: b.dept_id, name: b.dept_name, done: 0, normal: 0, overdue: 0, total: 0 });
                }
                const rec = byDept.get(b.dept_id);
                rec.total += 1;
                if (b.done) rec.done += 1;
                else if (b.overdue) rec.overdue += 1;
                else rec.normal += 1;
            }
        }
        return [...byDept.values()]
            .filter((r) => r.total > 0)
            .sort((a, b) => b.total - a.total || b.overdue - a.overdue)
            .slice(0, 8);
    }, [tasks, depts, roleMode, scopeDeptId, restrictToDepts]);

    const option = useMemo(() => {
        const rev = [...rows].reverse();
        const isDimmed = (rowKey) => {
            if (scopeDeptId) {
                return selectedExecutor != null && selectedExecutor !== rowKey;
            }
            return selectedDeptId != null && Number(selectedDeptId) !== Number(rowKey);
        };
        const mapSeriesData = (field) =>
            rev.map((r) => ({
                value: r[field],
                rawKey: r.key,
                itemStyle: { opacity: isDimmed(r.key) ? 0.35 : 1 },
            }));
        return {
            animationDuration: 220,
            grid: { top: 8, right: 24, bottom: 20, left: 108 },
            tooltip: {
                trigger: 'axis',
                axisPointer: { type: 'shadow' },
                backgroundColor: tokens.tooltipBg,
                borderColor: tokens.grid,
                textStyle: { color: tokens.text1, fontSize: 12 },
            },
            xAxis: {
                type: 'value',
                minInterval: 1,
                splitLine: { lineStyle: { color: tokens.grid } },
                axisLabel: { color: tokens.text3, fontSize: 11 },
            },
            yAxis: {
                type: 'category',
                data: rev.map((r) => r.name),
                axisLine: { show: false },
                axisTick: { show: false },
                axisLabel: {
                    color: tokens.text2,
                    fontSize: 12,
                    width: 96,
                    overflow: 'truncate',
                },
            },
            series: [
                {
                    name: '已完成',
                    type: 'bar',
                    stack: 'total',
                    barMaxWidth: 16,
                    itemStyle: { color: tokens.brand },
                    data: mapSeriesData('done'),
                },
                {
                    name: '推进中',
                    type: 'bar',
                    stack: 'total',
                    barMaxWidth: 16,
                    itemStyle: { color: tokens.coop },
                    data: mapSeriesData('normal'),
                },
                {
                    name: '超期滞后',
                    type: 'bar',
                    stack: 'total',
                    barMaxWidth: 16,
                    itemStyle: { color: tokens.danger },
                    data: mapSeriesData('overdue'),
                },
            ],
        };
    }, [rows, tokens, scopeDeptId, selectedDeptId, selectedExecutor]);

    return (
        <div className="sup-panel" data-testid="sup-ck-ranking">
            <div className="sup-panel__head">
                <span className="sup-panel__title">
                    {scopeDeptId ? '部门执行人承接分布' : '部门履约排行'}
                </span>
                <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                    {selectedDeptId && !scopeDeptId && onDrillDept ? (
                        <Button size="sm" variant="ghost" onClick={() => onDrillDept(selectedDeptId)}>
                            下钻部门
                        </Button>
                    ) : null}
                    {onRoleModeChange ? (
                        <Segmented
                            items={[
                                { value: 'resp', label: '主办履约' },
                                { value: 'coop', label: '配合协同' },
                            ]}
                            value={roleMode}
                            onChange={onRoleModeChange}
                            testId="sup-ck-role-mode"
                        />
                    ) : null}
                </div>
            </div>
            {rows.length === 0 ? (
                <EmptyState icon="inbox" title="当前范围暂无支线数据" desc="可切换「主办履约 / 配合协同」或调整上方联动筛选条件。" />
            ) : (
                <EChartBox
                    height={220}
                    option={option}
                    onBarOrSliceClick={(params) => {
                        const key = params?.data?.rawKey;
                        if (key == null) return;
                        if (scopeDeptId) {
                            onSelectExecutor?.(selectedExecutor === key ? null : key);
                        } else {
                            onSelectDept?.(Number(selectedDeptId) === Number(key) ? null : Number(key));
                        }
                    }}
                />
            )}
        </div>
    );
}
