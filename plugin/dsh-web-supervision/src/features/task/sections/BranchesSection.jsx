import React, { useEffect, useMemo, useState } from 'react';
import {
    Button,
    CollapseBox,
    DataTable,
    HelpTip,
    Icon,
    InlineNotice,
    Segmented,
    StatusDot,
    Tag,
    Textarea,
    fmtTime,
    useToast,
} from '@dsh-web/ui';
import { supApi } from '../../../app/api.js';
import { FREQ_LABELS, resolveBranchStatusMeta, todayIsoCn } from '../../../lib/status.js';
import { uName, uSerialNames } from '../../../lib/helpers.js';

function parseBranchMilestones(raw) {
    let list = raw;
    if (typeof list === 'string') {
        try {
            list = JSON.parse(list);
        } catch {
            list = [];
        }
    }
    if (!Array.isArray(list)) return [];
    return list.filter((m) => m && String(m.title || '').trim());
}

function canUserEditCoopBranch(branch, taskStage, me, isInspector) {
    if (!branch || branch.kind !== 'coop' || taskStage === 'archived') return false;
    if (branch.can_edit_coop_note) return true;
    if (isInspector || me?.sup_admin || me?.platform_admin) return true;
    if (me?.username && branch.executor === me.username) return true;
    const deptIdNum = Number(branch.dept_id);
    if ((me?.dept_head_of || []).map(Number).includes(deptIdNum)) return true;
    if ((me?.dept_admin_of || []).map(Number).includes(deptIdNum)) return true;
    return false;
}

function CoopNoteEditorCard({ taskId, branch, isPrimary = false, showDeptHeader = false, onReloadDetail }) {
    const toast = useToast();
    const [noteText, setNoteText] = useState(branch.coop_note || '');
    const [saving, setSaving] = useState(false);

    useEffect(() => {
        setNoteText(branch.coop_note || '');
    }, [branch.coop_note, branch.dept_id]);

    const handleSave = async () => {
        setSaving(true);
        try {
            await supApi(`/tasks/${taskId}/branches/${branch.dept_id}/coop-note`, {
                method: 'POST',
                body: {
                    coop_note: noteText.trim(),
                    ack_if_pending: true,
                },
            });
            toast?.('已保存配合协同随手记（免审直通本部门周月报）');
            await onReloadDetail();
        } catch (err) {
            toast?.(err.message || '保存配合随手记失败', 'danger');
        } finally {
            setSaving(false);
        }
    };

    return (
        <div
            style={{
                display: 'flex',
                flexDirection: 'column',
                gap: 8,
                padding: '10px 12px',
                background: 'var(--q-bg)',
                borderRadius: 'var(--q-r-md)',
                border: '1px solid var(--q-line)',
            }}
            data-testid={isPrimary ? 'sup-coop-note-card' : `sup-coop-note-card-${branch.dept_id}`}
        >
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8, flexWrap: 'wrap' }}>
                <div style={{ display: 'inline-flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
                    {showDeptHeader ? <Tag>{`配合 · ${branch.dept_name}`}</Tag> : null}
                    <span style={{ fontWeight: 600, fontSize: 'var(--q-fs-body-sm)' }}>
                        配合协同随手记（免审直通本部门周月报）
                    </span>
                    <HelpTip
                        label="配合随手记说明"
                        text="免走审批流，保存后自动确认知晓并同步进入本部门周月报配合工作附表，随时可补充更新。"
                    />
                </div>
                {branch.coop_note_at ? (
                    <span className="q-subtle">
                        {`${branch.coop_note_by ? uName(branch.coop_note_by) : ''} 更新于 ${fmtTime(branch.coop_note_at)}`}
                    </span>
                ) : null}
            </div>
            <Textarea
                rows={2}
                value={noteText}
                onChange={(e) => setNoteText(e.target.value)}
                placeholder="记录本部门配合协同工作进展要点（免审即存，自动带入本部门周月报配合附表）…"
                data-testid={isPrimary ? 'sup-coop-note-input' : `sup-coop-note-input-${branch.dept_id}`}
            />
            <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
                <Button
                    size="sm"
                    variant="secondary"
                    busy={saving}
                    onClick={handleSave}
                    data-testid={isPrimary ? 'sup-coop-note-save' : `sup-coop-note-save-${branch.dept_id}`}
                >
                    保存随手记
                </Button>
            </div>
        </div>
    );
}

