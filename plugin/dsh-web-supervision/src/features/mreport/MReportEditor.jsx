// 1:1 真实公文《月度/周度工作情况汇报》协同编辑器：居中公文抬头 + 完成度汇总条 + 1.2s 防抖静默保存 + 线下 Word 回填 + 提交核对弹窗
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
    Button,
    CollapseBox,
    Combobox,
    copyToClipboard,
    DocumentSurface,
    Drawer,
    EmptyState,
    Field,
    FileDropzone,
    fmtTime,
    HelpTip,
    Icon,
    IconButton,
    InlineNotice,
    instanceApiUrl,
    Modal,
    StatusDot,
    Switch,
    TableSkeleton,
    Tag,
    Textarea,
    useConfirm,
    useToast,
} from '@dsh-web/ui';
import { buildSupDownloadUrl, sanitizeErrorMessage, supApi, supFetchBytes } from '../../app/api.js';
import { useSupData } from '../../app/DataProvider.jsx';
import { downloadBytesAsFile, readFilesAsAttachments, uName } from '../../lib/helpers.js';
import { MREPORT_STATUS_META } from '../../lib/status.js';
import { formatOfficialPeriodSubtitle } from '../../shared/ChineseDateInputs.jsx';

const SYNC_PCT_OPTIONS = [
    { value: '', label: '保持台账原进度%' },
    { value: '25', label: '同步为 25%' },
    { value: '50', label: '同步为 50%' },
    { value: '75', label: '同步为 75%' },
    { value: '90', label: '同步为 90%' },
    { value: '100', label: '同步为 100%' },
];

const CN_CHAPTER_NUMS = ['一', '二', '三', '四', '五', '六', '七', '八'];

function formatChapterHeading(secName, idx) {
    const clean = String(secName || '').replace(/^[一二三四五六七八九十\d]+[、.．]\s*/, '');
    const prefix = CN_CHAPTER_NUMS[idx] || String(idx + 1);
    return `${prefix}、${clean}`;
}

function isPlaceholderSectionText(rawText) {
    const txt = String(rawText || '').trim();
    if (!txt) return true;
    return txt.includes('？？') || txt.includes('XXX');
}

function normalizeFiveColRows(rawRows = [], isWeekly = false, fallbackDeptName = '') {
    const defaultMeetingLabel = isWeekly ? '本周周例会及临时工作' : '上月月度会及临时工作';
    const normalized = rawRows.map((row, idx) => {
        const col1 = String(row.col1 ?? defaultMeetingLabel).trim() || defaultMeetingLabel;
        const isMeeting =
            row.group_kind === 'meeting' ||
            (!row.group_kind &&
                (col1.includes('月度会') || col1.includes('周例会') || col1.includes('临时工作')));
        const groupKind = isMeeting ? 'meeting' : 'annual';
        const col2 = String(row.col2 ?? row['分类'] ?? (isMeeting ? idx + 1 : '重点工作')).trim();
        const col3 = String(row.col3 ?? row['任务内容'] ?? '').trim();
        const col4 = String(row.col4 ?? row['牵头部门（中心）'] ?? row['主办部门'] ?? fallbackDeptName ?? '').trim();
        const col5 = String(row.col5 ?? row['工作进展'] ?? row['配合进展'] ?? '');
        return {
            raw: row,
            rIdx: idx,
            groupKind,
            col1,
            col2,
            col3,
            col4,
            col5,
        };
    });

    const n = normalized.length;
    const col1Spans = new Array(n).fill(1);
    const col2Spans = new Array(n).fill(1);

    for (let i = 0; i < n; i += 1) {
        if (i > 0 && normalized[i].col1 === normalized[i - 1].col1) {
            col1Spans[i] = 0;
        } else {
            let span = 1;
            while (i + span < n && normalized[i + span].col1 === normalized[i].col1) {
                span += 1;
            }
            col1Spans[i] = span;
        }

        if (normalized[i].groupKind === 'annual') {
            if (
                i > 0 &&
                normalized[i - 1].groupKind === 'annual' &&
                normalized[i].col1 === normalized[i - 1].col1 &&
                normalized[i].col2 === normalized[i - 1].col2
            ) {
                col2Spans[i] = 0;
            } else {
                let span2 = 1;
                while (
                    i + span2 < n &&
                    normalized[i + span2].groupKind === 'annual' &&
                    normalized[i + span2].col1 === normalized[i].col1 &&
                    normalized[i + span2].col2 === normalized[i].col2
                ) {
                    span2 += 1;
                }
                col2Spans[i] = span2;
            }
        } else {
            col2Spans[i] = 1;
        }
    }

    return normalized.map((item, idx) => ({
        ...item,
        col1Span: col1Spans[idx],
        col2Span: col2Spans[idx],
    }));
}

export function canUserEditMReport(me, deptId, status) {
    if (!me || !deptId || status === 'submitted' || status === 'merged') return false;
    const did = Number(deptId);
    const isSuper = Boolean(me.inspector || me.sup_admin || me.platform_admin);
    const isHead = (me.dept_head_of || []).includes(did);
    if (status === 'pending_head') {
        return isSuper || isHead;
    }
    if (isSuper) return true;
    return (
        isHead ||
        (me.dept_admin_of || []).includes(did) ||
        (me.member_dept_ids || []).includes(did) ||
        (me.supervisor_dept_ids || []).includes(did)
    );
}

