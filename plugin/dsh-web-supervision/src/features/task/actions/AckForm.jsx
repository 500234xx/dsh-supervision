import React, { useState } from 'react';
import { Button, fmtTime, useToast } from '@dsh-web/ui';
import { supApi } from '../../../app/api.js';

export function AckForm({ action, onDone }) {
    const toast = useToast();
    const [busy, setBusy] = useState(false);

    const handleAck = async () => {
        setBusy(true);
        try {
            await supApi(`/directives/${action.directive_id}/ack`, { method: 'POST', body: {} });
            toast?.('已确认知晓最新要求');
            await onDone();
        } catch (err) {
            toast?.(err.message || '操作失败', 'danger');
        } finally {
            setBusy(false);
        }
    };

    return (
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 16, flexWrap: 'wrap' }}>
            <div style={{ minWidth: 0, flex: 1 }}>
                <div className="q-prose">{action.directive_text || action.prefill_note}</div>
                <div className="q-subtle" style={{ marginTop: 4 }}>
                    {action.directive_author_name ? `${action.directive_author_name} 下达` : '领导要求'}
                    {action.directive_created_at ? ` · ${fmtTime(action.directive_created_at)}` : ''}
                </div>
            </div>
            <Button variant="primary" icon="check" busy={busy} onClick={handleAck} data-testid="sup-ack-submit">
                确认知晓
            </Button>
        </div>
    );
}
