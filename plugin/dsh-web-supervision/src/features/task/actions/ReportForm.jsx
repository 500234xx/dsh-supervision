// 常态随时推进填报表单：兼容已有待填单（/reports/{id}/submit）与无预生成单即时填报（/tasks/{id}/branches/{deptId}/report）
import React, { useState } from 'react';
import {
    Button,
    Combobox,
    Field,
    FileDropzone,
    InlineNotice,
    Input,
    PolishDiffView,
    Switch,
    Tag,
    Textarea,
    useToast,
} from '@dsh-web/ui';
import { supApi } from '../../../app/api.js';
import { REPORT_STATUS_OPTIONS } from '../../../lib/status.js';
import { readFilesAsAttachments } from '../../../lib/helpers.js';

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
    const firstLinkedWithNote = linkedTasks.find((l) => l.latest?.progress_note);

    const [reportStatus, setReportStatus] = useState(action.prefill_status || '推进中');
    const [progressNote, setProgressNote] = useState(action.prefill_note || '');
    const [progressPct, setProgressPct] = useState(
        action.prefill_pct != null ? String(Math.round(action.prefill_pct)) : '',
    );
    const [delayNote, setDelayNote] = useState(action.prefill_delay_note || '');
    const [attachments, setAttachments] = useState([]);
    const [syncLinked, setSyncLinked] = useState(false);

    const [aiBusy, setAiBusy] = useState(false);
    const [aiDiff, setAiDiff] = useState(null);
    const [submitBusy, setSubmitBusy] = useState(false);

    const markDirty = () => {
        if (onDirtyChange) onDirtyChange(true);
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
        if (showPct && aiDiff?.progress_pct != null) setProgressPct(String(aiDiff.progress_pct));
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

    const handleSubmit = async (e) => {
        e.preventDefault();
        if (!progressNote.trim()) {
            toast?.('请填写本期完成情况', 'danger');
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
                toast?.('形象进度须在 0–100% 之间', 'danger');
                return;
            }
            parsedPct = Math.round(pctNum);
        }
        setSubmitBusy(true);
        try {
            const submitUrl =
                action.report_id != null
                    ? `/reports/${action.report_id}/submit`
                    : `/tasks/${taskId}/branches/${action.dept_id}/report`;
            await supApi(submitUrl, {
                method: 'POST',
                body: {
                    report_status: reportStatus,
                    progress_note: progressNote.trim(),
                    progress_pct: parsedPct,
                    delay_note: delayNote.trim(),
                    attachments,
                    sync_linked: syncLinked,
                },
            });
            if (onDirtyChange) onDirtyChange(false);
            toast?.(reportStatus === '已完成' ? '已提交结项申请进入签批' : '进展填报已提交审核');
            await onDone();
        } catch (err) {
            toast?.(err.message || '提交进展失败', 'danger');
        } finally {
            setSubmitBusy(false);
        }
    };

    return (
        <form onSubmit={handleSubmit} style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
            {action.period_satisfied ? (
                <InlineNotice tone="brand" title="本周期已履约">
                    本周期已履约，可继续补充最新进展或提报已完成。
                </InlineNotice>
            ) : action.periods_count > 1 ? (
                <div className="q-subtle">
                    当前支线共有 {action.periods_count} 期未交填报单，本次提交最早待报期次（截止 {action.open_reports?.[0]?.period_end || '—'}）。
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
                    <Field label="形象进度（0–100%）">
                        <Input
                            type="number"
                            min={0}
                            max={100}
                            value={progressPct}
                            onChange={(e) => {
                                setProgressPct(e.target.value);
                                markDirty();
                            }}
                            placeholder="如 75"
                            data-testid="sup-report-pct"
                        />
                    </Field>
                ) : null}
            </div>

            <Field
                label="最新工作进展与完成情况"
                required
                hint="可先输入关键事实要点，点击右侧「智能润色」生成规范汇报并对比采纳"
            >
                <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 6, flexWrap: 'wrap', marginBottom: 6 }}>
                    {priorReport?.progress_note ? (
                        <Button
                            size="sm"
                            variant="ghost"
                            onClick={() => {
                                setProgressNote(priorReport.progress_note);
                                if (priorReport.report_status) setReportStatus(priorReport.report_status);
                                if (showPct && priorReport.progress_pct != null) {
                                    setProgressPct(String(Math.round(priorReport.progress_pct)));
                                }
                                markDirty();
                            }}
                            data-testid="sup-report-fill-prior"
                        >
                            带入上期填报
                        </Button>
                    ) : null}
                    {firstLinkedWithNote ? (
                        <Button
                            size="sm"
                            variant="ghost"
                            onClick={() => {
                                const lt = firstLinkedWithNote.latest;
                                setProgressNote(lt.progress_note);
                                if (lt.report_status) setReportStatus(lt.report_status);
                                if (showPct && lt.progress_pct != null) {
                                    setProgressPct(String(Math.round(lt.progress_pct)));
                                }
                                markDirty();
                            }}
                            data-testid="sup-report-fill-linked"
                        >
                            带入关联任务进展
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
                    rows={4}
                    value={progressNote}
                    onChange={(e) => {
                        setProgressNote(e.target.value);
                        markDirty();
                    }}
                    placeholder="请如实填写完成的节点工作、量化数据及交付成果…"
                    data-testid="sup-report-note"
                />
            </Field>

            {aiDiff ? (
                <PolishDiffView
                    originalText={aiDiff.originalText}
                    suggestedText={aiDiff.suggestedText}
                    title="智能润色对比预览"
                    onAdopt={handleAdoptAi}
                    onDiscard={() => setAiDiff(null)}
                />
            ) : null}

            {reportStatus === '延期' ? (
                <Field label="延期情况与追赶措施" required>
                    <Textarea
                        rows={2}
                        value={delayNote}
                        onChange={(e) => {
                            setDelayNote(e.target.value);
                            markDirty();
                        }}
                        placeholder="请说明延期客观原因及下一步整改节点…"
                        data-testid="sup-report-delay"
                    />
                </Field>
            ) : null}

            <FileDropzone
                label="上传佐证材料（可选）"
                hint="支持 PDF、图片、文本文档或 Office 附件"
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

            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: 12 }}>
                {linkedTasks.length > 0 ? (
                    <label style={{ display: 'inline-flex', alignItems: 'center', gap: 8, cursor: 'pointer', fontSize: 'var(--q-fs-body-sm)' }}>
                        <Switch checked={syncLinked} onChange={setSyncLinked} label="同步更新关联任务" testId="sup-report-sync" />
                        <span>{`同步更新已关联任务（${linkedTasks.length} 项）`}</span>
                    </label>
                ) : <span />}
                <Button type="submit" variant="primary" busy={submitBusy} data-testid="sup-report-submit">
                    提交进展填报
                </Button>
            </div>
        </form>
    );
}
