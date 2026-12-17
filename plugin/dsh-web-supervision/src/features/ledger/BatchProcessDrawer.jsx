// 全景台账统一「批量处理」抽屉（内置灵活筛选与勾选：导出与修订回导 / 批量发起填报 / 全量操作记录与一键撤回）
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
    Button,
    CheckControl,
    Combobox,
    Drawer,
    EmptyState,
    FileDropzone,
    InlineNotice,
    SearchInput,
    Segmented,
    StatusDot,
    TableSkeleton,
    Tag,
    fmtTime,
    useConfirm,
    useToast,
} from '@dsh-web/ui';
import { buildSupDownloadUrl, supApi } from '../../app/api.js';
import { displayCode, taskMatchesDept, uName } from '../../lib/helpers.js';
import { isTaskEffectivelyDone, isTaskRespOverdue, resolveFlowStage } from '../../lib/status.js';
import {
    buildUnifiedExportQueryParams,
    matchesArchiveWindow,
} from '../../shared/FinishDateRangeFilter.jsx';
import { Pagination, usePagination } from '../../shared/Pagination.jsx';

const REV_TYPE_META = {
    excel_sync: { label: '修订回导', tone: 'brand' },
    batch_dispatch: { label: '批量发起填报', tone: 'warn' },
    batch_delete: { label: '批量删除', tone: 'warn' },
};

const ARCHIVE_SCOPE_OPTIONS = [
    { value: 'unarchived', label: '未归档' },
    { value: 'archived', label: '已归档' },
    { value: 'all', label: '全部状态' },
];

function formatRevisionSummary(rev) {
    const type = rev?.revision_type || 'excel_sync';
    const sm = rev?.summary || {};
    if (type === 'batch_dispatch') {
        const tasksCnt = sm.dispatched_tasks ?? rev.dispatched_tasks ?? 0;
        const brCnt = sm.dispatched_branches ?? rev.dispatched_branches ?? 0;
        const skipCnt = sm.skipped_branches ?? 0;
        return `涉及 ${tasksCnt} 项任务 · 发起 ${brCnt} 条支线${skipCnt > 0 ? `（跳过 ${skipCnt} 条在途）` : ''}`;
    }
    if (type === 'batch_delete') {
        return `软删除 ${sm.deleted ?? rev.deleted_count ?? 0} 项任务`;
    }
    const parts = [
        `新增 ${sm.added ?? rev.added_count ?? 0}`,
        `修改 ${sm.modified ?? rev.modified_count ?? 0}`,
        `软删 ${sm.deleted ?? rev.deleted_count ?? 0}`,
    ];
    const arch = sm.archived ?? rev.archived_count ?? 0;
    if (arch > 0) parts.push(`归档 ${arch}`);
    return parts.join(' · ');
}

