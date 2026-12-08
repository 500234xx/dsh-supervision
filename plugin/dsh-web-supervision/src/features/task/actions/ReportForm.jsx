// 常态随时推进填报表单：形象进度每 5% 步进点选、支持「已线下汇报领导」免空话检测与「本周/本月/本季无进展」免推免审
import React, { useState } from 'react';
import {
    Button,
    CheckControl,
    CollapseBox,
    Combobox,
    Field,
    FileDropzone,
    HelpTip,
    InlineNotice,
    PolishDiffView,
    Switch,
    Tag,
    Textarea,
    useToast,
} from '@dsh-web/ui';
import { supApi } from '../../../app/api.js';
import { REPORT_STATUS_OPTIONS, todayIsoCn } from '../../../lib/status.js';
import { readFilesAsAttachments } from '../../../lib/helpers.js';
import { DateInputCn } from '../../../shared/ChineseDateInputs.jsx';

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

function parseReportMilestones(raw) {
    let list = raw;
    if (typeof list === 'string') {
        try {
            list = JSON.parse(list);
        } catch {
            list = [];
        }
    }
    if (!Array.isArray(list)) return [];
    return list
        .filter((m) => m && String(m.title || '').trim())
        .map((m, idx) => ({
            id: m.id || `m${idx + 1}`,
            title: String(m.title || '').trim(),
            due_date: String(m.due_date || ''),
            done: Boolean(m.done),
            done_at: String(m.done_at || ''),
        }));
}

