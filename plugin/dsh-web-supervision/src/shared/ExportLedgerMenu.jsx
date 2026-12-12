// 督办专责与部门工作台共享「导出台账 ▾」统一菜单（支持按勾选任务或当前筛选一键导出标准 Excel / 上会通报标绿台账）
import React, { useEffect, useRef, useState } from 'react';
import { Button, Combobox, HelpTip } from '@dsh-web/ui';
import { DateInputCn } from './ChineseDateInputs.jsx';

const BRIEFING_WINDOW_OPTIONS = [
    { value: '7d', label: '近 7 天更新标绿（推荐例会）' },
    { value: 'week', label: '自然本周更新标绿' },
    { value: 'since_date', label: '指定日期以来标绿' },
];

export function buildLedgerExportQueryParams({
    forBriefing = false,
    companyViewMode = 'mine',
    catFilter = 'all',
    deptId = '',
    selectedIds = null,
    filteredRows = null,
    hasActiveFilter = false,
    highlightWindow = '7d',
    highlightSinceDate = '',
    toast = null,
} = {}) {
    const params = new URLSearchParams();
    if (companyViewMode === 'company') {
        params.set('scope', 'company');
    }
    if (catFilter && catFilter !== 'all') {
        params.set('category_id', String(catFilter));
    }
    if (deptId) {
        params.set('dept_id', String(deptId));
    }
    const selArr = selectedIds ? [...selectedIds] : [];
    if (selArr.length > 0) {
        params.set('ids', selArr.join(','));
    } else if (hasActiveFilter && Array.isArray(filteredRows)) {
        params.set('ids', filteredRows.length > 0 ? filteredRows.map((r) => r.id).join(',') : 'none');
    }
    if (forBriefing) {
        const hw = highlightWindow || '7d';
        params.set('highlight_window', hw);
        if (hw === 'since_date') {
            if (!highlightSinceDate) {
                toast?.('请先选择上会通报标绿起始日期', 'danger');
                return null;
            }
            params.set('since_date', highlightSinceDate);
        }
    }
    const qs = params.toString();
    return qs ? `?${qs}` : '';
}

export function ExportLedgerMenu({
    selectedCount = 0,
    filteredCount = 0,
    highlightWindow = '7d',
    onHighlightWindowChange,
    highlightSinceDate = '',
    onHighlightSinceDateChange,
    onExportStandard,
    onExportBriefing,
    testId = 'sup-export-ledger-menu',
}) {
    const [open, setOpen] = useState(false);
    const wrapRef = useRef(null);

    useEffect(() => {
        if (!open) return undefined;
        const onDocClick = (ev) => {
            const target = ev.target;
            if (wrapRef.current && wrapRef.current.contains(target)) {
                return;
            }
            if (target?.closest?.('.q-pop, .q-helptip__pop, #q-portal-host')) {
                return;
            }
            setOpen(false);
        };
        const onKey = (ev) => {
            if (ev.key === 'Escape') setOpen(false);
        };
        document.addEventListener('mousedown', onDocClick);
        document.addEventListener('keydown', onKey);
        return () => {
            document.removeEventListener('mousedown', onDocClick);
            document.removeEventListener('keydown', onKey);
        };
    }, [open]);

    const targetCount = selectedCount > 0 ? selectedCount : filteredCount;
    const scopeSummary =
        selectedCount > 0
            ? `导出范围：已勾选 ${selectedCount} 项任务`
            : `导出范围：当前筛选共 ${filteredCount} 项任务`;
    const btnLabel =
        selectedCount > 0
            ? `导出台账（已选 ${selectedCount}）`
            : `导出台账（${filteredCount}）`;

    return (
        <div className="sup-export-menu" ref={wrapRef} data-testid={testId}>
            <Button
                variant="secondary"
                size="sm"
                icon="download"
                onClick={() => setOpen((v) => !v)}
                aria-expanded={open}
                aria-haspopup="menu"
                data-testid={`${testId}-trigger`}
            >
                {`${btnLabel} ▾`}
            </Button>

            {open ? (
                <div className="sup-export-menu__pop" role="menu" data-testid={`${testId}-popover`}>
                    <div className="sup-export-menu__scope">
                        <span>{scopeSummary}</span>
                        {selectedCount === 0 ? (
                            <span className="q-subtle">勾选任务行可精准导出指定项</span>
                        ) : null}
                    </div>

                    <div className="sup-export-menu__block">
                        <div className="sup-export-menu__title">标准 Excel 台账</div>
                        <div className="q-subtle">
                            含任务编号、进度、完成标准与部门归口，适合留存归档、线下汇报与修订回导。
                        </div>
                        <Button
                            size="sm"
                            variant="primary"
                            icon="download"
                            disabled={targetCount === 0}
                            onClick={() => {
                                setOpen(false);
                                onExportStandard?.();
                            }}
                            data-testid="sup-ledger-export"
                        >
                            {`导出标准 Excel（${targetCount}）`}
                        </Button>
                    </div>

                    <div className="sup-export-menu__divider" />

                    <div className="sup-export-menu__block">
                        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 6 }}>
                            <span className="sup-export-menu__title">上会通报台账（近期更新标绿）</span>
                            <HelpTip
                                label="标绿时间窗说明"
                                text="按例会周期精准标亮近期新填报进展（默认近 7 天，避免周一早例会漏标上周进展）。"
                            />
                        </div>
                        {onHighlightWindowChange ? (
                            <Combobox
                                value={highlightWindow || '7d'}
                                onChange={(v) => onHighlightWindowChange(v || '7d')}
                                options={BRIEFING_WINDOW_OPTIONS}
                                testId="sup-briefing-window-select"
                            />
                        ) : null}
                        {highlightWindow === 'since_date' && onHighlightSinceDateChange ? (
                            <DateInputCn
                                size="sm"
                                value={highlightSinceDate}
                                onChange={(v) => onHighlightSinceDateChange(v || '')}
                                allowClear
                                placeholder="选择标绿起日"
                                testId="sup-briefing-since-date"
                            />
                        ) : null}
                        <Button
                            size="sm"
                            variant="secondary"
                            icon="download"
                            disabled={targetCount === 0}
                            onClick={() => {
                                if (highlightWindow !== 'since_date' || highlightSinceDate) {
                                    setOpen(false);
                                }
                                onExportBriefing?.();
                            }}
                            data-testid="sup-export-briefing-btn"
                        >
                            {`导出上会通报台账（${targetCount}）`}
                        </Button>
                    </div>
                </div>
            ) : null}
        </div>
    );
}
