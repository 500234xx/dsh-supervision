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
import { displayCode, LINK_RELATION_LABELS, readFilesAsAttachments } from '../../../lib/helpers.js';
import { DatePickerCn } from '../../../shared/ChineseDateInputs.jsx';
import { ProgressBadge } from '../../../shared/ProgressBadge.jsx';
import { SimilarSearchModal } from '../SimilarSearchModal.jsx';

const PCT_STEP5_OPTIONS = Array.from({ length: 21 }, (_, idx) => {
    const val = String(idx * 5);
    return { value: val, label: `${val}%` };
});

function snapPctToStep5(raw) {
    if (raw == null || raw === '') return '';
    const num = Number(raw);
    if (!Number.isFinite(num)) return '';
    return String(Math.max(0, Math.min(100, Math.round(num / 5) * 5)));
}

export function PlanForm({
    taskId,
    action,
    catFields,
    initialLinks = [],
    inlineExecutor = null,
    inlineDeptHeads = null,
    hideFirstBanner = false,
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
                    relation: l.relation || 'equal',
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
        () => similarItems.map(({ code, relation }) => ({ code, relation: relation || 'equal' })),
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
        const body = {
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
        if (inlineExecutor) {
            body.executor = inlineExecutor;
        }
        if (Array.isArray(inlineDeptHeads) && inlineDeptHeads.length > 0) {
            body.dept_heads = inlineDeptHeads;
            body.dept_head = inlineDeptHeads[0];
        }
        return body;
    };

    const handleSaveDraft = async () => {
        if (inlineExecutor !== null && !inlineExecutor) {
            toast?.('请先在上方选择具体执行人', 'danger');
            return;
        }
        setSaveBusy(true);
        try {
            await supApi(`/tasks/${taskId}/branches/${action.dept_id}/plan`, {
                method: 'POST',
                body: buildBody(true),
            });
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
        if (inlineExecutor !== null && !inlineExecutor) {
            toast?.('请先在上方选择具体执行人', 'danger');
            return;
        }
        if (inlineDeptHeads !== null && catFields?.dept_head !== false && inlineDeptHeads.length === 0) {
            toast?.('请至少选择一位部门负责人用于审批把关', 'danger');
            return;
        }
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
            {!hideFirstBanner ? (
                <div className="sup-first-banner" data-testid="sup-plan-first-banner">
                    <div>
                        <div className="sup-first-banner__title">首次填报 · 含完成标准核定</div>
                        <div className="sup-first-banner__desc">
                            本次为任务下达后的首次报送，请明确量化完成标准、完成时限与反馈频率，并同步填报首次工作进展；审批通过后即正式进入常态推进并办结首期填报。
                        </div>
                    </div>
                </div>
            ) : null}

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
                <div className="sup-kv-grid sup-kv-grid--status-pct">
                    <Field label="首次完成状态" required>
                        <Combobox
                            value={reportStatus}
                            onChange={(v) => {
                                setReportStatus(v);
                                if (v === '已完成' && showPct && !progressPct) {
                                    setProgressPct('100');
                                }
                                markDirty();
                            }}
                            options={REPORT_STATUS_OPTIONS.map((s) => ({ value: s, label: s }))}
                            testId="sup-plan-report-status"
                        />
                    </Field>
                    {showPct ? (
                        <Field label="首次形象进度">
                            <div className="sup-pct-hero">
                                <div className="sup-pct-hero__picker">
                                    <Combobox
                                        value={progressPct}
                                        onChange={(val) => {
                                            setProgressPct(val || '');
                                            markDirty();
                                        }}
                                        options={PCT_STEP5_OPTIONS}
                                        placeholder="选择进度"
                                        testId="sup-plan-progress-pct"
                                    />
                                </div>
                                <div className="sup-pct-hero__bar">
                                    <ProgressBadge
                                        pct={progressPct === '' ? 0 : progressPct}
                                        size="lg"
                                        testId="sup-plan-progress-badge"
                                    />
                                </div>
                            </div>
                        </Field>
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
                    <Button size="sm" variant="secondary" icon="link" onClick={() => setSimOpen(true)}>
                        关联任务
                    </Button>
                    {similarItems.map(({ code, label, relation }) => (
                        <Tag
                            key={code}
                            icon="link"
                            onRemove={() => {
                                setSimilarItems((prev) => prev.filter((x) => x.code !== code));
                                markDirty();
                            }}
                        >
                            {`${LINK_RELATION_LABELS[relation] || '等于'} · ${label}`}
                        </Tag>
                    ))}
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
                    onSelectCode={(cd, itemObj, relation = 'equal') => {
                        setSimilarItems((prev) => {
                            const nextLabel = (itemObj && displayCode(itemObj)) || cd;
                            const exists = prev.some((x) => x.code === cd);
                            if (exists) {
                                return prev.map((x) => (x.code === cd ? { ...x, relation, label: nextLabel } : x));
                            }
                            return [...prev, { code: cd, label: nextLabel, relation }];
                        });
                        markDirty();
                    }}
                    onClose={() => setSimOpen(false)}
                />
            ) : null}
        </form>
    );
}