export function MReportEditor({ reportId, me, onClose, onSavedList, onOpenTask }) {
    const toast = useToast();
    const confirm = useConfirm();
    const supCtx = useSupData();
    const previewEditorRef = useRef(null);

    const [storedDetail, setDetail] = useState(null);
    const detail = storedDetail && Number(storedDetail.id) === Number(reportId) ? storedDetail : null;
    const detailSeq = useRef(0);
    const [sections, setSections] = useState({});
    const [tables, setTables] = useState([]);
    const [baseVersion, setBaseVersion] = useState(1);

    const [loading, setLoading] = useState(true);
    const [dirty, setDirty] = useState(false);
    const [isComposing, setIsComposing] = useState(false);
    const [autoSaveStatus, setAutoSaveStatus] = useState(''); // '' | 'saving' | 'saved'
    const [saveBusy, setSaveBusy] = useState(false);
    const [submitBusy, setSubmitBusy] = useState(false);
    const [aiBusy, setAiBusy] = useState(false);
    const [importDocxBusy, setImportDocxBusy] = useState(false);
    const [importModalOpen, setImportModalOpen] = useState(false);

    const [conflictInfo, setConflictInfo] = useState(null);
    const [aiPreviewSections, setAiPreviewSections] = useState(null);
    const [submitModalOpen, setSubmitModalOpen] = useState(false);
    const [syncToLedger, setSyncToLedger] = useState(true);
    const [rejectModalOpen, setRejectModalOpen] = useState(false);
    const [rejectReason, setRejectReason] = useState('');
    const [rejectBusy, setRejectBusy] = useState(false);
    const [reviewBusy, setReviewBusy] = useState(false);
    const [signoffBusy, setSignoffBusy] = useState(false);
    const [returnDraftModalOpen, setReturnDraftModalOpen] = useState(false);
    const [returnDraftReason, setReturnDraftReason] = useState('');
    const [returnDraftBusy, setReturnDraftBusy] = useState(false);
    const [mismatchHints, setMismatchHints] = useState([]);

    // P0-4 部门内经办人素材征集面板状态
    const [inputsPanelOpen, setInputsPanelOpen] = useState(false);
    const [inputsLoading, setInputsLoading] = useState(false);
    const [inputsList, setInputsList] = useState([]);
    const [requestInputsBusy, setRequestInputsBusy] = useState(false);
    const [adoptInputsBusy, setAdoptInputsBusy] = useState(false);

    const [viewMode, setViewMode] = useState('edit');
    const [previewBytes, setPreviewBytes] = useState(null);
    const [previewBusy, setPreviewBusy] = useState(false);
    const [previewErr, setPreviewErr] = useState('');
    const [univerDirty, setUniverDirty] = useState(false);
    const [exportBusy, setExportBusy] = useState(false);
    const [saveLibBusy, setSaveLibBusy] = useState(false);

    const sectionsRef = useRef(sections);
    const tablesRef = useRef(tables);
    const baseVersionRef = useRef(baseVersion);
    const dirtyRef = useRef(dirty);
    const composingRef = useRef(false);
    const autoSaveTimerRef = useRef(null);
    const saveInFlightRef = useRef(null);
    const hasSilentSavedRef = useRef(false);

    sectionsRef.current = sections;
    tablesRef.current = tables;
    dirtyRef.current = dirty;

    const clearAutoSaveTimer = useCallback(() => {
        if (autoSaveTimerRef.current) {
            clearTimeout(autoSaveTimerRef.current);
            autoSaveTimerRef.current = null;
        }
    }, []);

    useEffect(() => {
        return () => {
            clearAutoSaveTimer();
        };
    }, [clearAutoSaveTimer]);

    const taskCodeLookup = useMemo(() => {
        const m = new Map();
        for (const t of supCtx?.tasks || []) {
            if (t.code) m.set(String(t.code).toUpperCase(), t.id);
            if (t.display_code) m.set(String(t.display_code).toUpperCase(), t.id);
        }
        return m;
    }, [supCtx?.tasks]);

    const loadDetail = useCallback(async () => {
        if (!reportId) return;
        clearAutoSaveTimer();
        const seq = ++detailSeq.current;
        const requestedId = reportId;
        setLoading(true);
        setConflictInfo(null);
        setAutoSaveStatus('');
        try {
            const d = await supApi(`/mreports/${requestedId}`);
            if (seq !== detailSeq.current) return;
            if (Number(d.id) !== Number(requestedId)) return;
            const nextVer = Number(d.version || 1);
            baseVersionRef.current = nextVer;
            sectionsRef.current = d.sections || {};
            tablesRef.current = d.tables || [];
            dirtyRef.current = false;
            setDetail(d);
            setSections(d.sections || {});
            setTables(d.tables || []);
            setBaseVersion(nextVer);
            setDirty(false);
        } catch (err) {
            if (seq !== detailSeq.current) return;
            setDetail((prev) => (prev && Number(prev.id) === Number(requestedId) ? prev : null));
            toast?.(err.message || '加载汇报详情失败', 'danger');
        } finally {
            if (seq === detailSeq.current) setLoading(false);
        }
    }, [reportId, toast, clearAutoSaveTimer]);

    const loadInputs = useCallback(
        async ({ silent = false } = {}) => {
            if (!reportId) return;
            if (!silent) setInputsLoading(true);
            try {
                const res = await supApi(`/mreports/${reportId}/inputs`);
                setInputsList(Array.isArray(res?.inputs) ? res.inputs : []);
            } catch {
                if (!silent) setInputsList([]);
            } finally {
                if (!silent) setInputsLoading(false);
            }
        },
        [reportId],
    );

    useEffect(() => {
        setViewMode('edit');
        setPreviewBytes(null);
        setPreviewErr('');
        setUniverDirty(false);
        setSubmitModalOpen(false);
        setImportModalOpen(false);
        setReturnDraftModalOpen(false);
        setReturnDraftReason('');
        setMismatchHints([]);
        setInputsPanelOpen(false);
        setInputsList([]);
        hasSilentSavedRef.current = false;
        previewEditorRef.current = null;
        loadDetail();
    }, [loadDetail]);

    const isInspector = Boolean(me?.inspector);
    const canManagePeriod = Boolean(isInspector || me?.sup_admin || me?.platform_admin);
    const deptIdNum = Number(detail?.dept_id || 0);
    const isDeptHeadHere = Boolean(deptIdNum && (me?.dept_head_of || []).includes(deptIdNum));
    const isDeptAdminHere = Boolean(deptIdNum && (me?.dept_admin_of || []).includes(deptIdNum));
    const canManageDeptReport = Boolean(
        detail && detail.can_edit !== false && (canManagePeriod || isDeptHeadHere || isDeptAdminHere),
    );
    const isPureDeptAdmin = Boolean(
        detail && detail.can_edit !== false && isDeptAdminHere && !isDeptHeadHere && !canManagePeriod,
    );
    const isLocked = detail?.status === 'submitted' || detail?.status === 'merged';
    const isPendingHead = detail?.status === 'pending_head';
    const canEdit = Boolean(
        detail && detail.can_edit !== false && canUserEditMReport(me, detail.dept_id, detail.status),
    );
    const canSubmit = Boolean(
        detail &&
            detail.can_edit !== false &&
            !isLocked &&
            !isPendingHead &&
            canManageDeptReport,
    );
    const canHeadSignoff = Boolean(
        detail &&
            detail.can_edit !== false &&
            isPendingHead &&
            (isDeptHeadHere || canManagePeriod),
    );

    useEffect(() => {
        if (detail?.id && canManageDeptReport) {
            loadInputs({ silent: true });
        }
    }, [detail?.id, canManageDeptReport, loadInputs]);

    const effPeriodKey = detail?.period || detail?.month || '';
    const isWeekly =
        detail?.period_type === 'weekly' || String(effPeriodKey).toUpperCase().includes('-W');
    const docMainTitle = isWeekly ? '周度工作情况汇报' : '月度工作情况汇报';
    const docSubtitle =
        detail?.period_subtitle ||
        formatOfficialPeriodSubtitle(isWeekly ? 'weekly' : 'monthly', effPeriodKey);
    const docxFileName = detail
        ? `${String(detail.dept_name || '部门').replace(/[<>:"/\\|?*]+/g, '_')}_${effPeriodKey ? `${effPeriodKey}_` : ''}${docMainTitle}.docx`
        : `${docMainTitle}.docx`;

    const saveDraft = useCallback(
        async (
            overrideSections = sectionsRef.current,
            overrideTables = tablesRef.current,
            { silent = false } = {},
        ) => {
            clearAutoSaveTimer();
            if (saveInFlightRef.current) {
                await saveInFlightRef.current;
            }
            const run = (async () => {
                if (silent) {
                    setAutoSaveStatus('saving');
                } else {
                    setSaveBusy(true);
                }
                setConflictInfo(null);
                try {
                    const res = await supApi(`/mreports/${reportId}`, {
                        method: 'PUT',
                        body: {
                            sections: overrideSections,
                            tables: overrideTables,
                            base_version: baseVersionRef.current,
                        },
                    });
                    const nextVer = Number(res.version || baseVersionRef.current + 1);
                    baseVersionRef.current = nextVer;
                    setBaseVersion(nextVer);
                    if (!silent && res.sections) {
                        sectionsRef.current = res.sections;
                        setSections(res.sections);
                    }
                    setDetail((d) =>
                        d
                            ? {
                                  ...d,
                                  status: d.status === 'draft' ? 'editing' : d.status,
                                  stats: res.stats ?? d.stats,
                              }
                            : d,
                    );
                    const noNewerLocalEdits =
                        sectionsRef.current === overrideSections &&
                        tablesRef.current === overrideTables;
                    if (noNewerLocalEdits || !silent) {
                        dirtyRef.current = false;
                        setDirty(false);
                    }
                    if (silent) {
                        setAutoSaveStatus('saved');
                        hasSilentSavedRef.current = true;
                    } else {
                        setAutoSaveStatus('');
                        hasSilentSavedRef.current = false;
                        toast?.(`草稿已保存（v${nextVer}）`);
                        if (onSavedList) onSavedList();
                    }
                    return true;
                } catch (err) {
                    setAutoSaveStatus('');
                    if (err.status === 409 && err.payload?.code === 'conflict') {
                        setConflictInfo(err.payload);
                    } else if (!silent) {
                        toast?.(err.message || '保存汇报失败', 'danger');
                    }
                    return false;
                } finally {
                    if (!silent) setSaveBusy(false);
                }
            })();
            saveInFlightRef.current = run;
            try {
                return await run;
            } finally {
                if (saveInFlightRef.current === run) {
                    saveInFlightRef.current = null;
                }
            }
        },
        [reportId, toast, onSavedList, clearAutoSaveTimer],
    );

    const flushPendingAutoSave = useCallback(async () => {
        clearAutoSaveTimer();
        if (saveInFlightRef.current) {
            const ok = await saveInFlightRef.current;
            if (!ok) return false;
        }
        if (dirtyRef.current && canEdit) {
            return await saveDraft(sectionsRef.current, tablesRef.current, { silent: true });
        }
        return true;
    }, [canEdit, clearAutoSaveTimer, saveDraft]);

    // 1.2s 防抖静默自动保存（守护中文输入法 isComposing 期间不抢跑、不掉焦点）
    useEffect(() => {
        if (
            !canEdit ||
            !dirty ||
            viewMode !== 'edit' ||
            isComposing ||
            Boolean(conflictInfo) ||
            loading ||
            !detail
        ) {
            return undefined;
        }
        clearAutoSaveTimer();
        autoSaveTimerRef.current = setTimeout(() => {
            autoSaveTimerRef.current = null;
            if (!composingRef.current && dirtyRef.current) {
                saveDraft(sectionsRef.current, tablesRef.current, { silent: true });
            }
        }, 1200);
        return () => {
            clearAutoSaveTimer();
        };
    }, [
        canEdit,
        dirty,
        viewMode,
        isComposing,
        conflictInfo,
        loading,
        detail,
        sections,
        tables,
        clearAutoSaveTimer,
        saveDraft,
    ]);

    const handleCloseDrawer = useCallback(() => {
        clearAutoSaveTimer();
        if (hasSilentSavedRef.current && onSavedList) {
            hasSilentSavedRef.current = false;
            onSavedList();
        }
        if (onClose) onClose();
    }, [clearAutoSaveTimer, onClose, onSavedList]);

    const handleCompositionStart = () => {
        composingRef.current = true;
        setIsComposing(true);
    };

    const handleCompositionEnd = () => {
        composingRef.current = false;
        setIsComposing(false);
    };

    const handleImportDocxFiles = async (files) => {
        const picked = files?.[0];
        if (!picked) return;
        clearAutoSaveTimer();
        setImportDocxBusy(true);
        try {
            const [att] = await readFilesAsAttachments([picked]);
            if (!att?.file_data) {
                throw new Error('未能读取所选 Word 文件内容');
            }
            const res = await supApi(`/mreports/${reportId}/import-docx`, {
                method: 'POST',
                body: {
                    file_name: att.file_name,
                    file_data: att.file_data,
                },
            });
            const nextSections = res.sections || sectionsRef.current;
            const nextTables = res.tables || tablesRef.current;
            const nextVer = Number(res.version || baseVersionRef.current + 1);
            sectionsRef.current = nextSections;
            tablesRef.current = nextTables;
            baseVersionRef.current = nextVer;
            dirtyRef.current = false;
            setSections(nextSections);
            setTables(nextTables);
            setBaseVersion(nextVer);
            setDirty(false);
            setAutoSaveStatus('');
            setDetail((d) =>
                d
                    ? {
                          ...d,
                          status: res.status || (d.status === 'draft' ? 'editing' : d.status),
                          stats: res.stats ?? res.stats_text ?? d.stats,
                      }
                    : d,
            );
            const secCnt = Number(
                res.matched_sections ??
                    res.matched_sections_count ??
                    res.updated_sections_count ??
                    res.sections_updated ??
                    res.sections_count ??
                    res.stats?.matched_sections ??
                    0,
            );
            const rowCnt = Number(
                res.matched_rows ??
                    res.matched_rows_count ??
                    res.updated_rows_count ??
                    res.rows_updated ??
                    res.progress_count ??
                    res.tables_matched_count ??
                    res.stats?.matched_rows ??
                    0,
            );
            setImportModalOpen(false);
            toast?.(`已从 Word 回填 ${secCnt} 个章节、${rowCnt} 项附表进展`);
            if (onSavedList) onSavedList();
        } catch (err) {
            toast?.(err.message || '导入线下 Word 回填失败', 'danger');
        } finally {
            setImportDocxBusy(false);
        }
    };

    const handleAiDraftPreview = async () => {
        setAiBusy(true);
        try {
            const flushed = await flushPendingAutoSave();
            if (!flushed) return;
            const res = await supApi(`/mreports/${reportId}/ai-draft`, {
                method: 'POST',
                body: { preview_only: true },
            });
            setAiPreviewSections(res.sections || {});
            toast?.('已生成智能汇编预览，核对无误后点击「采纳覆盖草稿」生效');
        } catch (err) {
            toast?.(err.message || '智能汇编调用失败，请重试', 'danger');
        } finally {
            setAiBusy(false);
        }
    };

    const handleAdoptAiPreview = async () => {
        if (!aiPreviewSections) return;
        const merged = { ...sectionsRef.current, ...aiPreviewSections };
        sectionsRef.current = merged;
        setSections(merged);
        setAiPreviewSections(null);
        dirtyRef.current = true;
        setDirty(true);
        await saveDraft(merged, tablesRef.current, { silent: false });
    };

    const handleOpenSubmitModal = async () => {
        if (viewMode === 'preview' && univerDirty && confirm) {
            const ok = await confirm({
                title: '版式预览微调尚未导出归档',
                body: '正式提交将归档当前结构化四章与附表数据；若您在在线版式中做了排版微调，建议先点击右上角「导出 Word」或「存入资料库」保留定稿。是否继续提交汇报？',
                confirmText: '继续提交',
                cancelText: '先导出定稿',
            });
            if (!ok) return;
        }
        const flushed = await flushPendingAutoSave();
        if (!flushed) return;
        setSyncToLedger(true);
        setSubmitModalOpen(true);
    };

    const handleConfirmSubmitReport = async () => {
        setSubmitBusy(true);
        try {
            const flushed = await flushPendingAutoSave();
            if (!flushed) return;
            const res = await supApi(`/mreports/${reportId}/submit`, {
                method: 'POST',
                body: {
                    action: 'submit',
                    sync_to_ledger: syncToLedger,
                },
            });
            setSubmitModalOpen(false);
            hasSilentSavedRef.current = false;
            const hints = Array.isArray(res?.status_mismatch_hints) ? res.status_mismatch_hints : [];
            setMismatchHints(hints);
            if (res?.status === 'pending_head') {
                toast?.('已按部门审签策略呈交本部门负责人审签');
            } else if (hints.length > 0) {
                toast?.(
                    `部门${isWeekly ? '周报' : '月报'}已提交；检测到 ${hints.length} 项文字进展提及办结但台账仍为推进中，请同步更新台账状态`,
                );
            } else {
                toast?.(
                    syncToLedger
                        ? `部门${isWeekly ? '周报' : '月报'}已确认提交，微调进展已同步回写台账`
                        : `部门${isWeekly ? '周报' : '月报'}已确认提交`,
                );
            }
            await loadDetail();
            if (onSavedList) onSavedList();
        } catch (err) {
            toast?.(err.message || '提交汇报失败', 'danger');
        } finally {
            setSubmitBusy(false);
        }
    };

    const handleSubmitForHeadReview = async () => {
        setReviewBusy(true);
        try {
            const flushed = await flushPendingAutoSave();
            if (!flushed) return;
            await supApi(`/mreports/${reportId}/submit`, {
                method: 'POST',
                body: { action: 'submit_review' },
            });
            hasSilentSavedRef.current = false;
            toast?.('已呈交本部门负责人审签');
            await loadDetail();
            if (onSavedList) onSavedList();
        } catch (err) {
            toast?.(err.message || '呈交主任审签失败', 'danger');
        } finally {
            setReviewBusy(false);
        }
    };

    const handleHeadApproveSignoff = async () => {
        setSignoffBusy(true);
        try {
            const flushed = await flushPendingAutoSave();
            if (!flushed) return;
            const res = await supApi(`/mreports/${reportId}/submit`, {
                method: 'POST',
                body: {
                    action: 'approve_signoff',
                    sync_to_ledger: true,
                },
            });
            hasSilentSavedRef.current = false;
            const hints = Array.isArray(res?.status_mismatch_hints) ? res.status_mismatch_hints : [];
            setMismatchHints(hints);
            if (hints.length > 0) {
                toast?.(
                    `主任签发完成并已上报；另有 ${hints.length} 项文字进展提及办结但台账尚未完结，已向责任支线发送提醒`,
                );
            } else {
                toast?.(`已签发上报本部门${isWeekly ? '周报' : '月报'}并同步回写督办台账`);
            }
            await loadDetail();
            if (onSavedList) onSavedList();
        } catch (err) {
            toast?.(err.message || '主任签发上报失败', 'danger');
        } finally {
            setSignoffBusy(false);
        }
    };

    const handleConfirmReturnDraft = async () => {
        if (!returnDraftReason.trim()) {
            toast?.('请填写退回综合员补充修改的具体意见', 'danger');
            return;
        }
        setReturnDraftBusy(true);
        try {
            await supApi(`/mreports/${reportId}/submit`, {
                method: 'POST',
                body: {
                    action: 'return_draft',
                    reason: returnDraftReason.trim(),
                    comment: returnDraftReason.trim(),
                },
            });
            setReturnDraftModalOpen(false);
            setReturnDraftReason('');
            toast?.('已退回本部门综合员补充修改');
            await loadDetail();
            if (onSavedList) onSavedList();
        } catch (err) {
            toast?.(err.message || '退回修改失败', 'danger');
        } finally {
            setReturnDraftBusy(false);
        }
    };

    const handleToggleInputsPanel = () => {
        setInputsPanelOpen((prev) => {
            const next = !prev;
            if (next) {
                loadInputs();
            }
            return next;
        });
    };

    const handleRequestInputs = async () => {
        setRequestInputsBusy(true);
        try {
            const res = await supApi(`/mreports/${reportId}/inputs/request`, {
                method: 'POST',
                body: {},
            });
            if (Array.isArray(res?.inputs)) {
                setInputsList(res.inputs);
            } else {
                await loadInputs();
            }
            const cnt = Number(res?.requested_count ?? res?.inputs?.length ?? 0);
            toast?.(
                cnt > 0
                    ? `已向 ${cnt} 名本部门经办人下发本期素材征集待办`
                    : '本部门本期暂无关联具体执行人可征集素材',
            );
        } catch (err) {
            toast?.(err.message || '发起经办人素材征集失败', 'danger');
        } finally {
            setRequestInputsBusy(false);
        }
    };

    const adoptableInputIds = useMemo(
        () =>
            (inputsList || [])
                .filter((inp) => inp?.status === 'submitted' && inp?.id != null)
                .map((inp) => inp.id),
        [inputsList],
    );

    const handleAdoptInputs = async () => {
        if (!adoptableInputIds.length) return;
        setAdoptInputsBusy(true);
        try {
            const flushed = await flushPendingAutoSave();
            if (!flushed) return;
            await supApi(`/mreports/${reportId}/inputs/adopt`, {
                method: 'POST',
                body: {
                    input_ids: adoptableInputIds,
                    append_next_plan: true,
                },
            });
            toast?.(`已一键采纳 ${adoptableInputIds.length} 名经办人回传素材入稿`);
            await Promise.all([loadDetail(), loadInputs()]);
            if (onSavedList) onSavedList();
        } catch (err) {
            toast?.(err.message || '采纳经办人素材失败', 'danger');
        } finally {
            setAdoptInputsBusy(false);
        }
    };

    const handleConfirmReject = async () => {
        if (!rejectReason.trim()) {
            toast?.('退回重编必须填写退回原因', 'danger');
            return;
        }
        setRejectBusy(true);
        try {
            await supApi(`/mreports/${reportId}/reject`, {
                method: 'POST',
                body: { reason: rejectReason.trim() },
            });
            setRejectModalOpen(false);
            setRejectReason('');
            toast?.('已退回该部门重新修改');
            await loadDetail();
            if (onSavedList) onSavedList();
        } catch (err) {
            toast?.(err.message || '退回失败', 'danger');
        } finally {
            setRejectBusy(false);
        }
    };

    // 第 5 列「工作进展」行内微调同步回写 row.col5 与 row['工作进展']
    const updateProgressCell = (tIdx, rIdx, val, composingNow = false) => {
        if (composingNow) {
            composingRef.current = true;
            if (!isComposing) setIsComposing(true);
        }
        dirtyRef.current = true;
        setDirty(true);
        setTables((prev) => {
            const next = prev.map((tb, ti) => {
                if (ti !== tIdx) return tb;
                return {
                    ...tb,
                    rows: (tb.rows || []).map((row, ri) => {
                        if (ri !== rIdx) return row;
                        const nextRow = {
                            ...row,
                            col5: val,
                            工作进展: val,
                        };
                        if ('配合进展' in row) nextRow.配合进展 = val;
                        return nextRow;
                    }),
                };
            });
            tablesRef.current = next;
            return next;
        });
    };

    const updateRowSyncPct = (tIdx, rIdx, rawPct) => {
        dirtyRef.current = true;
        setDirty(true);
        setTables((prev) => {
            const next = prev.map((tb, ti) => {
                if (ti !== tIdx) return tb;
                return {
                    ...tb,
                    rows: (tb.rows || []).map((row, ri) => {
                        if (ri !== rIdx) return row;
                        const nextRow = { ...row };
                        if (rawPct === '' || rawPct == null) {
                            delete nextRow.sync_pct;
                        } else {
                            nextRow.sync_pct = Number(rawPct);
                        }
                        return nextRow;
                    }),
                };
            });
            tablesRef.current = next;
            return next;
        });
    };

    const loadExportPreviewBytes = async () => {
        setPreviewBusy(true);
        setPreviewErr('');
        setUniverDirty(false);
        previewEditorRef.current = null;
        try {
            const bytes = await supFetchBytes(`/mreports/${reportId}/export`);
            setPreviewBytes(bytes);
        } catch (err) {
            setPreviewErr(sanitizeErrorMessage(err, '生成公文版式预览失败，请点击重试'));
        } finally {
            setPreviewBusy(false);
        }
    };

    const handleToggleLayoutPreview = async () => {
        if (viewMode === 'preview') {
            if (univerDirty && confirm) {
                const ok = await confirm({
                    title: '返回协同编辑将重置版式微调',
                    body: '您在在线版式预览中的排版或文字微调尚未导出或存入资料库，返回结构化表单编辑后这些微调不会回写。是否继续返回？',
                    confirmText: '继续返回',
                    cancelText: '留在本页导出',
                    tone: 'danger',
                });
                if (!ok) return;
            }
            setUniverDirty(false);
            previewEditorRef.current = null;
            setViewMode('edit');
            return;
        }
        const saved = await flushPendingAutoSave();
        if (!saved) return;
        setViewMode('preview');
        await loadExportPreviewBytes();
    };

    const handleExportWord = async () => {
        if (viewMode === 'preview' && (previewEditorRef.current || previewBytes)) {
            setExportBusy(true);
            try {
                const outBytes = previewEditorRef.current
                    ? await previewEditorRef.current.flush()
                    : previewBytes;
                downloadBytesAsFile(outBytes, docxFileName);
                setPreviewBytes(outBytes);
                setUniverDirty(false);
                toast?.(`已导出当前版式文稿「${docxFileName}」`);
            } catch (err) {
                toast?.(sanitizeErrorMessage(err, '导出当前版式 Word 失败，请重试'), 'danger');
            } finally {
                setExportBusy(false);
            }
            return;
        }
        const saved = await flushPendingAutoSave();
        if (!saved) return;
        window.open(buildSupDownloadUrl(`/mreports/${reportId}/export`), '_blank', 'noopener');
    };

    const handleSaveToLibrary = async () => {
        if (!previewEditorRef.current && !previewBytes) return;
        setSaveLibBusy(true);
        try {
            const outBytes = previewEditorRef.current
                ? await previewEditorRef.current.flush()
                : previewBytes;
            const blob = new Blob([outBytes], {
                type: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
            });
            const qs = new URLSearchParams({
                parentPath: '个人上传与笔记',
                filename: docxFileName,
            });
            const resp = await fetch(instanceApiUrl(`api/dsh-web-library/upload?${qs.toString()}`), {
                method: 'POST',
                credentials: 'same-origin',
                headers: {
                    'content-type': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
                },
                body: blob,
            });
            const data = await resp.json().catch(() => ({}));
            if (!resp.ok || data?.ok === false) {
                throw new Error(data?.error || data?.message || `存入资料库失败（HTTP ${resp.status}）`);
            }
            setPreviewBytes(outBytes);
            setUniverDirty(false);
            toast?.(`已存入个人资料库「${data?.file?.relPath || `个人上传与笔记/${docxFileName}`}」`);
        } catch (err) {
            toast?.(sanitizeErrorMessage(err, '存入个人资料库失败，请稍后重试'), 'danger');
        } finally {
            setSaveLibBusy(false);
        }
    };

    const copyLocalDraft = () => {
        const text = Object.entries(sections)
            .map(([k, v]) => `【${k}】\n${v}`)
            .join('\n\n');
        copyToClipboard(text).then((ok) => {
            if (ok) {
                toast?.('已复制本地草稿全文至剪贴板');
            } else {
                toast?.('当前浏览器暂不支持自动复制，请手动全选复制', 'danger');
            }
        });
    };

    const stMeta = detail
        ? MREPORT_STATUS_META[detail.status] ||
          (detail.status === 'pending_head'
              ? { label: '待主任签发', tone: 'warn' }
              : { label: detail.status, tone: 'idle' })
        : null;
    const inputsCounts = useMemo(() => {
        let submitted = 0;
        let adopted = 0;
        for (const it of inputsList || []) {
            if (it?.status === 'submitted') submitted += 1;
            else if (it?.status === 'adopted') adopted += 1;
        }
        return { total: (inputsList || []).length, submitted, adopted };
    }, [inputsList]);
    const sectionOrder = useMemo(
        () => detail?.section_order || Object.keys(sections),
        [detail?.section_order, sections],
    );

    const completionStats = useMemo(() => {
        const totalSections = sectionOrder.length;
        let filledSections = 0;
        const emptySectionNames = [];
        sectionOrder.forEach((secName, idx) => {
            if (!isPlaceholderSectionText(sections[secName])) {
                filledSections += 1;
            } else {
                emptySectionNames.push(formatChapterHeading(secName, idx));
            }
        });

        let totalProgress = 0;
        let filledProgress = 0;
        const emptyProgressRows = [];
        for (const tb of tables || []) {
            const isCoop = tb.role_kind === 'coop' || String(tb.name || '').includes('配合');
            const rawRows = tb.rows || [];
            if (isCoop && rawRows.length === 0) continue;
            for (const row of rawRows) {
                totalProgress += 1;
                const val = String(row.col5 ?? row['工作进展'] ?? row['配合进展'] ?? '').trim();
                if (val) {
                    filledProgress += 1;
                } else {
                    emptyProgressRows.push({
                        code: row.display_code || row._code || '',
                        title: String(row.col3 ?? row['任务内容'] ?? '未命名事项').trim(),
                    });
                }
            }
        }
        const denom = totalSections + totalProgress;
        const overallPct =
            denom > 0
                ? Math.min(100, Math.round(((filledSections + filledProgress) / denom) * 100))
                : 100;

        return {
            filledSections,
            totalSections,
            emptySectionNames,
            filledProgress,
            totalProgress,
            emptyProgressRows,
            overallPct,
        };
    }, [sectionOrder, sections, tables]);

    const resolveRowTaskId = (rawRow) => {
        if (rawRow?.task_id) return Number(rawRow.task_id);
        const cd = String(rawRow?._code || rawRow?.display_code || '').trim().toUpperCase();
        if (cd && taskCodeLookup.has(cd)) return taskCodeLookup.get(cd);
        return null;
    };

    const canRejectReport = Boolean(
        detail &&
            canManagePeriod &&
            (detail.status === 'submitted' || detail.status === 'merged'),
    );

    return (
        <>
            <Drawer
                open={Boolean(reportId)}
                size="l"
                eyebrow={detail ? `${effPeriodKey} 期 · 版本 v${baseVersion}` : '加载中…'}
                title={detail ? `${detail.dept_name} · ${docMainTitle}` : '部门工作情况汇报'}
                holdBar={
                    stMeta ? (
                        <div style={{ display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
                            <StatusDot tone={stMeta.tone} label={stMeta.label} />
                            {detail?.stats ? <span className="q-subtle">{detail.stats}</span> : null}
                            {autoSaveStatus === 'saving' ? (
                                <span
                                    className="sup-autosave-pill"
                                    data-state={autoSaveStatus}
                                    role="status"
                                    aria-live="polite"
                                    data-testid="sup-mr-autosave-status"
                                >
                                    <span className="sup-autosave-pill__dot" aria-hidden="true" />
                                    <span>自动保存中…</span>
                                </span>
                            ) : autoSaveStatus === 'saved' && !dirty ? (
                                <span
                                    className="sup-autosave-pill"
                                    data-state={autoSaveStatus}
                                    role="status"
                                    aria-live="polite"
                                    data-testid="sup-mr-autosave-status"
                                >
                                    <Icon name="check" size={13} />
                                    <span>{`已自动保存 v${baseVersion}`}</span>
                                </span>
                            ) : null}
                        </div>
                    ) : null
                }
                tools={
                    detail ? (
                        <>
                            {canEdit && viewMode !== 'preview' ? (
                                <>
                                    {canManageDeptReport ? (
                                        <Button
                                            size="sm"
                                            variant={inputsPanelOpen ? 'primary' : 'secondary'}
                                            icon="users"
                                            disabled={saveBusy || submitBusy || aiBusy || importDocxBusy}
                                            onClick={handleToggleInputsPanel}
                                            data-testid="sup-mr-collect-inputs-btn"
                                        >
                                            {inputsCounts.total > 0
                                                ? `征集经办人素材 (${inputsCounts.submitted + inputsCounts.adopted}/${inputsCounts.total})`
                                                : '征集经办人素材'}
                                        </Button>
                                    ) : null}
                                    <Button
                                        size="sm"
                                        variant="secondary"
                                        icon="upload"
                                        busy={importDocxBusy}
                                        disabled={saveBusy || submitBusy || aiBusy}
                                        onClick={() => setImportModalOpen(true)}
                                        data-testid="sup-mr-import-docx-btn"
                                    >
                                        导入 Word 回填
                                    </Button>
                                    <Button
                                        size="sm"
                                        variant="secondary"
                                        icon="penLine"
                                        busy={aiBusy}
                                        disabled={saveBusy || submitBusy || importDocxBusy}
                                        onClick={handleAiDraftPreview}
                                        data-testid="sup-mr-ai-btn"
                                    >
                                        智能分类汇编
                                    </Button>
                                </>
                            ) : null}
                            <Button
                                size="sm"
                                variant={viewMode === 'preview' ? 'primary' : 'secondary'}
                                icon={viewMode === 'preview' ? 'penLine' : 'file'}
                                busy={previewBusy}
                                disabled={saveBusy || submitBusy || exportBusy || saveLibBusy || importDocxBusy}
                                onClick={handleToggleLayoutPreview}
                                data-testid="sup-mr-preview-btn"
                            >
                                {viewMode === 'preview' ? '返回协同编辑' : '版式预览'}
                            </Button>
                            {viewMode === 'preview' && canEdit && previewBytes ? (
                                <Button
                                    size="sm"
                                    variant="secondary"
                                    icon="folder"
                                    busy={saveLibBusy}
                                    disabled={previewBusy || exportBusy || submitBusy}
                                    onClick={handleSaveToLibrary}
                                    data-testid="sup-mr-save-lib-btn"
                                >
                                    存入资料库
                                </Button>
                            ) : null}
                            <Button
                                size="sm"
                                variant="secondary"
                                icon="download"
                                busy={exportBusy}
                                disabled={previewBusy || saveBusy || saveLibBusy || importDocxBusy}
                                onClick={handleExportWord}
                                data-testid="sup-mr-export-btn"
                            >
                                导出 Word
                            </Button>
                        </>
                    ) : null
                }
                footer={
                    detail ? (
                        <>
                            {canRejectReport ? (
                                <Button
                                    variant="danger"
                                    onClick={() => setRejectModalOpen(true)}
                                    data-testid="sup-mr-reject-btn"
                                >
                                    退回重编
                                </Button>
                            ) : null}
                            <div style={{ flex: 1 }} />
                            {canEdit && viewMode !== 'preview' ? (
                                <Button
                                    variant="secondary"
                                    busy={saveBusy}
                                    disabled={submitBusy || reviewBusy || signoffBusy || aiBusy || importDocxBusy}
                                    onClick={() => saveDraft(sectionsRef.current, tablesRef.current, { silent: false })}
                                    data-testid="sup-mr-save-btn"
                                >
                                    保存草稿
                                </Button>
                            ) : null}
                            {canSubmit && isPureDeptAdmin ? (
                                <Button
                                    variant="secondary"
                                    icon="send"
                                    busy={reviewBusy}
                                    disabled={saveBusy || submitBusy || aiBusy || importDocxBusy}
                                    onClick={handleSubmitForHeadReview}
                                    data-testid="sup-mr-submit-review-btn"
                                >
                                    呈主任审签
                                </Button>
                            ) : null}
                            {canSubmit ? (
                                <Button
                                    variant="primary"
                                    icon="check"
                                    busy={submitBusy}
                                    disabled={saveBusy || reviewBusy || aiBusy || importDocxBusy}
                                    onClick={handleOpenSubmitModal}
                                    data-testid="sup-mr-submit-btn"
                                >
                                    确认提交
                                </Button>
                            ) : null}
                            {canHeadSignoff ? (
                                <>
                                    <Button
                                        variant="secondary"
                                        disabled={signoffBusy || saveBusy}
                                        onClick={() => setReturnDraftModalOpen(true)}
                                        data-testid="sup-mr-return-draft-btn"
                                    >
                                        退回综合员修改
                                    </Button>
                                    <Button
                                        variant="primary"
                                        icon="check"
                                        busy={signoffBusy}
                                        disabled={saveBusy || aiBusy || importDocxBusy}
                                        onClick={handleHeadApproveSignoff}
                                        data-testid="sup-mr-head-approve-btn"
                                    >
                                        主任签发上报
                                    </Button>
                                </>
                            ) : null}
                        </>
                    ) : null
                }
                dirty={dirty || univerDirty}
                onClose={handleCloseDrawer}
                testId="sup-mreport-editor"
            >
                {(loading || (storedDetail && !detail)) && !detail ? (
                    <TableSkeleton rows={5} />
                ) : !detail ? (
                    <EmptyState
                        icon="alert"
                        title="未找到该期汇报记录"
                        desc="该期部门汇报可能已被移除或当前账号不在可见部门范围内。"
                    />
                ) : viewMode === 'preview' ? (
                    <div
                        style={{
                            height: 'calc(100vh - var(--q-top-banner-h, 0px) - 250px)',
                            minHeight: 420,
                            display: 'flex',
                            flexDirection: 'column',
                        }}
                    >
                        {previewBusy ? (
                            <div
                                style={{ display: 'flex', flexDirection: 'column', gap: 12, padding: '16px 0' }}
                                role="status"
                                aria-live="polite"
                                data-testid="sup-mr-preview-loading"
                            >
                                <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                                    <StatusDot tone="active" />
                                    <span className="q-subtle">
                                        {`正在生成《${detail.dept_name} · ${docMainTitle}》标准公文在线版式…`}
                                    </span>
                                </div>
                                <TableSkeleton rows={6} />
                            </div>
                        ) : previewErr ? (
                            <EmptyState
                                icon="alert"
                                title="公文版式预览生成失败"
                                desc={previewErr}
                                action={
                                    <Button size="sm" onClick={loadExportPreviewBytes}>
                                        重试
                                    </Button>
                                }
                            />
                        ) : previewBytes ? (
                            <DocumentSurface
                                bytes={previewBytes}
                                title={docxFileName}
                                readOnly={!canEdit}
                                editorRef={previewEditorRef}
                                onDirty={setUniverDirty}
                                testId="sup-mr-doc-surface"
                            />
                        ) : null}
                    </div>
                ) : (
                    <div style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
                        {(detail.status === 'rejected' || detail.status === 'editing') && detail.reject_reason ? (
                            <InlineNotice
                                tone="danger"
                                title={detail.status === 'rejected' ? '督办专责退回修改意见' : '部门负责人审阅退回意见'}
                            >
                                {detail.reject_reason}
                            </InlineNotice>
                        ) : null}

                        {detail.status === 'pending_head' ? (
                            <InlineNotice
                                tone="warn"
                                title="当前汇报正在等待本部门负责人审阅签发"
                                testId="sup-mr-pending-head-notice"
                            >
                                {canHeadSignoff
                                    ? '您可直接修订正文与附表，核对无误后点击右下角「主任签发上报」正式入列，或点击「退回综合员修改」。'
                                    : '已呈交本部门负责人审签，审签通过后自动正式上报督办汇总。'}
                            </InlineNotice>
                        ) : null}

                        {mismatchHints.length > 0 ? (
                            <InlineNotice
                                tone="warn"
                                title={`检测到 ${mismatchHints.length} 项文字进展已提及办结，而督办台账支线仍处于推进中`}
                                testId="sup-mr-mismatch-notice"
                            >
                                系统已向对应事项责任支线写入台账联动提醒，请执行人在督办台账提交 100% 办结报审以保持口径一致。
                            </InlineNotice>
                        ) : null}

                        {conflictInfo ? (
                            <InlineNotice
                                tone="danger"
                                title="检测到多人协同版本冲突"
                                action={
                                    <div style={{ display: 'flex', gap: 8 }}>
                                        <Button size="sm" variant="ghost" icon="copy" onClick={copyLocalDraft}>
                                            复制我的草稿
                                        </Button>
                                        <Button size="sm" variant="primary" onClick={loadDetail}>
                                            {`加载最新版本（v${conflictInfo.current_version}）`}
                                        </Button>
                                    </div>
                                }
                            >
                                {conflictInfo.error || '当前汇报已被其他协作者更新，请先加载最新版本后再合并修改。'}
                            </InlineNotice>
                        ) : null}

                        {/* 1:1 真实公文居中抬头区 */}
                        <div className="sup-doc-header" data-testid="sup-mr-doc-header">
                            <h3 className="sup-doc-header__title">{docMainTitle}</h3>
                            <div className="sup-doc-header__sub">{docSubtitle}</div>
                            <div className="sup-doc-header__dept">{detail.dept_name}</div>
                        </div>

                        {/* 完成度紧凑汇总条 */}
                        <div className="sup-mr-completion-strip" data-testid="sup-mr-completion-strip">
                            <span style={{ fontSize: 'var(--q-fs-body-sm)', fontWeight: 500 }}>
                                {`正文已填 ${completionStats.filledSections}/${completionStats.totalSections} 章 · 附表进展已填 ${completionStats.filledProgress}/${completionStats.totalProgress} 项 · 整体完成度 ${completionStats.overallPct}%`}
                            </span>
                            <div
                                className="sup-mr-completion-strip__bar"
                                role="progressbar"
                                aria-valuenow={completionStats.overallPct}
                                aria-valuemin={0}
                                aria-valuemax={100}
                                aria-label="汇报整体完成度"
                            >
                                <div
                                    className="sup-mr-mini-fill"
                                    style={{ width: `${completionStats.overallPct}%` }}
                                />
                            </div>
                        </div>

                        {canManageDeptReport ? (
                            <CollapseBox open={inputsPanelOpen} testId="sup-mr-inputs-panel">
                                <div className="sup-panel" style={{ gap: 12 }}>
                                    <div className="sup-panel__head">
                                        <div className="sup-title-with-help">
                                            <span className="sup-panel__title">本部门经办人周月报素材征集</span>
                                            <HelpTip text="一键向本部门本期在办主办与配合任务的具体执行人分发填报待办；经办人回传名下进展与下期工作计划后，可一键采纳合并进五列附表与工作计划章节。" />
                                            {inputsCounts.total > 0 ? (
                                                <Tag tone={inputsCounts.submitted > 0 ? 'brand' : 'idle'}>
                                                    {`共 ${inputsCounts.total} 人 · 待采纳 ${inputsCounts.submitted} · 已采纳 ${inputsCounts.adopted}`}
                                                </Tag>
                                            ) : null}
                                        </div>
                                        <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                                            <Button
                                                size="sm"
                                                variant="secondary"
                                                icon="send"
                                                busy={requestInputsBusy}
                                                disabled={!canEdit || adoptInputsBusy}
                                                onClick={handleRequestInputs}
                                                data-testid="sup-mr-request-inputs-btn"
                                            >
                                                一键向本部门经办人发起征集
                                            </Button>
                                            <Button
                                                size="sm"
                                                variant="primary"
                                                icon="check"
                                                busy={adoptInputsBusy}
                                                disabled={!canEdit || adoptableInputIds.length === 0 || requestInputsBusy}
                                                onClick={handleAdoptInputs}
                                                data-testid="sup-mr-adopt-inputs-btn"
                                            >
                                                一键采纳已回传素材入稿
                                            </Button>
                                        </div>
                                    </div>

                                    {inputsLoading && inputsList.length === 0 ? (
                                        <TableSkeleton rows={2} />
                                    ) : inputsList.length === 0 ? (
                                        <span className="q-subtle">
                                            尚未向本部门经办人发起本期素材征集，点击右上角「一键向本部门经办人发起征集」即可自动按各支线执行人分发填报清单。
                                        </span>
                                    ) : (
                                        <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                                            {inputsList.map((inp) => {
                                                let parsedTasks = inp.task_updates || [];
                                                if (typeof parsedTasks === 'string') {
                                                    try {
                                                        parsedTasks = JSON.parse(parsedTasks);
                                                    } catch {
                                                        parsedTasks = [];
                                                    }
                                                }
                                                if (!Array.isArray(parsedTasks)) parsedTasks = [];
                                                const stTone =
                                                    inp.status === 'adopted'
                                                        ? 'done'
                                                        : inp.status === 'submitted'
                                                          ? 'ok'
                                                          : 'warn';
                                                const stLabel =
                                                    inp.status === 'adopted'
                                                        ? '已采纳'
                                                        : inp.status === 'submitted'
                                                          ? '已回传'
                                                          : '待填报';
                                                return (
                                                    <div
                                                        key={inp.id || inp.assignee}
                                                        className="sup-input-card"
                                                        style={{
                                                            display: 'flex',
                                                            flexDirection: 'column',
                                                            gap: 6,
                                                            padding: '10px 12px',
                                                            borderRadius: 'var(--q-r-md)',
                                                            background: 'var(--q-bg)',
                                                            border: '1px solid var(--q-line)',
                                                        }}
                                                        data-testid={`sup-mr-input-row-${inp.assignee}`}
                                                    >
                                                        <div
                                                            style={{
                                                                display: 'flex',
                                                                alignItems: 'center',
                                                                justifyContent: 'space-between',
                                                                gap: 8,
                                                                flexWrap: 'wrap',
                                                            }}
                                                        >
                                                            <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                                                                <span className="q-cell-title">
                                                                    {inp.assignee_name || uName(inp.assignee)}
                                                                </span>
                                                                <StatusDot tone={stTone} label={stLabel} />
                                                            </div>
                                                            {inp.submitted_at ? (
                                                                <span className="q-subtle">{`回传于 ${fmtTime(inp.submitted_at)}`}</span>
                                                            ) : null}
                                                        </div>
                                                        {parsedTasks.length > 0 ? (
                                                            <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
                                                                {parsedTasks.map((tu, tIdx) => (
                                                                    <div key={`${tu.task_id || tIdx}`} className="q-cell-meta">
                                                                        <Tag>
                                                                            {tu.kind === 'coop' ? '配合' : '主办'}
                                                                        </Tag>
                                                                        <span className="sup-meta-seg">
                                                                            {tu.title || '督办事项'}
                                                                        </span>
                                                                        <span className="sup-meta-seg" style={{ color: 'var(--q-text-1)' }}>
                                                                            {tu.progress_note
                                                                                ? `进展：${tu.progress_note}`
                                                                                : '暂未填报新进展'}
                                                                        </span>
                                                                    </div>
                                                                ))}
                                                            </div>
                                                        ) : null}
                                                        {inp.next_plan_note ? (
                                                            <div style={{ fontSize: 'var(--q-fs-body-sm)', color: 'var(--q-text-2)' }}>
                                                                {`下期计划要点：${inp.next_plan_note}`}
                                                            </div>
                                                        ) : null}
                                                    </div>
                                                );
                                            })}
                                        </div>
                                    )}
                                </div>
                            </CollapseBox>
                        ) : null}

                        {aiPreviewSections ? (
                            <div className="sup-action-card" data-testid="sup-mr-ai-preview">
                                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
                                    <span style={{ fontWeight: 600 }}>智能汇编正文预览（尚未覆盖已存草稿）</span>
                                    <div style={{ display: 'flex', gap: 8 }}>
                                        <Button size="sm" variant="ghost" onClick={() => setAiPreviewSections(null)}>
                                            放弃预览
                                        </Button>
                                        <Button
                                            size="sm"
                                            variant="primary"
                                            icon="check"
                                            onClick={handleAdoptAiPreview}
                                            data-testid="sup-mr-ai-adopt"
                                        >
                                            采纳覆盖草稿
                                        </Button>
                                    </div>
                                </div>
                                {sectionOrder.map((sec, idx) => (
                                    <div key={sec} style={{ background: 'var(--q-bg)', padding: '10px 12px', borderRadius: 'var(--q-r-md)' }}>
                                        <div style={{ fontWeight: 600, marginBottom: 4 }}>{formatChapterHeading(sec, idx)}</div>
                                        <div className="q-prose" style={{ whiteSpace: 'pre-wrap' }}>
                                            {aiPreviewSections[sec] || '无。'}
                                        </div>
                                    </div>
                                ))}
                            </div>
                        ) : null}

                        {/* 正文四章编辑区 */}
                        <section style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
                            {sectionOrder.map((secName, idx) => (
                                <Field
                                    key={secName}
                                    label={formatChapterHeading(secName, idx)}
                                    hint={
                                        idx === 0 && detail.stats
                                            ? '首段重点工作统计导语由系统根据实时台账自动核定保护'
                                            : undefined
                                    }
                                >
                                    <Textarea
                                        mode={canEdit ? 'doc' : 'read'}
                                        readOnly={!canEdit}
                                        rows={idx === 0 ? 6 : 4}
                                        value={sections[secName] || ''}
                                        placeholder={idx >= 2 ? '无则填「无。」' : '请填写本章内容…'}
                                        onCompositionStart={handleCompositionStart}
                                        onCompositionEnd={handleCompositionEnd}
                                        onChange={(e) => {
                                            if (!canEdit) return;
                                            if (e.nativeEvent?.isComposing) {
                                                composingRef.current = true;
                                                if (!isComposing) setIsComposing(true);
                                            }
                                            const nextVal = e.target.value;
                                            dirtyRef.current = true;
                                            setDirty(true);
                                            setSections((p) => {
                                                const next = { ...p, [secName]: nextVal };
                                                sectionsRef.current = next;
                                                return next;
                                            });
                                        }}
                                    />
                                </Field>
                            ))}
                        </section>

                        {/* 底部标准五列合并公文附表（official_5col） */}
                        <section style={{ display: 'flex', flexDirection: 'column', gap: 20 }} data-testid="sup-mr-official-tables">
                            {tables.map((tb, tIdx) => {
                                const isCoop = tb.role_kind === 'coop' || String(tb.name || '').includes('配合');
                                const rawRows = tb.rows || [];
                                // 配合附表仅在有配合事项（rows.length > 0）时渲染
                                if (isCoop && rawRows.length === 0) return null;

                                const defaultSheetTitle = isCoop
                                    ? '配合重点工作开展情况表'
                                    : isWeekly
                                      ? '重点工作开展情况表'
                                      : '年度重点工作开展情况表';
                                const cleanTbName = String(tb.name || '')
                                    .replace(/^[一二三四五六七八九十\d]+[、.．]\s*/, '')
                                    .replace(/^附表[：:]?\s*/, '');
                                const captionTitle =
                                    tb.layout === 'official_5col' && cleanTbName
                                        ? `附表：${cleanTbName}`
                                        : `附表：${defaultSheetTitle}`;

                                const mergedRows = normalizeFiveColRows(rawRows, isWeekly, detail.dept_name);

                                return (
                                    <div key={tIdx} className="sup-official-sheet">
                                        <div className="sup-official-sheet__caption">{captionTitle}</div>
                                        <div className="sup-official-table-wrap">
                                            <table className="sup-official-table">
                                                <colgroup>
                                                    <col style={{ width: '11%' }} />
                                                    <col style={{ width: '10%' }} />
                                                    <col style={{ width: '37%' }} />
                                                    <col style={{ width: '14%' }} />
                                                    <col style={{ width: '28%' }} />
                                                </colgroup>
                                                <thead>
                                                    <tr>
                                                        <th colSpan={3}>工作任务</th>
                                                        <th>牵头部门（中心）</th>
                                                        <th>工作进展</th>
                                                    </tr>
                                                </thead>
                                                <tbody>
                                                    {mergedRows.length === 0 ? (
                                                        <tr>
                                                            <td colSpan={5} style={{ textAlign: 'center', color: 'var(--q-text-3)', padding: '18px 12px' }}>
                                                                本期暂无纳入附表统计的重点工作事项
                                                            </td>
                                                        </tr>
                                                    ) : (
                                                        mergedRows.map((mr) => {
                                                            const hitTaskId = resolveRowTaskId(mr.raw);
                                                            const progStr = String(mr.col5 || '');
                                                            const autoProgRows = Math.max(
                                                                2,
                                                                Math.min(
                                                                    6,
                                                                    Math.ceil(progStr.length / 18) +
                                                                        (progStr.match(/\n/g) || []).length,
                                                                ),
                                                            );
                                                            return (
                                                                <tr key={mr.raw._code || mr.rIdx}>
                                                                    {mr.col1Span > 0 ? (
                                                                        <td
                                                                            rowSpan={mr.col1Span}
                                                                            className="sup-official-table__center"
                                                                        >
                                                                            {mr.col1}
                                                                        </td>
                                                                    ) : null}
                                                                    {mr.col2Span > 0 ? (
                                                                        <td
                                                                            rowSpan={mr.col2Span}
                                                                            className="sup-official-table__center"
                                                                        >
                                                                            {mr.col2}
                                                                        </td>
                                                                    ) : null}
                                                                    <td>
                                                                        <div className="sup-official-task-cell">
                                                                            <span>{mr.col3 || '—'}</span>
                                                                            {hitTaskId && onOpenTask ? (
                                                                                <IconButton
                                                                                    icon="external"
                                                                                    size="sm"
                                                                                    label={`查看任务详情 ${mr.raw.display_code || ''}`}
                                                                                    onClick={() => onOpenTask(hitTaskId)}
                                                                                />
                                                                            ) : null}
                                                                        </div>
                                                                    </td>
                                                                    <td className="sup-official-table__center">
                                                                        {mr.col4 || '—'}
                                                                    </td>
                                                                    <td>
                                                                        {canEdit ? (
                                                                            <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                                                                                <Textarea
                                                                                    rows={autoProgRows}
                                                                                    value={mr.col5}
                                                                                    onCompositionStart={handleCompositionStart}
                                                                                    onCompositionEnd={handleCompositionEnd}
                                                                                    onChange={(e) =>
                                                                                        updateProgressCell(
                                                                                            tIdx,
                                                                                            mr.rIdx,
                                                                                            e.target.value,
                                                                                            Boolean(e.nativeEvent?.isComposing),
                                                                                        )
                                                                                    }
                                                                                    placeholder="填写本周期工作进展…"
                                                                                    style={{ minHeight: 56, width: '100%' }}
                                                                                />
                                                                                {!isCoop ? (
                                                                                    <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'flex-end', gap: 6 }}>
                                                                                        <Combobox
                                                                                            inline
                                                                                            value={
                                                                                                mr.raw.sync_pct != null &&
                                                                                                mr.raw.sync_pct !== ''
                                                                                                    ? String(mr.raw.sync_pct)
                                                                                                    : ''
                                                                                            }
                                                                                            options={SYNC_PCT_OPTIONS}
                                                                                            onChange={(v) =>
                                                                                                updateRowSyncPct(tIdx, mr.rIdx, v)
                                                                                            }
                                                                                            testId={`sup-mr-sync-pct-${tIdx}-${mr.rIdx}`}
                                                                                        />
                                                                                    </div>
                                                                                ) : null}
                                                                            </div>
                                                                        ) : (
                                                                            <span style={{ whiteSpace: 'pre-wrap' }}>
                                                                                {mr.col5 || '—'}
                                                                            </span>
                                                                        )}
                                                                    </td>
                                                                </tr>
                                                            );
                                                        })
                                                    )}
                                                </tbody>
                                            </table>
                                        </div>
                                    </div>
                                );
                            })}
                        </section>
                    </div>
                )}
            </Drawer>

            <Modal
                open={importModalOpen}
                size="s"
                title="导入线下 Word 回填汇报"
                onClose={() => !importDocxBusy && setImportModalOpen(false)}
                testId="sup-mr-import-docx-modal"
                footer={
                    <Button
                        variant="ghost"
                        disabled={importDocxBusy}
                        onClick={() => setImportModalOpen(false)}
                    >
                        关闭
                    </Button>
                }
            >
                <FileDropzone
                    accept=".docx"
                    disabled={importDocxBusy}
                    label={
                        importDocxBusy
                            ? '正在解析 Word 章节与五列附表…'
                            : '拖拽或选择线下填写的 Word 汇报（.docx）'
                    }
                    hint="自动匹配四章正文与五列附表工作进展并递增版本号"
                    onFiles={handleImportDocxFiles}
                    testId="sup-mr-import-docx-dropzone"
                />
            </Modal>

            <Modal
                open={submitModalOpen}
                size="m"
                title={`确认提交部门${isWeekly ? '周报' : '月报'}`}
                onClose={() => !submitBusy && setSubmitModalOpen(false)}
                testId="sup-mr-submit-modal"
                footer={
                    <>
                        <Button
                            variant="ghost"
                            disabled={submitBusy}
                            onClick={() => setSubmitModalOpen(false)}
                        >
                            返回检查
                        </Button>
                        <Button
                            variant="primary"
                            icon="check"
                            busy={submitBusy}
                            onClick={handleConfirmSubmitReport}
                            data-testid="sup-mr-submit-confirm"
                        >
                            确认正式提交
                        </Button>
                    </>
                }
            >
                <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
                    <div className="sup-mr-completion-strip">
                        <span style={{ fontSize: 'var(--q-fs-body-sm)', fontWeight: 600 }}>
                            {`正文已填 ${completionStats.filledSections}/${completionStats.totalSections} 章 · 附表进展已填 ${completionStats.filledProgress}/${completionStats.totalProgress} 项 · 整体完成度 ${completionStats.overallPct}%`}
                        </span>
                    </div>

                    {completionStats.emptySectionNames.length > 0 ||
                    completionStats.emptyProgressRows.length > 0 ? (
                        <InlineNotice
                            tone="warn"
                            title="检测到部分章节或重点工作尚未填写"
                            testId="sup-mr-submit-missing-notice"
                        >
                            <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
                                {completionStats.emptySectionNames.length > 0 ? (
                                    <div>{`未填写正文章节：${completionStats.emptySectionNames.join('、')}`}</div>
                                ) : null}
                                {completionStats.emptyProgressRows.length > 0 ? (
                                    <div>
                                        {`仍有 ${completionStats.emptyProgressRows.length} 项重点工作未填写进展`}
                                        <div style={{ marginTop: 4, display: 'flex', flexDirection: 'column', gap: 2 }}>
                                            {completionStats.emptyProgressRows.slice(0, 4).map((r, i) => (
                                                <div key={`${r.code || i}`} className="q-cell-meta">
                                                    {r.code ? <span className="sup-meta-seg q-mono">{r.code}</span> : null}
                                                    <span className="sup-meta-seg">{r.title}</span>
                                                </div>
                                            ))}
                                            {completionStats.emptyProgressRows.length > 4 ? (
                                                <div className="q-cell-meta">
                                                    {`其余 ${completionStats.emptyProgressRows.length - 4} 项未展开`}
                                                </div>
                                            ) : null}
                                        </div>
                                    </div>
                                ) : null}
                            </div>
                        </InlineNotice>
                    ) : (
                        <InlineNotice tone="brand" title="正文各章与附表进展均已填写完整">
                            正式提交后本部门本期汇报将锁定，并进入督办专责跨部门合并队列。
                        </InlineNotice>
                    )}

                    <div
                        style={{
                            display: 'flex',
                            alignItems: 'center',
                            gap: 8,
                            padding: '10px 12px',
                            borderRadius: 'var(--q-r-md)',
                            background: 'var(--q-surface-1)',
                            border: '1px solid var(--q-line)',
                        }}
                    >
                        <div className="sup-switch-label">
                            <Switch
                                checked={syncToLedger}
                                onChange={setSyncToLedger}
                                label="同步将本表微调的工作进展回写至督办任务台账"
                                testId="sup-mr-submit-sync-switch"
                            />
                            <span onClick={() => setSyncToLedger((v) => !v)}>
                                同步将本表微调的工作进展回写至督办任务台账
                            </span>
                        </div>
                        <HelpTip text="开启后，本部门主办附表中非空的工作进展将同步更新至对应督办任务支线进展记录，空进展不会覆盖台账既有数据。" />
                    </div>
                </div>
            </Modal>

            <Modal
                open={rejectModalOpen}
                size="s"
                title={`退回部门${isWeekly ? '周报' : '月报'}重编`}
                onClose={() => setRejectModalOpen(false)}
                testId="sup-mr-reject-modal"
                footer={
                    <>
                        <Button variant="ghost" onClick={() => setRejectModalOpen(false)}>取消</Button>
                        <Button
                            variant="danger-solid"
                            busy={rejectBusy}
                            onClick={handleConfirmReject}
                            data-testid="sup-mr-reject-confirm"
                        >
                            确认退回
                        </Button>
                    </>
                }
            >
                <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
                    {detail?.status === 'merged' ? (
                        <InlineNotice
                            tone="warn"
                            title="退回已合并报告将使当前汇总总表失效"
                            testId="sup-mr-reject-merged-warn"
                        >
                            该部门汇报已纳入本期合并总表，退回重编后当前汇总总表将自动标记为待重新合并状态，需待部门重交后重新执行合并。
                        </InlineNotice>
                    ) : null}
                    <Field label="退回修改原因" required>
                        <Textarea
                            rows={3}
                            value={rejectReason}
                            onChange={(e) => setRejectReason(e.target.value)}
                            placeholder="请写明需要补充或修订的具体内容…"
                            data-testid="sup-mr-reject-reason"
                        />
                    </Field>
                </div>
            </Modal>

            <Modal
                open={returnDraftModalOpen}
                size="s"
                title="退回综合员补充修改"
                onClose={() => !returnDraftBusy && setReturnDraftModalOpen(false)}
                testId="sup-mr-return-draft-modal"
                footer={
                    <>
                        <Button
                            variant="ghost"
                            disabled={returnDraftBusy}
                            onClick={() => setReturnDraftModalOpen(false)}
                        >
                            取消
                        </Button>
                        <Button
                            variant="primary"
                            busy={returnDraftBusy}
                            onClick={handleConfirmReturnDraft}
                            data-testid="sup-mr-return-draft-confirm"
                        >
                            确认退回修改
                        </Button>
                    </>
                }
            >
                <Field label="审阅修改意见" required>
                    <Textarea
                        rows={3}
                        value={returnDraftReason}
                        onChange={(e) => setReturnDraftReason(e.target.value)}
                        placeholder="请写明需要综合员补充核实的进展数据或计划要点…"
                        data-testid="sup-mr-return-draft-reason"
                    />
                </Field>
            </Modal>
        </>
    );
}
