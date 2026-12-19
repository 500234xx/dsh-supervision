import React from 'react';
import { Button, fmtTime } from '@dsh-web/ui';
import { useSupData } from '../../../app/DataProvider.jsx';

export function AckForm({ action, onDone }) {
    const { ackingDirectiveId, ackDirective } = useSupData();
    const busy = ackingDirectiveId === action.directive_id;

    return (
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 16, flexWrap: 'wrap' }}>
            <div style={{ minWidth: 0, flex: 1 }}>
                <div className="q-prose">{action.directive_text || action.prefill_note}</div>
                <div className="q-subtle" style={{ marginTop: 4 }}>
                    {action.directive_author_name ? `${action.directive_author_name} 下达` : '领导要求'}
                    {action.directive_created_at ? ` · ${fmtTime(action.directive_created_at)}` : ''}
                </div>
            </div>
            <Button
                variant="primary"
                icon="check"
                busy={busy}
                onClick={() => ackDirective(action.directive_id, { onAfter: onDone })}
                data-testid="sup-ack-submit"
            >
                确认知晓
            </Button>
        </div>
    );
}
