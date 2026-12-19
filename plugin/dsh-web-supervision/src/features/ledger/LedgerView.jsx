// 督办专责专属单主场（全景台账）：默认未归档筛选 + 唯一收敛「批量处理」入口（导出修订/发起填报/批量软删均支持一键撤回）
import React, { useMemo, useState } from 'react';
import { AttentionStrip, Button, EmptyState, MetricStrip, Modal, Tag, fmtTime, useToast } from '@dsh-web/ui';
import { useSupData } from '../../app/DataProvider.jsx';
import { buildSupDownloadUrl, supApi } from '../../app/api.js';
import { displayCode, taskMatchesDept } from '../../lib/helpers.js';
import {
    isTaskEffectivelyDone,
    isTaskRespOverdue,
    resolveFlowStage,
} from '../../lib/status.js';
import {
    buildUnifiedExportQueryParams,
    FinishDateRangeFilter,
    matchesArchiveWindow,
} from '../../shared/FinishDateRangeFilter.jsx';
import { Pagination, usePagination } from '../../shared/Pagination.jsx';
import { AttentionPanel } from './AttentionPanel.jsx';
import { LedgerToolbar } from './LedgerToolbar.jsx';
import { LedgerTable } from './LedgerTable.jsx';
import { BatchProcessDrawer } from './BatchProcessDrawer.jsx';

function isRiskTask(task) {
    if (isTaskEffectivelyDone(task)) return false;
    if (isTaskRespOverdue(task)) return true;
    return task.status === '延期' || task.status === '滞后';
}

