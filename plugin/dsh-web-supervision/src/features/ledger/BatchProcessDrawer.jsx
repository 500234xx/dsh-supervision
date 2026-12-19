// 全景台账统一「批量处理」抽屉（内置灵活筛选与勾选：导出与修订回导 / 批量发起填报 / 全量操作记录与一键撤回）
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
    Button,
    CheckControl,
    Combobox,
    Drawer,
    EmptyState,
    Field,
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
import { useSupData } from '../../app/DataProvider.jsx';
import { displayCode, taskMatchesDept, uName } from '../../lib/helpers.js';
import { isTaskEffectivelyDone, isTaskRespOverdue, resolveFlowStage, todayIsoCn } from '../../lib/status.js';
import { DatePickerCn } from '../../shared/ChineseDateInputs.jsx';
import {
    buildUnifiedExportQueryParams,
    matchesArchiveWindow,
} from '../../shared/FinishDateRangeFilter.jsx';
import { Pagination, usePagination } from '../../shared/Pagination.jsx';
import { SerialLeaderPicker } from '../../shared/SerialLeaderPicker.jsx';

function getCurrentWeekSundayIso() {
    const todayStr = todayIsoCn();
    const parts = todayStr.split('-').map(Number);
    if (parts.length !== 3 || parts.some((n) => !Number.isFinite(n))) return todayStr;
    const dt = new Date(Date.UTC(parts[0], parts[1] - 1, parts[2]));
    const dow = dt.getUTCDay(); // 0=Sun, 1=Mon ... 6=Sat
    const addDays = dow === 0 ? 0 : 7 - dow;
    dt.setUTCDate(dt.getUTCDate() + addDays);
    return dt.toISOString().slice(0, 10);
}

