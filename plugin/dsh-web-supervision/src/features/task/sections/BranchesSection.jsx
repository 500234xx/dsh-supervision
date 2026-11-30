import React, { useState } from 'react';
import { Button, InlineNotice, StatusDot, Tag, fmtTime, useToast } from '@dsh-web/ui';
import { supApi } from '../../../app/api.js';
import { FREQ_LABELS, resolveBranchStatusMeta, todayIsoCn } from '../../../lib/status.js';
import { uName, uSerialNames } from '../../../lib/helpers.js';

function BranchCard({ branch, taskStage, catFields, isInspector, onReloadDetail, onPreviewAttachment }) {
    const toast = useToast();
    const [showHistory, setShowHistory] = useState(false);
    const [qcBusyId, setQcBusyId] = useState(null);
    const today = todayIsoCn();
    const stMeta = resolveBranchStatusMeta(branch, taskStage, today);
    const history = branch.history_reports || [];
    const latestRep = history[0] || branch.flow_report || branch.current_report;

    const triggerManualQc = async (reportId) => {
        setQcBusyId(reportId);
        try {
            await supApi(`/reports/${reportId}/ai-check`, { method: 'POST', body: {} });
            toast?.('已完成填报质量复检');
            await onReloadDetail();
        } catch (err) {
            toast?.(err.message || '质量检测调用失败', 'danger');
        } finally {
            setQcBusyId(null);
        }
    };

    return (
        <div className="sup-branch-card" data-testid={`sup-branch-${branch.dept_id}`}>
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12, flexWrap: 'wrap' }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                    <Tag>{branch.kind === 'resp' ? '主办' : '配合'}</Tag>
                    <span style={{ fontWeight: 600, fontSize: 'var(--q-fs-title-sm)' }}>{branch.dept_name}</span>
                </div>
                <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                    {branch.flow_report ? <Tag>在途签批中</Tag> : null}
                    <StatusDot tone={stMeta.tone} label={stMeta.label} />
                    {catFields?.progress_pct !== false && branch.progress_pct != null ? (
                        <span className="q-mono q-subtle">{Math.round(branch.progress_pct)}%</span>
                    ) : null}
                </div>
            </div>

            <div className="q-cell-meta" style={{ flexWrap: 'wrap' }}>
                <span>执行人：{branch.executor ? uName(branch.executor) : '待指派'}</span>
                {catFields?.dept_head !== false && branch.dept_head ? (
                    <>
                        <span>·</span>
                        <span>负责人：{uName(branch.dept_head)}</span>
                    </>
                ) : null}
                {catFields?.supervisor_head !== false && branch.supervisor_head ? (
                    <>
                        <span>·</span>
                        <span>监管主任：{uName(branch.supervisor_head)}</span>
                    </>
                ) : null}
                {catFields?.lead_leader !== false && (branch.lead_leaders || []).length > 0 ? (
                    <>
                        <span>·</span>
                        <span>牵头领导：{uSerialNames(branch.lead_leaders)}</span>
                    </>
                ) : null}
                {branch.deadline ? (
                    <>
                        <span>·</span>
                        <span className="q-mono">时限 {branch.deadline}</span>
                    </>
                ) : null}
                <span>·</span>
                <span>{FREQ_LABELS[branch.freq] || '按周'}反馈</span>
            </div>

            {catFields?.standard !== false && branch.standard ? (
                <div style={{ fontSize: 'var(--q-fs-body-sm)', color: 'var(--q-text-2)' }}>
                    <span className="q-subtle">完成标准：</span>
                    {branch.standard}
                </div>
            ) : null}

            {branch.bounced_comment ? (
                <InlineNotice tone="danger" title="本支线退回修改意见">
                    {branch.bounced_by ? `${uName(branch.bounced_by)}：` : ''}
                    {branch.bounced_comment}
                </InlineNotice>
            ) : null}

            {branch.progress_note ? (
                <div className="q-prose" style={{ paddingTop: 4 }}>
                    <span className="q-subtle">最新进展：</span>
                    {branch.progress_note}
                </div>
            ) : null}

            {latestRep?.check?.has_issue ? (
                <InlineNotice
                    tone="warn"
                    title={`质量诊断 · ${latestRep.check.category || '需关注'}`}
                    action={
                        isInspector ? (
                            <Button
                                size="sm"
                                variant="ghost"
                                busy={qcBusyId === latestRep.id}
                                onClick={() => triggerManualQc(latestRep.id)}
                            >
                                重新检测
                            </Button>
                        ) : null
                    }
                >
                    {latestRep.check.opinion || latestRep.check.note}
                </InlineNotice>
            ) : null}

            {history.length > 0 ? (
                <div style={{ paddingTop: 4 }}>
                    <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
                        <Button
                            size="sm"
                            variant="ghost"
                            onClick={() => setShowHistory((p) => !p)}
                        >
                            {showHistory ? '收起历史填报' : `查看历次填报（${history.length} 次）`}
                        </Button>
                        {isInspector && latestRep && !latestRep.check?.has_issue ? (
                            <Button
                                size="sm"
                                variant="ghost"
                                busy={qcBusyId === latestRep.id}
                                onClick={() => triggerManualQc(latestRep.id)}
                            >
                                质量检测
                            </Button>
                        ) : null}
                    </div>
                    {showHistory ? (
                        <div className="sup-flat-list" style={{ marginTop: 8 }}>
                            {history.map((rp) => (
                                <div key={rp.id} style={{ padding: '8px 0', borderBottom: '1px solid var(--q-line)' }}>
                                    <div className="q-cell-meta">
                                        <span className="q-mono">{rp.period_start} ~ {rp.period_end}</span>
                                        <span>·</span>
                                        <span>{rp.report_status || '推进中'}</span>
                                        {rp.progress_pct != null ? <span>· {Math.round(rp.progress_pct)}%</span> : null}
                                        <span>·</span>
                                        <span>{uName(rp.submitted_by)} 提交于 {fmtTime(rp.submitted_at)}</span>
                                    </div>
                                    <div className="q-prose" style={{ marginTop: 4 }}>{rp.progress_note}</div>
                                    {(rp.attachments || []).length > 0 ? (
                                        <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginTop: 6 }}>
                                            {rp.attachments.map((att) => (
                                                <Button
                                                    key={att.id}
                                                    size="sm"
                                                    variant="ghost"
                                                    icon="paperclip"
                                                    onClick={() => onPreviewAttachment(att)}
                                                >
                                                    {att.file_name}
                                                </Button>
                                            ))}
                                        </div>
                                    ) : null}
                                </div>
                            ))}
                        </div>
                    ) : null}
                </div>
            ) : null}
        </div>
    );
}

export function BranchesSection({ detail, isInspector, onReloadDetail, onPreviewAttachment }) {
    const respLines = detail.resp_lines || [];
    const coopLines = detail.coop_lines || [];
    const catFields = detail.category_config?.fields || {};

    return (
        <section style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
            <div className="q-section-head">
                <span className="q-section-title">
                    {`承办部门支线 · 主办 ${respLines.length} / 配合 ${coopLines.length}`}
                </span>
            </div>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
                {respLines.map((ln) => (
                    <BranchCard
                        key={ln.dept_id}
                        branch={ln}
                        taskStage={detail.stage}
                        catFields={catFields}
                        isInspector={isInspector}
                        onReloadDetail={onReloadDetail}
                        onPreviewAttachment={onPreviewAttachment}
                    />
                ))}
                {coopLines.map((ln) => (
                    <BranchCard
                        key={ln.dept_id}
                        branch={ln}
                        taskStage={detail.stage}
                        catFields={catFields}
                        isInspector={isInspector}
                        onReloadDetail={onReloadDetail}
                        onPreviewAttachment={onPreviewAttachment}
                    />
                ))}
            </div>
        </section>
    );
}
