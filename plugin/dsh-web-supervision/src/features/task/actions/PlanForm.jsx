// 首次填报表单（v2.5.15：合并「量化完成标准核定 + 首次工作进展」，一次送审通过即正式激活并办结首期）
import React, { useMemo, useState } from 'react';
import {
    Button,
    CollapseBox,
    Combobox,
    Field,
    FileDropzone,
    Switch,
    Tag,
    Textarea,
    useToast,
} from '@dsh-web/ui';
import { supApi } from '../../../app/api.js';
import { FREQ_OPTIONS, REPORT_STATUS_OPTIONS } from '../../../lib/status.js';
import { displayCode, readFilesAsAttachments } from '../../../lib/helpers.js';
import { DatePickerCn } from '../../../shared/ChineseDateInputs.jsx';
import { ProgressPctField, snapPctToStep5 } from '../../../shared/ProgressBadge.jsx';
import { SimilarSearchModal } from '../SimilarSearchModal.jsx';

export function PlanForm({
    taskId,
    action,
    catFields,
    initialLinks = [],
    onDone,
    onSubmitted,
    onDirtyChange,
}) {
    const toast = useToast();
    const needStandard = catFields?.standard !== false;
    const showPct = catFields?.progress_pct !== false;
    const [standard, setStandard] = useState(action.prefill_note || '');
    const [deadline, setDeadline] = useState(action.prefill_deadline || '');
    const [freq, setFreq] = useState(action.prefill_freq || 'weekly');

    // 首次工作进展字段（与完成标准合并同一次送审）
    const [reportStatus, setReportStatus] = useState(
        REPORT_STATUS_OPTIONS.includes(action.prefill_status) ? action.prefill_status : '推进中',
    );
    const [progressPct, setProgressPct] = useState(() => snapPctToStep5(action.prefill_pct));
    const [progressNote, setProgressNote] = useState(action.prefill_progress_note || '');
    const [delayNote, setDelayNote] = useState(action.prefill_delay_note || '');
    const [offlineReported, setOfflineReported] = useState(Boolean(action.prefill_offline_reported));
    const [attachments, setAttachments] = useState([]);
    const existingAttachments = Array.isArray(action.attachments) ? action.attachments : [];

    const [similarItems, setSimilarItems] = useState(() => {
        const seen = new Set();
        const out = [];
        for (const l of initialLinks || []) {
            if (l?.code && !seen.has(l.code)) {
                seen.add(l.code);
                out.push({
                    code: l.code,
                    label: displayCode(l),
                });
            }
        }
        return out;
    });
    const [simOpen, setSimOpen] = useState(false);
    const [saveBusy, setSaveBusy] = useState(false);
    const [submitBusy, setSubmitBusy] = useState(false);

    const markDirty = () => {
        if (onDirtyChange) onDirtyChange(true);
    };

    const similarPayload = useMemo(
        () => similarItems.map(({ code }) => ({ code })),
        [similarItems],
    );

    const handleFiles = async (files) => {
        try {
            const items = await readFilesAsAttachments(files);
            setAttachments((prev) => [...prev, ...items]);
            markDirty();
        } catch (err) {
            toast?.(err.message || '读取佐证材料失败', 'danger');
        }
    };

    const buildBody = (isDraft) => {
        let parsedPct = null;
        if (showPct && progressPct !== '') {
            const num = Number(progressPct);
            if (Number.isFinite(num)) parsedPct = Math.max(0, Math.min(100, Math.round(num)));
        }
        return {
            draft: isDraft,
            standard: standard.trim(),
            deadline,
            freq,
            similar_codes: similarPayload,
            has_first_report: true,
            report_status: reportStatus,
            progress_pct: parsedPct,
            progress_note: progressNote.trim(),
            delay_note: delayNote.trim(),
            offline_reported: offlineReported,
            attachments,
        };
    };

    const handleSaveDraft = async () => {
        setSaveBusy(true);
        try {
            await supApi(`/tasks/${taskId}/branches/${action.dept_id}/plan`, {
                method: 'POST',
                body: buildBody(true),
            });
            setAttachments([]);
            if (onDirtyChange) onDirtyChange(false);
            toast?.('已暂存完成标准与首次进展草稿');
            await onDone();
        } catch (err) {
            toast?.(err.message || '保存草稿失败', 'danger');
        } finally {
            setSaveBusy(false);
        }
    };

    const handleSubmit = async (e) => {
        e.preventDefault();
        if (needStandard && !standard.trim()) {
            toast?.('请填写量化完成标准', 'danger');
            return;
        }
        if (!deadline) {
            toast?.('请选择本支线完成时限', 'danger');
            return;
        }
        if (reportStatus === '延期' && !delayNote.trim()) {
            toast?.('状态选为「延期」时必须填写延期说明与整改节点', 'danger');
            return;
        }
        if (showPct) {
            const pctNum = progressPct === '' ? null : Math.round(Number(progressPct));
            if (reportStatus === '已完成' && pctNum !== 100) {
                toast?.('完成状态为「已完成」时，形象进度必须为 100%', 'danger');
                return;
            }
            if (reportStatus !== '已完成' && pctNum === 100) {
                toast?.('形象进度为 100% 时，完成状态必须选择「已完成」', 'danger');
                return;
            }
        }
        setSubmitBusy(true);
        try {
            await supApi(`/tasks/${taskId}/branches/${action.dept_id}/plan`, {
                method: 'POST',
                body: buildBody(false),
            });
            if (onDirtyChange) onDirtyChange(false);
            toast?.('已合并提交完成标准与首次工作进展，待各级领导核定');
            if (onSubmitted) await onSubmitted();
            else await onDone();
        } catch (err) {
            toast?.(err.message || '提交首次填报失败', 'danger');
        } finally {
            setSubmitBusy(false);
        }
    };

    const anyBusy = saveBusy || submitBusy;

    return (
        <form onSubmit={handleSubmit} style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
            <div className="sup-first-banner" data-testid="sup-plan-first-banner">
                <div>
                    <div className="sup-first-banner__title">首次填报 · 含完成标准核定</div>
                    <div className="sup-first-banner__desc">
                        本次为任务下达后的首次报送，请明确量化完成标准、完成时限与反馈频率，并同步填报首次工作进展；审批通过后即正式进入常态推进并办结首期填报。
                    </div>
                </div>
            </div>

            <div className="sup-form-highlight">
                {needStandard ? (
                    <Field label="完成标准" required hint="含阶段时间点的子标准将由系统在后台自动识别并同步至工作日历提醒">
                        <Textarea
                            rows={3}
                            value={standard}
                            onChange={(e) => {
                                setStandard(e.target.value);
                                markDirty();
                            }}
                            placeholder="请填写可核验、可量化的本部门交付标准…"
                            data-testid="sup-plan-standard"
                        />
                    </Field>
                ) : null}

                <div className="sup-kv-grid">
                    <Field label="本支线完成时限" required>
                        <DatePickerCn
                            value={deadline}
                            onChange={(v) => {
                                setDeadline(v);
                                markDirty();
                            }}
                            allowClear={false}
                            testId="sup-plan-deadline"
                        />
                    </Field>
                    <Field label="周期反馈频率" required>
                        <Combobox
                            value={freq}
                            onChange={(v) => {
                                setFreq(v);
                                markDirty();
                            }}
                            options={FREQ_OPTIONS}
                            testId="sup-plan-freq"
                        />
                    </Field>
                </div>
            </div>

            <div className="sup-form-highlight" data-testid="sup-plan-first-progress-block">
                <div className="sup-kv-grid">
                    <Field label="首次完成状态" required>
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
                            testId="sup-plan-report-status"
                        />
                    </Field>
                    {showPct ? (
                        <ProgressPctField
                            label="首次形象进度"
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
                            testId="sup-plan-progress-pct"
                            badgeTestId="sup-plan-progress-badge"
                        />
                    ) : null}
                </div>

                <Field label="首次工作进展（与完成标准合并送审）">
                    <Textarea
                        rows={3}
                        value={progressNote}
                        onChange={(e) => {
                            setProgressNote(e.target.value);
                            markDirty();
                        }}
                        placeholder="填写当前已开展工作、阶段数据与下一步安排（如仅核定完成标准可简述启动安排）…"
                        data-testid="sup-plan-progress-note"
                    />
                </Field>

                <CollapseBox open={reportStatus === '延期'}>
                    <Field label="延期说明与整改节点" required>
                        <Textarea
                            rows={2}
                            value={delayNote}
                            onChange={(e) => {
                                setDelayNote(e.target.value);
                                markDirty();
                            }}
                            placeholder="说明延期原因及追赶节点…"
                            data-testid="sup-plan-delay-note"
                        />
                    </Field>
                </CollapseBox>

                <FileDropzone
                    label="首次佐证材料（可选）"
                    multiple
                    onFiles={handleFiles}
                    testId="sup-plan-files"
                />

                {existingAttachments.length > 0 ? (
                    <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', alignItems: 'center' }} data-testid="sup-plan-existing-attachments">
                        <span className="q-subtle" style={{ fontSize: 'var(--q-fs-caption)' }}>已上传佐证：</span>
                        {existingAttachments.map((att, idx) => (
                            <Tag key={`ex-${att.id || att.file_name}-${idx}`} icon="paperclip">
                                {att.file_name}
                            </Tag>
                        ))}
                    </div>
                ) : null}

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
            </div>

            {similarItems.length > 0 ? (
                <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
                    <span className="q-subtle" style={{ fontSize: 'var(--q-fs-caption)' }}>已关联任务：</span>
                    {similarItems.map(({ code, label }) => (
                        <Tag
                            key={code}
                            icon="link"
                            onRemove={() => {
                                setSimilarItems((prev) => prev.filter((x) => x.code !== code));
                                markDirty();
                            }}
                        >
                            {label}
                        </Tag>
                    ))}
                </div>
            ) : null}

            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: 8 }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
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
                            testId="sup-plan-offline-switch"
                        />
                        <span>已线下汇报领导</span>
                    </div>
                    <Button variant="secondary" icon="link" onClick={() => setSimOpen(true)}>
                        关联任务
                    </Button>
                </div>
                <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                    <Button
                        variant="secondary"
                        busy={saveBusy}
                        disabled={anyBusy && !saveBusy}
                        onClick={handleSaveDraft}
                        data-testid="sup-plan-save"
                    >
                        保存草稿
                    </Button>
                    <Button
                        type="submit"
                        variant="primary"
                        busy={submitBusy}
                        disabled={anyBusy && !submitBusy}
                        data-testid="sup-plan-submit"
                    >
                        提交首次填报
                    </Button>
                </div>
            </div>

            {simOpen ? (
                <SimilarSearchModal
                    open={simOpen}
                    taskId={taskId}
                    deptId={action.dept_id}
                    selectedCodes={similarItems.map((x) => x.code)}
                    onSelectCode={(cd, itemObj) => {
                        setSimilarItems((prev) => {
                            const nextLabel = (itemObj && displayCode(itemObj)) || cd;
                            if (prev.some((x) => x.code === cd)) return prev;
                            return [...prev, { code: cd, label: nextLabel }];
                        });
                        markDirty();
                    }}
                    onClose={() => setSimOpen(false)}
                />
            ) : null}
        </form>
    );
}
