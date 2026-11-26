import React from 'react';
import { Button, Combobox, DropdownMenu, SearchInput } from '@dsh-web/ui';
import { STAGE_FILTER_OPTIONS } from '../../lib/status.js';

export function LedgerToolbar({
    kw,
    onKwChange,
    deptId,
    onDeptChange,
    stage,
    onStageChange,
    quickFilter,
    onQuickFilterChange,
    counts,
    deptOptions,
    isInspector,
    filteredCount,
    onOpenImport,
    onExport,
    onReset,
}) {
    const hasFilter = Boolean(kw || deptId || stage || quickFilter);

    const countPills = [
        { key: 'active', label: '在办', count: counts.active, tone: undefined },
        { key: 'overdue', label: '主办超期', count: counts.overdue, tone: 'danger' },
        { key: 'coop_lag', label: '配合滞后', count: counts.coopLag, tone: 'warn' },
        { key: 'due_soon', label: '临期', count: counts.dueSoon, tone: undefined },
        { key: 'mine', label: '待我处理', count: counts.mine, tone: undefined },
    ];

    const moreItems = isInspector
        ? [
              {
                  key: 'import',
                  icon: 'upload',
                  label: '导入纪要或台账',
                  onClick: onOpenImport,
              },
              {
                  key: 'export',
                  icon: 'download',
                  label: `导出当前筛选（${filteredCount} 条）`,
                  onClick: onExport,
              },
          ]
        : [];

    return (
        <div className="sup-toolbar" data-testid="sup-ledger-toolbar">
            <div className="sup-toolbar__filters">
                <SearchInput
                    value={kw}
                    onChange={onKwChange}
                    placeholder="搜索事项、编号或分类…"
                    style={{ width: 240 }}
                    data-testid="sup-ledger-search"
                />
                <Combobox
                    inline
                    allowClear
                    searchable
                    value={deptId}
                    onChange={onDeptChange}
                    options={deptOptions}
                    placeholder="承办部门"
                    testId="sup-ledger-dept"
                />
                <Combobox
                    inline
                    allowClear
                    value={stage}
                    onChange={onStageChange}
                    options={STAGE_FILTER_OPTIONS.filter((o) => o.value !== '')}
                    placeholder="流转阶段"
                    testId="sup-ledger-stage"
                />
                <div className="q-count-filters" role="group" aria-label="快捷筛选">
                    {countPills.map((p) => {
                        const pressed = quickFilter === p.key;
                        return (
                            <button
                                key={p.key}
                                type="button"
                                className="q-count-filter"
                                aria-pressed={pressed ? 'true' : 'false'}
                                data-tone={p.tone}
                                data-testid={`sup-filter-${p.key}`}
                                onClick={() => onQuickFilterChange(pressed ? '' : p.key)}
                            >
                                <span>{p.label}</span>
                                <span className="q-count-filter__num">{p.count}</span>
                            </button>
                        );
                    })}
                </div>
                {hasFilter ? (
                    <Button variant="ghost" size="sm" onClick={onReset}>
                        重置筛选
                    </Button>
                ) : null}
            </div>
            {moreItems.length > 0 ? (
                <DropdownMenu
                    align="right"
                    testId="sup-ledger-more"
                    trigger={
                        <Button variant="secondary" size="md" icon="more">
                            导入与导出
                        </Button>
                    }
                    items={moreItems}
                />
            ) : null}
        </div>
    );
}
