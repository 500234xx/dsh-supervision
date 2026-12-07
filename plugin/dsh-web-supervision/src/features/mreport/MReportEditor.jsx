// 1:1 真实公文《月度/周度工作情况汇报》协同编辑器：居中公文抬头 + 自动编号四章正文 + 标准五列合并附表（official_5col）
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
    Button,
    DocumentSurface,
    Drawer,
    EmptyState,
    Field,
    IconButton,
    InlineNotice,
    instanceApiUrl,
    Modal,
    StatusDot,
    TableSkeleton,
    Textarea,
    useConfirm,
    useToast,
} from '@dsh-web/ui';
import { buildSupDownloadUrl, sanitizeErrorMessage, supApi, supFetchBytes } from '../../app/api.js';
import { useSupData } from '../../app/DataProvider.jsx';
import { downloadBytesAsFile } from '../../lib/helpers.js';
import { MREPORT_STATUS_META } from '../../lib/status.js';
import { formatOfficialPeriodSubtitle } from '../../shared/ChineseDateInputs.jsx';

const CN_CHAPTER_NUMS = ['一', '二', '三', '四', '五', '六', '七', '八'];

function formatChapterHeading(secName, idx) {
    const clean = String(secName || '').replace(/^[一二三四五六七八九十\d]+[、.．]\s*/, '');
    const prefix = CN_CHAPTER_NUMS[idx] || String(idx + 1);
    return `${prefix}、${clean}`;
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
    if (!me || !deptId || status === 'submitted') return false;
    if (me.inspector || me.sup_admin || me.platform_admin) return true;
    const did = Number(deptId);
    return (
        (me.dept_head_of || []).includes(did) ||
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
    const [saveBusy, setSaveBusy] = useState(false);
    const [submitBusy, setSubmitBusy] = useState(false);
    const [aiBusy, setAiBusy] = useState(false);

    const [conflictInfo, setConflictInfo] = useState(null);
    const [aiPreviewSections, setAiPreviewSections] = useState(null);
    const [rejectModalOpen, setRejectModalOpen] = useState(false);
    const [rejectReason, setRejectReason] = useState('');
    const [rejectBusy, setRejectBusy] = useState(false);
    const [viewMode, setViewMode] = useState('edit');
    const [previewBytes, setPreviewBytes] = useState(null);
    const [previewBusy, setPreviewBusy] = useState(false);
    const [previewErr, setPreviewErr] = useState('');
    const [univerDirty, setUniverDirty] = useState(false);
    const [exportBusy, setExportBusy] = useState(false);
    const [saveLibBusy, setSaveLibBusy] = useState(false);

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
        const seq = ++detailSeq.current;
        const requestedId = reportId;
        setLoading(true);
        setConflictInfo(null);
        try {
            const d = await supApi(`/mreports/${requestedId}`);
            if (seq !== detailSeq.current) return;
            if (Number(d.id) !== Number(requestedId)) return;
            setDetail(d);
            setSections(d.sections || {});
            setTables(d.tables || []);
            setBaseVersion(Number(d.version || 1));
            setDirty(false);
        } catch (err) {
            if (seq !== detailSeq.current) return;
            setDetail((prev) => (prev && Number(prev.id) === Number(requestedId) ? prev : null));
            toast?.(err.message || '加载汇报详情失败', 'danger');
        } finally {
            if (seq === detailSeq.current) setLoading(false);
        }
    }, [reportId, toast]);

    useEffect(() => {
        setViewMode('edit');
        setPreviewBytes(null);
        setPreviewErr('');
        setUniverDirty(false);
        previewEditorRef.current = null;
        loadDetail();
    }, [loadDetail]);

    const isInspector = Boolean(me?.inspector);
    const isSubmitted = detail?.status === 'submitted';
    const canEdit = Boolean(detail && canUserEditMReport(me, detail.dept_id, detail.status));
    const canSubmit = Boolean(
        detail &&
            !isSubmitted &&
            (isInspector ||
                me?.sup_admin ||
                me?.platform_admin ||
                (me?.dept_head_of || []).includes(detail.dept_id) ||
                (me?.dept_admin_of || []).includes(detail.dept_id)),
    );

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

    const saveDraft = async (overrideSections = sections, overrideTables = tables) => {
        setSaveBusy(true);
        setConflictInfo(null);
        try {
            const res = await supApi(`/mreports/${reportId}`, {
                method: 'PUT',
                body: {
                    sections: overrideSections,
                    tables: overrideTables,
                    base_version: baseVersion,
                },
            });
            setSections(res.sections || overrideSections);
            setBaseVersion(Number(res.version || baseVersion + 1));
            setDetail((d) =>
                d
                    ? {
                          ...d,
                          status: d.status === 'draft' ? 'editing' : d.status,
                          stats: res.stats ?? d.stats,
                      }
                    : d,
            );
            setDirty(false);
            toast?.(`草稿已保存（v${res.version || baseVersion + 1}）`);
            if (onSavedList) onSavedList();
            return true;
        } catch (err) {
            if (err.status === 409 && err.payload?.code === 'conflict') {
                setConflictInfo(err.payload);
            } else {
                toast?.(err.message || '保存汇报失败', 'danger');
            }
            return false;
        } finally {
            setSaveBusy(false);
        }
    };

    const handleAiDraftPreview = async () => {
        setAiBusy(true);
        try {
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
        const merged = { ...sections, ...aiPreviewSections };
        setSections(merged);
        setAiPreviewSections(null);
        setDirty(true);
        await saveDraft(merged, tables);
    };

    const handleSubmitReport = async () => {
        if (viewMode === 'preview' && univerDirty) {
            const ok = confirm
                ? await confirm({
                      title: '版式预览微调尚未导出归档',
                      body: '正式提交将归档当前结构化四章与附表数据；若您在在线版式中做了排版微调，建议先点击右上角「导出 Word」或「存入资料库」保留定稿。是否继续提交汇报？',
                      confirmText: '继续提交',
                      cancelText: '先导出定稿',
                  })
                : window.confirm('版式预览中的排版微调尚未导出或存入资料库，是否继续提交结构化汇报？');
            if (!ok) return;
        }
        setSubmitBusy(true);
        try {
            if (dirty) {
                const saved = await saveDraft();
                if (!saved) return;
            }
            await supApi(`/mreports/${reportId}/submit`, {
                method: 'POST',
                body: { action: 'submit' },
            });
            toast?.(`部门${isWeekly ? '周报' : '月报'}已确认提交`);
            await loadDetail();
            if (onSavedList) onSavedList();
        } catch (err) {
            toast?.(err.message || '提交汇报失败', 'danger');
        } finally {
            setSubmitBusy(false);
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
    const updateProgressCell = (tIdx, rIdx, val) => {
        setDirty(true);
        setTables((prev) =>
            prev.map((tb, ti) => {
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
            }),
        );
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
            if (univerDirty) {
                const ok = confirm
                    ? await confirm({
                          title: '返回协同编辑将重置版式微调',
                          body: '您在在线版式预览中的排版或文字微调尚未导出或存入资料库，返回结构化表单编辑后这些微调不会回写。是否继续返回？',
                          confirmText: '继续返回',
                          cancelText: '留在本页导出',
                          tone: 'danger',
                      })
                    : window.confirm('版式预览中的微调尚未导出或存入资料库，是否放弃微调并返回协同编辑？');
                if (!ok) return;
            }
            setUniverDirty(false);
            previewEditorRef.current = null;
            setViewMode('edit');
            return;
        }
        if (dirty && canEdit) {
            const saved = await saveDraft();
            if (!saved) return;
        }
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
        if (dirty && canEdit) {
            const saved = await saveDraft();
            if (!saved) return;
        }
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
        if (navigator.clipboard?.writeText) {
            navigator.clipboard
                .writeText(text)
                .then(() => toast?.('已复制本地草稿全文至剪贴板'))
                .catch(() => {});
        }
    };

    const stMeta = detail ? MREPORT_STATUS_META[detail.status] || { label: detail.status, tone: 'idle' } : null;
    const sectionOrder = detail?.section_order || Object.keys(sections);

    const resolveRowTaskId = (rawRow) => {
        if (rawRow?.task_id) return Number(rawRow.task_id);
        const cd = String(rawRow?._code || rawRow?.display_code || '').trim().toUpperCase();
        if (cd && taskCodeLookup.has(cd)) return taskCodeLookup.get(cd);
        return null;
    };

    return (
        <>
            <Drawer
                open={Boolean(reportId)}
                size="l"
                eyebrow={detail ? `${effPeriodKey} 期 · 版本 v${baseVersion}` : '加载中…'}
                title={detail ? `${detail.dept_name} · ${docMainTitle}` : '部门工作情况汇报'}
                holdBar={
                    stMeta ? (
                        <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
                            <StatusDot tone={stMeta.tone} label={stMeta.label} />
                            {detail?.stats ? <span className="q-subtle">{detail.stats}</span> : null}
                        </div>
                    ) : null
                }
                tools={
                    detail ? (
                        <>
                            {canEdit && viewMode !== 'preview' ? (
                                <Button
                                    size="sm"
                                    variant="secondary"
                                    icon="penLine"
                                    busy={aiBusy}
                                    disabled={saveBusy || submitBusy}
                                    onClick={handleAiDraftPreview}
                                    data-testid="sup-mr-ai-btn"
                                >
                                    智能分类汇编
                                </Button>
                            ) : null}
                            <Button
                                size="sm"
                                variant={viewMode === 'preview' ? 'primary' : 'secondary'}
                                icon={viewMode === 'preview' ? 'penLine' : 'file'}
                                busy={previewBusy}
                                disabled={saveBusy || submitBusy || exportBusy || saveLibBusy}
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
                                disabled={previewBusy || saveBusy || saveLibBusy}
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
                            {isInspector && detail.status === 'submitted' ? (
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
                                    disabled={submitBusy || aiBusy}
                                    onClick={() => saveDraft()}
                                    data-testid="sup-mr-save-btn"
                                >
                                    保存草稿
                                </Button>
                            ) : null}
                            {canSubmit ? (
                                <Button
                                    variant="primary"
                                    icon="check"
                                    busy={submitBusy}
                                    disabled={saveBusy || aiBusy}
                                    onClick={handleSubmitReport}
                                    data-testid="sup-mr-submit-btn"
                                >
                                    确认提交
                                </Button>
                            ) : null}
                        </>
                    ) : null
                }
                dirty={dirty || univerDirty}
                onClose={onClose}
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
                            <div className="q-subtle" style={{ padding: '36px 0', textAlign: 'center' }}>
                                正在生成《{detail.dept_name} · {docMainTitle}》标准公文在线版式…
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
                    <div style={{ display: 'flex', flexDirection: 'column', gap: 22 }}>
                        {detail.status === 'rejected' && detail.reject_reason ? (
                            <InlineNotice tone="danger" title="督办专责退回修改意见">
                                {detail.reject_reason}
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
                                        onChange={(e) => {
                                            if (!canEdit) return;
                                            setSections((p) => ({ ...p, [secName]: e.target.value }));
                                            setDirty(true);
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
                                                                            <Textarea
                                                                                rows={autoProgRows}
                                                                                value={mr.col5}
                                                                                onChange={(e) =>
                                                                                    updateProgressCell(tIdx, mr.rIdx, e.target.value)
                                                                                }
                                                                                placeholder="填写本周期工作进展…"
                                                                                style={{ minHeight: 56, width: '100%' }}
                                                                            />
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
                <Field label="退回修改原因" required>
                    <Textarea
                        rows={3}
                        value={rejectReason}
                        onChange={(e) => setRejectReason(e.target.value)}
                        placeholder="请写明需要补充或修订的具体内容…"
                        data-testid="sup-mr-reject-reason"
                    />
                </Field>
            </Modal>
        </>
    );
}
