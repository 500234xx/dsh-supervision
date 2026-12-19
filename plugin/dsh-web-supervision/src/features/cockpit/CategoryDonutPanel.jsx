// 驾驶舱态势卡：任务类别构成环图（全量口径与总览卡片总数严格一致，未匹配类别归入「其他类别」，点击扇区直滑三层树抽屉）
import React, { useMemo } from 'react';
import { EmptyState, getChartTokens } from '@dsh-web/ui';
import { EChartBox } from './EChartBox.jsx';

export function CategoryDonutPanel({
    tasks = [],
    categories = [],
    chartTheme = 'light',
    onSelectCategory,
}) {
    const tokens = useMemo(() => getChartTokens(chartTheme), [chartTheme]);

    const data = useMemo(() => {
        const enabledCats = (categories || []).filter((c) => c.enabled !== false);
        const catMap = new Map();
        for (const c of enabledCats) {
            catMap.set(Number(c.id), c);
        }
        const counts = new Map();
        let otherCount = 0;
        for (const t of tasks || []) {
            const cid = Number(t.category_id);
            if (catMap.has(cid)) {
                counts.set(cid, (counts.get(cid) || 0) + 1);
            } else {
                otherCount += 1;
            }
        }
        const items = enabledCats
            .map((c) => ({
                id: Number(c.id),
                name: c.name,
                value: counts.get(Number(c.id)) || 0,
            }))
            .filter((d) => d.value > 0)
            .map((d, idx) => ({
                ...d,
                color: tokens.series[idx % tokens.series.length],
            }));
        if (otherCount > 0) {
            items.push({
                id: '__other__',
                name: '其他类别',
                value: otherCount,
                color: tokens.coop || tokens.text3,
            });
        }
        return items;
    }, [tasks, categories, tokens]);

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
                                onSelectCategory?.(cid === '__other__' ? '__other__' : Number(cid));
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
                                onClick={() =>
                                    onSelectCategory?.(d.id === '__other__' ? '__other__' : Number(d.id))
                                }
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
