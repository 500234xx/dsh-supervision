// 承办部门支线区（v2.5.0：仅保留主办支线推进与紧凑矩阵；会办/配合部门降为纯只读元数据；隐藏手动里程碑噪音）
import React, { useEffect, useMemo, useState } from 'react';
import {
    Button,
    CollapseBox,
    DataTable,
    Icon,
    InlineNotice,
    Segmented,
    StatusDot,
    Tag,
    fmtTime,
    useToast,
} from '@dsh-web/ui';
import { supApi } from '../../../app/api.js';
import { FREQ_LABELS, resolveBranchStatusMeta, todayIsoCn } from '../../../lib/status.js';
import { stripStandardPrefix, uName, uSerialNames } from '../../../lib/helpers.js';
import { ProgressBadge } from '../../../shared/ProgressBadge.jsx';

function BranchCard({
    branch,
    taskStage,
    catFields,
    isInspector,
    canViewQc,
    onReloadDetail,
    onPreviewAttachment,
    staggerIndex = 0,
}) {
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
    const stdText = stripStandardPrefix(branch.standard);
    const progText = String(branch.progress_note || '').trim();
    const branchPct =
        catFields?.progress_pct !== false && branch.progress_pct != null
            ? Math.max(0, Math.min(100, Math.round(Number(branch.progress_pct) || 0)))
            : null;

    return (
        <div
            className="sup-branch-card sup-stagger-item"
            style={{ '--sup-i': staggerIndex }}
            data-testid={`sup-branch-${branch.dept_id}`}
        >
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12, flexWrap: 'wrap' }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                    <Tag>主办</Tag>
                    <span style={{ fontWeight: 600, fontSize: 'var(--q-fs-title-sm)' }}>{branch.dept_name}</span>
                    {latestRep?.offline_reported ? <Tag>已线下汇报领导</Tag> : null}
                    {latestRep?.no_progress ? <Tag>{latestRep.report_status || '本周无进展'}</Tag> : null}
                </div>
                <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
                    {branch.flow_report ? <Tag>在途签批中</Tag> : null}
                    <StatusDot tone={stMeta.tone} label={stMeta.label} />
                    {branchPct != null ? (
                        <ProgressBadge pct={branchPct} size="md" testId={`sup-branch-pct-${branch.dept_id}`} />
                    ) : null}
                </div>
            </div>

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
                <InlineNotice tone="warn" title="本支线退回修改意见">
                    {branch.bounced_by ? `${uName(branch.bounced_by)}：` : ''}
                    {branch.bounced_comment}
                </InlineNotice>
            ) : null}

            <div className="q-cell-meta" style={{ flexWrap: 'wrap' }}>
                <span className="sup-meta-seg">执行人：{branch.executor ? uName(branch.executor) : '待指派'}</span>
                {catFields?.lead_leader !== false && (branch.lead_leaders || []).length > 0 ? (
                    <span className="sup-meta-seg">牵头领导：{uSerialNames(branch.lead_leaders)}</span>
                ) : null}
                {branch.deadline ? (
                    <span className="sup-meta-seg q-mono">时限 {branch.deadline}</span>
                ) : null}
                <span className="sup-meta-seg">{FREQ_LABELS[branch.freq] || '按周'}反馈</span>
                {catFields?.dept_head !== false && ((branch.dept_heads || []).length > 0 || branch.dept_head) ? (
                    <span className="sup-meta-seg">
                        部门负责人：{(branch.dept_heads || []).length > 0 ? uSerialNames(branch.dept_heads) : uName(branch.dept_head)}
                    </span>
                ) : null}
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

            {(history.length > 0 ||
                (isInspector &&
                    canViewQc &&
                    latestRep &&
                    !latestRep.check?.has_issue &&
                    !latestRep.offline_reported &&
                    !latestRep.no_progress)) ? (
                <div style={{ paddingTop: 2 }}>
                    <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
                        {history.length > 0 ? (
                            <Button
                                size="sm"
                                variant="ghost"
                                onClick={() => setShowHistory((p) => !p)}
                                data-testid={`sup-branch-history-toggle-${branch.dept_id}`}
                            >
                                <span
                                    style={{
                                        display: 'inline-flex',
                                        transition: 'transform var(--sup-dur-fast, 160ms) var(--sup-ease-spring, ease)',
                                        transform: showHistory ? 'rotate(180deg)' : 'none',
                                    }}
                                    aria-hidden="true"
                                >
                                    <Icon name="chevronDown" size={14} />
                                </span>
                                <span>{showHistory ? '收起历史填报' : `查看历次填报（${history.length} 次）`}</span>
                            </Button>
                        ) : (
                            <span />
                        )}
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
                    {history.length > 0 ? (
                        <CollapseBox open={showHistory} testId={`sup-branch-history-${branch.dept_id}`}>
                            <div className="sup-flat-list" style={{ marginTop: 8 }}>
                                {history.map((rp) => (
                                    <div key={rp.id} style={{ padding: '8px 0', borderBottom: '1px solid var(--q-line)' }}>
                                        <div className="q-cell-meta" style={{ flexWrap: 'wrap' }}>
                                            <span className="sup-meta-seg q-mono">{rp.period_start} ~ {rp.period_end}</span>
                                            <span className="sup-meta-seg" style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                                                <span>{rp.report_status || '推进中'}</span>
                                                {rp.progress_pct != null ? <ProgressBadge pct={rp.progress_pct} size="sm" showTrack={false} /> : null}
                                                {rp.is_first_report ? <span className="sup-first-badge">首次</span> : null}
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
                        </CollapseBox>
                    ) : null}
                </div>
            ) : null}
        </div>
    );
}

function computeBranchSortRank(ln, today) {
    if (ln.line_status === 'line_completed' || ln.line_status === 'archived') {
        return 4;
    }
    const isOverdue = Boolean(ln.overdue || (ln.deadline && ln.deadline < today));
    if (isOverdue) return 0;
    const repStatus = ln.current_report?.report_status || ln.report_status || '';
    if (repStatus === '延期' || repStatus === '滞后' || ln.score === '未完成') {
        return 1;
    }
    const note = String(ln.progress_note || '').trim();
    if (!note || ln.line_status === 'pending_assign' || ln.line_status === 'pending_plan') {
        return 2;
    }
    return 3;
}

export function BranchesSection({
    detail,
    isInspector,
    canViewQc = false,
    onReloadDetail,
    onPreviewAttachment,
}) {
    const today = todayIsoCn();
    const respLines = detail.resp_lines || [];
    const coopLines = detail.coop_lines || [];
    const catFields = detail.category_config?.fields || {};
    const isManyBranches = respLines.length >= 5;
    const [viewMode, setViewMode] = useState(() => (respLines.length >= 5 ? 'matrix' : 'cards'));

    useEffect(() => {
        setViewMode(respLines.length >= 5 ? 'matrix' : 'cards');
    }, [detail.id, respLines.length]);

    const hasBranchProgressOrStandard = respLines.some(
        (ln) =>
            Boolean(ln.standard && String(ln.standard).trim()) ||
            Boolean(ln.progress_note && String(ln.progress_note).trim()) ||
            Boolean(ln.bounced_comment && String(ln.bounced_comment).trim()) ||
            (ln.history_reports || []).length > 0 ||
            Boolean(ln.flow_report),
    );

    const sortedMatrixRows = useMemo(() => {
        return [...respLines]
            .map((ln, idx) => ({ ...ln, _rowKey: `resp-${ln.dept_id}-${idx}` }))
            .sort((a, b) => {
                const ra = computeBranchSortRank(a, today);
                const rb = computeBranchSortRank(b, today);
                if (ra !== rb) return ra - rb;
                return Number(a.dept_id || 0) - Number(b.dept_id || 0);
            });
    }, [respLines, today]);

    const matrixColumns = useMemo(
        () => [
            {
                key: 'dept_name',
                title: '主办部门',
                minWidth: 120,
                render: (row) => <span style={{ fontWeight: 600 }}>{row.dept_name}</span>,
            },
            {
                key: 'executor',
                title: '执行人',
                width: 104,
                render: (row) => <span>{row.executor ? uName(row.executor) : '待指派'}</span>,
            },
            {
                key: 'status',
                title: '状态与进度',
                width: 180,
                render: (row) => {
                    const stMeta = resolveBranchStatusMeta(row, detail.stage, today);
                    const pct =
                        catFields?.progress_pct !== false && row.progress_pct != null
                            ? Math.max(0, Math.min(100, Math.round(Number(row.progress_pct) || 0)))
                            : null;
                    return (
                        <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
                            <StatusDot tone={stMeta.tone} label={stMeta.label} />
                            {pct != null ? <ProgressBadge pct={pct} size="sm" showTrack={false} /> : null}
                        </div>
                    );
                },
            },
            {
                key: 'note',
                title: '最新进展摘要',
                className: 'q-col-main',
                minWidth: 220,
                render: (row) => {
                    const note = String(row.progress_note || '').trim();
                    if (note) return <div className="q-prose">{note}</div>;
                    const std = stripStandardPrefix(row.standard);
                    if (std) return <div className="q-subtle">{`完成标准：${std}`}</div>;
                    return <span className="q-muted">暂未填报进展</span>;
                },
            },
        ],
        [catFields?.progress_pct, detail.stage, today],
    );

    if (!isInspector && detail.stage === 'pending_accept' && !hasBranchProgressOrStandard && coopLines.length === 0) {
        return null;
    }

    const coopDeptLabel = coopLines.map((l) => l.dept_name).filter(Boolean).join('、');

    return (
        <section className="sup-section-card" data-testid="sup-branches-card">
            <div className="q-section-head" style={{ flexWrap: 'wrap', gap: 8 }}>
                <span className="q-section-title">
                    {`主办部门推进情况 · ${respLines.length} 个主办部门`}
                </span>
                {isManyBranches ? (
                    <Segmented
                        items={[
                            { value: 'matrix', label: '紧凑矩阵' },
                            { value: 'cards', label: '详情卡片' },
                        ]}
                        value={viewMode}
                        onChange={setViewMode}
                        testId="sup-branch-view-mode"
                    />
                ) : null}
            </div>

            {isManyBranches && viewMode === 'matrix' ? (
                <div className="sup-branch-matrix" data-testid="sup-branch-matrix-wrap">
                    <DataTable
                        compact
                        rowKey="_rowKey"
                        columns={matrixColumns}
                        rows={sortedMatrixRows}
                        ariaLabel="主办部门推进紧凑矩阵"
                        testId="sup-branch-matrix-table"
                    />
                </div>
            ) : (
                <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
                    {respLines.map((ln, idx) => (
                        <BranchCard
                            key={ln.dept_id}
                            branch={ln}
                            taskStage={detail.stage}
                            catFields={catFields}
                            isInspector={isInspector}
                            canViewQc={canViewQc}
                            onReloadDetail={onReloadDetail}
                            onPreviewAttachment={onPreviewAttachment}
                            staggerIndex={idx}
                        />
                    ))}
                </div>
            )}

            {coopDeptLabel ? (
                <div
                    className="q-cell-meta"
                    style={{ paddingTop: 6, borderTop: '1px solid var(--q-line)' }}
                    data-testid="sup-coop-readonly-line"
                >
                    <span>{`会办 / 配合部门（仅展示，不触发线上流转）：${coopDeptLabel}`}</span>
                </div>
            ) : null}
        </section>
    );
}
