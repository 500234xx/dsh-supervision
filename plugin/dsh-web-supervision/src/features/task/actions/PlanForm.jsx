import React, { useMemo, useState } from 'react';
import { Button, Combobox, Field, Tag, Textarea, useToast } from '@dsh-web/ui';
import { supApi } from '../../../app/api.js';
import { FREQ_OPTIONS } from '../../../lib/status.js';
import { displayCode } from '../../../lib/helpers.js';
import { DatePickerCn } from '../../../shared/ChineseDateInputs.jsx';
import { SimilarSearchModal } from '../SimilarSearchModal.jsx';

export function PlanForm({ taskId, action, catFields, initialLinks = [], onDone, onDirtyChange }) {
    const toast = useToast();
    const needStandard = catFields?.standard !== false;
    const [standard, setStandard] = useState(action.prefill_note || '');
    const [deadline, setDeadline] = useState(action.prefill_deadline || '');
    const [freq, setFreq] = useState(action.prefill_freq || 'weekly');
    const [similarCodes, setSimilarCodes] = useState(() =>
        Array.from(new Set((initialLinks || []).map((l) => l.code).filter(Boolean))),
    );
    const [codeLabelMap, setCodeLabelMap] = useState(() => {
        const m = {};
        for (const l of initialLinks || []) {
            if (l.code) m[l.code] = displayCode(l);
        }
        return m;
    });
    const [simOpen, setSimOpen] = useState(false);
    const [busy, setBusy] = useState(false);

    const markDirty = () => {
        if (onDirtyChange) onDirtyChange(true);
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
        setBusy(true);
        try {
            await supApi(`/tasks/${taskId}/branches/${action.dept_id}/plan`, {
                method: 'POST',
                body: {
                    standard: standard.trim(),
                    deadline,
                    freq,
                    similar_codes: similarCodes,
                },
            });
            if (onDirtyChange) onDirtyChange(false);
            toast?.('承接方案已提交签批');
            await onDone();
        } catch (err) {
            toast?.(err.message || '提交承接方案失败', 'danger');
        } finally {
            setBusy(false);
        }
    };

    const shownChips = useMemo(
        () => similarCodes.map((cd) => ({ code: cd, label: codeLabelMap[cd] || cd })),
        [similarCodes, codeLabelMap],
    );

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

            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: 8 }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
                    <Button size="sm" variant="secondary" icon="link" onClick={() => setSimOpen(true)}>
                        关联相似任务
                    </Button>
                    {shownChips.map(({ code, label }) => (
                        <Tag
                            key={code}
                            icon="link"
                            onRemove={() => {
                                setSimilarCodes((prev) => prev.filter((x) => x !== code));
                                markDirty();
                            }}
                        >
                            {label}
                        </Tag>
                    ))}
                </div>
                <Button type="submit" variant="primary" busy={busy} data-testid="sup-plan-submit">
                    提交承接方案
                </Button>
            </div>

            {simOpen ? (
                <SimilarSearchModal
                    open={simOpen}
                    taskId={taskId}
                    deptId={action.dept_id}
                    selectedCodes={similarCodes}
                    onSelectCode={(cd, itemObj) => {
                        setSimilarCodes((prev) => (prev.includes(cd) ? prev : [...prev, cd]));
                        if (itemObj) {
                            setCodeLabelMap((prev) => ({ ...prev, [cd]: displayCode(itemObj) }));
                        }
                        markDirty();
                    }}
                    onClose={() => setSimOpen(false)}
                />
            ) : null}
        </form>
    );
}