function BranchCard({
    taskId,
    branch,
    taskStage,
    catFields,
    me,
    isInspector,
    canViewQc,
    isPrimaryCoopEditor = false,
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
    const stdText = String(branch.standard || '').trim();
    const progText = String(branch.progress_note || '').trim();

    if (branch.kind === 'coop') {
        const canEditCoop = canUserEditCoopBranch(branch, taskStage, me, isInspector);
        const savedCoopNote = String(branch.coop_note || branch.progress_note || '').trim();
        return (
            <div
                className="sup-branch-card sup-stagger-item"
                style={{ '--sup-i': staggerIndex }}
                data-testid={`sup-branch-${branch.dept_id}`}
            >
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
                {savedCoopNote && !canEditCoop ? (
                    <div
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
                            <span>配合协同进展</span>
                            {branch.coop_note_by ? <span>{`· ${uName(branch.coop_note_by)}`}</span> : null}
                            {branch.coop_note_at ? <span>{`· ${fmtTime(branch.coop_note_at)}`}</span> : null}
                        </div>
                        <div className="q-prose">{savedCoopNote}</div>
                    </div>
                ) : null}
                {canEditCoop ? (
                    <CoopNoteEditorCard
                        taskId={taskId}
                        branch={branch}
                        isPrimary={isPrimaryCoopEditor}
                        onReloadDetail={onReloadDetail}
                    />
                ) : null}
            </div>
        );
    }

    const msList = parseBranchMilestones(branch.milestones);
    const msTotal = Number(branch.milestone_total_count ?? msList.length) || 0;
    const msDone =
        Number(branch.milestone_done_count ?? msList.filter((m) => m?.done).length) || 0;
    const msOverdue = Boolean(
        branch.milestone_overdue ||
            msList.some((m) => !m?.done && m?.due_date && m.due_date < today),
    );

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
                    <Tag>{branch.kind === 'resp' ? '主办' : '配合'}</Tag>
                    <span style={{ fontWeight: 600, fontSize: 'var(--q-fs-title-sm)' }}>{branch.dept_name}</span>
                    {latestRep?.offline_reported ? <Tag>已线下汇报领导</Tag> : null}
                    {latestRep?.no_progress ? <Tag>{latestRep.report_status || '本周无进展'}</Tag> : null}
                </div>
                <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
                    {branch.flow_report ? <Tag>在途签批中</Tag> : null}
                    <StatusDot tone={stMeta.tone} label={stMeta.label} />
                    {msOverdue && stMeta.label !== '里程碑滞后' ? (
                        <StatusDot tone="warn" label="里程碑滞后" />
                    ) : null}
                    {msTotal > 0 ? (
                        <Tag
                            className="sup-milestone-badge"
                            tone={msOverdue ? 'warn' : msDone >= msTotal ? 'ok' : undefined}
                        >
                            {`节点 ${msDone}/${msTotal}`}
                        </Tag>
                    ) : null}
                    {branchPct != null ? (
                        <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                            <span
                                className="sup-mr-mini-track"
                                style={{ display: 'block', width: 56 }}
                                aria-hidden="true"
                            >
                                <span
                                    className="sup-mr-mini-fill"
                                    style={{ display: 'block', width: `${branchPct}%` }}
                                />
                            </span>
                            <span className="q-mono" style={{ fontWeight: 600, color: 'var(--q-brand-text)' }}>
                                {branchPct}%
                            </span>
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

            {msList.length > 0 ? (
                <div className="sup-milestone-list" style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
                    {msList.map((ms, mIdx) => {
                        const isNodeOverdue = !ms.done && ms.due_date && ms.due_date < today;
                        return (
                            <div
                                key={ms.id || mIdx}
                                className="sup-milestone-row"
                                style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8, flexWrap: 'wrap' }}
                            >
                                <StatusDot
                                    tone={ms.done ? 'done' : isNodeOverdue ? 'warn' : 'idle'}
                                    label={ms.title}
                                />
                                {ms.due_date ? (
                                    <span className="q-subtle q-mono">{`节点时限 ${ms.due_date}`}</span>
                                ) : null}
                            </div>
                        );
                    })}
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
                    <CollapseBox open={showHistory} testId={`sup-branch-history-${branch.dept_id}`}>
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
                    </CollapseBox>
                </div>
            ) : null}
        </div>
    );
}

