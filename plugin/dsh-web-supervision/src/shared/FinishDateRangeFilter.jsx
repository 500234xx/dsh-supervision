// 完结时间区间筛选 + 默认「在办 + 近30天完结」窗口控制组件（全驾驶舱/部门台账/个人台账/全景台账统一复用）
import React from 'react';
import { Button, Segmented } from '@dsh-web/ui';
import { daysUntil, isTaskEffectivelyDone, todayIsoCn } from '../lib/status.js';
import { DatePickerCn } from './ChineseDateInputs.jsx';

export function matchesArchiveWindow(
    task,
    { windowMode = 'recent30', finishFrom = '', finishTo = '' } = {},
    refToday = todayIsoCn(),
) {
    if (!task) return false;
    const isDone = isTaskEffectivelyDone(task);
    const archivedDate = String(task.archived_date || task.archived_at || '').slice(0, 10);

    if (finishFrom || finishTo) {
        if (!isDone || !archivedDate) return false;
        if (finishFrom && archivedDate < finishFrom) return false;
        if (finishTo && archivedDate > finishTo) return false;
        return true;
    }

    if (windowMode === 'all' || !isDone) {
        return true;
    }

    if (!archivedDate || !/^\d{4}-\d{2}-\d{2}$/.test(archivedDate)) {
        return true;
    }
    const diff = daysUntil(refToday, archivedDate);
    // daysUntil(target, base) returns (target - base) days -> refToday - archivedDate
    return diff == null || diff <= 30;
}

export function FinishDateRangeFilter({
    windowMode = 'recent30',
    onWindowModeChange,
    finishFrom = '',
    onFinishFromChange,
    finishTo = '',
    onFinishToChange,
    showWindowToggle = true,
    testId = 'sup-finish-date-filter',
}) {
    const hasCustomRange = Boolean(finishFrom || finishTo);

    return (
        <div
            style={{
                display: 'inline-flex',
                alignItems: 'center',
                gap: 8,
                flexWrap: 'wrap',
            }}
            data-testid={testId}
        >
            {showWindowToggle && onWindowModeChange ? (
                <Segmented
                    size="sm"
                    items={[
                        { value: 'recent30', label: '在办+近30天完结' },
                        { value: 'all', label: '全部历史' },
                    ]}
                    value={windowMode}
                    onChange={onWindowModeChange}
                    testId={`${testId}-window`}
                />
            ) : null}
            <div style={{ display: 'inline-flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
                <span className="q-subtle" style={{ fontSize: 'var(--q-fs-caption)' }}>
                    完结日期
                </span>
                <div style={{ width: 150 }}>
                    <DatePickerCn
                        value={finishFrom}
                        onChange={onFinishFromChange}
                        placeholder="完结起日期"
                        testId={`${testId}-from`}
                    />
                </div>
                <span className="q-subtle">—</span>
                <div style={{ width: 150 }}>
                    <DatePickerCn
                        value={finishTo}
                        onChange={onFinishToChange}
                        placeholder="完结止日期"
                        testId={`${testId}-to`}
                    />
                </div>
                {hasCustomRange ? (
                    <Button
                        size="sm"
                        variant="ghost"
                        onClick={() => {
                            onFinishFromChange('');
                            onFinishToChange('');
                        }}
                    >
                        清除日期
                    </Button>
                ) : null}
            </div>
        </div>
    );
}
