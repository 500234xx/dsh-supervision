// 在途填报签批流转提示与一键「撤回重填」卡片
import React, { useState } from 'react';
import { Button, fmtTime, StatusDot, useToast } from '@dsh-web/ui';
import { supApi } from '../../../app/api.js';

export function WithdrawReportCard({ action, onDone }) {
    const toast = useToast();
    const [busy, setBusy] = useState(false);

    const handleWithdraw = async () => {
        if (!action?.report_id) return;
        setBusy(true);
        try {
            await supApi(`/reports/${action.report_id}/withdraw`, {
                method: 'POST',
                body: {},
            });
            toast?.('已撤回在途填报，可修改后重新提交');
            await onDone?.();
        } catch (err) {
            toast?.(err.message || '撤回填报失败', 'danger');
        } finally {
            setBusy(false);
        }
    };

    return (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }} data-testid="sup-withdraw-report-card">
            <div
                style={{
                    background: 'var(--q-bg)',
                    borderRadius: 'var(--q-r-md)',
                    padding: '10px 14px',
                    display: 'flex',
                    flexDirection: 'column',
                    gap: 6,
                }}
            >
                <div className="q-cell-meta" style={{ justifyContent: 'space-between' }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                        <StatusDot tone="active" label={action.prefill_status || '推进中'} />
                        {action.prefill_pct != null ? (
                            <span className="q-mono">{`形象进度 ${Math.round(action.prefill_pct)}%`}</span>
                        ) : null}
                        {action.approver_label ? (
                            <span>{`当前审批：${action.approver_label}`}</span>
                        ) : null}
                    </div>
                    {action.submitted_at ? (
                        <span>{`提交于 ${fmtTime(action.submitted_at)}`}</span>
                    ) : null}
                </div>
                {action.prefill_note ? (
                    <div className="q-prose">{action.prefill_note}</div>
                ) : null}
            </div>

            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12, flexWrap: 'wrap' }}>
                <span className="q-subtle">在终审完结前，您可主动撤回本轮填报补充修改后再重新提交</span>
                <Button
                    variant="secondary"
                    icon="arrowLeft"
                    busy={busy}
                    onClick={handleWithdraw}
                    data-testid="sup-report-withdraw"
                >
                    撤回重填
                </Button>
            </div>
        </div>
    );
}