const REV_TYPE_META = {
    excel_sync: { label: '修订回导', tone: 'brand' },
    batch_dispatch: { label: '批量发起填报', tone: 'warn' },
    batch_leaders: { label: '批量设置领导', tone: 'brand' },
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
        const dlPart = sm.deadline ? ` · 截止 ${sm.deadline}` : '';
        return `涉及 ${tasksCnt} 项任务 · 发起 ${brCnt} 条支线${dlPart}${skipCnt > 0 ? `（跳过 ${skipCnt} 条在途）` : ''}`;
    }
    if (type === 'batch_leaders') {
        const cnt = sm.updated_tasks ?? 0;
        const parts = [];
        if (sm.apply_issue) parts.push('任务下达领导');
        if (sm.apply_lead) parts.push('牵头领导');
        return `批量调整 ${cnt} 项任务的${parts.join('与') || '领导'}`;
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
    selectedIds = null,
    allTasks = [],
    onClearSelection,
    onClose,
    onApplied,
}) {
    const toast = useToast();
    const confirm = useConfirm();
    const { personList } = useSupData();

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
    const [dispatchDeadline, setDispatchDeadline] = useState(() => getCurrentWeekSundayIso());
    const [batchIssueLeaders, setBatchIssueLeaders] = useState([]);
    const [batchLeadLeaders, setBatchLeadLeaders] = useState([]);
    const [leadersBusy, setLeadersBusy] = useState(false);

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
            const fs = resolveFlowStage(t);
            if (scopeStatusTab === 'archived') {
                if (fs !== 'archived') return false;
                if (
                    (scopeFinishFrom || scopeFinishTo) &&
                    !matchesArchiveWindow(t, {
                        archiveStatus: 'archived',
                        finishFrom: scopeFinishFrom,
                        finishTo: scopeFinishTo,
                    })
                ) {
                    return false;
                }
                return true;
            }
            if (!matchesArchiveWindow(t, { archiveStatus: scopeArchive, finishFrom: scopeFinishFrom, finishTo: scopeFinishTo })) return false;
            if (scopeStatusTab === 'confirm_change') return fs === 'confirm_change';
            if (scopeStatusTab === 'active') return fs === 'active';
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

    const leadersTargetTasks = useMemo(() => {
        if (pickedCount > 0) {
            return (allTasks || []).filter((t) => effectivePickedIds.has(t.id));
        }
        return scopedRows;
    }, [pickedCount, effectivePickedIds, allTasks, scopedRows]);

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
            setDispatchDeadline(getCurrentWeekSundayIso());
            setBatchIssueLeaders([]);
            setBatchLeadLeaders([]);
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
            // 候选软删默认不勾选，避免误删未导出的任务；需软删时由用户主动勾选确认
            setExcludedDeleteCodes(new Set((res.deleted || []).map((d) => d.code).filter(Boolean)));
            toast?.(
                `对照解析完成：新增 ${res.summary?.added || 0}、修改 ${res.summary?.modified || 0}、候选软删 ${res.summary?.deleted || 0}（默认保留，可按需勾选）`,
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
        if (!dispatchDeadline) {
            toast?.('请先设置本次发起填报的截止时间', 'danger');
            return;
        }
        setDispatchBusy(true);
        try {
            const res = await supApi('/tasks/batch-dispatch-report', {
                method: 'POST',
                body: { task_ids: ids, deadline: dispatchDeadline },
            });
            const pushed = Number(res?.dispatched_branches ?? 0);
            const skipped = Number(res?.skipped_branches ?? 0);
            toast?.(
                pushed > 0
                    ? `已向 ${pushed} 条在办主办支线发起填报（截止 ${res?.deadline || dispatchDeadline}）${skipped > 0 ? `，${skipped} 条已有在途已跳过` : ''}，下方可随时直接撤回`
                    : '目标任务当前暂无可新发起的主办支线（可能已有在途填报）',
            );
            setPickedIds(new Set());
            onClearSelection?.();
            await Promise.all([loadRevisions(), onApplied?.()]);
        } catch (err) {
            toast?.(err.message || '批量发起填报失败', 'danger');
        } finally {
            setDispatchBusy(false);
        }
    };

    const handleBatchSetLeaders = async () => {
        const targetIds = leadersTargetTasks.map((t) => t.id);
        if (!targetIds.length) {
            toast?.('当前筛选范围内暂无可设置领导的任务', 'danger');
            return;
        }
        const applyIssue = batchIssueLeaders.length > 0;
        const applyLead = batchLeadLeaders.length > 0;
        if (!applyIssue && !applyLead) {
            toast?.('请至少选择「任务下达领导」或「牵头领导」其中一项', 'danger');
            return;
        }
        const scopeDesc = pickedCount > 0 ? `已勾选的 ${targetIds.length} 项任务` : `当前筛选出的全部 ${targetIds.length} 项任务`;
        const fieldsDesc = [applyIssue ? '任务下达领导' : '', applyLead ? '牵头领导' : ''].filter(Boolean).join('与');
        if (confirm) {
            const ok = await confirm({
                title: `确认批量更新 ${targetIds.length} 项任务的领导？`,
                body: `将把所选${fieldsDesc}统一应用至${scopeDesc}，自动同步未审结流转节点并留存快照，支持一键撤回。`,
                confirmText: '确认批量应用',
                cancelText: '取消',
            });
            if (!ok) return;
        }
        setLeadersBusy(true);
        try {
            const res = await supApi('/tasks/batch-leaders', {
                method: 'POST',
                body: {
                    task_ids: targetIds,
                    apply_issue: applyIssue,
                    apply_lead: applyLead,
                    ...(applyIssue ? { issue_leaders: batchIssueLeaders } : {}),
                    ...(applyLead ? { lead_leaders: batchLeadLeaders } : {}),
                },
            });
            const updated = Number(res?.updated_tasks ?? 0);
            toast?.(
                updated > 0
                    ? `已批量更新 ${updated} 项任务的${fieldsDesc}，可在「操作记录与撤回」一键撤回`
                    : '目标任务暂未发生领导变更',
            );
            setBatchIssueLeaders([]);
            setBatchLeadLeaders([]);
            setPickedIds(new Set());
            onClearSelection?.();
            await Promise.all([loadRevisions(), onApplied?.()]);
            if (updated > 0) setTab('history');
        } catch (err) {
            toast?.(err.message || '批量设置领导失败', 'danger');
        } finally {
            setLeadersBusy(false);
        }
    };

    const handleRollback = async (rev) => {
        if (!rev?.id) return;
        const type = rev.revision_type || 'excel_sync';
        const bodyText =
            type === 'batch_dispatch'
                ? '撤回将作废本次批量发起中所有尚未提交的待填报单；若有部门已提前提交进展，将予以保留并提示数量。'
                : type === 'batch_leaders'
                  ? '撤回将无损还原本次批量调整前的任务下达领导与牵头领导配置，并同步未审步骤。'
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

    const recentDispatchRevs = useMemo(
        () => (revisions || []).filter((r) => r.revision_type === 'batch_dispatch').slice(0, 6),
        [revisions],
    );

    const exportCount = pickedCount > 0 ? pickedCount : scopedRows.length;
    const effectiveTabPickedCount = tab === 'dispatch' ? dispatchTargetTasks.length : pickedCount;
    const showArchiveFilter = tab === 'sync' || tab === 'leaders';
    const hasDrawerFilter = Boolean(
        scopeCatId ||
            scopeDeptId ||
            scopeKw ||
            (showArchiveFilter && (scopeArchive !== 'unarchived' || scopeStatusTab !== 'all' || scopeFinishFrom || scopeFinishTo)),
    );

    const skippedNonActivePicked = tab === 'dispatch' ? Math.max(0, pickedCount - dispatchTargetTasks.length) : 0;
    const inheritedFilterDesc = useMemo(() => {
        if (!showArchiveFilter) return '';
        const parts = [];
        const tabLabels = {
            confirm_change: '标准确认/变更',
            active: '常态推进',
            archived: '销项归档',
            overdue: '超期任务',
        };
        if (scopeStatusTab && scopeStatusTab !== 'all' && tabLabels[scopeStatusTab]) {
            parts.push(`阶段：${tabLabels[scopeStatusTab]}`);
        }
        if (scopeFinishFrom || scopeFinishTo) {
            parts.push(`完成日期：${scopeFinishFrom || '不限'} ~ ${scopeFinishTo || '不限'}`);
        }
        return parts.join(' · ');
    }, [showArchiveFilter, scopeStatusTab, scopeFinishFrom, scopeFinishTo]);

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
                        placeholder="全部承办部门"
                        testId="sup-batch-dept-select"
                    />
                    {showArchiveFilter ? (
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

            {inheritedFilterDesc ? (
                <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                    <Tag
                        tone="brand"
                        onRemove={() => {
                            setScopeStatusTab('all');
                            setScopeFinishFrom('');
                            setScopeFinishTo('');
                        }}
                    >
                        {`已继承台账条件 · ${inheritedFilterDesc}`}
                    </Tag>
                </div>
            ) : null}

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
                            {skippedNonActivePicked > 0 ? (
                                <Tag tone="warn">{`已跳过 ${skippedNonActivePicked} 项非常态推进`}</Tag>
                            ) : null}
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

    const anyDrawerBusy = applyBusy || dispatchBusy || leadersBusy || previewBusy;

    return (
        <Drawer
            open={open}
            size="l"
            title="批量处理"
            onClose={() => {
                if (!anyDrawerBusy) onClose?.();
            }}
            testId="sup-batch-process-drawer"
            holdBar={
                <Segmented
                    items={[
                        { value: 'sync', label: '导出与修订回导', testId: 'sup-batch-tab-sync' },
                        { value: 'dispatch', label: '批量发起填报', testId: 'sup-batch-tab-dispatch' },
                        { value: 'leaders', label: '批量设置领导', testId: 'sup-batch-tab-leaders' },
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
                ) : tab === 'dispatch' ? (
                    <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', width: '100%', gap: 10 }}>
                        <span className="q-subtle">
                            {dispatchTargetTasks.length > 0
                                ? `将向 ${dispatchTargetTasks.length} 项常态推进任务发起填报（截止 ${dispatchDeadline || '未设'}）`
                                : '当前无满足条件的常态推进任务'}
                        </span>
                        <Button
                            variant="primary"
                            icon="send"
                            busy={dispatchBusy}
                            disabled={dispatchTargetTasks.length === 0 || !dispatchDeadline}
                            onClick={handleBatchDispatch}
                            data-testid="sup-batch-dispatch-confirm"
                        >
                            {pickedCount > 0
                                ? `向已选任务发起填报（${dispatchTargetTasks.length} 项）`
                                : `确认发起填报（${dispatchTargetTasks.length} 项）`}
                        </Button>
                    </div>
                ) : tab === 'leaders' ? (
                    <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', width: '100%', gap: 10 }}>
                        <span className="q-subtle">
                            {leadersTargetTasks.length > 0
                                ? `范围：${pickedCount > 0 ? '已勾选' : '当前筛选'} ${leadersTargetTasks.length} 项任务`
                                : '当前筛选范围内暂无任务'}
                        </span>
                        <Button
                            variant="primary"
                            icon="users"
                            busy={leadersBusy}
                            disabled={
                                leadersTargetTasks.length === 0 ||
                                (!batchIssueLeaders.length && !batchLeadLeaders.length)
                            }
                            onClick={handleBatchSetLeaders}
                            data-testid="sup-batch-leaders-confirm"
                        >
                            {pickedCount > 0
                                ? `批量应用到已选（${leadersTargetTasks.length} 项）`
                                : `批量应用到当前筛选（${leadersTargetTasks.length} 项）`}
                        </Button>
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
                                        {`候选软删任务（默认保留，按需勾选软删；当前将软删 ${effectiveDeleteCount} 项）`}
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
                            按任务类别（如年度目标任务）、主办部门或关键词筛选并勾选处于「常态推进」的任务，设置截止时间后点击底部按钮发起填报单；发错或改期时可随时在下方一键撤回。
                        </div>
                        <div className="sup-form-highlight" style={{ marginBottom: 12 }}>
                            <Field
                                label="本次填报截止时间"
                                required
                                hint="截止日落在本周日及以内时，立即推入「本周待我处理」与「本周应办」；截止日在未来周时，先进入「全量待我处理 / 全量应办」支持提前填报，到达截止所在周自动推入「本周待我处理」。"
                            >
                                <div style={{ maxWidth: 260 }}>
                                    <DatePickerCn
                                        value={dispatchDeadline}
                                        onChange={setDispatchDeadline}
                                        allowClear={false}
                                        testId="sup-dispatch-deadline"
                                    />
                                </div>
                            </Field>
                        </div>
                        {renderFilterAndPicker('发起填报')}
                    </div>

                    {recentDispatchRevs.length > 0 ? (
                        <div className="sup-section-card" data-testid="sup-dispatch-recent-list">
                            <div className="q-section-head">
                                <span className="q-section-title">近期发起填报记录（支持直接撤回）</span>
                                <Button size="sm" variant="ghost" onClick={() => setTab('history')}>
                                    查看全部记录
                                </Button>
                            </div>
                            <div className="sup-dispatch-recent">
                                {recentDispatchRevs.map((rev) => (
                                    <div key={rev.id} className="sup-mr-snap-card">
                                        <div style={{ display: 'flex', flexDirection: 'column', gap: 4, minWidth: 0, flex: 1 }}>
                                            <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                                                <Tag tone="warn">发起填报</Tag>
                                                <span style={{ fontWeight: 600 }}>{rev.filename || `发起批次 #${rev.id}`}</span>
                                            </div>
                                            <div className="q-cell-meta" style={{ flexWrap: 'wrap' }}>
                                                <span className="sup-meta-seg">{`${uName(rev.created_by)} 发起于 ${fmtTime(rev.created_at)}`}</span>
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
                                                data-testid={`sup-dispatch-withdraw-${rev.id}`}
                                            >
                                                撤回发起
                                            </Button>
                                        ) : null}
                                    </div>
                                ))}
                            </div>
                        </div>
                    ) : null}
                </div>
            ) : tab === 'leaders' ? (
                <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
                    <div className="sup-section-card" data-testid="sup-batch-leaders-panel">
                        <div className="q-section-head">
                            <span className="q-section-title">批量设置任务领导</span>
                        </div>
                        <div className="q-subtle" style={{ marginBottom: 12 }}>
                            适合周月会部署任务等批量立项场景：筛选并勾选目标任务后，在下方选择「任务下达领导」或「分管 / 牵头领导」（留空项保持原配置不变），点击底部按钮统一应用并自动留存快照。
                        </div>
                        <div className="sup-kv-grid" style={{ marginBottom: 14 }}>
                            <Field label="批量设置任务下达领导（可选）">
                                <SerialLeaderPicker
                                    users={personList}
                                    value={batchIssueLeaders}
                                    onChange={setBatchIssueLeaders}
                                    placeholder="留空则保持各任务原有下达领导"
                                    testId="sup-batch-leaders-issue-picker"
                                />
                            </Field>
                            <Field label="批量设置分管 / 牵头领导（可选）">
                                <SerialLeaderPicker
                                    users={personList}
                                    value={batchLeadLeaders}
                                    onChange={setBatchLeadLeaders}
                                    placeholder="留空则保持各支线原有牵头领导"
                                    testId="sup-batch-leaders-lead-picker"
                                />
                            </Field>
                        </div>
                        {renderFilterAndPicker('批量设领导')}
                    </div>
                </div>
            ) : revLoading ? (
                <TableSkeleton rows={4} />
            ) : revisions.length === 0 ? (
                <EmptyState
                    icon="history"
                    title="暂无批量操作记录"
                    desc="执行修订回导、批量发起填报、批量设置领导或批量删除后，系统均会留存完整快照，可在此处随时一键撤回。"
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