export function BatchProcessDrawer({
    open,
    initialTab = 'sync', // 'sync' | 'dispatch' | 'history'
    cats = [],
    depts = [],
    deptNames = {},
    defaultCatId = '',
    deptId = '',
    kw = '',
    statusTab = 'all',
    archiveStatus = 'unarchived',
    finishFrom = '',
    finishTo = '',
    companyViewMode = 'mine',
    selectedIds = null,
    allTasks = [],
    onClearSelection,
    onClose,
    onApplied,
}) {
    const toast = useToast();
    const confirm = useConfirm();

    const prevOpenRef = useRef(false);
    const [tab, setTab] = useState(initialTab);
    const [scopeCatId, setScopeCatId] = useState(String(defaultCatId || ''));
    const [scopeDeptId, setScopeDeptId] = useState(String(deptId || ''));
    const [scopeKw, setScopeKw] = useState(String(kw || ''));
    const [scopeArchive, setScopeArchive] = useState(archiveStatus || 'unarchived');
    const [scopeStatusTab, setScopeStatusTab] = useState(statusTab || 'all');
    const [scopeFinishFrom, setScopeFinishFrom] = useState(finishFrom || '');
    const [scopeFinishTo, setScopeFinishTo] = useState(finishTo || '');
    const [pickedIds, setPickedIds] = useState(() => new Set());

    const [previewBusy, setPreviewBusy] = useState(false);
    const [applyBusy, setApplyBusy] = useState(false);
    const [dispatchBusy, setDispatchBusy] = useState(false);
    const [preview, setPreview] = useState(null);
    const [excludedDeleteCodes, setExcludedDeleteCodes] = useState(() => new Set());
    const [previewErr, setPreviewErr] = useState('');

    const [revLoading, setRevLoading] = useState(false);
    const [revisions, setRevisions] = useState([]);
    const [rollbackBusyId, setRollbackBusyId] = useState(null);
    const revPag = usePagination(revisions, {
        defaultPageSize: 10,
        pageSizeOptions: [10, 20, 50],
    });

    const catOptions = useMemo(
        () => (cats || []).filter((c) => c.enabled !== false).map((c) => ({ value: String(c.id), label: c.name })),
        [cats],
    );

    const deptOptions = useMemo(
        () => (depts || []).filter((d) => d.enabled !== false).map((d) => ({ value: String(d.id), label: d.name })),
        [depts],
    );

    // 导出/修订候选池：支持抽屉内自由筛选（类别/部门/关键词/归档状态），可一键重置全部条件
    const scopedRows = useMemo(() => {
        const q = String(scopeKw || '').trim().toLowerCase();
        return (allTasks || []).filter((t) => {
            if (scopeCatId && String(t.category_id) !== String(scopeCatId)) return false;
            if (scopeDeptId && !taskMatchesDept(t, scopeDeptId)) return false;
            if (q) {
                const hay = `${t.display_code || ''} ${t.code || ''} ${t.title || ''} ${t.category_name || ''} ${t.l1_name || ''} ${t.l2_name || ''} ${t.l3_name || ''}`.toLowerCase();
                if (!hay.includes(q)) return false;
            }
            if (!matchesArchiveWindow(t, { archiveStatus: scopeArchive, finishFrom: scopeFinishFrom, finishTo: scopeFinishTo })) return false;
            const fs = resolveFlowStage(t);
            if (scopeStatusTab === 'confirm_change') return fs === 'confirm_change';
            if (scopeStatusTab === 'active') return fs === 'active';
            if (scopeStatusTab === 'archived') return fs === 'archived';
            if (scopeStatusTab === 'overdue') {
                return !isTaskEffectivelyDone(t) && (isTaskRespOverdue(t) || t.status === '延期' || t.status === '滞后');
            }
            return true;
        });
    }, [allTasks, scopeCatId, scopeDeptId, scopeKw, scopeArchive, scopeFinishFrom, scopeFinishTo, scopeStatusTab]);

    // 批量发起填报候选池：始终面向全量「常态推进」任务按抽屉内类别/部门/关键词灵活筛选，不被主台账已归档等页签锁死
    const activeDispatchCandidates = useMemo(() => {
        const q = String(scopeKw || '').trim().toLowerCase();
        return (allTasks || []).filter((t) => {
            if (t.stage !== 'active') return false;
            if (scopeCatId && String(t.category_id) !== String(scopeCatId)) return false;
            if (scopeDeptId && !taskMatchesDept(t, scopeDeptId)) return false;
            if (q) {
                const hay = `${t.display_code || ''} ${t.code || ''} ${t.title || ''} ${t.category_name || ''} ${t.l1_name || ''} ${t.l2_name || ''} ${t.l3_name || ''}`.toLowerCase();
                if (!hay.includes(q)) return false;
            }
            return true;
        });
    }, [allTasks, scopeCatId, scopeDeptId, scopeKw]);

    const visiblePool = tab === 'dispatch' ? activeDispatchCandidates : scopedRows;
    const poolPag = usePagination(visiblePool, {
        defaultPageSize: 8,
        pageSizeOptions: [8, 20, 50],
        resetKey: `${tab}|${scopeCatId}|${scopeDeptId}|${scopeKw}|${scopeArchive}|${scopeStatusTab}`,
    });

    const validTaskIdSet = useMemo(() => new Set((allTasks || []).map((t) => t.id)), [allTasks]);
    const effectivePickedIds = useMemo(() => {
        const next = new Set();
        for (const id of pickedIds) {
            if (validTaskIdSet.has(id)) next.add(id);
        }
        return next;
    }, [pickedIds, validTaskIdSet]);

    const pickedCount = effectivePickedIds.size;

    const visibleIds = useMemo(() => visiblePool.map((t) => t.id), [visiblePool]);
    const allVisibleChecked = visibleIds.length > 0 && visibleIds.every((id) => effectivePickedIds.has(id));
    const someVisibleChecked = visibleIds.some((id) => effectivePickedIds.has(id));

    const toggleOneTask = (id, checked) => {
        setPickedIds((prev) => {
            const next = new Set(prev);
            if (checked) next.add(id);
            else next.delete(id);
            return next;
        });
    };

    const toggleAllVisible = (checked) => {
        setPickedIds((prev) => {
            const next = new Set(prev);
            for (const id of visibleIds) {
                if (checked) next.add(id);
                else next.delete(id);
            }
            return next;
        });
    };

    const isPartialScope = Boolean(
        pickedCount > 0 ||
            scopeDeptId ||
            scopeKw ||
            scopeFinishFrom ||
            scopeFinishTo ||
            (scopeStatusTab && scopeStatusTab !== 'all' && scopeStatusTab !== 'archived'),
    );

    const dispatchTargetTasks = useMemo(() => {
        if (pickedCount > 0) {
            return (allTasks || []).filter((t) => effectivePickedIds.has(t.id) && t.stage === 'active');
        }
        return activeDispatchCandidates;
    }, [pickedCount, effectivePickedIds, allTasks, activeDispatchCandidates]);

    const loadRevisions = useCallback(async () => {
        setRevLoading(true);
        try {
            const res = await supApi('/ledger/revisions');
            setRevisions(Array.isArray(res?.revisions) ? res.revisions : []);
        } catch (err) {
            toast?.(err.message || '加载操作记录失败', 'danger');
        } finally {
            setRevLoading(false);
        }
    }, [toast]);

    // 仅在抽屉由关闭切为打开时同步主台账初始上下文，避免操作后 reload/clearSelection 导致强行回弹页签
    useEffect(() => {
        const wasOpen = prevOpenRef.current;
        prevOpenRef.current = Boolean(open);
        if (open && !wasOpen) {
            setTab(initialTab || 'sync');
            setScopeCatId(String(defaultCatId || ''));
            setScopeDeptId(String(deptId || ''));
            setScopeKw(String(kw || ''));
            setScopeArchive(archiveStatus || 'unarchived');
            setScopeStatusTab(statusTab || 'all');
            setScopeFinishFrom(finishFrom || '');
            setScopeFinishTo(finishTo || '');
            setPickedIds(new Set(selectedIds ? [...selectedIds] : []));
            setPreview(null);
            setPreviewErr('');
            setExcludedDeleteCodes(new Set());
            loadRevisions();
        }
    }, [open, initialTab, defaultCatId, deptId, kw, archiveStatus, statusTab, finishFrom, finishTo, selectedIds, loadRevisions]);

    const handleResetDrawerFilters = () => {
        setScopeCatId('');
        setScopeDeptId('');
        setScopeKw('');
        setScopeArchive('unarchived');
        setScopeStatusTab('all');
        setScopeFinishFrom('');
        setScopeFinishTo('');
    };

    const handleExportFullLedger = () => {
        const qs = buildUnifiedExportQueryParams({
            companyViewMode,
            catFilter: pickedCount > 0 ? 'all' : scopeCatId || 'all',
            deptId: pickedCount > 0 ? '' : scopeDeptId,
            archiveStatus: pickedCount > 0 ? 'all' : scopeArchive,
            selectedIds: pickedCount > 0 ? effectivePickedIds : null,
            filteredRows: scopedRows,
            hasActiveFilter: isPartialScope,
        });
        window.open(buildSupDownloadUrl(`/export/tasks${qs}`), '_blank', 'noopener');
    };

    const handleUploadPreview = async (files) => {
        const f = files?.[0];
        if (!f) return;
        setPreviewBusy(true);
        setPreviewErr('');
        setPreview(null);
        setExcludedDeleteCodes(new Set());
        try {
            const fd = new FormData();
            fd.append('file', f);
            if (scopeCatId) fd.append('category_id', scopeCatId);
            fd.append('archive_status', pickedCount > 0 ? 'all' : scopeArchive);
            if (isPartialScope) fd.append('partial_mode', '1');
            const res = await supApi('/ledger/import-revision/preview', { method: 'POST', body: fd });
            setPreview(res);
            toast?.(
                `对照解析完成：新增 ${res.summary?.added || 0}、修改 ${res.summary?.modified || 0}、候选软删 ${res.summary?.deleted || 0}`,
            );
        } catch (err) {
            const msg = err.message || '解析修订台账失败';
            setPreviewErr(msg);
            toast?.(msg, 'danger');
        } finally {
            setPreviewBusy(false);
        }
    };

    const toggleKeepDeleteCode = (code, willDelete) => {
        setExcludedDeleteCodes((prev) => {
            const next = new Set(prev);
            if (willDelete) next.delete(code);
            else next.add(code);
            return next;
        });
    };

    const effectiveDeleteCount = useMemo(() => {
        if (!preview?.deleted) return 0;
        return preview.deleted.filter((d) => !excludedDeleteCodes.has(d.code)).length;
    }, [preview, excludedDeleteCodes]);

    const totalChangesToApply =
        (preview?.added?.length || 0) + (preview?.modified?.length || 0) + effectiveDeleteCount;

    const handleApplyRevision = async () => {
        if (!preview?.preview_payload || totalChangesToApply === 0) return;
        setApplyBusy(true);
        try {
            const res = await supApi('/ledger/import-revision/apply', {
                method: 'POST',
                body: {
                    preview_payload: preview.preview_payload,
                    category_id: scopeCatId || preview.scope_category_id || undefined,
                    apply_deletes: true,
                    exclude_delete_codes: [...excludedDeleteCodes],
                },
            });
            const sm = res?.summary || {};
            toast?.(
                `修订已生效（新增 ${sm.added ?? res.added_count ?? 0}、修改 ${sm.modified ?? res.modified_count ?? 0}、软删 ${sm.deleted ?? res.deleted_count ?? 0}），支持随时一键撤回`,
            );
            setPreview(null);
            await Promise.all([loadRevisions(), onApplied?.()]);
            setTab('history');
        } catch (err) {
            toast?.(err.message || '应用修订失败', 'danger');
        } finally {
            setApplyBusy(false);
        }
    };

    const handleBatchDispatch = async () => {
        const ids = dispatchTargetTasks.map((t) => t.id);
        if (!ids.length) {
            toast?.('当前没有可发起填报的常态推进任务', 'warn');
            return;
        }
        setDispatchBusy(true);
        try {
            const res = await supApi('/tasks/batch-dispatch-report', {
                method: 'POST',
                body: { task_ids: ids },
            });
            const pushed = Number(res?.dispatched_branches ?? 0);
            const skipped = Number(res?.skipped_branches ?? 0);
            toast?.(
                pushed > 0
                    ? `已向 ${pushed} 条在办主办支线发起填报待办${skipped > 0 ? `（${skipped} 条已有在途填报已跳过）` : ''}，可在「操作记录与撤回」一键撤回`
                    : '目标任务当前暂无可新发起的主办支线（可能已有在途填报）',
            );
            setPickedIds(new Set());
            onClearSelection?.();
            await Promise.all([loadRevisions(), onApplied?.()]);
            if (pushed > 0) setTab('history');
        } catch (err) {
            toast?.(err.message || '批量发起填报失败', 'danger');
        } finally {
            setDispatchBusy(false);
        }
    };

    const handleRollback = async (rev) => {
        if (!rev?.id) return;
        const type = rev.revision_type || 'excel_sync';
        const bodyText =
            type === 'batch_dispatch'
                ? '撤回将作废本次批量发起中所有尚未提交的待填报单；若有部门已提前提交进展，将予以保留并提示数量。'
                : type === 'batch_delete'
                  ? '撤回将无损恢复本次批量删除的全部任务与支线记录。'
                  : '撤回将无损恢复本次修订修改或软删除的全部任务字段与支线，并将本次新增行标记软删除。';
        if (confirm) {
            const ok = await confirm({
                title: `确认一键撤回「${rev.filename || `批次 #${rev.id}`}」？`,
                body: bodyText,
                confirmText: '确认一键撤回',
                cancelText: '取消',
                tone: 'danger',
            });
            if (!ok) return;
        }
        setRollbackBusyId(rev.id);
        try {
            const res = await supApi(`/ledger/revisions/${rev.id}/rollback`, { method: 'POST', body: {} });
            if (type === 'batch_dispatch') {
                const v = Number(res?.voided_reports ?? 0);
                const s = Number(res?.skipped_submitted ?? 0);
                toast?.(
                    `已撤回 ${v} 条未提交填报单${s > 0 ? `（保留 ${s} 条已提前提交记录）` : ''}`,
                );
            } else {
                toast?.('已完成一键无损撤回');
            }
            await Promise.all([loadRevisions(), onApplied?.()]);
        } catch (err) {
            toast?.(err.message || '撤回失败', 'danger');
        } finally {
            setRollbackBusyId(null);
        }
    };

    const exportCount = pickedCount > 0 ? pickedCount : scopedRows.length;
    const effectiveTabPickedCount = tab === 'dispatch' ? dispatchTargetTasks.length : pickedCount;
    const hasDrawerFilter = Boolean(
        scopeCatId ||
            scopeDeptId ||
            scopeKw ||
            (tab === 'sync' && (scopeArchive !== 'unarchived' || scopeStatusTab !== 'all' || scopeFinishFrom || scopeFinishTo)),
    );

    const renderFilterAndPicker = (modeLabel) => (
        <div className="sup-batch-picker-box" data-testid={`sup-batch-picker-${tab}`}>
            <div className="sup-toolbar" style={{ gap: 8 }}>
                <div className="sup-toolbar__filters" style={{ gap: 8 }}>
                    <SearchInput
                        value={scopeKw}
                        onChange={setScopeKw}
                        placeholder="搜索任务内容、编号或分类…"
                        className="sup-search"
                        data-testid="sup-batch-search"
                    />
                    <Combobox
                        inline
                        allowClear
                        value={scopeCatId}
                        onChange={(v) => setScopeCatId(v || '')}
                        options={catOptions}
                        placeholder="全部任务类别"
                        testId={tab === 'dispatch' ? 'sup-dispatch-cat-select' : 'sup-rev-cat-select'}
                    />
                    <Combobox
                        inline
                        allowClear
                        searchable
                        value={scopeDeptId}
                        onChange={(v) => setScopeDeptId(v || '')}
                        options={deptOptions}
                        placeholder="全部主办部门"
                        testId="sup-batch-dept-select"
                    />
                    {tab === 'sync' ? (
                        <Combobox
                            inline
                            value={scopeArchive}
                            onChange={(v) => {
                                setScopeArchive(v || 'unarchived');
                                setScopeStatusTab('all');
                            }}
                            options={ARCHIVE_SCOPE_OPTIONS}
                            placeholder="归档状态"
                            testId="sup-batch-archive-select"
                        />
                    ) : null}
                    {hasDrawerFilter ? (
                        <Button size="sm" variant="ghost" onClick={handleResetDrawerFilters}>
                            重置筛选
                        </Button>
                    ) : null}
                </div>
            </div>

            <div className="sup-batch-picker-bar">
                <div style={{ display: 'inline-flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
                    <CheckControl
                        checked={allVisibleChecked}
                        indeterminate={someVisibleChecked && !allVisibleChecked}
                        disabled={visiblePool.length === 0}
                        onChange={toggleAllVisible}
                        testId="sup-batch-select-all"
                    >
                        {`全选当前筛选（${visiblePool.length} 项）`}
                    </CheckControl>
                    {pickedCount > 0 ? (
                        <>
                            <Tag tone="brand">
                                {tab === 'dispatch'
                                    ? `已勾选 ${effectiveTabPickedCount} 项在办`
                                    : `已勾选 ${pickedCount} 项`}
                            </Tag>
                            <Button
                                size="sm"
                                variant="ghost"
                                onClick={() => setPickedIds(new Set())}
                                data-testid="sup-batch-clear-picked"
                            >
                                清空勾选
                            </Button>
                        </>
                    ) : (
                        <span className="q-subtle">{`未单独勾选时，默认按当前筛选全部 ${visiblePool.length} 项${modeLabel}`}</span>
                    )}
                </div>
            </div>

            {visiblePool.length === 0 ? (
                <EmptyState
                    icon="inbox"
                    title={tab === 'dispatch' ? '暂无可发起填报的常态推进任务' : '当前筛选下暂无任务'}
                    desc="可调整上方任务类别、部门或关键词筛选条件。"
                />
            ) : (
                <>
                    <div className="sup-batch-picker-list" data-testid="sup-batch-task-list">
                        {poolPag.pageItems.map((t) => {
                            const checked = effectivePickedIds.has(t.id);
                            const respLabel = (t.dept_ids || [])
                                .map((did) => deptNames?.[did] || '')
                                .filter(Boolean)
                                .join('、');
                            return (
                                <div
                                    key={t.id}
                                    className="sup-batch-picker-row"
                                    data-selected={checked ? 'true' : undefined}
                                    onClick={() => toggleOneTask(t.id, !checked)}
                                >
                                    <div onClick={(e) => e.stopPropagation()}>
                                        <CheckControl
                                            checked={checked}
                                            onChange={(val) => toggleOneTask(t.id, val)}
                                            label={`勾选任务 ${displayCode(t)}`}
                                            testId={`sup-batch-task-chk-${t.id}`}
                                        />
                                    </div>
                                    <div style={{ minWidth: 0, flex: 1 }}>
                                        <div className="q-cell-title">{t.title}</div>
                                        <div className="q-cell-meta" style={{ flexWrap: 'wrap' }}>
                                            <span className="sup-meta-seg q-mono">{displayCode(t)}</span>
                                            {t.category_name ? <span className="sup-meta-seg">{t.category_name}</span> : null}
                                            {respLabel ? <span className="sup-meta-seg">{respLabel}</span> : null}
                                            {t.deadline ? <span className="sup-meta-seg q-mono">{`时限 ${t.deadline}`}</span> : null}
                                        </div>
                                    </div>
                                </div>
                            );
                        })}
                    </div>
                    <Pagination
                        total={poolPag.total}
                        page={poolPag.page}
                        pageSize={poolPag.pageSize}
                        pageSizeOptions={poolPag.pageSizeOptions}
                        onPageChange={poolPag.setPage}
                        onPageSizeChange={poolPag.setPageSize}
                        testId="sup-batch-picker-pagination"
                    />
                </>
            )}
        </div>
    );

    return (
        <Drawer
            open={open}
            size="l"
            title="批量处理"
            onClose={onClose}
            testId="sup-batch-process-drawer"
            holdBar={
                <Segmented
                    items={[
                        { value: 'sync', label: '导出与修订回导', testId: 'sup-batch-tab-sync' },
                        { value: 'dispatch', label: '批量发起填报', testId: 'sup-batch-tab-dispatch' },
                        { value: 'history', label: `操作记录与撤回 (${revisions.length})`, testId: 'sup-batch-tab-history' },
                    ]}
                    value={tab}
                    onChange={setTab}
                    testId="sup-batch-tabs"
                />
            }
            footer={
                tab === 'sync' && preview ? (
                    <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', width: '100%', gap: 10 }}>
                        <span className="q-subtle">
                            {`将应用：新增 ${preview.added?.length || 0} 项 · 修改 ${preview.modified?.length || 0} 项 · 软删 ${effectiveDeleteCount} 项`}
                        </span>
                        <div style={{ display: 'flex', gap: 8 }}>
                            <Button variant="ghost" onClick={() => setPreview(null)} disabled={applyBusy}>
                                重新上传
                            </Button>
                            <Button
                                variant="primary"
                                busy={applyBusy}
                                disabled={totalChangesToApply === 0}
                                onClick={handleApplyRevision}
                                data-testid="sup-rev-apply-btn"
                            >
                                确认应用修订
                            </Button>
                        </div>
                    </div>
                ) : null
            }
        >
            {tab === 'sync' ? (
                <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
                    <div className="sup-section-card">
                        <div className="q-section-head">
                            <span className="q-section-title">第一步：筛选并勾选要导出的任务</span>
                            <Button
                                size="sm"
                                variant="primary"
                                icon="download"
                                disabled={exportCount === 0}
                                onClick={handleExportFullLedger}
                                data-testid="sup-batch-export-btn"
                            >
                                {pickedCount > 0
                                    ? `导出所选台账（${pickedCount}）`
                                    : `导出当前筛选台账（${exportCount}）`}
                            </Button>
                        </div>
                        <div className="q-subtle" style={{ marginBottom: 10 }}>
                            统一最全字段标准台账格式（周月会按时间排序，年度目标自动纵向合并任务名称/序号/分项指标，混合导出自动分 Sheet）；支持离线微调汇报，或修改、增删、打分后原样回导。
                        </div>
                        {renderFilterAndPicker('导出')}
                    </div>

                    <div className="sup-section-card">
                        <div className="q-section-head">
                            <span className="q-section-title">第二步：上传修订 / 新增 / 删减 / 终评打分表生成对照</span>
                        </div>
                        <FileDropzone
                            label={previewBusy ? '正在解析并比对台账差异…' : '拖拽或点击上传修改后的标准台账（.xlsx）'}
                            hint="按首列「任务编号」精准匹配，识别新增行、字段修改、候选软删及终评归档，应用前留存完整快照支持一键撤回"
                            accept=".xlsx,.xlsm"
                            disabled={previewBusy || applyBusy}
                            onFiles={handleUploadPreview}
                            testId="sup-rev-upload-dropzone"
                        />
                        {previewErr ? (
                            <InlineNotice tone="warn" title="台账解析未完成">
                                {previewErr}
                            </InlineNotice>
                        ) : null}
                    </div>

                    {preview ? (
                        <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }} data-testid="sup-rev-diff-result">
                            <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                                <Tag tone="brand">{`新增 ${preview.summary?.added || 0}`}</Tag>
                                <Tag tone="warn">{`修改 ${preview.summary?.modified || 0}`}</Tag>
                                <Tag>{`候选软删 ${effectiveDeleteCount}/${preview.summary?.deleted || 0}`}</Tag>
                                <Tag>{`无变更 ${preview.summary?.unchanged || 0}`}</Tag>
                            </div>

                            {(preview.warnings || []).length > 0 ? (
                                <InlineNotice tone="warn" title={`检测到 ${preview.warnings.length} 条核对提示`}>
                                    <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
                                        {preview.warnings.slice(0, 8).map((w, i) => (
                                            <div key={i}>{w}</div>
                                        ))}
                                    </div>
                                </InlineNotice>
                            ) : null}

                            {(preview.modified || []).length > 0 ? (
                                <div className="sup-section-card">
                                    <div className="q-section-title">{`字段修改对照（${preview.modified.length} 项）`}</div>
                                    <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
                                        {preview.modified.map((m) => (
                                            <div key={m.code} className="sup-branch-card">
                                                <div style={{ fontWeight: 600 }}>{`序号 ${m.seq} · ${m.title}`}</div>
                                                {(m.changes || []).map((ch, ci) => (
                                                    <div key={`${m.code}-${ch.field}-${ci}`} style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
                                                        <span className="q-subtle">{ch.label}</span>
                                                        <div className="sup-diff-grid">
                                                            <div className="sup-diff-old">{`修订前：${ch.before || '（空）'}`}</div>
                                                            <div className="sup-diff-new">{`修订后：${ch.after || '（空）'}`}</div>
                                                        </div>
                                                    </div>
                                                ))}
                                            </div>
                                        ))}
                                    </div>
                                </div>
                            ) : null}

                            {(preview.added || []).length > 0 ? (
                                <div className="sup-section-card">
                                    <div className="q-section-title">{`新增任务（${preview.added.length} 项）`}</div>
                                    <div className="sup-flat-list">
                                        {preview.added.map((a, idx) => (
                                            <div key={`add-${idx}`} className="sup-todo-row" style={{ cursor: 'default' }}>
                                                <div style={{ minWidth: 0, flex: 1 }}>
                                                    <div className="q-cell-title">{a.title}</div>
                                                    <div className="q-cell-meta">
                                                        {a.l1_name ? <span className="sup-meta-seg">{a.l1_name}</span> : null}
                                                        {(a.resp_dept_names || []).length > 0 ? (
                                                            <span className="sup-meta-seg">{`主办：${a.resp_dept_names.join('、')}`}</span>
                                                        ) : null}
                                                        {a.deadline ? <span className="sup-meta-seg q-mono">{`时限 ${a.deadline}`}</span> : null}
                                                    </div>
                                                </div>
                                                <Tag tone="brand">新增</Tag>
                                            </div>
                                        ))}
                                    </div>
                                </div>
                            ) : null}

                            {preview.partial_mode ? (
                                <InlineNotice tone="info" title="局部筛选导出模式 · 已跳过缺行软删检测">
                                    当前基于勾选/筛选子集对照回导，仅执行新增与修改，不会误删未导出的其他任务。
                                </InlineNotice>
                            ) : null}

                            {(preview.deleted || []).length > 0 ? (
                                <div className="sup-section-card">
                                    <div className="q-section-title">
                                        {`候选软删任务（取消勾选可保留，当前将软删 ${effectiveDeleteCount} 项）`}
                                    </div>
                                    <div className="sup-flat-list">
                                        {preview.deleted.map((d) => {
                                            const willDelete = !excludedDeleteCodes.has(d.code);
                                            return (
                                                <div key={d.code} className="sup-todo-row" style={{ cursor: 'default' }}>
                                                    <CheckControl
                                                        checked={willDelete}
                                                        onChange={(val) => toggleKeepDeleteCode(d.code, val)}
                                                        label={`软删除 ${d.title}`}
                                                    />
                                                    <div style={{ minWidth: 0, flex: 1 }}>
                                                        <div className="q-cell-title">{d.title}</div>
                                                        <div className="q-cell-meta">
                                                            {(d.resp_dept_names || []).length > 0 ? (
                                                                <span className="sup-meta-seg">{d.resp_dept_names.join('、')}</span>
                                                            ) : null}
                                                        </div>
                                                    </div>
                                                    <Tag tone={willDelete ? 'warn' : undefined}>
                                                        {willDelete ? '将软删' : '已保留'}
                                                    </Tag>
                                                </div>
                                            );
                                        })}
                                    </div>
                                </div>
                            ) : null}
                        </div>
                    ) : null}
                </div>
            ) : tab === 'dispatch' ? (
                <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
                    <div className="sup-section-card">
                        <div className="q-section-head">
                            <span className="q-section-title">批量发起填报待办</span>
                            <Button
                                size="sm"
                                variant="primary"
                                icon="send"
                                busy={dispatchBusy}
                                disabled={dispatchTargetTasks.length === 0}
                                onClick={handleBatchDispatch}
                                data-testid="sup-batch-dispatch-confirm"
                            >
                                {pickedCount > 0
                                    ? `向已选任务发起填报（${dispatchTargetTasks.length} 项）`
                                    : `确认发起填报（${dispatchTargetTasks.length} 项）`}
                            </Button>
                        </div>
                        <div className="q-subtle" style={{ marginBottom: 10 }}>
                            按任务类别、主办部门或关键词筛选并勾选处于「常态推进」的任务，即时向主办部门发起填报单；发起后立即进入执行人「待我处理」及部门/驾驶舱「已办 / 应办」，支持在操作记录中随时一键撤回。
                        </div>
                        {renderFilterAndPicker('发起填报')}
                    </div>
                </div>
            ) : revLoading ? (
                <TableSkeleton rows={4} />
            ) : revisions.length === 0 ? (
                <EmptyState
                    icon="history"
                    title="暂无批量操作记录"
                    desc="执行修订回导、批量发起填报或批量删除后，系统均会留存完整快照，可在此处随时一键撤回。"
                />
            ) : (
                <>
                    <div className="sup-mr-snap-list" data-testid="sup-rev-history-list">
                        {revPag.pageItems.map((rev) => {
                            const typeMeta = REV_TYPE_META[rev.revision_type] || REV_TYPE_META.excel_sync;
                            return (
                                <div key={rev.id} className="sup-mr-snap-card">
                                    <div style={{ display: 'flex', flexDirection: 'column', gap: 4, minWidth: 0, flex: 1 }}>
                                        <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                                            <Tag tone={typeMeta.tone}>{typeMeta.label}</Tag>
                                            <span style={{ fontWeight: 600 }}>{rev.filename || `批次 #${rev.id}`}</span>
                                        </div>
                                        <div className="q-cell-meta" style={{ flexWrap: 'wrap' }}>
                                            <span className="sup-meta-seg">{`${uName(rev.created_by)} 操作于 ${fmtTime(rev.created_at)}`}</span>
                                            <span className="sup-meta-seg">{formatRevisionSummary(rev)}</span>
                                            <span className="sup-meta-seg">
                                                {rev.rolled_back_at ? (
                                                    <StatusDot tone="idle" label={`已撤回于 ${fmtTime(rev.rolled_back_at)}`} />
                                                ) : (
                                                    <StatusDot tone="done" label="已生效" />
                                                )}
                                            </span>
                                        </div>
                                    </div>
                                    {!rev.rolled_back_at ? (
                                        <Button
                                            size="sm"
                                            variant="secondary"
                                            icon="history"
                                            busy={rollbackBusyId === rev.id}
                                            onClick={() => handleRollback(rev)}
                                            data-testid={`sup-rev-rollback-${rev.id}`}
                                        >
                                            一键撤回
                                        </Button>
                                    ) : null}
                                </div>
                            );
                        })}
                    </div>
                    <Pagination
                        total={revPag.total}
                        page={revPag.page}
                        pageSize={revPag.pageSize}
                        pageSizeOptions={revPag.pageSizeOptions}
                        onPageChange={revPag.setPage}
                        onPageSizeChange={revPag.setPageSize}
                        testId="sup-rev-history-pagination"
                    />
                </>
            )}
        </Drawer>
    );
}
