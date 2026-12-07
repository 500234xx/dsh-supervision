import React, { useState } from 'react';
import { Button, InlineNotice, StatusDot, Tag, fmtTime, useToast } from '@dsh-web/ui';
import { supApi } from '../../../app/api.js';
import { FREQ_LABELS, resolveBranchStatusMeta, todayIsoCn } from '../../../lib/status.js';
import { uName, uSerialNames } from '../../../lib/helpers.js';

function BranchCard({ branch, taskStage, catFields, isInspector, canViewQc, onReloadDetail, onPreviewAttachment }) {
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

    const showStd = catFields?.standard !== false;
    const stdText = String(branch.standard || '').trim();
    const progText = String(branch.progress_note || '').trim();

    if (branch.kind === 'coop') {
        return (
            <div className="sup-branch-card" data-testid={`sup-branch-${branch.dept_id}`}>
                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12, flexWrap: 'wrap' }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                        <Tag>配合</Tag>
                        <span style={{ fontWeight: 600, fontSize: 'var(--q-fs-title-sm)' }}>{branch.dept_name}</span>
                        <span className="q-cell-meta">
                            配合人员：{branch.executor ? uName(branch.executor) : '待指派'}
                        </span>
                        {branch.dept_head ? (
                            <span className="q-cell-meta">负责人：{uName(branch.dept_head)}</span>
                        ) : null}
                    </div>
                    <StatusDot tone={stMeta.tone} label={stMeta.label} />
                </div>
            </div>
        );
    }

    return (
        <div className="sup-branch-card" data-testid={`sup-branch-${branch.dept_id}`}>
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12, flexWrap: 'wrap' }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                    <Tag>{branch.kind === 'resp' ? '主办' : '配合'}</Tag>
                    <span style={{ fontWeight: 600, fontSize: 'var(--q-fs-title-sm)' }}>{branch.dept_name}</span>
                    {latestRep?.offline_reported ? <Tag>已线下汇报领导</Tag> : null}
                    {latestRep?.no_progress ? <Tag>{latestRep.report_status || '本周无进展'}</Tag> : null}
                </div>
                <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                    {branch.flow_report ? <Tag>在途签批中</Tag> : null}
                    <StatusDot tone={stMeta.tone} label={stMeta.label} />
                    {catFields?.progress_pct !== false && branch.progress_pct != null ? (
                        <span className="q-mono" style={{ fontWeight: 600, color: 'var(--q-brand-text)' }}>
                            {Math.round(branch.progress_pct)}%
                        </span>
                    ) : null}
                </div>
            </div>

            {/* 最重要内容置顶紧挨对比：完成标准 vs 最新填报进展 */}
            {(showStd || progText) ? (
                <div className="sup-std-vs-prog" data-testid={`sup-branch-compare-${branch.dept_id}`}>
                    {showStd ? (
                        <div className="sup-std-vs-prog__col">
                            <div className="sup-std-vs-prog__label">完成标准</div>
                            <div className="sup-std-vs-prog__body">
                                {stdText || <span className="q-subtle">待确认完成标准</span>}
                            </div>
                        </div>
                    ) : null}
                    <div className="sup-std-vs-prog__col sup-std-vs-prog__col--prog">
                        <div className="sup-std-vs-prog__label">最新填报进展</div>
                        <div className="sup-std-vs-prog__body">
                            {progText || <span className="q-subtle">暂未填报进展</span>}
                        </div>
                    </div>
                </div>
            ) : null}

            {branch.bounced_comment ? (
                <InlineNotice tone="danger" title="本支线退回修改意见">
                    {branch.bounced_by ? `${uName(branch.bounced_by)}：` : ''}
                    {branch.bounced_comment}
                </InlineNotice>
            ) : null}

            {/* 次要节点责任人与频率后置 */}
            <div className="q-cell-meta" style={{ flexWrap: 'wrap' }}>
                <span className="sup-meta-seg">执行人：{branch.executor ? uName(branch.executor) : '待指派'}</span>
                {catFields?.dept_head !== false && branch.dept_head ? (
                    <span className="sup-meta-seg">负责人：{uName(branch.dept_head)}</span>
                ) : null}
                {branch.dept_admin ? (
                    <span className="sup-meta-seg">管理员：{uName(branch.dept_admin)}</span>
                ) : null}
                {catFields?.lead_leader !== false && (branch.lead_leaders || []).length > 0 ? (
                    <span className="sup-meta-seg">分管领导：{uSerialNames(branch.lead_leaders)}</span>
                ) : null}
                {branch.deadline ? (
                    <span className="sup-meta-seg q-mono">时限 {branch.deadline}</span>
                ) : null}
                <span className="sup-meta-seg">{FREQ_LABELS[branch.freq] || '按周'}反馈</span>
            </div>

            {canViewQc && latestRep?.check?.has_issue ? (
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
                <div style={{ paddingTop: 2 }}>
                    <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
                        <Button
                            size="sm"
                            variant="ghost"
                            onClick={() => setShowHistory((p) => !p)}
                        >
                            {showHistory ? '收起历史填报' : `查看历次填报（${history.length} 次）`}
                        </Button>
                        {isInspector && canViewQc && latestRep && !latestRep.check?.has_issue && !latestRep.offline_reported && !latestRep.no_progress ? (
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
                                    <div className="q-cell-meta" style={{ flexWrap: 'wrap' }}>
                                        <span className="sup-meta-seg q-mono">{rp.period_start} ~ {rp.period_end}</span>
                                        <span className="sup-meta-seg">
                                            <span>{rp.report_status || '推进中'}</span>
                                            {rp.progress_pct != null ? <span>· {Math.round(rp.progress_pct)}%</span> : null}
                                            {rp.offline_reported ? <Tag>已线下汇报领导</Tag> : null}
                                            {rp.no_progress ? <Tag>免推免审</Tag> : null}
                                        </span>
                                        <span className="sup-meta-seg">{uName(rp.submitted_by)} 提交于 {fmtTime(rp.submitted_at)}</span>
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

export function BranchesSection({ detail, isInspector, canViewQc = false, onReloadDetail, onPreviewAttachment }) {
    const respLines = detail.resp_lines || [];
    const coopLines = detail.coop_lines || [];
    const catFields = detail.category_config?.fields || {};
    const allLines = [...respLines, ...coopLines];
    const hasBranchProgressOrStandard = allLines.some(
        (ln) =>
            Boolean(ln.standard && String(ln.standard).trim()) ||
            Boolean(ln.progress_note && String(ln.progress_note).trim()) ||
            Boolean(ln.bounced_comment && String(ln.bounced_comment).trim()) ||
            (ln.history_reports || []).length > 0 ||
            Boolean(ln.flow_report),
    );

    if (!isInspector && detail.stage === 'pending_accept' && !hasBranchProgressOrStandard) {
        return null;
    }

    return (
        <section className="sup-section-card" data-testid="sup-branches-card">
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
                        canViewQc={canViewQc}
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
                        canViewQc={canViewQc}
                        onReloadDetail={onReloadDetail}
                        onPreviewAttachment={onPreviewAttachment}
                    />
                ))}
            </div>
        </section>
    );
}
