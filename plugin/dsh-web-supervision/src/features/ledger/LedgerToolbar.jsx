// 全景台账瘦身分层工具栏（左侧筛选 · 右侧 3 组清晰闭环动作：常驻发起填报 / 线下修订打分 / 统一导出台账）
import React from 'react';
import { Button, Combobox, SearchInput } from '@dsh-web/ui';
import { ExportLedgerMenu } from '../../shared/ExportLedgerMenu.jsx';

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
    onExport,
    onExportBriefing,
    onReset,
}) {
    const hasFilter = Boolean(kw || (catFilter && catFilter !== 'all') || deptId);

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
                    {hasFilter ? (
                        <Button variant="ghost" size="sm" onClick={onReset}>
                            重置筛选
                        </Button>
                    ) : null}
                </div>

                <div className="sup-toolbar__actions">
                    {canBatchDelete && onBatchDispatchReport ? (
                        <Button
                            variant={selectedCount > 0 ? 'primary' : 'secondary'}
                            size="sm"
                            icon="send"
                            disabled={selectedCount === 0}
                            busy={batchDispatching}
                            title={
                                selectedCount > 0
                                    ? `向已勾选的 ${selectedCount} 项在办任务发起本期填报待办`
                                    : '请先在下方列表左侧勾选需要发起填报的任务（如年度目标任务）'
                            }
                            onClick={onBatchDispatchReport}
                            data-testid="sup-ledger-batch-dispatch"
                        >
                            {selectedCount > 0 ? `发起填报（${selectedCount}）` : '发起填报'}
                        </Button>
                    ) : null}

                    {onOpenRevisionDrawer ? (
                        <Button
                            variant="secondary"
                            size="sm"
                            icon="upload"
                            onClick={onOpenRevisionDrawer}
                            data-testid="sup-ledger-revision-btn"
                        >
                            线下修订 / 打分
                        </Button>
                    ) : null}

                    <ExportLedgerMenu
                        selectedCount={selectedCount}
                        filteredCount={filteredCount}
                        highlightWindow={highlightWindow}
                        onHighlightWindowChange={onHighlightWindowChange}
                        highlightSinceDate={highlightSinceDate}
                        onHighlightSinceDateChange={onHighlightSinceDateChange}
                        onExportStandard={onExport}
                        onExportBriefing={onExportBriefing}
                        testId="sup-ledger-export-menu"
                    />
                </div>
            </div>

            {canBatchDelete && selectedCount > 0 ? (
                <div className="sup-toolbar-sel-bar" data-testid="sup-ledger-selection-bar">
                    <span style={{ fontSize: 'var(--q-fs-body-sm)', fontWeight: 500, color: 'var(--q-brand-text)' }}>
                        {`已勾选 ${selectedCount} 项督办任务`}
                    </span>
                    <div style={{ display: 'inline-flex', alignItems: 'center', gap: 8 }}>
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
