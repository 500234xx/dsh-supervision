// 全景台账精简工具栏（搜索、类别、部门筛选、多选批量删除与导出 Excel）
import React from 'react';
import { Button, Combobox, SearchInput } from '@dsh-web/ui';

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
    onBatchDelete,
    onExport,
    onReset,
}) {
    const hasFilter = Boolean(kw || (catFilter && catFilter !== 'all') || deptId);

    return (
        <div className="sup-toolbar" data-testid="sup-ledger-toolbar">
            <div className="sup-toolbar__filters">
                <SearchInput
                    value={kw}
                    onChange={onKwChange}
                    placeholder="搜索事项、DB-YYYY-NNN 编号或分类…"
                    style={{ width: 260 }}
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

            <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                {canBatchDelete && selectedCount > 0 ? (
                    <>
                        <Button
                            variant="ghost"
                            size="sm"
                            onClick={onClearSelection}
                            data-testid="sup-ledger-clear-sel"
                        >
                            {`取消已选（${selectedCount}）`}
                        </Button>
                        <Button
                            variant="danger-solid"
                            size="sm"
                            icon="trash"
                            onClick={onBatchDelete}
                            data-testid="sup-ledger-batch-delete"
                        >
                            {`批量删除（${selectedCount}）`}
                        </Button>
                    </>
                ) : null}
                <Button
                    variant="secondary"
                    size="sm"
                    icon="download"
                    onClick={onExport}
                    data-testid="sup-ledger-export"
                >
                    {`导出 Excel（${filteredCount}）`}
                </Button>
            </div>
        </div>
    );
}
