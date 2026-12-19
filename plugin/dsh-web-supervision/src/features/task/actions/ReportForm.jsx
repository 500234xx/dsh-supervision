// 常态随时推进填报表单（v2.5.0：隐藏里程碑手动勾选 + 取消静默同步等价开关 + 表单内「+ 关联任务」与右侧「关联任务填报参考」一键引用）
import React, { useMemo, useState } from 'react';
import {
    Button,
    CollapseBox,
    Combobox,
    Field,
    FileDropzone,
    InlineNotice,
    PolishDiffView,
    Switch,
    Tag,
    Textarea,
    useToast,
} from '@dsh-web/ui';
import { supApi } from '../../../app/api.js';
import { REPORT_STATUS_OPTIONS } from '../../../lib/status.js';
import { displayCode, readFilesAsAttachments } from '../../../lib/helpers.js';
import { ProgressPctField, snapPctToStep5 } from '../../../shared/ProgressBadge.jsx';
import { SimilarSearchModal } from '../SimilarSearchModal.jsx';

const NO_PROGRESS_BY_FREQ = {
    weekly: '本周无进展',
    monthly: '本月无进展',
    quarterly: '本季无进展',
};

export function ReportForm({
    taskId,
    action,
    branchLine = null,
    catFields,
    linkedTasks = [],
    linkedReferences = [],
    priorReport = null,
    onDone,
    onReloadDetail,
    onDirtyChange,
}) {
    const toast = useToast();
    const showPct = catFields?.progress_pct !== false;
    const noProgressLabel = NO_PROGRESS_BY_FREQ[action.freq] || '本周无进展';
    const isDraftRestored = Boolean(
        action.draft_restored || branchLine?.draft_restored || branchLine?.saved_draft,
    );
    const restoredAttachmentList = Array.isArray(action.restored_attachments)
        ? action.restored_attachments
        : Array.isArray(action.attachments)
          ? action.attachments
          : [];
    const initialFuseActive = Boolean(
        action.no_progress_fuse_active ||
            branchLine?.no_progress_fuse_active ||
            Number(action.consecutive_no_progress ?? branchLine?.consecutive_no_progress ?? 0) >= 1,
    );

    const [reportStatus, setReportStatus] = useState(
        REPORT_STATUS_OPTIONS.includes(action.prefill_status) ? action.prefill_status : '推进中',
    );
    const [progressNote, setProgressNote] = useState(action.prefill_note || '');
    const [progressPct, setProgressPct] = useState(() => snapPctToStep5(action.prefill_pct));
    const [delayNote, setDelayNote] = useState(action.prefill_delay_note || '');
    const [offlineReported, setOfflineReported] = useState(Boolean(action.prefill_offline_reported));
    const [attachments, setAttachments] = useState([]);
    const [fuseTriggered, setFuseTriggered] = useState(false);
    const [noProgressReason, setNoProgressReason] = useState('');
    const showFuseReason = initialFuseActive || fuseTriggered;

    const [simOpen, setSimOpen] = useState(false);
    const [aiBusy, setAiBusy] = useState(false);
    const [aiDiff, setAiDiff] = useState(null);
    const [submitBusy, setSubmitBusy] = useState(false);
    const [noProgBusy, setNoProgBusy] = useState(false);

    const markDirty = () => {
        if (onDirtyChange) onDirtyChange(true);
    };

    // 整理右侧「关联任务填报参考」卡片（展示全部关联任务，仅引用填报内容）
    const referenceItems = useMemo(() => {
        const seen = new Set();
        const out = [];
        const pushItem = (raw) => {
            if (!raw) return;
            const key = String(raw.code || raw.task_id || '');
            if (!key || seen.has(key)) return;
            seen.add(key);
            const latestNote = String(raw.progress_note || raw.latest?.progress_note || '').trim();
            out.push({
                key,
                code: raw.code || '',
                display_code: displayCode(raw),
                title: raw.title || '',
                progress_note: latestNote,
            });
        };
        for (const r of linkedReferences || []) pushItem(r);
        for (const l of linkedTasks || []) pushItem(l);
        return out;
    }, [linkedReferences, linkedTasks]);

    const submitEndpoint =
        action.report_id != null
            ? `/reports/${action.report_id}/submit`
            : `/tasks/${taskId}/branches/${action.dept_id}/report`;

    const handleBindLink = async (code, itemObj) => {
        try {
            await supApi(`/tasks/${taskId}/links`, {
                method: 'POST',
                body: { other_code: code, reason: '填报关联' },
            });
            toast?.(`已关联 ${displayCode(itemObj) || code}，可从右侧直接引用内容或点击「智能引用关联任务」`);
            setSimOpen(false);
            if (onReloadDetail) await onReloadDetail();
        } catch (err) {
            toast?.(err.message || '绑定关联任务失败', 'danger');
        }
    };

    const handleCiteReference = (ref) => {
        if (!ref?.progress_note) {
            toast?.('该关联任务暂无最新填报内容可引用', 'danger');
            return;
        }
        setProgressNote((prev) => {
            const trimmed = String(prev || '').trim();
            if (!trimmed) return ref.progress_note;
            if (trimmed.includes(ref.progress_note)) return prev;
            return `${trimmed}\n${ref.progress_note}`;
        });
        markDirty();
        toast?.(`已将「${ref.title || ref.display_code}」填报内容填入编辑框`);
    };

    const handleAiPolish = async () => {
        setAiBusy(true);
        try {
            const polishUrl =
                action.report_id != null
                    ? `/reports/${action.report_id}/ai-draft`
                    : `/tasks/${taskId}/branches/${action.dept_id}/report-ai-draft`;
            const b = await supApi(polishUrl, {
                method: 'POST',
                body: {
                    rough_note: progressNote,
                    task_id: taskId,
                    dept_id: action.dept_id,
                },
            });
            const d = b?.draft || b;
            setAiDiff({
                originalText: progressNote,
                suggestedText: d.progress_note || '',
            });
        } catch (err) {
            toast?.(err.message || '智能引用关联任务调用失败，请重试', 'danger');
        } finally {
            setAiBusy(false);
        }
    };

    const handleAdoptAi = (textVal) => {
        setProgressNote(textVal);
        setAiDiff(null);
        markDirty();
    };

    const handleFiles = async (files) => {
        try {
            const items = await readFilesAsAttachments(files);
            setAttachments((prev) => [...prev, ...items]);
            markDirty();
        } catch (err) {
            toast?.(err.message || '读取文件失败', 'danger');
        }
    };

    const handleNoProgressSubmit = async () => {
        const effReason = (noProgressReason.trim() || progressNote.trim());
        if (showFuseReason && effReason.length < 5) {
            toast?.('连续无进展或临期低进度时，请填写不少于 5 个字的受阻原因与推进说明', 'danger');
            return;
        }
        setNoProgBusy(true);
        try {
            await supApi(submitEndpoint, {
                method: 'POST',
                body: {
                    no_progress: true,
                    report_status: noProgressLabel,
                    progress_note: effReason || noProgressLabel,
                    ...(effReason ? { no_progress_reason: effReason } : {}),
                    attachments,
                },
            });
            if (onDirtyChange) onDirtyChange(false);
            toast?.(`已登记「${noProgressLabel}」（免审批直接完成本期）`);
            await onDone();
        } catch (err) {
            if (err?.code === 'NO_PROGRESS_REASON_REQUIRED' || err?.status === 400) {
                setFuseTriggered(true);
            }
            toast?.(err.message || '登记无进展失败', 'danger');
        } finally {
            setNoProgBusy(false);
        }
    };

    const handleSubmit = async (e) => {
        e.preventDefault();
        if (!progressNote.trim()) {
            toast?.('请填写本期完成情况（如无新进展可点右下角「' + noProgressLabel + '」）', 'danger');
            return;
        }
        if (reportStatus === '延期' && !delayNote.trim()) {
            toast?.('状态选为「延期」时必须填写延期情况说明', 'danger');
            return;
        }
        let parsedPct = null;
        if (showPct && progressPct !== '') {
            const pctNum = Number(progressPct);
            if (!Number.isFinite(pctNum) || pctNum < 0 || pctNum > 100) {
                toast?.('请选择有效的形象进度（0–100%）', 'danger');
                return;
            }
            parsedPct = Math.round(pctNum);
        }
        if (showPct) {
            if (reportStatus === '已完成' && parsedPct !== 100) {
                toast?.('完成状态为「已完成」时，形象进度必须为 100%', 'danger');
                return;
            }
            if (reportStatus !== '已完成' && parsedPct === 100) {
                toast?.('形象进度为 100% 时，完成状态必须选择「已完成」', 'danger');
                return;
            }
        }
        setSubmitBusy(true);
        try {
            await supApi(submitEndpoint, {
                method: 'POST',
                body: {
                    report_status: reportStatus,
                    progress_note: progressNote.trim(),
                    progress_pct: parsedPct,
                    delay_note: delayNote.trim(),
                    offline_reported: offlineReported,
                    no_progress: false,
                    attachments,
                },
            });
            if (onDirtyChange) onDirtyChange(false);
            toast?.(
                reportStatus === '已完成'
                    ? '已提交结项申请，审批通过后将直接销项归档'
                    : offlineReported
                      ? '已提交进展（已标明线下汇报领导，免空话检测）'
                      : '进展填报已提交审核',
            );
            await onDone();
        } catch (err) {
            toast?.(err.message || '提交进展失败', 'danger');
        } finally {
            setSubmitBusy(false);
        }
    };

    const editorBody = (
        <div className="sup-form-highlight" style={{ minWidth: 0 }}>
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8, flexWrap: 'wrap', marginBottom: 6 }}>
                <label className="q-label" style={{ margin: 0 }}>
                    本期进展<span style={{ color: 'var(--q-danger)', marginLeft: 3 }}>*</span>
                </label>
                <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
                    <Button
                        size="sm"
                        variant="ghost"
                        icon="link"
                        onClick={() => setSimOpen(true)}
                        data-testid="sup-report-add-link-btn"
                    >
                        + 关联任务
                    </Button>
                    {priorReport?.progress_note ? (
                        <Button
                            size="sm"
                            variant="ghost"
                            onClick={() => {
                                setProgressNote(priorReport.progress_note);
                                const nextSt = REPORT_STATUS_OPTIONS.includes(priorReport.report_status)
                                    ? priorReport.report_status
                                    : reportStatus;
                                let nextPct =
                                    showPct && priorReport.progress_pct != null
                                        ? snapPctToStep5(priorReport.progress_pct)
                                        : progressPct;
                                if (showPct) {
                                    if (nextSt === '已完成') nextPct = '100';
                                    else if (nextPct === '100') nextPct = '';
                                }
                                setReportStatus(nextSt);
                                if (showPct) setProgressPct(nextPct);
                                markDirty();
                            }}
                            data-testid="sup-report-fill-prior"
                        >
                            带入上期
                        </Button>
                    ) : null}
                    <Button
                        size="sm"
                        variant="secondary"
                        icon="penLine"
                        busy={aiBusy}
                        onClick={handleAiPolish}
                        data-testid="sup-report-ai-btn"
                    >
                        智能引用关联任务
                    </Button>
                </div>
            </div>
            <Textarea
                rows={4}
                value={progressNote}
                onChange={(e) => {
                    setProgressNote(e.target.value);
                    markDirty();
                }}
                placeholder="填写本期关键进展、数据及成果…"
                data-testid="sup-report-note"
            />

            {aiDiff ? (
                <PolishDiffView
                    originalText={aiDiff.originalText}
                    suggestedText={aiDiff.suggestedText}
                    title="智能引用关联任务 · 内容对比"
                    onAdopt={handleAdoptAi}
                    onDiscard={() => setAiDiff(null)}
                />
            ) : null}
        </div>
    );

    return (
        <form onSubmit={handleSubmit} style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
            {isDraftRestored ? (
                <InlineNotice
                    tone="info"
                    title="任务标准或时限刚有更新，已为您自动保留原填报内容与附件，请核对后重提"
                    testId="sup-report-draft-restored"
                >
                    {restoredAttachmentList.length > 0
                        ? `已一并恢复原佐证附件 ${restoredAttachmentList.length} 份（${restoredAttachmentList.map((a) => a.file_name).filter(Boolean).join('、')}）。`
                        : null}
                </InlineNotice>
            ) : null}

            {action.is_proxy ? (
                <InlineNotice tone="default" title={`部门代办${action.executor_name ? `（原执行人：${action.executor_name}）` : ''}`} />
            ) : action.period_satisfied ? (
                <InlineNotice tone="brand" title="本期已填报，可补充最新进展或提报完成" />
            ) : action.periods_count > 1 ? (
                <div className="q-subtle">
                    {`待报 ${action.periods_count} 期，本次提交最早待报期（截止 ${action.open_reports?.[0]?.period_end || '—'}）`}
                </div>
            ) : null}

            <div className="sup-form-highlight">
                <div className="sup-kv-grid">
                    <Field label="完成状态" required>
                        <Combobox
                            value={reportStatus}
                            onChange={(v) => {
                                setReportStatus(v);
                                if (showPct) {
                                    if (v === '已完成') {
                                        setProgressPct('100');
                                    } else if (Number(progressPct) === 100) {
                                        setProgressPct('');
                                    }
                                }
                                markDirty();
                            }}
                            options={REPORT_STATUS_OPTIONS.map((s) => ({ value: s, label: s }))}
                            testId="sup-report-status"
                        />
                    </Field>
                    {showPct ? (
                        <ProgressPctField
                            label="形象进度"
                            value={progressPct}
                            reportStatus={reportStatus}
                            onChange={(val) => {
                                setProgressPct(val);
                                if (val === '100' && reportStatus !== '已完成') {
                                    setReportStatus('已完成');
                                } else if (val !== '100' && reportStatus === '已完成') {
                                    setReportStatus('推进中');
                                }
                                markDirty();
                            }}
                            testId="sup-report-pct"
                            badgeTestId="sup-report-pct-badge"
                        />
                    ) : null}
                </div>
            </div>

            {referenceItems.length > 0 ? (
                <div className="sup-rep-split">
                    {editorBody}
                    <aside className="sup-rep-ref-panel" data-testid="sup-report-ref-panel">
                        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 6 }}>
                            <span style={{ fontWeight: 600, fontSize: 'var(--q-fs-body-sm)' }}>
                                {`关联任务填报参考（${referenceItems.length}）`}
                            </span>
                        </div>
                        {referenceItems.map((ref) => (
                            <div key={ref.key} className="sup-rep-ref-card" data-testid={`sup-report-ref-${ref.code || ref.key}`}>
                                <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
                                    {ref.display_code ? <span className="q-mono q-subtle">{ref.display_code}</span> : null}
                                    <span style={{ fontWeight: 500, fontSize: 'var(--q-fs-body-sm)' }}>{ref.title}</span>
                                </div>
                                <div className="q-prose" style={{ fontSize: 'var(--q-fs-caption)' }}>
                                    {ref.progress_note || <span className="q-subtle">暂未填报进展</span>}
                                </div>
                                {ref.progress_note ? (
                                    <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
                                        <Button
                                            size="sm"
                                            variant="secondary"
                                            onClick={() => handleCiteReference(ref)}
                                            data-testid={`sup-report-cite-${ref.code || ref.key}`}
                                        >
                                            引用内容
                                        </Button>
                                    </div>
                                ) : null}
                            </div>
                        ))}
                    </aside>
                </div>
            ) : (
                editorBody
            )}

            <CollapseBox open={reportStatus === '延期'} testId="sup-report-delay-collapse">
                <Field label="延期说明与整改节点" required>
                    <Textarea
                        rows={2}
                        value={delayNote}
                        onChange={(e) => {
                            setDelayNote(e.target.value);
                            markDirty();
                        }}
                        placeholder="说明延期原因及追赶节点…"
                        data-testid="sup-report-delay"
                    />
                </Field>
            </CollapseBox>

            <FileDropzone
                label="佐证材料（可选）"
                multiple
                onFiles={handleFiles}
                testId="sup-report-files"
            />

            {attachments.length > 0 ? (
                <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                    {attachments.map((att, idx) => (
                        <Tag
                            key={`${att.file_name}-${idx}`}
                            icon="paperclip"
                            onRemove={() => setAttachments((prev) => prev.filter((_, i) => i !== idx))}
                        >
                            {att.file_name}
                        </Tag>
                    ))}
                </div>
            ) : null}

            <CollapseBox open={showFuseReason} testId="sup-no-progress-fuse-collapse">
                <Field
                    label="连续无进展或临期低进度说明"
                    required
                    helpTip="连续两期填报无进展或临近截止不足 3 天且进度低于 50% 时，登记无进展须填写不少于 5 字的受阻原因及下一步推进安排，系统将自动计入督办质量关注清单。"
                >
                    <Textarea
                        rows={2}
                        value={noProgressReason}
                        onChange={(e) => {
                            setNoProgressReason(e.target.value);
                            markDirty();
                        }}
                        placeholder="请如实填写本期暂无实质进展的客观受阻原因及下一步推进安排（不少于 5 个字）…"
                        data-testid="sup-no-progress-reason"
                    />
                </Field>
            </CollapseBox>

            <div style={{ display: 'flex', flexDirection: 'column', gap: 10, paddingTop: 4, borderTop: '1px solid var(--q-line)' }}>
                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: 12 }}>
                    <div
                        className="sup-switch-label"
                        onClick={() => {
                            setOfflineReported((prev) => !prev);
                            markDirty();
                        }}
                    >
                        <Switch
                            checked={offlineReported}
                            onChange={(v) => {
                                setOfflineReported(Boolean(v));
                                markDirty();
                            }}
                            label="已线下向领导汇报"
                            testId="sup-report-offline-switch"
                        />
                        <span>已线下汇报领导</span>
                    </div>

                    <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'flex-end', gap: 8, flexWrap: 'wrap' }}>
                        <Button
                            type="button"
                            variant="secondary"
                            icon="clock"
                            busy={noProgBusy}
                            disabled={submitBusy}
                            onClick={handleNoProgressSubmit}
                            data-testid="sup-report-no-progress"
                        >
                            {noProgressLabel}
                        </Button>
                        <Button
                            type="submit"
                            variant="primary"
                            busy={submitBusy}
                            disabled={noProgBusy}
                            data-testid="sup-report-submit"
                        >
                            提交进展
                        </Button>
                    </div>
                </div>
            </div>

            {simOpen ? (
                <SimilarSearchModal
                    open={simOpen}
                    taskId={taskId}
                    deptId={action.dept_id}
                    selectedCodes={(linkedTasks || []).map((l) => l.code)}
                    onSelectCode={handleBindLink}
                    onClose={() => setSimOpen(false)}
                />
            ) : null}
        </form>
    );
}
