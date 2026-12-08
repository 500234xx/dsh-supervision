// 常态随时推进填报表单：形象进度每 5% 步进点选、支持「已线下汇报领导」免空话检测与「本周/本月/本季无进展」免推免审
import React, { useState } from 'react';
import {
    Button,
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
import { readFilesAsAttachments } from '../../../lib/helpers.js';

const PCT_STEP5_OPTIONS = Array.from({ length: 21 }, (_, idx) => {
    const val = String(idx * 5);
    return { value: val, label: `${val}%` };
});

function snapPctToStep5(raw) {
    if (raw == null || raw === '') return '';
    const num = Number(raw);
    if (!Number.isFinite(num)) return '';
    const clamped = Math.max(0, Math.min(100, Math.round(num / 5) * 5));
    return String(clamped);
}

const NO_PROGRESS_BY_FREQ = {
    weekly: '本周无进展',
    monthly: '本月无进展',
    quarterly: '本季无进展',
};

export function ReportForm({
    taskId,
    action,
    catFields,
    linkedTasks = [],
    priorReport = null,
    onDone,
    onDirtyChange,
}) {
    const toast = useToast();
    const showPct = catFields?.progress_pct !== false;
    const equalLinkedTasks = (linkedTasks || []).filter((l) => (l.relation || 'equal') === 'equal');
    const firstLinkedWithNote = (linkedTasks || []).find((l) => l.latest?.progress_note);
    const noProgressLabel = NO_PROGRESS_BY_FREQ[action.freq] || '本周无进展';

    const [reportStatus, setReportStatus] = useState(
        REPORT_STATUS_OPTIONS.includes(action.prefill_status) ? action.prefill_status : '推进中',
    );
    const [progressNote, setProgressNote] = useState(action.prefill_note || '');
    const [progressPct, setProgressPct] = useState(() => snapPctToStep5(action.prefill_pct));
    const [delayNote, setDelayNote] = useState(action.prefill_delay_note || '');
    const [offlineReported, setOfflineReported] = useState(false);
    const [attachments, setAttachments] = useState([]);
    const [syncLinked, setSyncLinked] = useState(false);

    const [aiBusy, setAiBusy] = useState(false);
    const [aiDiff, setAiDiff] = useState(null);
    const [submitBusy, setSubmitBusy] = useState(false);
    const [noProgBusy, setNoProgBusy] = useState(false);

    const markDirty = () => {
        if (onDirtyChange) onDirtyChange(true);
    };

    const submitEndpoint =
        action.report_id != null
            ? `/reports/${action.report_id}/submit`
            : `/tasks/${taskId}/branches/${action.dept_id}/report`;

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
                report_status: d.report_status,
                progress_pct: d.progress_pct,
                delay_note: d.delay_note,
            });
        } catch (err) {
            toast?.(err.message || '智能润色调用失败，请重试', 'danger');
        } finally {
            setAiBusy(false);
        }
    };

    const handleAdoptAi = (textVal) => {
        setProgressNote(textVal);
        if (aiDiff?.report_status) setReportStatus(aiDiff.report_status);
        if (showPct && aiDiff?.progress_pct != null) setProgressPct(snapPctToStep5(aiDiff.progress_pct));
        if (aiDiff?.delay_note) setDelayNote(aiDiff.delay_note);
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
        setNoProgBusy(true);
        try {
            await supApi(submitEndpoint, {
                method: 'POST',
                body: {
                    no_progress: true,
                    report_status: noProgressLabel,
                    progress_note: progressNote.trim() || noProgressLabel,
                    attachments,
                    sync_linked: syncLinked,
                },
            });
            if (onDirtyChange) onDirtyChange(false);
            toast?.(`已登记「${noProgressLabel}」（免审批直接完成本期）`);
            await onDone();
        } catch (err) {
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
                    sync_linked: syncLinked,
                },
            });
            if (onDirtyChange) onDirtyChange(false);
            toast?.(
                reportStatus === '已完成'
                    ? '已提交结项申请进入签批'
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

    return (
        <form onSubmit={handleSubmit} style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
            {action.is_proxy ? (
                <InlineNotice tone="default" title={`部门代办${action.executor_name ? `（原执行人：${action.executor_name}）` : ''}`} />
            ) : action.period_satisfied ? (
                <InlineNotice tone="brand" title="本期已填报，可补充最新进展或提报完成" />
            ) : action.periods_count > 1 ? (
                <div className="q-subtle">
                    {`待报 ${action.periods_count} 期，本次提交最早待报期（截止 ${action.open_reports?.[0]?.period_end || '—'}）`}
                </div>
            ) : null}

            <div className="sup-kv-grid">
                <Field label="完成状态" required>
                    <Combobox
                        value={reportStatus}
                        onChange={(v) => {
                            setReportStatus(v);
                            if (v === '已完成' && showPct && !progressPct) setProgressPct('100');
                            markDirty();
                        }}
                        options={REPORT_STATUS_OPTIONS.map((s) => ({ value: s, label: s }))}
                        testId="sup-report-status"
                    />
                </Field>
                {showPct ? (
                    <Field label="形象进度">
                        <Combobox
                            value={progressPct}
                            onChange={(val) => {
                                setProgressPct(val || '');
                                markDirty();
                            }}
                            options={PCT_STEP5_OPTIONS}
                            placeholder="选择进度"
                            testId="sup-report-pct"
                        />
                    </Field>
                ) : null}
            </div>

            <Field label="本期进展" required>
                <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 6, flexWrap: 'wrap', marginBottom: 6 }}>
                    {priorReport?.progress_note ? (
                        <Button
                            size="sm"
                            variant="ghost"
                            onClick={() => {
                                setProgressNote(priorReport.progress_note);
                                if (REPORT_STATUS_OPTIONS.includes(priorReport.report_status)) {
                                    setReportStatus(priorReport.report_status);
                                }
                                if (showPct && priorReport.progress_pct != null) {
                                    setProgressPct(snapPctToStep5(priorReport.progress_pct));
                                }
                                markDirty();
                            }}
                            data-testid="sup-report-fill-prior"
                        >
                            带入上期
                        </Button>
                    ) : null}
                    {firstLinkedWithNote ? (
                        <Button
                            size="sm"
                            variant="ghost"
                            onClick={() => {
                                const lt = firstLinkedWithNote.latest;
                                setProgressNote(lt.progress_note);
                                if (REPORT_STATUS_OPTIONS.includes(lt.report_status)) {
                                    setReportStatus(lt.report_status);
                                }
                                if (showPct && lt.progress_pct != null) {
                                    setProgressPct(snapPctToStep5(lt.progress_pct));
                                }
                                markDirty();
                            }}
                            data-testid="sup-report-fill-linked"
                        >
                            带入关联进展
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
                        智能润色
                    </Button>
                </div>
                <Textarea
                    rows={3}
                    value={progressNote}
                    onChange={(e) => {
                        setProgressNote(e.target.value);
                        markDirty();
                    }}
                    placeholder="填写本期关键进展、数据及成果…"
                    data-testid="sup-report-note"
                />
            </Field>

            {aiDiff ? (
                <PolishDiffView
                    originalText={aiDiff.originalText}
                    suggestedText={aiDiff.suggestedText}
                    title="智能润色对比"
                    onAdopt={handleAdoptAi}
                    onDiscard={() => setAiDiff(null)}
                />
            ) : null}

            {reportStatus === '延期' ? (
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
            ) : null}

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

            <div style={{ display: 'flex', flexDirection: 'column', gap: 10, paddingTop: 4, borderTop: '1px solid var(--q-line)' }}>
                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: 12 }}>
                    <label style={{ display: 'inline-flex', alignItems: 'center', gap: 8, cursor: 'pointer', fontSize: 'var(--q-fs-body-sm)' }}>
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
                    </label>

                    {equalLinkedTasks.length > 0 ? (
                        <label style={{ display: 'inline-flex', alignItems: 'center', gap: 8, cursor: 'pointer', fontSize: 'var(--q-fs-body-sm)' }}>
                            <Switch checked={syncLinked} onChange={setSyncLinked} label="同步更新等价关联任务" testId="sup-report-sync" />
                            <span>{`同步更新等价任务（${equalLinkedTasks.length} 项）`}</span>
                        </label>
                    ) : null}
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
        </form>
    );
}
