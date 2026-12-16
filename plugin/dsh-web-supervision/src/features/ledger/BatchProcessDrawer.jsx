// 全景台账统一「批量处理」抽屉（导出与修订回导 / 批量发起填报 / 全量操作记录与一键撤回）
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
    Button,
    CheckControl,
    Combobox,
    Drawer,
    EmptyState,
    Field,
    FileDropzone,
    InlineNotice,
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

    const [tab, setTab] = useState(initialTab);
    const [scopeCatId, setScopeCatId] = useState(String(defaultCatId || ''));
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

    const selectedCount = selectedIds ? selectedIds.size : 0;

    // 基于全量任务 + 当前部门/关键词/归档/状态筛选 + 抽屉独立选择的类别 scopeCatId 实时计算，不受外部类别筛选截断
    const scopedRows = useMemo(() => {
        const q = String(kw || '').trim().toLowerCase();
        return (allTasks || []).filter((t) => {
            if (scopeCatId && String(t.category_id) !== String(scopeCatId)) return false;
            if (deptId && !taskMatchesDept(t, deptId)) return false;
            if (q) {
                const hay = `${t.display_code || ''} ${t.code || ''} ${t.title || ''} ${t.category_name || ''} ${t.l1_name || ''} ${t.l2_name || ''} ${t.l3_name || ''}`.toLowerCase();
                if (!hay.includes(q)) return false;
            }
            if (!matchesArchiveWindow(t, { archiveStatus, finishFrom, finishTo })) return false;
            const fs = resolveFlowStage(t);
            if (statusTab === 'confirm_change') return fs === 'confirm_change';
            if (statusTab === 'active') return fs === 'active';
            if (statusTab === 'archived') return fs === 'archived';
            if (statusTab === 'overdue') {
                return !isTaskEffectivelyDone(t) && (isTaskRespOverdue(t) || t.status === '延期' || t.status === '滞后');
            }
            return true;
        });
    }, [allTasks, scopeCatId, deptId, kw, archiveStatus, finishFrom, finishTo, statusTab]);

    const isPartialScope = Boolean(
        selectedCount > 0 ||
            deptId ||
            kw ||
            finishFrom ||
            finishTo ||
            (statusTab && statusTab !== 'all' && statusTab !== 'archived'),
    );

    const dispatchTargetTasks = useMemo(() => {
        const pool =
            selectedCount > 0
                ? (allTasks || []).filter((t) => selectedIds.has(t.id))
                : scopedRows;
        return pool.filter((t) => t.stage === 'active');
    }, [selectedCount, selectedIds, allTasks, scopedRows]);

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

    useEffect(() => {
        if (open) {
            setTab(initialTab || 'sync');
            setScopeCatId(String(defaultCatId || ''));
            setPreview(null);
            setPreviewErr('');
            setExcludedDeleteCodes(new Set());
            loadRevisions();
        }
    }, [open, initialTab, defaultCatId, loadRevisions]);

    const handleExportFullLedger = () => {
        const qs = buildUnifiedExportQueryParams({
            companyViewMode,
            catFilter: scopeCatId || 'all',
            deptId,
            archiveStatus: selectedCount > 0 ? 'all' : archiveStatus,
            selectedIds,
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
            fd.append('archive_status', selectedCount > 0 ? 'all' : archiveStatus);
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

    const exportCount = selectedCount > 0 ? selectedCount : scopedRows.length;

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
                            <span className="q-section-title">第一步：导出最全字段标准台账</span>
                        </div>
                        <div className="q-subtle" style={{ marginBottom: 10 }}>
                            全系统统一最全字段格式（含任务编号、分类分解、进展状态、最终评分、考核评语与是否归档）：周月会任务按时间排序，年度目标任务按任务名称 / 任务序号 / 分项指标自动纵向合并单元格；导出后可直接汇报微调，或修订、增删、打分后原样回导。
                        </div>
                        <div style={{ display: 'flex', alignItems: 'flex-end', gap: 10, flexWrap: 'wrap' }}>
                            {selectedCount === 0 ? (
                                <div style={{ minWidth: 210, flex: '0 1 250px' }}>
                                    <Field label="导出/对照任务类别（可选）">
                                        <Combobox
                                            allowClear
                                            value={scopeCatId}
                                            onChange={(v) => setScopeCatId(v || '')}
                                            options={catOptions}
                                            placeholder="全部任务类别（分 Sheet 导出）"
                                            testId="sup-rev-cat-select"
                                        />
                                    </Field>
                                </div>
                            ) : (
                                <Tag tone="brand">{`当前已勾选 ${selectedCount} 项任务`}</Tag>
                            )}
                            <Button
                                size="sm"
                                variant="primary"
                                icon="download"
                                disabled={exportCount === 0}
                                onClick={handleExportFullLedger}
                                data-testid="sup-batch-export-btn"
                            >
                                {selectedCount > 0
                                    ? `导出所选台账（${selectedCount}）`
                                    : `导出最全字段台账（${exportCount}）`}
                            </Button>
                        </div>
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
                        </div>
                        <div className="q-subtle" style={{ marginBottom: 12 }}>
                            向目标常态推进任务的主办部门即时发起本期填报单（如年度目标阶段调度）；发起后立即进入执行人「待我处理」以及部门工作台与驾驶舱「已办 / 应办」，并记录操作快照支持随时一键撤回。
                        </div>
                        {selectedCount === 0 ? (
                            <div style={{ maxWidth: 260, marginBottom: 12 }}>
                                <Field label="按类别筛选目标在办任务（可选）">
                                    <Combobox
                                        allowClear
                                        value={scopeCatId}
                                        onChange={(v) => setScopeCatId(v || '')}
                                        options={catOptions}
                                        placeholder="全部当前筛选在办任务"
                                        testId="sup-dispatch-cat-select"
                                    />
                                </Field>
                            </div>
                        ) : null}
                        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 10, flexWrap: 'wrap' }}>
                            <span style={{ fontWeight: 500 }}>
                                {selectedCount > 0
                                    ? `已勾选任务中共有 ${dispatchTargetTasks.length} 项处于「常态推进」可发起填报`
                                    : `当前范围共有 ${dispatchTargetTasks.length} 项处于「常态推进」可发起填报`}
                            </span>
                            <Button
                                size="sm"
                                variant="primary"
                                icon="send"
                                busy={dispatchBusy}
                                disabled={dispatchTargetTasks.length === 0}
                                onClick={handleBatchDispatch}
                                data-testid="sup-batch-dispatch-confirm"
                            >
                                {`确认发起填报（${dispatchTargetTasks.length} 项）`}
                            </Button>
                        </div>
                        {dispatchTargetTasks.length > 0 ? (
                            <div className="sup-flat-list" style={{ marginTop: 12 }}>
                                {dispatchTargetTasks.slice(0, 10).map((t) => (
                                    <div key={t.id} className="sup-todo-row" style={{ cursor: 'default' }}>
                                        <div style={{ minWidth: 0, flex: 1 }}>
                                            <div className="q-cell-title">{t.title}</div>
                                            <div className="q-cell-meta">
                                                <span className="sup-meta-seg q-mono">{displayCode(t)}</span>
                                                {t.category_name ? <span className="sup-meta-seg">{t.category_name}</span> : null}
                                                {t.deadline ? <span className="sup-meta-seg q-mono">{`时限 ${t.deadline}`}</span> : null}
                                            </div>
                                        </div>
                                    </div>
                                ))}
                                {dispatchTargetTasks.length > 10 ? (
                                    <div className="q-subtle" style={{ padding: '6px 10px' }}>
                                        {`… 其余 ${dispatchTargetTasks.length - 10} 项将一并发起`}
                                    </div>
                                ) : null}
                            </div>
                        ) : (
                            <EmptyState
                                icon="inbox"
                                title="暂无可发起填报的常态推进任务"
                                desc="请在台账勾选处于「常态推进」的任务，或切换上方类别范围。"
                            />
                        )}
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
