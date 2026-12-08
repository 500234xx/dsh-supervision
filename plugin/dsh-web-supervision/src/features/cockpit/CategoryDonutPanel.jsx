import React, { useMemo } from 'react';
import { Button, EmptyState, getChartTokens } from '@dsh-web/ui';
import { EChartBox } from './EChartBox.jsx';

export function CategoryDonutPanel({
    tasks = [],
    categories = [],
    selectedCategoryId = null,
    onSelectCategory,
    chartTheme = 'light',
}) {
    const tokens = getChartTokens(chartTheme);

    const data = useMemo(() => {
        const counts = new Map();
        for (const t of tasks) {
            counts.set(t.category_id, (counts.get(t.category_id) || 0) + 1);
        }
        return categories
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
                backgroundColor: tokens.tooltipBg,
                borderColor: tokens.grid,
                textStyle: { color: tokens.text1, fontSize: 12 },
                formatter: '{b}：{c} 项（{d}%）',
            },
            legend: {
                orient: 'vertical',
                right: 0,
                top: 'middle',
                textStyle: { color: tokens.text2, fontSize: 11.5 },
                icon: 'circle',
                itemWidth: 8,
                itemHeight: 8,
            },
            graphic: [
                {
                    type: 'text',
                    left: '24%',
                    top: '42%',
                    style: {
                        text: `${total}`,
                        textAlign: 'center',
                        fill: tokens.text1,
                        fontSize: 20,
                        fontWeight: 600,
                    },
                },
                {
                    type: 'text',
                    left: '24%',
                    top: '56%',
                    style: {
                        text: '事项总数',
                        textAlign: 'center',
                        fill: tokens.text3,
                        fontSize: 11,
                    },
                },
            ],
            series: [
                {
                    name: '任务类别',
                    type: 'pie',
                    radius: ['50%', '72%'],
                    center: ['28%', '50%'],
                    avoidLabelOverlap: true,
                    label: { show: false },
                    data: data.map((d) => {
                        const dimmed = selectedCategoryId != null && Number(selectedCategoryId) !== Number(d.id);
                        return {
                            name: d.name,
                            value: d.value,
                            catId: d.id,
                            itemStyle: {
                                color: d.color,
                                opacity: dimmed ? 0.35 : 1,
                                borderColor: tokens.bg,
                                borderWidth: 2,
                            },
                        };
                    }),
                },
            ],
        }),
        [data, selectedCategoryId, tokens, total],
    );

    return (
        <div className="sup-panel" data-testid="sup-ck-donut">
            <div className="sup-panel__head">
                <span className="sup-panel__title">任务类别构成</span>
                <span className="q-subtle">计入驾驶舱统计 · 点击扇区查看</span>
            </div>
            {data.length === 0 ? (
                <EmptyState
                    icon="inbox"
                    title="暂无计入驾驶舱统计的事项"
                    desc="未纳入督办不在此图。可切换右上角「统计类别」或清除筛选。"
                />
            ) : (
                <>
                    <EChartBox
                        height={186}
                        option={option}
                        onBarOrSliceClick={(params) => {
                            const cid = params?.data?.catId;
                            if (cid == null) return;
                            onSelectCategory?.(Number(cid));
                        }}
                    />
                    <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                        {data.map((d) => (
                            <Button
                                key={d.id}
                                size="sm"
                                variant="secondary"
                                className="sup-pill-btn"
                                onClick={() => onSelectCategory?.(Number(d.id))}
                                data-testid={`sup-ck-cat-pill-${d.id}`}
                            >
                                {`${d.name} (${d.value})`}
                            </Button>
                        ))}
                    </div>
                </>
            )}
        </div>
    );
}