function computeBranchSortRank(ln, taskStage, today) {
    if (ln.line_status === 'line_completed' || ln.line_status === 'archived' || ln.line_status === 'coop_acked') {
        return 4;
    }
    const isResp = ln.kind === 'resp';
    const isOverdue = isResp && Boolean(ln.overdue || (ln.deadline && ln.deadline < today));
    if (isOverdue) return 0;
    const msList = parseBranchMilestones(ln.milestones);
    const msOverdue = Boolean(
        ln.milestone_overdue || msList.some((m) => !m?.done && m?.due_date && m.due_date < today),
    );
    const repStatus = ln.current_report?.report_status || ln.report_status || '';
    if (msOverdue || repStatus === '延期' || repStatus === '滞后' || ln.score === '未完成') {
        return 1;
    }
    const note = String((ln.kind === 'coop' ? ln.coop_note || ln.progress_note : ln.progress_note) || '').trim();
    if (!note || ln.line_status === 'pending_assign' || ln.line_status === 'pending_plan' || ln.line_status === 'pending_ack') {
        return 2;
    }
    return 3;
}

export function BranchesSection({
    detail,
    me = null,
    isInspector,
    canViewQc = false,
    canSynthesizeLeaderReport = false,
    onSynthesizeLeaderReport,
    onReloadDetail,
    onPreviewAttachment,
}) {
    const today = todayIsoCn();
    const respLines = detail.resp_lines || [];
    const coopLines = detail.coop_lines || [];
    const catFields = detail.category_config?.fields || {};
    const allLines = [...respLines, ...coopLines];
    const isManyBranches = allLines.length >= 5;
    const [viewMode, setViewMode] = useState(() => (allLines.length >= 5 ? 'matrix' : 'cards'));

    useEffect(() => {
        setViewMode(allLines.length >= 5 ? 'matrix' : 'cards');
    }, [detail.id, allLines.length]);

    const editableCoopLines = useMemo(
        () => coopLines.filter((ln) => canUserEditCoopBranch(ln, detail.stage, me, isInspector)),
        [coopLines, detail.stage, me, isInspector],
    );
    const primaryCoopDeptId = editableCoopLines[0]?.dept_id ?? null;

    const hasBranchProgressOrStandard =
        editableCoopLines.length > 0 ||
        allLines.some(
            (ln) =>
                Boolean(ln.standard && String(ln.standard).trim()) ||
                Boolean(ln.progress_note && String(ln.progress_note).trim()) ||
                Boolean(ln.coop_note && String(ln.coop_note).trim()) ||
                Boolean(ln.bounced_comment && String(ln.bounced_comment).trim()) ||
                parseBranchMilestones(ln.milestones).length > 0 ||
                (ln.history_reports || []).length > 0 ||
                Boolean(ln.flow_report),
        );

    const sortedMatrixRows = useMemo(() => {
        return [...allLines]
            .map((ln, idx) => ({ ...ln, _rowKey: `${ln.kind || 'resp'}-${ln.dept_id}-${idx}` }))
            .sort((a, b) => {
                const ra = computeBranchSortRank(a, detail.stage, today);
                const rb = computeBranchSortRank(b, detail.stage, today);
                if (ra !== rb) return ra - rb;
                if (a.kind !== b.kind) return a.kind === 'resp' ? -1 : 1;
                return Number(a.dept_id || 0) - Number(b.dept_id || 0);
            });
    }, [allLines, detail.stage, today]);

    const matrixColumns = useMemo(
        () => [
            {
                key: 'dept_name',
                title: '部门',
                minWidth: 116,
                render: (row) => <span style={{ fontWeight: 600 }}>{row.dept_name}</span>,
            },
            {
                key: 'kind',
                title: '职责',
                width: 72,
                render: (row) => <Tag>{row.kind === 'coop' ? '配合' : '主办'}</Tag>,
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
                width: 210,
                render: (row) => {
                    const stMeta = resolveBranchStatusMeta(row, detail.stage, today);
                    const pct =
                        row.kind === 'resp' && catFields?.progress_pct !== false && row.progress_pct != null
                            ? Math.max(0, Math.min(100, Math.round(Number(row.progress_pct) || 0)))
                            : null;
                    const msList = parseBranchMilestones(row.milestones);
                    const msTotal = Number(row.milestone_total_count ?? msList.length) || 0;
                    const msDone = Number(row.milestone_done_count ?? msList.filter((m) => m?.done).length) || 0;
                    const msOverdue = Boolean(
                        row.milestone_overdue || msList.some((m) => !m?.done && m?.due_date && m.due_date < today),
                    );
                    return (
                        <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
                            <StatusDot tone={stMeta.tone} label={stMeta.label} />
                            {pct != null ? <span className="q-subtle q-mono">{`${pct}%`}</span> : null}
                            {msTotal > 0 ? (
                                <Tag
                                    className="sup-milestone-badge"
                                    tone={msOverdue ? 'warn' : msDone >= msTotal ? 'ok' : undefined}
                                >
                                    {`节点 ${msDone}/${msTotal}`}
                                </Tag>
                            ) : null}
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
                    const note = String(
                        (row.kind === 'coop' ? row.coop_note || row.progress_note : row.progress_note) || '',
                    ).trim();
                    if (note) return <div className="q-prose">{note}</div>;
                    const std = String(row.standard || '').trim();
                    if (std) return <div className="q-subtle">{`完成标准：${std}`}</div>;
                    return <span className="q-muted">暂未填报进展</span>;
                },
            },
        ],
        [catFields?.progress_pct, detail.stage, today],
    );

    if (!isInspector && detail.stage === 'pending_accept' && !hasBranchProgressOrStandard) {
        return null;
    }

    return (
        <section className="sup-section-card" data-testid="sup-branches-card">
            <div className="q-section-head" style={{ flexWrap: 'wrap', gap: 8 }}>
                <span className="q-section-title">
                    {`承办部门支线 · 主办 ${respLines.length} / 配合 ${coopLines.length}`}
                </span>
                <div style={{ display: 'inline-flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                    {canSynthesizeLeaderReport && onSynthesizeLeaderReport ? (
                        <Button
                            size="sm"
                            variant="secondary"
                            icon="send"
                            onClick={onSynthesizeLeaderReport}
                            data-testid="sup-branch-batch-leader-report"
                        >
                            一键汇总各支线进展呈报下达领导
                        </Button>
                    ) : null}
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
            </div>
            {isManyBranches && viewMode === 'matrix' ? (
                <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
                    <div className="sup-branch-matrix" data-testid="sup-branch-matrix-wrap">
                        <DataTable
                            compact
                            rowKey="_rowKey"
                            columns={matrixColumns}
                            rows={sortedMatrixRows}
                            ariaLabel="承办部门支线紧凑矩阵"
                            testId="sup-branch-matrix-table"
                        />
                    </div>
                    {editableCoopLines.map((ln, cIdx) => (
                        <CoopNoteEditorCard
                            key={`matrix-coop-${ln.dept_id}`}
                            taskId={detail.id}
                            branch={ln}
                            isPrimary={cIdx === 0}
                            showDeptHeader
                            onReloadDetail={onReloadDetail}
                        />
                    ))}
                </div>
            ) : (
                <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
                    {respLines.map((ln, idx) => (
                        <BranchCard
                            key={ln.dept_id}
                            taskId={detail.id}
                            branch={ln}
                            taskStage={detail.stage}
                            catFields={catFields}
                            me={me}
                            isInspector={isInspector}
                            canViewQc={canViewQc}
                            onReloadDetail={onReloadDetail}
                            onPreviewAttachment={onPreviewAttachment}
                            staggerIndex={idx}
                        />
                    ))}
                    {coopLines.map((ln, idx) => (
                        <BranchCard
                            key={ln.dept_id}
                            taskId={detail.id}
                            branch={ln}
                            taskStage={detail.stage}
                            catFields={catFields}
                            me={me}
                            isInspector={isInspector}
                            canViewQc={canViewQc}
                            isPrimaryCoopEditor={primaryCoopDeptId != null && Number(ln.dept_id) === Number(primaryCoopDeptId)}
                            onReloadDetail={onReloadDetail}
                            onPreviewAttachment={onPreviewAttachment}
                            staggerIndex={respLines.length + idx}
                        />
                    ))}
                </div>
            )}
        </section>
    );
}
