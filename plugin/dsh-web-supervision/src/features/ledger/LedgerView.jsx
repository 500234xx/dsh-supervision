// 督办专责专属单主场（全景督办台）：4 阶段状态总览条直驱满宽表格 + 完结区间筛选 + 暂存核对草稿箱 + 多选批量删除
import React, { useMemo, useState } from 'react';
import { AttentionStrip, Button, EmptyState, MetricStrip, Modal, Tag, fmtTime, useToast } from '@dsh-web/ui';
import { useSupData } from '../../app/DataProvider.jsx';
import { buildSupDownloadUrl, supApi } from '../../app/api.js';
import { displayCode, taskMatchesDept } from '../../lib/helpers.js';
import {
    isTaskEffectivelyDone,
    isTaskRespOverdue,
    resolveFlowStage,
    todayIsoCn,
} from '../../lib/status.js';
import { FinishDateRangeFilter, matchesArchiveWindow } from '../../shared/FinishDateRangeFilter.jsx';
import { buildLedgerExportQueryParams } from '../../shared/ExportLedgerMenu.jsx';
import { AttentionPanel } from './AttentionPanel.jsx';
import { LedgerToolbar } from './LedgerToolbar.jsx';
import { LedgerTable } from './LedgerTable.jsx';
import { LedgerRevisionDrawer } from './LedgerRevisionDrawer.jsx';
import { DueApprovalDrawer } from '../cockpit/DueApprovalDrawer.jsx';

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
        depts,
        deptNames,
        attention,
        pendingImports,
        loading,
        loadError,
        reload,
        companyViewMode,
        openTask,
        openCreate,
        openImport,
    } = useSupData();
    const toast = useToast();

    const today = todayIsoCn();
    const [statusTab, setStatusTab] = useState('all'); // 'all' | 'draft' | 'confirm_change' | 'active' | 'archived' | 'overdue'
    const [catFilter, setCatFilter] = useState('all');
    const [kw, setKw] = useState('');
    const [deptId, setDeptId] = useState('');
    const [windowMode, setWindowMode] = useState('recent30');
    const [finishFrom, setFinishFrom] = useState('');
    const [finishTo, setFinishTo] = useState('');
    const [discardBusyId, setDiscardBusyId] = useState(null);
    const [attentionOpen, setAttentionOpen] = useState(false);
    const [todosDrawerOpen, setTodosDrawerOpen] = useState(false);
    const [selectedIds, setSelectedIds] = useState(() => new Set());
    const [batchDeleteOpen, setBatchDeleteOpen] = useState(false);
    const [batchDeleting, setBatchDeleting] = useState(false);
    const [batchDispatching, setBatchDispatching] = useState(false);
    const [revisionDrawerOpen, setRevisionDrawerOpen] = useState(false);
    const [highlightWindow, setHighlightWindow] = useState('7d');
    const [highlightSinceDate, setHighlightSinceDate] = useState('');

    const isInspector = Boolean(me?.inspector);
    const canBatchDelete = Boolean(me?.inspector || me?.sup_admin || me?.platform_admin);

    const todoTaskIds = useMemo(
        () => new Set((todos || []).map((td) => td.task_id).filter(Boolean)),
        [todos],
    );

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
                sub: '全口径任务总数（默认展示在办+近30天完结）',
                testId: 'sup-ledger-kpi-all',
            },
            ...(isInspector || canBatchDelete
                ? [
                      {
                          key: 'draft',
                          label: '立项派单',
                          value: statusCounts.draft,
                          tone: statusCounts.draft > 0 ? 'warn' : undefined,
                          sub: '暂存核对草稿箱（仅专责可见）',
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
        [statusCounts, isInspector, canBatchDelete],
    );

    const filteredRows = useMemo(() => {
        if (statusTab === 'draft') return [];
        const effWindow =
            statusTab === 'archived' && windowMode === 'recent30' && !finishFrom && !finishTo
                ? 'all'
                : windowMode;
        return deptScopedTasks.filter((t) => {
            if (!matchesArchiveWindow(t, { windowMode: effWindow, finishFrom, finishTo }, today)) {
                return false;
            }
            const fs = resolveFlowStage(t);
            if (statusTab === 'confirm_change') return fs === 'confirm_change';
            if (statusTab === 'active') return fs === 'active';
            if (statusTab === 'archived') return fs === 'archived';
            if (statusTab === 'overdue') return isRiskTask(t);
            return true;
        });
    }, [deptScopedTasks, statusTab, windowMode, finishFrom, finishTo, today]);

    const existingIdSet = useMemo(() => new Set((tasks || []).map((t) => t.id)), [tasks]);
    const validSelectedIds = useMemo(() => {
        const next = new Set();
        for (const id of selectedIds) {
            if (existingIdSet.has(id)) next.add(id);
        }
        return next;
    }, [existingIdSet, selectedIds]);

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

    const handleBatchDispatchReport = async () => {
        const ids = [...validSelectedIds];
        if (!ids.length) return;
        setBatchDispatching(true);
        try {
            const res = await supApi('/tasks/batch-dispatch-report', {
                method: 'POST',
                body: { task_ids: ids },
            });
            const pushed = Number(res?.dispatched_branches ?? 0);
            const skipped = Number(res?.skipped_branches ?? 0);
            toast?.(
                pushed > 0
                    ? `已向 ${pushed} 条在办主办支线定向发起填报待办${skipped > 0 ? `（${skipped} 条已有在途填报已跳过）` : ''}`
                    : '所选任务当前暂无可新发起的在办主办支线（可能已有在途填报或尚未进入常态推进）',
            );
            setSelectedIds(new Set());
            await reload();
        } catch (err) {
            toast?.(err.message || '定向发起填报失败', 'danger');
        } finally {
            setBatchDispatching(false);
        }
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
            toast?.(`已批量删除 ${res.deleted_count ?? ids.length} 项督办任务`);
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
        const segs = [];
        if ((todos || []).length > 0) {
            segs.push({
                key: 'my-todos',
                tone: (todos || []).some((t) => t.kind === 'return_notice' || t.kind === 'branch_returned')
                    ? 'warn'
                    : 'active',
                label: `${todos.length} 项待我处理`,
            });
        }
        if (isInspector && attention.length > 0) {
            segs.push({ key: 'qc', tone: 'warn', label: `${attention.length} 条质量与错派关注` });
        }
        if (isInspector && pendingImports.length > 0) {
            segs.push({ key: 'imp', tone: 'active', label: `${pendingImports.length} 批待核对入库` });
        }
        return segs;
    }, [todos, isInspector, attention.length, pendingImports.length]);

    const handleCombinedAlertClick = () => {
        if ((todos || []).length > 0) {
            setTodosDrawerOpen(true);
        } else if (isInspector && (attention.length > 0 || pendingImports.length > 0)) {
            setAttentionOpen(true);
        }
    };

    const buildExportQueryParams = ({ forBriefing = false } = {}) =>
        buildLedgerExportQueryParams({
            forBriefing,
            companyViewMode,
            catFilter,
            deptId,
            selectedIds: validSelectedIds,
            filteredRows,
            hasActiveFilter: Boolean(kw || deptId || statusTab !== 'all' || finishFrom || finishTo || windowMode !== 'all'),
            highlightWindow,
            highlightSinceDate,
            toast,
        });

    const handleExport = () => {
        const queryParams = buildExportQueryParams({ forBriefing: false });
        if (queryParams == null) return;
        window.open(buildSupDownloadUrl(`/export/tasks${queryParams}`), '_blank', 'noopener');
    };

    const handleExportBriefing = () => {
        const queryParams = buildExportQueryParams({ forBriefing: true });
        if (queryParams == null) return;
        window.open(buildSupDownloadUrl(`/export/briefing${queryParams}`), '_blank', 'noopener');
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

    const resetFilters = () => {
        setKw('');
        setCatFilter('all');
        setDeptId('');
        setStatusTab('all');
        setWindowMode('recent30');
        setFinishFrom('');
        setFinishTo('');
    };

    return (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }} data-testid="sup-view-body-ledger">
            <MetricStrip
                items={metricItems}
                activeKey={statusTab}
                onSelect={(k) => setStatusTab(k || 'all')}
                className="sup-metrics-compact"
                testId="sup-ledger-kpis"
            />

            {combinedAlertSegments.length > 0 ? (
                <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                    <div style={{ flex: 1, minWidth: 260 }}>
                        <AttentionStrip
                            segments={combinedAlertSegments}
                            actionText={
                                (todos || []).length > 0
                                    ? '打开待我处理'
                                    : '查看诊断与待入库批次'
                            }
                            onClick={handleCombinedAlertClick}
                            testId="sup-attention-strip"
                        />
                    </div>
                    {(todos || []).length > 0 && isInspector && (attention.length > 0 || pendingImports.length > 0) ? (
                        <Button
                            size="sm"
                            variant="secondary"
                            onClick={() => setAttentionOpen(true)}
                            data-testid="sup-open-attention-btn"
                        >
                            查看质量诊断与草稿
                        </Button>
                    ) : null}
                </div>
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
                        <div className="sup-flat-list">
                            {(pendingImports || []).map((imp, idx) => (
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
                        filteredCount={filteredRows.length}
                        selectedCount={validSelectedIds.size}
                        canBatchDelete={canBatchDelete}
                        onClearSelection={() => setSelectedIds(new Set())}
                        onBatchDispatchReport={handleBatchDispatchReport}
                        batchDispatching={batchDispatching}
                        onBatchDelete={() => setBatchDeleteOpen(true)}
                        onOpenRevisionDrawer={canBatchDelete ? () => setRevisionDrawerOpen(true) : undefined}
                        highlightWindow={highlightWindow}
                        onHighlightWindowChange={setHighlightWindow}
                        highlightSinceDate={highlightSinceDate}
                        onHighlightSinceDateChange={setHighlightSinceDate}
                        onExport={handleExport}
                        onExportBriefing={handleExportBriefing}
                        onReset={resetFilters}
                    />

                    <div className="sup-secondary-bar">
                        <span className="q-subtle">{`当前视图共 ${filteredRows.length} 项督办事项`}</span>
                        <FinishDateRangeFilter
                            windowMode={statusTab === 'archived' && !finishFrom && !finishTo ? 'all' : windowMode}
                            onWindowModeChange={setWindowMode}
                            finishFrom={finishFrom}
                            onFinishFromChange={setFinishFrom}
                            finishTo={finishTo}
                            onFinishToChange={setFinishTo}
                            showWindowToggle={statusTab !== 'archived'}
                            testId="sup-ledger-finish-filter"
                        />
                    </div>

                    <LedgerTable
                        rows={filteredRows}
                        loading={loading}
                        error={loadError}
                        onRetry={reload}
                        isInspector={isInspector}
                        canBatchSelect={canBatchDelete}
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
                </>
            )}

            <AttentionPanel
                open={attentionOpen}
                onClose={() => setAttentionOpen(false)}
                attention={attention}
                pendingImports={pendingImports}
                onOpenTask={openTask}
                onResumeImport={openImport}
            />

            <DueApprovalDrawer
                open={todosDrawerOpen}
                initialTab="approvals"
                todos={todos || []}
                cats={cats || []}
                onClose={() => setTodosDrawerOpen(false)}
                onOpenTask={openTask}
                onRefresh={reload}
            />

            <LedgerRevisionDrawer
                open={revisionDrawerOpen}
                cats={cats || []}
                defaultCatId={catFilter !== 'all' ? String(catFilter) : ''}
                onClose={() => setRevisionDrawerOpen(false)}
                onApplied={reload}
            />

            <Modal
                open={batchDeleteOpen}
                size="s"
                title="批量删除督办任务"
                onClose={() => setBatchDeleteOpen(false)}
                testId="sup-batch-delete-modal"
                footer={
                    <>
                        <Button variant="ghost" onClick={() => setBatchDeleteOpen(false)}>取消</Button>
                        <Button
                            variant="danger-solid"
                            busy={batchDeleting}
                            onClick={handleConfirmBatchDelete}
                            data-testid="sup-batch-delete-confirm"
                        >
                            {`确认永久删除（${validSelectedIds.size} 项）`}
                        </Button>
                    </>
                }
            >
                <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                    <div>
                        即将永久删除已勾选的 <strong>{validSelectedIds.size}</strong> 项督办任务（含关联支线、填报记录、审批历史及附件），删除后不可恢复。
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
