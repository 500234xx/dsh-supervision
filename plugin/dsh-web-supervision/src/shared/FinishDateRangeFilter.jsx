// 归档状态筛选（默认「未归档」| 已归档 | 全部）+ 完结日期区间 + 统一最全字段导出参数构造（全仓共用）
import React from 'react';
import { Button, Segmented } from '@dsh-web/ui';
import { isTaskEffectivelyDone } from '../lib/status.js';
import { DatePickerCn } from './ChineseDateInputs.jsx';

export function matchesArchiveWindow(
    task,
    { archiveStatus = 'unarchived', finishFrom = '', finishTo = '' } = {},
) {
    if (!task) return false;
    const isDone = isTaskEffectivelyDone(task);
    const archivedDate = String(task.archived_date || task.archived_at || '').slice(0, 10);

    if (archiveStatus === 'unarchived') {
        return !isDone;
    }
    if (archiveStatus === 'archived') {
        if (!isDone) return false;
        if (finishFrom && (!archivedDate || archivedDate < finishFrom)) return false;
        if (finishTo && (!archivedDate || archivedDate > finishTo)) return false;
        return true;
    }
    if (finishFrom || finishTo) {
        if (!isDone || !archivedDate) return false;
        if (finishFrom && archivedDate < finishFrom) return false;
        if (finishTo && archivedDate > finishTo) return false;
        return true;
    }
    return true;
}

export function buildUnifiedExportQueryParams({
    scope = '',
    catFilter = 'all',
    deptId = '',
    archiveStatus = '',
    selectedIds = null,
    filteredRows = null,
    hasActiveFilter = false,
} = {}) {
    const params = new URLSearchParams();
    if (scope) {
        params.set('scope', scope);
    }
    if (catFilter && catFilter !== 'all') {
        params.set('category_id', String(catFilter));
    }
    if (deptId) {
        params.set('dept_id', String(deptId));
    }
    if (archiveStatus && archiveStatus !== 'all') {
        params.set('archive_status', archiveStatus);
    }
    const selArr = selectedIds ? [...selectedIds] : [];
    if (selArr.length > 0) {
        params.set('ids', selArr.join(','));
    } else if (hasActiveFilter && Array.isArray(filteredRows)) {
        params.set('ids', filteredRows.length > 0 ? filteredRows.map((r) => r.id).join(',') : 'none');
    }
    const qs = params.toString();
    return qs ? `?${qs}` : '';
}

export function FinishDateRangeFilter({
    archiveStatus = 'unarchived',
    onArchiveStatusChange,
    finishFrom = '',
    onFinishFromChange,
    finishTo = '',
    onFinishToChange,
    showArchiveToggle = true,
    testId = 'sup-archive-filter',
}) {
    const hasCustomRange = Boolean(finishFrom || finishTo);
    const showDateRange = archiveStatus === 'archived' && Boolean(onFinishFromChange && onFinishToChange);

    const handleFromChange = (nextFrom) => {
        if (nextFrom && finishTo && nextFrom > finishTo) {
            onFinishFromChange?.(finishTo);
            onFinishToChange?.(nextFrom);
        } else {
            onFinishFromChange?.(nextFrom);
        }
    };

    const handleToChange = (nextTo) => {
        if (nextTo && finishFrom && finishFrom > nextTo) {
            onFinishFromChange?.(nextTo);
            onFinishToChange?.(finishFrom);
        } else {
            onFinishToChange?.(nextTo);
        }
    };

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
            {showArchiveToggle && onArchiveStatusChange ? (
                <Segmented
                    items={[
                        { value: 'unarchived', label: '未归档', testId: `${testId}-unarchived` },
                        { value: 'archived', label: '已归档', testId: `${testId}-archived` },
                        { value: 'all', label: '全部', testId: `${testId}-all` },
                    ]}
                    value={archiveStatus}
                    onChange={(next) => {
                        onArchiveStatusChange(next);
                        if (next !== 'archived') {
                            onFinishFromChange?.('');
                            onFinishToChange?.('');
                        }
                    }}
                    testId={`${testId}-status`}
                />
            ) : null}
            {showDateRange ? (
                <div style={{ display: 'inline-flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
                    <span className="q-subtle" style={{ fontSize: 'var(--q-fs-caption)' }}>
                        完结日期
                    </span>
                    <div style={{ width: 164 }}>
                        <DatePickerCn
                            value={finishFrom}
                            onChange={handleFromChange}
                            placeholder="完结起日期"
                            testId={`${testId}-from`}
                        />
                    </div>
                    <span className="q-subtle">—</span>
                    <div style={{ width: 164 }}>
                        <DatePickerCn
                            value={finishTo}
                            onChange={handleToChange}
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
            ) : null}
        </div>
    );
}
