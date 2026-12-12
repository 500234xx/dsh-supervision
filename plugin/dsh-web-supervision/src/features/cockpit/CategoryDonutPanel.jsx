// 驾驶舱态势卡：任务类别构成环图（v2.5.1 移除环图底部重复分类胶囊，点击扇区直滑三层树抽屉）
import React, { useMemo } from 'react';
import { EmptyState, getChartTokens } from '@dsh-web/ui';
import { EChartBox } from './EChartBox.jsx';

export function CategoryDonutPanel({
    tasks = [],
    categories = [],
    chartTheme = 'light',
    onSelectCategory,
}) {
    const tokens = getChartTokens(chartTheme);

    const data = useMemo(() => {
        const counts = new Map();
        for (const t of tasks || []) {
            if (t.included === false) continue;
            counts.set(t.category_id, (counts.get(t.category_id) || 0) + 1);
        }
        return (categories || [])
            .filter((c) => c.enabled !== false && c.in_cockpit_chart !== false)
            .map((c, idx) => ({
                id: c.id,
                name: c.name,
                value: counts.get(c.id) || 0,
                color: tokens.series[idx % tokens.series.length],
            }))
            .filter((d) => d.value > 0);
    }, [tasks, categories, tokens.series]);

    const total = useMemo(() => data.reduce((acc, d) => acc + d.value, 0), [data]);

    const option = useMemo(
        () => ({
            animationDuration: 220,
            tooltip: {
                trigger: 'item',
                confine: true,
                backgroundColor: tokens.tooltipBg,
                borderColor: tokens.grid,
                textStyle: { color: tokens.text1, fontSize: 12 },
                formatter: '{b}：{c} 项（{d}%）',
            },
            series: [
                {
                    name: '任务类别',
                    type: 'pie',
                    radius: ['58%', '84%'],
                    center: ['50%', '50%'],
                    avoidLabelOverlap: true,
                    label: { show: false },
                    data: data.map((d) => ({
                        name: d.name,
                        value: d.value,
                        catId: d.id,
                        itemStyle: {
                            color: d.color,
                            borderColor: tokens.bg,
                            borderWidth: 2,
                        },
                    })),
                },
            ],
        }),
        [data, tokens],
    );

    return (
        <div className="sup-panel" data-testid="sup-ck-donut">
            <div className="sup-panel__head">
                <span className="sup-panel__title">任务类别构成</span>
                <span className="q-subtle">点击扇区或图例查看明细</span>
            </div>
            {data.length === 0 ? (
                <EmptyState
                    icon="inbox"
                    title="暂无任务类别统计"
                    desc="当前视野下暂无可统计的在办或历史督办任务。"
                />
            ) : (
                <div className="sup-donut-layout">
                    <div className="sup-donut-ring">
                        <EChartBox
                            height={186}
                            option={option}
                            onBarOrSliceClick={(params) => {
                                const cid = params?.data?.catId;
                                if (cid == null) return;
                                onSelectCategory?.(Number(cid));
                            }}
                        />
                        <div className="sup-donut-center" aria-hidden="true">
                            <span className="sup-donut-center__num q-mono">{total}</span>
                            <span className="sup-donut-center__lbl">事项总数</span>
                        </div>
                    </div>
                    <div className="sup-donut-legend" role="list" aria-label="任务类别图例">
                        {data.map((d) => (
                            <button
                                key={d.id}
                                type="button"
                                className="sup-donut-legend__row"
                                title={`${d.name}：${d.value} 项`}
                                onClick={() => onSelectCategory?.(Number(d.id))}
                            >
                                <span
                                    className="sup-donut-legend__dot"
                                    style={{ background: d.color }}
                                />
                                <span className="sup-donut-legend__name">{d.name}</span>
                                <span className="sup-donut-legend__val q-mono">{d.value}</span>
                            </button>
                        ))}
                    </div>
                </div>
            )}
        </div>
    );
}
