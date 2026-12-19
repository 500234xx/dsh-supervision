import React, { useState } from 'react';
import { Button, Field, InlineNotice, Tag, Textarea, useToast } from '@dsh-web/ui';
import { supApi } from '../../../app/api.js';
import { ProgressBadge } from '../../../shared/ProgressBadge.jsx';

function SummaryGroupBlock({ label, tagLabel, items = [], isFirstReport = false }) {
    if (!items.length) return null;
    return (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
            <div className="q-subtle" style={{ fontWeight: 600 }}>{label}</div>
            {items.map((it) => (
                <div
                    key={it.dept_id || it.dept_name}
                    className="sup-filled-box sup-filled-box--standard"
                >
                    <div className="sup-filled-box__head">
                        <div className="q-cell-meta" style={{ flexWrap: 'wrap' }}>
                            <Tag>{tagLabel}</Tag>
                            <strong>{it.dept_name}</strong>
                            {it.executor_name ? <span>· 执行人 {it.executor_name}</span> : null}
                            {it.deadline ? <span className="q-mono">· 时限 {it.deadline}</span> : null}
                            {it.freq_label ? <span>· {it.freq_label}反馈</span> : null}
                        </div>
                    </div>
                    {it.standard ? (
                        <div>
                            <div className="sup-filled-box__label">拟定完成标准</div>
                            <div className="sup-filled-box__body">{it.standard}</div>
                        </div>
                    ) : null}
                    {it.progress_note || it.progress_pct != null ? (
                        <div className="sup-filled-box" style={{ marginTop: 4 }} data-testid="sup-approve-group-progress-box">
                            <div className="sup-filled-box__head">
                                <span className="sup-filled-box__label">
                                    {isFirstReport ? `首次工作进展${it.report_status ? ` · ${it.report_status}` : ''}` : '完结 / 最新进展'}
                                </span>
                                {it.progress_pct != null ? (
                                    <ProgressBadge pct={it.progress_pct} size="md" />
                                ) : null}
                            </div>
                            <div className="sup-filled-box__body">
                                {it.progress_note || <span className="q-subtle">暂无进展文字说明</span>}
                            </div>
                        </div>
                    ) : null}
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
                    ...(action.proxy_as_leader ? { proxy_as_leader: true } : {}),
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
    const isFirstReport = Boolean(action.is_first_report || action.kind === 'approve_accept');

    return (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
            {isFirstReport ? (
                <div className="sup-first-banner" data-testid="sup-approve-first-banner">
                    <div>
                        <div className="sup-first-banner__title">首次 · 请重点核定完成标准</div>
                        <div className="sup-first-banner__desc">
                            该任务为首次提交，请重点核定量化完成标准、完成时限与反馈频率，并同步审阅首次工作进展；终审通过后即正式进入常态推进并办结首期填报。
                        </div>
                    </div>
                </div>
            ) : null}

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
                    <SummaryGroupBlock
                        label={isFirstReport ? '主办部门完成标准与首次进展' : '主办部门完成标准'}
                        tagLabel="主办"
                        items={summaryGroups.resp}
                        isFirstReport={isFirstReport}
                    />
                </div>
            ) : planSummary ? (
                <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
                    <div className="sup-filled-box sup-filled-box--standard">
                        <div className="sup-filled-box__head">
                            <div className="q-cell-meta" style={{ flexWrap: 'wrap' }}>
                                {planSummary.dept_name ? <strong>{planSummary.dept_name}</strong> : null}
                                {planSummary.executor_name ? <span>执行人：{planSummary.executor_name}</span> : null}
                                {planSummary.deadline ? <span className="q-mono">时限：{planSummary.deadline}</span> : null}
                                {planSummary.freq_label ? <span>频率：{planSummary.freq_label}</span> : null}
                            </div>
                        </div>
                        {planSummary.standard ? (
                            <div>
                                <div className="sup-filled-box__label">拟定完成标准（请重点核定）</div>
                                <div className="sup-filled-box__body">{planSummary.standard}</div>
                            </div>
                        ) : null}
                    </div>
                    {planSummary.progress_note || planSummary.progress_pct != null ? (
                        <div className="sup-filled-box" data-testid="sup-approve-first-progress-box">
                            <div className="sup-filled-box__head">
                                <span className="sup-filled-box__label">
                                    {`首次工作进展${planSummary.report_status ? ` · ${planSummary.report_status}` : ''}`}
                                </span>
                                {planSummary.progress_pct != null ? (
                                    <ProgressBadge pct={planSummary.progress_pct} size="md" testId="sup-approve-first-progress-badge" />
                                ) : null}
                            </div>
                            <div className="sup-filled-box__body">
                                {planSummary.progress_note || <span className="q-subtle">暂无进展文字说明</span>}
                            </div>
                        </div>
                    ) : null}
                </div>
            ) : changeSummary ? (
                <div className="sup-filled-box sup-filled-box--standard">
                    <div className="q-cell-meta" style={{ flexWrap: 'wrap' }}>
                        {changeSummary.dept_name ? <strong>{changeSummary.dept_name}</strong> : null}
                        {changeSummary.new_deadline ? <span className="q-mono">新时限：{changeSummary.new_deadline}</span> : null}
                        {changeSummary.new_freq_label ? <span>新频率：{changeSummary.new_freq_label}</span> : null}
                    </div>
                    {changeSummary.new_criteria ? (
                        <div>
                            <div className="sup-filled-box__label">变更后完成标准</div>
                            <div className="sup-filled-box__body">{changeSummary.new_criteria}</div>
                        </div>
                    ) : null}
                    {changeSummary.reason ? (
                        <div>
                            <div className="sup-filled-box__label">变更理由</div>
                            <div className="sup-filled-box__body">{changeSummary.reason}</div>
                        </div>
                    ) : null}
                </div>
            ) : action.kind === 'approve_assess' ? (
                <div className="sup-filled-box sup-filled-box--standard" data-testid="sup-approve-assess-box">
                    <div className="sup-filled-box__label">专项考核说明</div>
                    <div className="sup-filled-box__body">
                        {action.prefill_note || <span className="q-subtle">暂无说明</span>}
                    </div>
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
                        <div className="sup-filled-box__head">
                            <div className="sup-std-vs-prog__label">
                                {`本期填报进展${action.prefill_status ? ` · ${action.prefill_status}` : ''}`}
                            </div>
                            {action.prefill_pct != null ? (
                                <ProgressBadge pct={action.prefill_pct} size="md" />
                            ) : null}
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
