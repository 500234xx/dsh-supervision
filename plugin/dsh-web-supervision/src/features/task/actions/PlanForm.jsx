import React, { useMemo, useState } from 'react';
import {
    Button,
    CheckControl,
    Combobox,
    Field,
    HelpTip,
    IconButton,
    Input,
    Tag,
    Textarea,
    useToast,
} from '@dsh-web/ui';
import { supApi } from '../../../app/api.js';
import { FREQ_OPTIONS } from '../../../lib/status.js';
import { displayCode, LINK_RELATION_LABELS } from '../../../lib/helpers.js';
import { DateInputCn, DatePickerCn } from '../../../shared/ChineseDateInputs.jsx';
import { SimilarSearchModal } from '../SimilarSearchModal.jsx';

function normalizePlanMilestones(raw) {
    let list = raw;
    if (typeof list === 'string') {
        try {
            list = JSON.parse(list);
        } catch {
            list = [];
        }
    }
    if (!Array.isArray(list)) return [];
    return list.map((m, idx) => ({
        id: m?.id || `m${idx + 1}`,
        title: String(m?.title || ''),
        due_date: String(m?.due_date || ''),
        done: Boolean(m?.done),
        done_at: String(m?.done_at || ''),
    }));
}

export function PlanForm({
    taskId,
    action,
    branchLine = null,
    catFields,
    initialLinks = [],
    onDone,
    onSubmitted,
    onDirtyChange,
}) {
    const toast = useToast();
    const needStandard = catFields?.standard !== false;
    const [standard, setStandard] = useState(action.prefill_note || '');
    const [deadline, setDeadline] = useState(action.prefill_deadline || '');
    const [freq, setFreq] = useState(action.prefill_freq || 'weekly');
    const [milestones, setMilestones] = useState(() =>
        normalizePlanMilestones(action.milestones ?? action.prefill_milestones ?? branchLine?.milestones),
    );
    const [msAiBusy, setMsAiBusy] = useState(false);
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

    const buildCleanMilestones = () =>
        milestones
            .filter((m) => String(m.title || '').trim())
            .map((m, idx) => ({
                id: m.id || `m${idx + 1}`,
                title: String(m.title || '').trim(),
                due_date: m.due_date || '',
                done: Boolean(m.done),
                ...(m.done_at ? { done_at: m.done_at } : {}),
            }));

    const addMilestone = () => {
        setMilestones((prev) => [
            ...prev,
            {
                id: `m${Date.now()}_${prev.length + 1}`,
                title: '',
                due_date: deadline || '',
                done: false,
                done_at: '',
            },
        ]);
        markDirty();
    };

    const updateMilestone = (idx, patch) => {
        setMilestones((prev) => prev.map((m, i) => (i === idx ? { ...m, ...patch } : m)));
        markDirty();
    };

    const removeMilestone = (idx) => {
        setMilestones((prev) => prev.filter((_, i) => i !== idx));
        markDirty();
    };

    const handleAiMilestones = async () => {
        setMsAiBusy(true);
        try {
            const res = await supApi(`/tasks/${taskId}/branches/${action.dept_id}/milestones-ai`, {
                method: 'POST',
                body: {
                    standard: standard.trim(),
                    deadline,
                },
            });
            const nextMs = normalizePlanMilestones(res.milestones || []);
            setMilestones(nextMs);
            markDirty();
            toast?.(`已智能提取 ${nextMs.length} 个阶段里程碑节点`);
        } catch (err) {
            toast?.(err.message || '智能提取里程碑失败', 'danger');
        } finally {
            setMsAiBusy(false);
        }
    };

    const similarPayload = useMemo(
        () => similarItems.map(({ code, relation }) => ({ code, relation: relation || 'equal' })),
        [similarItems],
    );

    const handleSaveDraft = async () => {
        setSaveBusy(true);
        try {
            await supApi(`/tasks/${taskId}/branches/${action.dept_id}/plan`, {
                method: 'POST',
                body: {
                    draft: true,
                    standard: standard.trim(),
                    deadline,
                    freq,
                    similar_codes: similarPayload,
                    milestones: buildCleanMilestones(),
                },
            });
            if (onDirtyChange) onDirtyChange(false);
            toast?.('已保存完成标准草稿');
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
            toast?.('请选择完成时限', 'danger');
            return;
        }
        setSubmitBusy(true);
        try {
            await supApi(`/tasks/${taskId}/branches/${action.dept_id}/plan`, {
                method: 'POST',
                body: {
                    draft: false,
                    standard: standard.trim(),
                    deadline,
                    freq,
                    similar_codes: similarPayload,
                    milestones: buildCleanMilestones(),
                },
            });
            if (onDirtyChange) onDirtyChange(false);
            toast?.('完成标准已提交审核');
            if (onSubmitted) await onSubmitted();
            else await onDone();
        } catch (err) {
            toast?.(err.message || '提交完成标准失败', 'danger');
        } finally {
            setSubmitBusy(false);
        }
    };

    const anyBusy = saveBusy || submitBusy;

    return (
        <form onSubmit={handleSubmit} style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
            {needStandard ? (
                <Field label="完成标准" required>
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

            <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8, flexWrap: 'wrap' }}>
                    <div style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                        <span style={{ fontWeight: 600, fontSize: 'var(--q-fs-body-sm)' }}>阶段里程碑节点（可选）</span>
                        <HelpTip
                            label="阶段里程碑说明"
                            text="跨月或长周期任务可拆解 2 至 5 个关键时间节点，后续推进填报可直接勾选达成进度，节点逾期系统自动标警提示。"
                        />
                    </div>
                    <div style={{ display: 'inline-flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
                        <Button
                            size="sm"
                            variant="secondary"
                            icon="spark"
                            busy={msAiBusy}
                            disabled={anyBusy}
                            onClick={handleAiMilestones}
                            data-testid="sup-milestone-ai-btn"
                        >
                            AI 提取里程碑
                        </Button>
                        <Button
                            size="sm"
                            variant="secondary"
                            icon="plus"
                            disabled={anyBusy}
                            onClick={addMilestone}
                            data-testid="sup-milestone-add-btn"
                        >
                            添加阶段节点
                        </Button>
                    </div>
                </div>
                {milestones.length > 0 ? (
                    <div className="sup-milestone-list" data-testid="sup-plan-milestone-list">
                        {milestones.map((ms, idx) => (
                            <div
                                key={ms.id || idx}
                                className="sup-milestone-row"
                                style={{
                                    display: 'flex',
                                    alignItems: 'center',
                                    gap: 8,
                                    flexWrap: 'wrap',
                                }}
                            >
                                <div style={{ flex: '1 1 220px', minWidth: 160 }}>
                                    <Input
                                        size="sm"
                                        value={ms.title || ''}
                                        onChange={(e) => updateMilestone(idx, { title: e.target.value })}
                                        placeholder={`阶段节点 #${idx + 1} 交付目标…`}
                                        data-testid={`sup-plan-ms-title-${idx}`}
                                    />
                                </div>
                                <div style={{ width: 164 }}>
                                    <DateInputCn
                                        size="sm"
                                        value={ms.due_date || ''}
                                        onChange={(v) => updateMilestone(idx, { due_date: v || '' })}
                                        allowClear
                                        placeholder="节点完成时限"
                                        testId={`sup-plan-ms-due-${idx}`}
                                    />
                                </div>
                                <CheckControl
                                    checked={Boolean(ms.done)}
                                    onChange={(val) => updateMilestone(idx, { done: val })}
                                    testId={`sup-plan-ms-done-${idx}`}
                                >
                                    已完成
                                </CheckControl>
                                <IconButton
                                    size="sm"
                                    icon="trash"
                                    label="移除该阶段节点"
                                    onClick={() => removeMilestone(idx)}
                                    data-testid={`sup-plan-ms-del-${idx}`}
                                />
                            </div>
                        ))}
                    </div>
                ) : null}
            </div>

            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: 8 }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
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
                        保存
                    </Button>
                    <Button
                        type="submit"
                        variant="primary"
                        busy={submitBusy}
                        disabled={anyBusy && !submitBusy}
                        data-testid="sup-plan-submit"
                    >
                        提交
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
