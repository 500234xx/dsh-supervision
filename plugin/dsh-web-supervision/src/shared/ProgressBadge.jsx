// 醒目任务进展百分比组件（青衡 2.0 统一语义令牌，支持 sm / md / lg 三档尺寸）
import React from 'react';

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