export function ReportForm({
    taskId,
    action,
    branchLine = null,
    catFields,
    linkedTasks = [],
    priorReport = null,
    onDone,
    onDirtyChange,
}) {
    const toast = useToast();
    const today = todayIsoCn();
    const showPct = catFields?.progress_pct !== false;
    const firstLinkedWithNote = linkedTasks.find((l) => l.latest?.progress_note);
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
    const [completedDate, setCompletedDate] = useState(() => {
        if (action.prefill_completed_date) return action.prefill_completed_date;
        if (action.completed_date) return action.completed_date;
        if (action.prefill_status === '已完成') return todayIsoCn();
        return '';
    });
    const [delayNote, setDelayNote] = useState(action.prefill_delay_note || '');
    const [offlineReported, setOfflineReported] = useState(false);
    const [attachments, setAttachments] = useState([]);
    const [syncLinked, setSyncLinked] = useState(false);
    const [milestones, setMilestones] = useState(() => {
        const fromAct = parseReportMilestones(action.milestones);
        return fromAct.length > 0 ? fromAct : parseReportMilestones(branchLine?.milestones);
    });
    const [fuseTriggered, setFuseTriggered] = useState(false);
    const [noProgressReason, setNoProgressReason] = useState('');
    const showFuseReason = initialFuseActive || fuseTriggered;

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
        if (aiDiff?.report_status) {
            setReportStatus(aiDiff.report_status);
            if (aiDiff.report_status === '已完成' && !completedDate) {
                setCompletedDate(todayIsoCn());
            }
        }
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

    const toggleMilestoneDone = (idx, nextDone) => {
        setMilestones((prev) =>
            prev.map((m, i) =>
                i === idx
                    ? {
                          ...m,
                          done: Boolean(nextDone),
                          done_at: nextDone ? m.done_at || today : '',
                      }
                    : m,
            ),
        );
        markDirty();
    };

    const buildMilestoneUpdatesPayload = () =>
        milestones.length > 0
            ? {
                  milestone_updates: milestones.map((m, idx) => ({
                      id: m.id || `m${idx + 1}`,
                      title: m.title,
                      due_date: m.due_date || '',
                      done: Boolean(m.done),
                  })),
                  milestones,
              }
            : {};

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
                    sync_linked: syncLinked,
                    ...buildMilestoneUpdatesPayload(),
                },
            });
            if (onDirtyChange) onDirtyChange(false);
            toast?.(`已登记「${noProgressLabel}」（免审批直接完成本期）`);
            await onDone();
        } catch (err) {
            if (
                err?.code === 'NO_PROGRESS_REASON_REQUIRED' ||
                err?.status === 400
            ) {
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
        setSubmitBusy(true);
        try {
            await supApi(submitEndpoint, {
                method: 'POST',
                body: {
                    report_status: reportStatus,
                    progress_note: progressNote.trim(),
                    progress_pct: parsedPct,
                    completed_date: completedDate,
                    delay_note: delayNote.trim(),
                    offline_reported: offlineReported,
                    no_progress: false,
                    attachments,
                    sync_linked: syncLinked,
                    ...buildMilestoneUpdatesPayload(),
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
                <InlineNotice tone="default" title={`当前为部门代办填报${action.executor_name ? `（原执行人：${action.executor_name}）` : ''}`}>
                    代填提交后将按正常流程呈送本部门负责人与分管领导签批（点「{noProgressLabel}」免推免审）。
                </InlineNotice>
            ) : action.period_satisfied ? (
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
                            if (v === '已完成') {
                                if (showPct && !progressPct) setProgressPct('100');
                                if (!completedDate) setCompletedDate(todayIsoCn());
                            }
                            markDirty();
                        }}
                        options={REPORT_STATUS_OPTIONS.map((s) => ({ value: s, label: s }))}
                        testId="sup-report-status"
                    />
                </Field>
                {showPct ? (
                    <Field label="形象进度（每 5% 递增点选）">
                        <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                            <Combobox
                                value={progressPct}
                                onChange={(val) => {
                                    setProgressPct(val || '');
                                    markDirty();
                                }}
                                options={PCT_STEP5_OPTIONS}
                                placeholder="选择形象进度（0%–100%）"
                                testId="sup-report-pct"
                            />
                            <div
                                className="sup-mr-mini-track"
                                style={{ maxWidth: 'none' }}
                                aria-hidden="true"
                            >
                                <div
                                    className="sup-mr-mini-fill"
                                    style={{
                                        width: `${Math.max(0, Math.min(100, Number(progressPct) || 0))}%`,
                                    }}
                                />
                            </div>
                        </div>
                    </Field>
                ) : null}
                <Field
                    label="实际完成时间"
                    helpTip="提报已完成时默认带入当天日期，也可按实际办结日期修改或清空。"
                >
                    <DateInputCn
                        value={completedDate}
                        onChange={(val) => {
                            setCompletedDate(val || '');
                            markDirty();
                        }}
                        allowClear
                        placeholder="选择实际完成日期（可选）"
                        testId="sup-report-completed-date"
                    />
                </Field>
            </div>

            <Field
                label="最新工作进展与完成情况"
                required
                hint="可先输入关键事实要点，点击右侧「智能润色」生成规范汇报；若本周期暂无新进展可直接点底部「本周无进展」"
            >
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
                                if (priorReport.completed_date) {
                                    setCompletedDate(priorReport.completed_date);
                                } else if (priorReport.report_status === '已完成' && !completedDate) {
                                    setCompletedDate(todayIsoCn());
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
                                if (REPORT_STATUS_OPTIONS.includes(lt.report_status)) {
                                    setReportStatus(lt.report_status);
                                }
                                if (showPct && lt.progress_pct != null) {
                                    setProgressPct(snapPctToStep5(lt.progress_pct));
                                }
                                if (lt.completed_date) {
                                    setCompletedDate(lt.completed_date);
                                } else if (lt.report_status === '已完成' && !completedDate) {
                                    setCompletedDate(todayIsoCn());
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

            {milestones.length > 0 ? (
                <div className="sup-milestone-list" data-testid="sup-report-milestones" style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                    <div style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                        <span style={{ fontWeight: 600, fontSize: 'var(--q-fs-body-sm)' }}>阶段里程碑节点勾选</span>
                        <span className="q-subtle">
                            {`（已完成 ${milestones.filter((m) => m.done).length}/${milestones.length}）`}
                        </span>
                    </div>
                    {milestones.map((ms, mIdx) => {
                        const isOverdue = !ms.done && ms.due_date && ms.due_date < today;
                        return (
                            <div
                                key={ms.id || mIdx}
                                className="sup-milestone-row"
                                style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8, flexWrap: 'wrap' }}
                            >
                                <CheckControl
                                    checked={Boolean(ms.done)}
                                    onChange={(val) => toggleMilestoneDone(mIdx, val)}
                                    testId={`sup-report-ms-check-${ms.id || mIdx}`}
                                >
                                    {ms.title}
                                </CheckControl>
                                <div style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                                    {ms.due_date ? <span className="q-subtle q-mono">{`时限 ${ms.due_date}`}</span> : null}
                                    {isOverdue ? (
                                        <Tag tone="warn">节点滞后</Tag>
                                    ) : ms.done ? (
                                        <Tag tone="ok">已达成</Tag>
                                    ) : null}
                                </div>
                            </div>
                        );
                    })}
                </div>
            ) : null}

            <CollapseBox open={reportStatus === '延期'} testId="sup-report-delay-collapse">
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
            </CollapseBox>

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

                    {linkedTasks.length > 0 ? (
                        <div
                            className="sup-switch-label"
                            onClick={() => setSyncLinked((prev) => !prev)}
                        >
                            <Switch checked={syncLinked} onChange={setSyncLinked} label="同步更新关联任务" testId="sup-report-sync" />
                            <span>{`同步更新已关联任务（${linkedTasks.length} 项）`}</span>
                        </div>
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
                        {`${noProgressLabel}（免推免审）`}
                    </Button>
                    <Button
                        type="submit"
                        variant="primary"
                        busy={submitBusy}
                        disabled={noProgBusy}
                        data-testid="sup-report-submit"
                    >
                        提交进展填报
                    </Button>
                </div>
            </div>
        </form>
    );
}
