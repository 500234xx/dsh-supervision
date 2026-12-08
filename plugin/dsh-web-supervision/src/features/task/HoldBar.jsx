import React from 'react';
import { StatusDot, Tag } from '@dsh-web/ui';
import { resolveTaskStatusMeta, todayIsoCn } from '../../lib/status.js';

export function HoldBar({ detail }) {
    if (!detail) return null;
    const today = todayIsoCn();
    const stMeta = resolveTaskStatusMeta(detail, today);
    const hi = detail.held_info || {};
    const coopLag = detail.coop_lag_depts || [];

    return (
        <div style={{ display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap', fontSize: 'var(--q-fs-body-sm)' }}>
            <StatusDot tone={stMeta.tone} label={stMeta.label} />
            {hi.display_name ? (
                <>
                    <span className="q-sep">·</span>
                    <span style={{ color: hi.is_me ? 'var(--q-brand-text)' : 'var(--q-text-2)', fontWeight: hi.is_me ? 600 : 400 }}>
                        当前责任：{hi.display_name}
                        {hi.role_label ? `（${hi.role_label}）` : ''}
                        {hi.action ? ` · ${hi.action}` : ''}
                    </span>
                    {hi.is_me ? <Tag>轮到您处理</Tag> : null}
                </>
            ) : detail.held_label ? (
                <>
                    <span className="q-sep">·</span>
                    <span className="q-muted">{detail.held_label}</span>
                </>
            ) : null}
            {coopLag.length > 0 && detail.stage !== 'archived' ? (
                <>
                    <span className="q-sep">·</span>
                    <StatusDot
                        tone="warn"
                        label={
                            coopLag.length > 2
                                ? `配合滞后：${coopLag.slice(0, 2).join('、')}等${coopLag.length}个部门`
                                : `配合滞后：${coopLag.join('、')}`
                        }
                    />
                </>
            ) : null}
        </div>
    );
}
