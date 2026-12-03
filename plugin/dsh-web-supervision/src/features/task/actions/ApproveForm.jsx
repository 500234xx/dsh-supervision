import React, { useState } from 'react';
import { Button, Field, InlineNotice, Tag, Textarea, useToast } from '@dsh-web/ui';
import { supApi } from '../../../app/api.js';

function SummaryGroupBlock({ label, tagLabel, items = [] }) {
    if (!items.length) return null;
    return (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
            <div className="q-subtle" style={{ fontWeight: 600 }}>{label}</div>
            {items.map((it) => (
                <div
                    key={it.dept_id || it.dept_name}
                    style={{
                        background: 'var(--q-bg)',
                        padding: '8px 12px',
                        borderRadius: 'var(--q-r-md)',
                        display: 'flex',
                        flexDirection: 'column',
                        gap: 4,
                    }}
                >
                    <div className="q-cell-meta">
                        <Tag>{tagLabel}</Tag>
                        <strong>{it.dept_name}</strong>
                        {it.deadline ? <span>· 时限 {it.deadline}</span> : null}
                        {it.freq_label ? <span>· {it.freq_label}反馈</span> : null}
                        {it.progress_pct != null ? <span>· 进度 {Math.round(it.progress_pct)}%</span> : null}
                    </div>
                    {it.standard ? <div className="q-prose">{it.standard}</div> : null}
                    {it.progress_note ? <div className="q-subtle">{`完结进展：${it.progress_note}`}</div> : null}
                </div>
            ))}
        </div>
    );
}

export function ApproveForm({ action, branchStandard = '', canViewQc = false, onDone, onPreviewAttachment }) {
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

    const summaryGroups = action.summary_groups;
    const planSummary = action.plan_summary;
    const changeSummary = action.change_summary;
    const endorsements = action.leader_endorsements || [];
    const isReportingToIssuer = Boolean(action.is_reporting_to_issuer);

    return (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
            {endorsements.length > 0 ? (
                <InlineNotice tone="default" title="牵头领导汇报把关意见" testId="sup-leader-endorsements">
                    {endorsements.map((ed, i) => (
                        <div key={`${ed.approver}-${i}`}>
                            <strong>{ed.approver_name}</strong>：{ed.comment}
                        </div>
                    ))}
                </InlineNotice>
            ) : null}

            {summaryGroups ? (
                <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
                    <SummaryGroupBlock label="主办部门完成标准" tagLabel="主办" items={summaryGroups.resp} />
                    <SummaryGroupBlock label="配合部门协同标准" tagLabel="配合" items={summaryGroups.coop} />
                </div>
            ) : planSummary ? (
                <div
                    style={{
                        background: 'var(--q-bg)',
                        padding: '10px 12px',
                        borderRadius: 'var(--q-r-md)',
                        display: 'flex',
                        flexDirection: 'column',
                        gap: 4,
                    }}
                >
                    <div className="q-cell-meta">
                        {planSummary.dept_name ? <strong>{planSummary.dept_name}</strong> : null}
                        {planSummary.deadline ? <span>时限：{planSummary.deadline}</span> : null}
                        {planSummary.freq_label ? <span>频率：{planSummary.freq_label}</span> : null}
                    </div>
                    {planSummary.standard ? <div className="q-prose">{planSummary.standard}</div> : null}
                </div>
            ) : changeSummary ? (
                <div
                    style={{
                        background: 'var(--q-bg)',
                        padding: '10px 12px',
                        borderRadius: 'var(--q-r-md)',
                        display: 'flex',
                        flexDirection: 'column',
                        gap: 4,
                    }}
                >
                    <div className="q-cell-meta" style={{ flexWrap: 'wrap' }}>
                        {changeSummary.dept_name ? <strong>{changeSummary.dept_name}</strong> : null}
                        {changeSummary.new_deadline ? <span>新时限：{changeSummary.new_deadline}</span> : null}
                        {changeSummary.new_freq_label ? <span>新频率：{changeSummary.new_freq_label}</span> : null}
                    </div>
                    {changeSummary.new_criteria ? <div className="q-prose">新标准：{changeSummary.new_criteria}</div> : null}
                    {changeSummary.reason ? <div className="q-prose">变更理由：{changeSummary.reason}</div> : null}
                </div>
            ) : action.prefill_note ? (
                <div className="sup-std-vs-prog">
                    {branchStandard ? (
                        <div className="sup-std-vs-prog__col">
                            <div className="sup-std-vs-prog__label">完成标准</div>
                            <div className="sup-std-vs-prog__body">{branchStandard}</div>
                        </div>
                    ) : null}
                    <div className="sup-std-vs-prog__col sup-std-vs-prog__col--prog">
                        <div className="sup-std-vs-prog__label">
                            {`本期填报进展${action.prefill_status ? ` · ${action.prefill_status}` : ''}${action.prefill_pct != null ? ` (${Math.round(action.prefill_pct)}%)` : ''}`}
                        </div>
                        <div className="sup-std-vs-prog__body">{action.prefill_note}</div>
                        {action.delay_note ? (
                            <div className="q-subtle" style={{ marginTop: 4 }}>
                                {`延期/滞后原因：${action.delay_note}`}
                            </div>
                        ) : null}
                    </div>
                </div>
            ) : null}

            {canViewQc && action.report_check?.has_issue ? (
                <InlineNotice
                    tone="warn"
                    title={`质量诊断 · ${action.report_check.category || '需关注'}`}
                >
                    {action.report_check.opinion || action.report_check.note}
                </InlineNotice>
            ) : null}

            {(action.attachments || []).length > 0 && onPreviewAttachment ? (
                <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                    {action.attachments.map((att) => (
                        <Button
                            key={att.id}
                            size="sm"
                            variant="secondary"
                            icon="paperclip"
                            onClick={() => onPreviewAttachment(att)}
                        >
                            {att.file_name}
                        </Button>
                    ))}
                </div>
            ) : null}

            <Field label={isReportingToIssuer ? '向任务下达领导呈报意见（退回时必填）' : '签批意见（退回时必填）'}>
                <Textarea
                    rows={2}
                    value={comment}
                    onChange={(e) => setComment(e.target.value)}
                    placeholder={
                        isReportingToIssuer
                            ? '请填写本事项核实把关与汇报意见，通过后将呈报任务下达领导审定…'
                            : '可填写审核意见；如退回请写明具体修改要求…'
                    }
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
                    {isReportingToIssuer ? '签署把关并呈报' : '签批通过'}
                </Button>
            </div>
        </div>
    );
}
