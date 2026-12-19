import React from 'react';
import { Button, StatusDot, Tag } from '@dsh-web/ui';
import { resolveTaskStatusMeta, todayIsoCn } from '../../lib/status.js';

export function HoldBar({ detail, proxyActions = [], onOpenProxy = null }) {
    if (!detail) return null;
    const today = todayIsoCn();
    const stMeta = resolveTaskStatusMeta(detail, today);
    const hi = detail.held_info || {};

    return (
        <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap', fontSize: 'var(--q-fs-body-sm)' }}>
            <StatusDot tone={stMeta.tone} label={stMeta.label} />
            {hi.display_name ? (
                <>
                    <span className="q-sep">·</span>
                    <span style={{ color: hi.is_me ? 'var(--q-brand-text)' : 'var(--q-text-2)', fontWeight: hi.is_me ? 600 : 400 }}>
                        {hi.display_name}
                        {hi.action ? ` · ${hi.action}` : ''}
                    </span>
                    {hi.is_me ? <Tag>待您处理</Tag> : null}
                </>
            ) : detail.held_label ? (
                <>
                    <span className="q-sep">·</span>
                    <span className="q-muted">{detail.held_label}</span>
                </>
            ) : null}
            {proxyActions.length > 0 && onOpenProxy ? (
                <Button
                    size="sm"
                    variant="ghost"
                    title="领导不便操作时，由督办专责代为按正常流程推进"
                    onClick={onOpenProxy}
                    data-testid="sup-leader-proxy-btn"
                >
                    推进
                </Button>
            ) : null}
        </div>
    );
}
