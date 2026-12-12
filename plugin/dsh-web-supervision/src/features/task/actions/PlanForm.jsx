// 完成标准确认表单（v2.5.0：隐藏手动里程碑编辑，后端从完成标准文本静默提取阶段节点至日历）
import React, { useMemo, useState } from 'react';
import {
    Button,
    Combobox,
    Field,
    Tag,
    Textarea,
    useToast,
} from '@dsh-web/ui';
import { supApi } from '../../../app/api.js';
import { FREQ_OPTIONS } from '../../../lib/status.js';
import { displayCode, LINK_RELATION_LABELS } from '../../../lib/helpers.js';
import { DatePickerCn } from '../../../shared/ChineseDateInputs.jsx';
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
    const [standard, setStandard] = useState(action.prefill_note || '');
    const [deadline, setDeadline] = useState(action.prefill_deadline || '');
    const [freq, setFreq] = useState(action.prefill_freq || 'weekly');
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
