// 全景台账精简工具栏（搜索、类别、部门筛选、多选批量删除、导出 Excel 与上会通报台账）
import React from 'react';
import { Button, Combobox, CountBadge, HelpTip, SearchInput } from '@dsh-web/ui';
import { buildSupDownloadUrl } from '../../app/api.js';
import { DateInputCn } from '../../shared/ChineseDateInputs.jsx';

const BRIEFING_WINDOW_OPTIONS = [
    { value: '7d', label: '近 7 天更新标绿（推荐例会）' },
    { value: 'week', label: '自然本周更新标绿' },
    { value: 'since_date', label: '指定日期以来标绿' },
];

export function LedgerToolbar({
    kw,
    onKwChange,
    catFilter,
    onCatChange,
    catOptions = [],
    deptId,
    onDeptChange,
    deptOptions = [],
    filteredCount = 0,
    selectedCount = 0,
    selectedIds,
    canBatchDelete = false,
    onClearSelection,
    onBatchDispatchReport,
    batchDispatching = false,
    onBatchDelete,
    onOpenRevisionDrawer,
    highlightWindow = '7d',
    onHighlightWindowChange,
    highlightSinceDate = '',
    onHighlightSinceDateChange,
    companyViewMode = 'mine',
    onExport,
    onExportBriefing,
    onReset,
}) {
    const hasFilter = Boolean(kw || (catFilter && catFilter !== 'all') || deptId);

    const handleBriefingExport = () => {
        if (typeof onExportBriefing === 'function') {
            onExportBriefing();
            return;
        }
        const params = new URLSearchParams();
        if (companyViewMode === 'company') {
            params.set('scope', 'company');
        }
        if (catFilter && catFilter !== 'all') {
            params.set('category_id', String(catFilter));
        }
        const selArr = selectedIds ? [...selectedIds] : [];
        if (selArr.length > 0) {
            params.set('ids', selArr.join(','));
        }
        params.set('highlight_window', highlightWindow || '7d');
        if (highlightWindow === 'since_date' && highlightSinceDate) {
            params.set('since_date', highlightSinceDate);
        }
        const qs = params.toString();
        const queryParams = qs ? `?${qs}` : '';
        window.open(buildSupDownloadUrl(`/export/briefing${queryParams}`), '_blank', 'noopener');
    };

    const exportTargetCount = selectedCount > 0 ? selectedCount : filteredCount;

    return (
        <div className="sup-toolbar" data-testid="sup-ledger-toolbar">
            <div className="sup-toolbar__filters">
                <SearchInput
                    value={kw}
                    onChange={onKwChange}
                    placeholder="搜索事项内容或分类…"
                    className="sup-search"
                    data-testid="sup-ledger-search"
                />
                <Combobox
                    inline
                    allowClear
                    value={catFilter === 'all' ? '' : catFilter}
                    onChange={(v) => onCatChange(v || 'all')}
                    options={catOptions}
                    placeholder="全部任务类别"
                    testId="sup-ledger-cat"
                />
                <Combobox
                    inline
                    allowClear
                    searchable
                    value={deptId}
                    onChange={onDeptChange}
                    options={deptOptions}
                    placeholder="全部承办部门"
                    testId="sup-ledger-dept"
                />
                {hasFilter ? (
                    <Button variant="ghost" size="sm" onClick={onReset}>
                        重置筛选
                    </Button>
                ) : null}
            </div>

            <div className="sup-toolbar__actions">
                {canBatchDelete && selectedCount > 0 ? (
                    <div
                        className="sup-batch-pill"
                        role="region"
                        aria-label="已选督办事项批量操作"
                        aria-live="polite"
                    >
                        <CountBadge count={selectedCount} tone="brand" />
                        <Button
                            variant="ghost"
                            size="sm"
                            onClick={onClearSelection}
                            data-testid="sup-ledger-clear-sel"
                        >
                            {`取消已选（${selectedCount}）`}
                        </Button>
                        {onBatchDispatchReport ? (
                            <Button
                                variant="primary"
                                size="sm"
                                icon="send"
                                busy={batchDispatching}
                                onClick={onBatchDispatchReport}
                                data-testid="sup-ledger-batch-dispatch"
                            >
                                {`发起填报（${selectedCount}）`}
                            </Button>
                        ) : null}
                        <Button
                            variant="danger-solid"
                            size="sm"
                            icon="trash"
                            onClick={onBatchDelete}
                            data-testid="sup-ledger-batch-delete"
                        >
                            {`批量删除（${selectedCount}）`}
                        </Button>
                    </div>
                ) : null}
                {onOpenRevisionDrawer ? (
                    <Button
                        variant="secondary"
                        size="sm"
                        icon="upload"
                        onClick={onOpenRevisionDrawer}
                        data-testid="sup-ledger-revision-btn"
                    >
                        修订 / 打分回导
                    </Button>
                ) : null}
                <div style={{ display: 'inline-flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
                    {onHighlightWindowChange ? (
                        <Combobox
                            inline
                            value={highlightWindow || '7d'}
                            onChange={(v) => onHighlightWindowChange(v || '7d')}
                            options={BRIEFING_WINDOW_OPTIONS}
                            testId="sup-briefing-window-select"
                        />
                    ) : null}
                    {highlightWindow === 'since_date' && onHighlightSinceDateChange ? (
                        <div style={{ width: 156 }}>
                            <DateInputCn
                                size="sm"
                                value={highlightSinceDate}
                                onChange={(v) => onHighlightSinceDateChange(v || '')}
                                allowClear
                                placeholder="选择标绿起日"
                                testId="sup-briefing-since-date"
                            />
                        </div>
                    ) : null}
                    <Button
                        variant="secondary"
                        size="sm"
                        icon="download"
                        onClick={handleBriefingExport}
                        data-testid="sup-export-briefing-btn"
                    >
                        {`导出上会通报台账（${exportTargetCount}）`}
                    </Button>
                    <HelpTip
                        label="标绿时间窗说明"
                        text="切换标绿时间窗可按例会周期精准标亮近期新填报进展（默认近 7 天，避免周一早例会漏标上周进展）。"
                    />
                </div>
                <Button
                    variant="secondary"
                    size="sm"
                    icon="download"
                    onClick={onExport}
                    data-testid="sup-ledger-export"
                >
                    {`导出 Excel（${exportTargetCount}）`}
                </Button>
            </div>
        </div>
    );
}
