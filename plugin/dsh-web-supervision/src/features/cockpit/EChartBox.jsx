import React, { useEffect, useRef } from 'react';
import * as echarts from 'echarts/core';
import { BarChart, LineChart, PieChart } from 'echarts/charts';
import {
    GraphicComponent,
    GridComponent,
    LegendComponent,
    TooltipComponent,
} from 'echarts/components';
import { SVGRenderer } from 'echarts/renderers';
import { useResizeObserver } from '@dsh-web/ui';

echarts.use([
    PieChart,
    BarChart,
    LineChart,
    GridComponent,
    TooltipComponent,
    LegendComponent,
    GraphicComponent,
    SVGRenderer,
]);

export function EChartBox({ option, height = 240, onBarOrSliceClick, testId }) {
    const domRef = useRef(null);
    const chartRef = useRef(null);
    const clickRef = useRef(onBarOrSliceClick);
    clickRef.current = onBarOrSliceClick;

    useEffect(() => {
        if (!domRef.current) return undefined;
        const inst = echarts.init(domRef.current, undefined, { renderer: 'svg' });
        chartRef.current = inst;
        const handler = (params) => {
            if (clickRef.current) clickRef.current(params);
        };
        inst.on('click', handler);
        return () => {
            inst.off('click', handler);
            inst.dispose();
            chartRef.current = null;
        };
    }, []);

    useEffect(() => {
        if (chartRef.current && option) {
            chartRef.current.setOption(option, { notMerge: true });
        }
    }, [option]);

    useResizeObserver(domRef, () => {
        if (chartRef.current) chartRef.current.resize();
    });

    return (
        <div
            ref={domRef}
            style={{ width: '100%', height }}
            data-testid={testId}
        />
    );
}
