// 醒目任务进展百分比组件（青衡 2.0 统一语义令牌，含列表徽章 ProgressBadge 与表单控件 ProgressPctField）
import React from 'react';
import { Combobox } from '@dsh-web/ui';

export const PCT_STEP5_OPTIONS = Array.from({ length: 21 }, (_, idx) => {
    const val = String(idx * 5);
    return { value: val, label: `${val}%` };
});

export function snapPctToStep5(raw) {
    if (raw == null || raw === '') return '';
    const num = Number(raw);
    if (!Number.isFinite(num)) return '';
    return String(Math.max(0, Math.min(100, Math.round(num / 5) * 5)));
}

export function ProgressPctField({
    label = '形象进度',
    value = '',
    reportStatus = '',
    onChange,
    testId,
    badgeTestId,
}) {
    const pctNum = value === '' ? 0 : Math.max(0, Math.min(100, Number(value) || 0));
    const pctTone = reportStatus === '延期' || reportStatus === '滞后' ? 'warn' : pctNum > 0 ? 'brand' : 'idle';
    return (
        <div className="sup-pct-field">
            <div className="sup-pct-field__head">
                <span className="sup-pct-field__label">{label}</span>
                <span className="sup-pct-field__val q-mono" data-tone={pctTone} data-testid={badgeTestId}>
                    {`${pctNum}%`}
                </span>
            </div>
            <Combobox
                value={value}
                onChange={(val) => onChange?.(val || '')}
                options={PCT_STEP5_OPTIONS}
                placeholder="选择进度"
                testId={testId}
            />
            <div className="sup-pct-field__track" aria-hidden="true">
                <div className="sup-pct-field__fill" data-tone={pctTone} style={{ width: `${pctNum}%` }} />
            </div>
        </div>
    );
}

export function ProgressBadge({
    pct,
    size = 'sm', // 'sm' | 'md' | 'lg'
    showTrack = true,
    tone = 'auto', // 'auto' | 'brand' | 'warn' | 'done'
    label = '',
    testId,
}) {
    if (pct == null || pct === '') return null;
    const rawNum = Number(pct);
    if (!Number.isFinite(rawNum)) return null;
    const clamped = Math.max(0, Math.min(100, Math.round(rawNum)));
    const resolvedTone =
        tone !== 'auto'
            ? tone
            : clamped >= 100
              ? 'done'
              : clamped === 0
                ? 'idle'
                : 'brand';

    return (
        <span
            className={`sup-prog-badge sup-prog-badge--${size}`}
            data-tone={resolvedTone}
            data-testid={testId}
        >
            {label ? <span className="sup-prog-badge__lbl">{label}</span> : null}
            {showTrack ? (
                <span className="sup-prog-badge__track" aria-hidden="true">
                    <span
                        className="sup-prog-badge__fill"
                        style={{ width: `${clamped}%` }}
                    />
                </span>
            ) : null}
            <span className="sup-prog-badge__pill q-mono">{`${clamped}%`}</span>
        </span>
    );
}