export function LedgerView() {
    const {
        me,
        cats,
        tasks,
        todos,
        allTodos,
        depts,
        deptNames,
        attention,
        pendingImports,
        loading,
        loadError,
        reload,
        openTask,
        openCreate,
        openImport,
    } = useSupData();
    const toast = useToast();

    const [statusTab, setStatusTab] = useState('all'); // 'all' | 'draft' | 'confirm_change' | 'active' | 'archived' | 'overdue'
    const [catFilter, setCatFilter] = useState('all');
    const [kw, setKw] = useState('');
    const [deptId, setDeptId] = useState('');
    const [archiveStatus, setArchiveStatus] = useState('unarchived'); // 'unarchived' | 'archived' | 'all'
    const [finishFrom, setFinishFrom] = useState('');
    const [finishTo, setFinishTo] = useState('');
    const [discardBusyId, setDiscardBusyId] = useState(null);
    const [attentionOpen, setAttentionOpen] = useState(false);
    const [selectedIds, setSelectedIds] = useState(() => new Set());
    const [batchDeleteOpen, setBatchDeleteOpen] = useState(false);
    const [batchDeleting, setBatchDeleting] = useState(false);
    const [batchDrawerState, setBatchDrawerState] = useState(null); // null | 'sync' | 'dispatch' | 'history'

    const isInspector = Boolean(me?.inspector);
    const canBatch = isInspector;

    const todoTaskIds = useMemo(() => {
        const s = new Set();
        for (const td of allTodos || []) {
            if (td?.task_id) s.add(td.task_id);
        }
        for (const td of todos || []) {
            if (td?.task_id) s.add(td.task_id);
        }
        return s;
    }, [allTodos, todos]);

    const enabledCats = useMemo(() => (cats || []).filter((c) => c.enabled !== false), [cats]);

    const catOptions = useMemo(
        () => enabledCats.map((c) => ({ value: String(c.id), label: c.name })),
        [enabledCats],
    );

    const deptScopedTasks = useMemo(() => {
        const q = kw.trim().toLowerCase();
        return (tasks || []).filter((t) => {
            if (catFilter !== 'all' && String(t.category_id) !== String(catFilter)) return false;
            if (deptId && !taskMatchesDept(t, deptId)) return false;
            if (q) {
                const hay = `${t.display_code || ''} ${t.code || ''} ${t.title || ''} ${t.category_name || ''} ${t.l1_name || ''} ${t.l2_name || ''} ${t.l3_name || ''}`.toLowerCase();
                if (!hay.includes(q)) return false;
            }
            return true;
        });
    }, [tasks, catFilter, deptId, kw]);

    const statusCounts = useMemo(() => {
        let confirmChange = 0;
        let active = 0;
        let archived = 0;
        let overdue = 0;
        for (const t of deptScopedTasks) {
            const fs = resolveFlowStage(t);
            if (fs === 'archived') archived += 1;
            else if (fs === 'confirm_change') confirmChange += 1;
            else active += 1;
            if (isRiskTask(t)) overdue += 1;
        }
        return {
            all: deptScopedTasks.length,
            unarchived: deptScopedTasks.length - archived,
            draft: (pendingImports || []).length,
            confirmChange,
            active,
            archived,
            overdue,
        };
    }, [deptScopedTasks, pendingImports]);

    const metricItems = useMemo(
        () => [
            {
                key: 'all',
                label: '全部任务',
                value: statusCounts.all,
                sub: `未归档 ${statusCounts.unarchived} · 已归档 ${statusCounts.archived}`,
                testId: 'sup-ledger-kpi-all',
            },
            ...(isInspector
                ? [
                      {
                          key: 'draft',
                          label: '立项派单',
                          value: statusCounts.draft,
                          tone: statusCounts.draft > 0 ? 'warn' : undefined,
                          sub: '待核对导入草稿（按批计）',
                          testId: 'sup-ledger-kpi-draft',
                      },
                  ]
                : []),
            {
                key: 'confirm_change',
                label: '标准确认/变更',
                value: statusCounts.confirmChange,
                testId: 'sup-ledger-kpi-pending',
            },
            {
                key: 'active',
                label: '常态推进',
                value: statusCounts.active,
                tone: 'brand',
                testId: 'sup-ledger-kpi-active',
            },
            {
                key: 'archived',
                label: '销项归档',
                value: statusCounts.archived,
                testId: 'sup-ledger-kpi-archived',
            },
            {
                key: 'overdue',
                label: '超期任务',
                value: statusCounts.overdue,
                tone: statusCounts.overdue > 0 ? 'warn' : undefined,
                testId: 'sup-ledger-kpi-risk',
            },
        ],
        [statusCounts, isInspector],
    );

    const effectiveArchiveStatus =
        statusTab === 'archived'
            ? 'archived'
            : statusTab === 'confirm_change' || statusTab === 'active' || statusTab === 'overdue'
              ? 'unarchived'
              : archiveStatus;

    const filteredRows = useMemo(() => {
        if (statusTab === 'draft') return [];
        return deptScopedTasks.filter((t) => {
            const fs = resolveFlowStage(t);
            if (statusTab === 'archived') {
                if (fs !== 'archived') return false;
                if (
                    (finishFrom || finishTo) &&
                    !matchesArchiveWindow(t, { archiveStatus: 'archived', finishFrom, finishTo })
                ) {
                    return false;
                }
                return true;
            }
            if (!matchesArchiveWindow(t, { archiveStatus: effectiveArchiveStatus, finishFrom, finishTo })) {
                return false;
            }
            if (statusTab === 'confirm_change') return fs === 'confirm_change';
            if (statusTab === 'active') return fs === 'active';
            if (statusTab === 'overdue') return isRiskTask(t);
            return true;
        });
    }, [deptScopedTasks, statusTab, effectiveArchiveStatus, finishFrom, finishTo]);

    const ledgerPag = usePagination(filteredRows, {
        defaultPageSize: 20,
        pageSizeOptions: [20, 50, 100],
        resetKey: `${catFilter}|${deptId}|${statusTab}|${effectiveArchiveStatus}|${finishFrom}|${finishTo}|${kw}`,
    });
    const draftsPag = usePagination(pendingImports || [], {
        defaultPageSize: 10,
        pageSizeOptions: [10, 20, 50],
    });

    const filteredRowIdSet = useMemo(() => new Set(filteredRows.map((t) => t.id)), [filteredRows]);
    const validSelectedIds = useMemo(() => {
        const next = new Set();
        for (const id of selectedIds) {
            if (filteredRowIdSet.has(id)) next.add(id);
        }
        return next;
    }, [filteredRowIdSet, selectedIds]);

    const selectedSampleCodes = useMemo(() => {
        return (tasks || [])
            .filter((t) => validSelectedIds.has(t.id))
            .slice(0, 6)
            .map((t) => displayCode(t));
    }, [tasks, validSelectedIds]);

    const toggleSelectOne = (id, checked) => {
        setSelectedIds((prev) => {
            const next = new Set(prev);
            if (checked) next.add(id);
            else next.delete(id);
            return next;
        });
    };

    const toggleSelectAll = (checked, rowIds) => {
        setSelectedIds((prev) => {
            const next = new Set(prev);
            for (const id of rowIds) {
                if (checked) next.add(id);
                else next.delete(id);
            }
            return next;
        });
    };

    const handleConfirmBatchDelete = async () => {
        const ids = [...validSelectedIds];
        if (!ids.length) return;
        setBatchDeleting(true);
        try {
            const res = await supApi('/tasks/batch-delete', {
                method: 'POST',
                body: { task_ids: ids },
            });
            toast?.(`已批量删除 ${res.deleted_count ?? ids.length} 项督办任务，可在「批量处理 → 操作记录与撤回」一键撤回`);
            setSelectedIds(new Set());
            setBatchDeleteOpen(false);
            await reload();
        } catch (err) {
            toast?.(err.message || '批量删除失败', 'danger');
        } finally {
            setBatchDeleting(false);
        }
    };

    const deptOptions = useMemo(
        () =>
            (depts || [])
                .filter((d) => d.enabled !== false)
                .map((d) => ({ value: String(d.id), label: d.name })),
        [depts],
    );

    const combinedAlertSegments = useMemo(() => {
        if (!isInspector || attention.length === 0) return [];
        return [{ key: 'qc', tone: 'warn', label: `${attention.length} 条错派退回与质量诊断` }];
    }, [isInspector, attention.length]);

    const handleCombinedAlertClick = () => {
        if (isInspector && attention.length > 0) {
            setAttentionOpen(true);
        }
    };

    const handleDiscardDraft = async (impId) => {
        setDiscardBusyId(impId);
        try {
            await supApi(`/imports/${impId}/discard`, { method: 'POST', body: {} });
            toast?.('已作废该暂存核对批次');
            await reload();
        } catch (err) {
            toast?.(err.message || '作废草稿失败', 'danger');
        } finally {
            setDiscardBusyId(null);
        }
    };

    const handleReadonlyExport = () => {
        if (filteredRows.length === 0) {
            toast?.('当前筛选结果为空，暂无可导出的任务', 'warn');
            return;
        }
        const isSubset = filteredRows.length < (tasks || []).length;
        const qs = buildUnifiedExportQueryParams({
            catFilter,
            deptId,
            archiveStatus: effectiveArchiveStatus,
            filteredRows: isSubset ? filteredRows : [],
            hasActiveFilter: Boolean(
                isSubset &&
                    (kw || deptId || statusTab !== 'all' || finishFrom || finishTo || effectiveArchiveStatus !== 'all'),
            ),
        });
        window.open(buildSupDownloadUrl(`/export/tasks${qs}`), '_blank', 'noopener');
    };

    const resetFilters = () => {
        setKw('');
        setCatFilter('all');
        setDeptId('');
        setStatusTab('all');
        setArchiveStatus('unarchived');
        setFinishFrom('');
        setFinishTo('');
    };

    return (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }} data-testid="sup-view-body-ledger">
            <MetricStrip
                items={metricItems}
                activeKey={statusTab}
                onSelect={(k) => {
                    const nextTab = k || 'all';
                    setStatusTab(nextTab);
                    if (nextTab !== 'archived' && nextTab !== 'all') {
                        setFinishFrom('');
                        setFinishTo('');
                    }
                }}
                className="sup-metrics-compact"
                testId="sup-ledger-kpis"
            />

            {combinedAlertSegments.length > 0 ? (
                <AttentionStrip
                    segments={combinedAlertSegments}
                    actionText="查看质量诊断"
                    onClick={handleCombinedAlertClick}
                    testId="sup-attention-strip"
                />
            ) : null}

            {statusTab === 'draft' ? (
                <div className="sup-panel" data-testid="sup-ledger-draft-panel">
                    <div className="sup-panel__head">
                        <div className="sup-panel__title">立项派单 · 暂存核对草稿箱</div>
                        {isInspector ? (
                            <Button
                                size="sm"
                                variant="primary"
                                icon="upload"
                                onClick={() => openImport({ categoryId: catFilter !== 'all' ? Number(catFilter) : null })}
                            >
                                导入新纪要/台账
                            </Button>
                        ) : null}
                    </div>
                    {(pendingImports || []).length === 0 ? (
                        <EmptyState
                            icon="inbox"
                            title="暂无暂存核对草稿"
                            desc="导入会议纪要或台账时点击「暂存核对」，草稿将自动归入此处供随时继续编辑与确认发布。"
                        />
                    ) : (
                        <>
                            <div className="sup-flat-list">
                                {draftsPag.pageItems.map((imp, idx) => (
                                    <div
                                        key={imp.id}
                                        className="sup-todo-row sup-stagger-item"
                                        style={{ '--sup-i': idx }}
                                        data-testid={`sup-draft-row-${imp.id}`}
                                        onClick={() => openImport({ importId: imp.id })}
                                    >
                                        <div style={{ minWidth: 0, flex: 1 }}>
                                            <div className="q-cell-title">{imp.filename || `导入批次 #${imp.id}`}</div>
                                            <div className="q-cell-meta" style={{ flexWrap: 'wrap' }}>
                                                {imp.category_name ? <Tag>{imp.category_name}</Tag> : null}
                                                <span>{`待核对 ${imp.candidate_count ?? (imp.candidates || []).length} 项`}</span>
                                                {imp.created_at ? <span>{fmtTime(imp.created_at)}</span> : null}
                                            </div>
                                        </div>
                                        <div style={{ display: 'flex', gap: 8 }} onClick={(e) => e.stopPropagation()}>
                                            <Button
                                                size="sm"
                                                variant="ghost"
                                                busy={discardBusyId === imp.id}
                                                onClick={() => handleDiscardDraft(imp.id)}
                                            >
                                                作废
                                            </Button>
                                            <Button
                                                size="sm"
                                                variant="primary"
                                                onClick={() => openImport({ importId: imp.id })}
                                                data-testid={`sup-draft-resume-${imp.id}`}
                                            >
                                                继续核对 / 发布
                                            </Button>
                                        </div>
                                    </div>
                                ))}
                            </div>
                            <Pagination
                                total={draftsPag.total}
                                page={draftsPag.page}
                                pageSize={draftsPag.pageSize}
                                pageSizeOptions={draftsPag.pageSizeOptions}
                                onPageChange={draftsPag.setPage}
                                onPageSizeChange={draftsPag.setPageSize}
                                testId="sup-ledger-drafts-pagination"
                            />
                        </>
                    )}
                </div>
            ) : (
                <>
                    <LedgerToolbar
                        kw={kw}
                        onKwChange={setKw}
                        catFilter={catFilter}
                        onCatChange={setCatFilter}
                        catOptions={catOptions}
                        deptId={deptId}
                        onDeptChange={setDeptId}
                        deptOptions={deptOptions}
                        archiveStatus={effectiveArchiveStatus}
                        onArchiveStatusChange={(val) => {
                            setArchiveStatus(val);
                            if (val === 'unarchived') {
                                setFinishFrom('');
                                setFinishTo('');
                            }
                        }}
                        showArchiveSelect={statusTab === 'all'}
                        hasExtraFilter={Boolean(statusTab !== 'all' || finishFrom || finishTo)}
                        selectedCount={validSelectedIds.size}
                        canBatch={canBatch}
                        onClearSelection={() => setSelectedIds(new Set())}
                        onOpenBatchDrawer={canBatch ? (initial) => setBatchDrawerState(initial || 'sync') : undefined}
                        onDirectExport={!canBatch ? handleReadonlyExport : undefined}
                        onBatchDelete={() => setBatchDeleteOpen(true)}
                        onReset={resetFilters}
                    />

                    <div className="sup-secondary-bar">
                        <span className="q-subtle">
                            {`当前视图共 ${filteredRows.length} 项督办事项（${effectiveArchiveStatus === 'unarchived' ? '默认未归档' : effectiveArchiveStatus === 'archived' ? '已归档' : '含已归档'}）`}
                        </span>
                        {effectiveArchiveStatus !== 'unarchived' ? (
                            <FinishDateRangeFilter
                                archiveStatus={effectiveArchiveStatus}
                                showArchiveToggle={false}
                                finishFrom={finishFrom}
                                onFinishFromChange={setFinishFrom}
                                finishTo={finishTo}
                                onFinishToChange={setFinishTo}
                                testId="sup-ledger-finish-filter"
                            />
                        ) : null}
                    </div>

                    <LedgerTable
                        rows={ledgerPag.pageItems}
                        loading={loading}
                        error={loadError}
                        onRetry={reload}
                        isInspector={isInspector}
                        canBatchSelect={canBatch}
                        selectedIds={validSelectedIds}
                        onToggleSelect={toggleSelectOne}
                        onToggleSelectAll={toggleSelectAll}
                        deptNames={deptNames}
                        todoTaskIds={todoTaskIds}
                        onOpenTask={openTask}
                        emptyAction={
                            isInspector ? (
                                <div style={{ display: 'flex', gap: 8 }}>
                                    <Button
                                        variant="secondary"
                                        size="sm"
                                        icon="upload"
                                        onClick={() => openImport({ categoryId: catFilter !== 'all' ? Number(catFilter) : null })}
                                    >
                                        导入纪要/台账
                                    </Button>
                                    <Button
                                        variant="primary"
                                        size="sm"
                                        icon="plus"
                                        onClick={() => openCreate(catFilter !== 'all' ? Number(catFilter) : null)}
                                    >
                                        新建任务
                                    </Button>
                                </div>
                            ) : null
                        }
                    />
                    <Pagination
                        total={ledgerPag.total}
                        page={ledgerPag.page}
                        pageSize={ledgerPag.pageSize}
                        pageSizeOptions={ledgerPag.pageSizeOptions}
                        onPageChange={ledgerPag.setPage}
                        onPageSizeChange={ledgerPag.setPageSize}
                        testId="sup-ledger-pagination"
                    />
                </>
            )}

            <AttentionPanel
                open={attentionOpen}
                onClose={() => setAttentionOpen(false)}
                attention={attention}
                onOpenTask={openTask}
                onAfterAck={reload}
            />

            <BatchProcessDrawer
                open={Boolean(batchDrawerState)}
                initialTab={batchDrawerState || 'sync'}
                cats={cats || []}
                depts={depts || []}
                deptNames={deptNames || {}}
                defaultCatId={catFilter !== 'all' ? String(catFilter) : ''}
                deptId={deptId}
                kw={kw}
                statusTab={statusTab}
                archiveStatus={effectiveArchiveStatus}
                finishFrom={finishFrom}
                finishTo={finishTo}
                selectedIds={validSelectedIds}
                allTasks={tasks || []}
                onClearSelection={() => setSelectedIds(new Set())}
                onClose={() => setBatchDrawerState(null)}
                onApplied={reload}
            />

            <Modal
                open={batchDeleteOpen}
                size="s"
                title="批量删除督办任务"
                onClose={() => {
                    if (!batchDeleting) setBatchDeleteOpen(false);
                }}
                testId="sup-batch-delete-modal"
                footer={
                    <>
                        <Button variant="ghost" disabled={batchDeleting} onClick={() => setBatchDeleteOpen(false)}>取消</Button>
                        <Button
                            variant="danger-solid"
                            busy={batchDeleting}
                            onClick={handleConfirmBatchDelete}
                            data-testid="sup-batch-delete-confirm"
                        >
                            {`确认删除（${validSelectedIds.size} 项）`}
                        </Button>
                    </>
                }
            >
                <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                    <div>
                        即将删除已勾选的 <strong>{validSelectedIds.size}</strong> 项督办任务。系统会自动留存快照，误删后可随时在「批量处理 → 操作记录与撤回」中一键恢复。
                    </div>
                    {selectedSampleCodes.length > 0 ? (
                        <div className="q-subtle">
                            {`涉及编号：${selectedSampleCodes.join('、')}${validSelectedIds.size > selectedSampleCodes.length ? ' 等' : ''}`}
                        </div>
                    ) : null}
                </div>
            </Modal>
        </div>
    );
}
