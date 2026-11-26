import React, { useState } from 'react';
import { Button, Field, Textarea, useToast } from '@dsh-web/ui';
import { supApi } from '../../../app/api.js';

export function ApproveForm({ action, onDone }) {
    const toast = useToast();
    const [comment, setComment] = useState('');
    const [busyAction, setBusyAction] = useState('');

    const act = async (decision) => {
        if (decision === 'reject' && !comment.trim()) {
            toast?.('退回修改时必须填写退回原因', 'danger');
            return;
        }
        setBusyAction(decision);
        try {
            await supApi(`/steps/${action.step_id}`, {
                method: 'POST',
                body: {
                    action: decision,
                    comment: comment.trim(),
                },
            });
            toast?.(decision === 'approve' ? '签批已通过' : '已退回修改');
            await onDone();
        } catch (err) {
            toast?.(err.message || '签批操作失败', 'danger');
        } finally {
            setBusyAction('');
        }
    };

    return (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
            {action.prefill_note ? (
                <div className="q-prose" style={{ background: 'var(--q-bg)', padding: '10px 12px', borderRadius: 'var(--q-r-md)' }}>
                    {action.prefill_status ? <strong style={{ marginRight: 8 }}>[{action.prefill_status}]</strong> : null}
                    {action.prefill_note}
                    {action.prefill_pct != null ? `（${Math.round(action.prefill_pct)}%）` : ''}
                </div>
            ) : null}

            <Field label="签批意见（退回时必填）">
                <Textarea
                    rows={2}
                    value={comment}
                    onChange={(e) => setComment(e.target.value)}
                    placeholder="可填写审核意见；如退回请写明具体修改要求…"
                    data-testid="sup-approve-comment"
                />
            </Field>

            <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8 }}>
                <Button
                    variant="danger"
                    busy={busyAction === 'reject'}
                    disabled={Boolean(busyAction)}
                    onClick={() => act('reject')}
                    data-testid="sup-approve-reject"
                >
                    退回修改
                </Button>
                <Button
                    variant="primary"
                    icon="check"
                    busy={busyAction === 'approve'}
                    disabled={Boolean(busyAction)}
                    onClick={() => act('approve')}
                    data-testid="sup-approve-pass"
                >
                    签批通过
                </Button>
            </div>
        </div>
    );
}
