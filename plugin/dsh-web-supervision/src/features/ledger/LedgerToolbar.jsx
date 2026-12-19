// 全景台账极简工具栏（左侧筛选含归档状态 · 右侧唯一收敛入口「批量处理」）
import React from 'react';
import { Button, Combobox, SearchInput } from '@dsh-web/ui';

const ARCHIVE_FILTER_OPTIONS = [
    { value: 'unarchived', label: '未归档' },
    { value: 'archived', label: '已归档' },
    { value: 'all', label: '全部状态' },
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
    archiveStatus = 'unarchived',
    onArchiveStatusChange,
    showArchiveSelect = true,
    hasExtraFilter = false,
    selectedCount = 0,
    canBatch = false,
    onClearSelection,
    onOpenBatchDrawer,
    onDirectExport,
    onBatchDelete,
    onReset,
}) {
    const hasFilter = Boolean(
        kw ||
            (catFilter && catFilter !== 'all') ||
            deptId ||
            (showArchiveSelect && archiveStatus !== 'unarchived') ||
            hasExtraFilter,
    );

    return (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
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
                    {showArchiveSelect && onArchiveStatusChange ? (
                        <Combobox
                            inline
                            value={archiveStatus}
                            onChange={(v) => onArchiveStatusChange(v || 'unarchived')}
                            options={ARCHIVE_FILTER_OPTIONS}
                            placeholder="归档状态"
                            testId="sup-ledger-archive-filter"
                        />
                    ) : null}
                    {hasFilter ? (
                        <Button variant="ghost" size="sm" onClick={onReset}>
                            重置筛选
                        </Button>
                    ) : null}
                </div>

                <div className="sup-toolbar__actions">
                    {canBatch && onOpenBatchDrawer ? (
                        <Button
                            variant="secondary"
                            size="sm"
                            icon="sliders"
                            onClick={() => onOpenBatchDrawer('sync')}
                            data-testid="sup-ledger-batch-btn"
                        >
                            批量处理
                        </Button>
                    ) : onDirectExport ? (
                        <Button
                            variant="secondary"
                            size="sm"
                            icon="download"
                            onClick={onDirectExport}
                            data-testid="sup-ledger-export-btn"
                        >
                            导出台账
                        </Button>
                    ) : null}
                </div>
            </div>

            {canBatch && selectedCount > 0 ? (
                <div className="sup-toolbar-sel-bar" data-testid="sup-ledger-selection-bar">
                    <span style={{ fontSize: 'var(--q-fs-body-sm)', fontWeight: 500, color: 'var(--q-brand-text)' }}>
                        {`已勾选 ${selectedCount} 项督办任务`}
                    </span>
                    <div style={{ display: 'inline-flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                        {onOpenBatchDrawer ? (
                            <>
                                <Button
                                    variant="primary"
                                    size="sm"
                                    icon="send"
                                    onClick={() => onOpenBatchDrawer('dispatch')}
                                    data-testid="sup-ledger-batch-dispatch"
                                >
                                    {`发起填报（${selectedCount}）`}
                                </Button>
                                <Button
                                    variant="secondary"
                                    size="sm"
                                    icon="download"
                                    onClick={() => onOpenBatchDrawer('sync')}
                                    data-testid="sup-ledger-batch-export"
                                >
                                    {`导出 / 修订（${selectedCount}）`}
                                </Button>
                            </>
                        ) : null}
                        <Button
                            variant="danger"
                            size="sm"
                            icon="trash"
                            onClick={onBatchDelete}
                            data-testid="sup-ledger-batch-delete"
                        >
                            {`删除（${selectedCount}）`}
                        </Button>
                        <Button
                            variant="ghost"
                            size="sm"
                            onClick={onClearSelection}
                            data-testid="sup-ledger-clear-sel"
                        >
                            取消已选
                        </Button>
                    </div>
                </div>
            ) : null}
        </div>
    );
}
