// 任务详情抽屉（4 阶段流转可视化进度条 + 头部显式外露二级动作与删除任务按钮）
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { Button, Drawer, EmptyState, Icon, StatusDot, TableSkeleton, Timeline } from '@dsh-web/ui';
import { useSupData } from '../../app/DataProvider.jsx';
import { supApi } from '../../app/api.js';
import { STAGE_LABELS } from '../../lib/status.js';
import { buildTaskTimeline, displayCode, uName } from '../../lib/helpers.js';
import { HoldBar } from './HoldBar.jsx';
import { MyActionCard } from './MyActionCard.jsx';
import { OverviewSection } from './sections/OverviewSection.jsx';
import { BranchesSection } from './sections/BranchesSection.jsx';
import { DirectivesSection } from './sections/DirectivesSection.jsx';
import { ChangesAssessSection } from './sections/ChangesAssessSection.jsx';
import { AttachmentsSection } from './sections/AttachmentsSection.jsx';
import { InspectorEditDrawer } from './InspectorEditDrawer.jsx';
import { DeleteTaskModal } from './DeleteTaskModal.jsx';
import { AttachmentPreviewModal } from './AttachmentPreviewModal.jsx';

function TaskStageBar({ detail }) {
    if (!detail) return null;
    const hi = detail.held_info || {};
    const holdText = hi.display_name
        ? `${hi.display_name}${hi.action ? ` · ${hi.action}` : ''}`
        : detail.held_label || '';

    const hasPendingChange = (detail.changes || []).some((c) => c.status === 'flow');
    const hasCompletionStep = (detail.steps || []).some(
        (s) => s.stage === 'completion' && (s.status === 'active' || s.status === 'pending'),
    );
    const respLinesOnly = (detail.lines || []).filter((l) => l.kind === 'resp');
    const allLinesCompleted =
        respLinesOnly.length > 0 &&
        respLinesOnly.every((l) => l.line_status === 'line_completed' || l.line_status === 'archived');

    let curIdx = 1; // 0..3
    if (detail.stage === 'archived') {
        curIdx = 4; // 全部完成
    } else if (detail.stage === 'pending_accept' || hasPendingChange) {
        curIdx = 1;
    } else if (hasCompletionStep || allLinesCompleted) {
        curIdx = 3;
    } else {
        curIdx = 2;
    }

    const steps = [
        {
            title: '立项派单',
            doneSub: detail.created_by ? `${uName(detail.created_by)} 已下发` : '已完成发布',
        },
        {
            title: '标准确认/变更',
            currentSub: holdText || '指派执行人与标准/变更审批',
            doneSub: '主办完成标准已生效',
            pendingSub: '待进入确认',
        },
        {
            title: '常态推进',
            currentSub:
                detail.progress_pct != null
                    ? `主办进度 ${Math.round(detail.progress_pct)}%${holdText ? ` · ${holdText}` : ''}`
                    : holdText || '生效随时可填报进展',
            doneSub: '主办支线已提报完成',
            pendingSub: '生效后随时填报',
        },
        {
            title: '销项归档',
            currentSub: holdText || '四档销项打分评定中',
            doneSub: detail.score ? `已归档 · ${detail.score}` : '已办结归档',
            pendingSub: '主办完成后评定',
        },
    ];

    return (
        <div className="sup-stage-bar" role="list" aria-label="全生命周期流转阶段" data-testid="sup-task-stage-bar">
            {steps.map((st, i) => {
                const state = i < curIdx ? 'done' : i === curIdx ? 'current' : 'upcoming';
                const sub =
                    state === 'done'
                        ? st.doneSub
                        : state === 'current'
                          ? st.currentSub
                          : st.pendingSub;
                return (
                    <div key={st.title} role="listitem" className="sup-stage-step" data-state={state}>
                        <div className="sup-stage-step__head">
                            {state === 'done' ? (
                                <Icon name="checkCircle" size={14} />
                            ) : state === 'current' ? (
                                <StatusDot tone="active" />
                            ) : (
                                <span className="q-mono">{i + 1}</span>
                            )}
                            <span>{st.title}</span>
                        </div>
                        <div className="sup-stage-step__sub" title={sub}>{sub}</div>
                    </div>
                );
            })}
        </div>
    );
}

export function TaskDrawer({ taskId, onClose }) {
    const { me, cats, depts, dictItems, personList, reload, dismissBranchTodo, openTask } = useSupData();
    const [detail, setDetail] = useState(null);
    const [loading, setLoading] = useState(true);
    const [err, setErr] = useState(null);
    const [dirty, setDirty] = useState(false);

    const [editOpen, setEditOpen] = useState(false);
    const [deleteOpen, setDeleteOpen] = useState(false);
    const [directiveOpen, setDirectiveOpen] = useState(false);
    const [leaderReportOpen, setLeaderReportOpen] = useState(false);
    const [leaderReportPrefill, setLeaderReportPrefill] = useState('');
    const [changeOpen, setChangeOpen] = useState(false);
    const [assessOpen, setAssessOpen] = useState(false);
    const [previewAtt, setPreviewAtt] = useState(null);

    const fetchDetail = useCallback(async () => {
        if (!taskId) return;
        setLoading(true);
        setErr(null);
        try {
            const d = await supApi(`/tasks/${taskId}`);
            setDetail(d);
        } catch (e) {
            setErr(e.message || '加载任务详情失败');
        } finally {
            setLoading(false);
        }
    }, [taskId]);

    useEffect(() => {
        fetchDetail();
    }, [fetchDetail]);

    const handleActionDone = async () => {
        setDirty(false);
        await Promise.all([fetchDetail(), reload()]);
    };

    const handleCloseAfterAction = async (deptId = null) => {
        setDirty(false);
        if (dismissBranchTodo && taskId) {
            dismissBranchTodo(taskId, deptId);
        }
        onClose();
        await reload();
    };

    const isInspector = Boolean(me?.inspector);
    const isAdmin = Boolean(me?.sup_admin || me?.platform_admin);

    const canDirect = useMemo(() => {
        if (!me || !detail || detail.stage === 'archived') return false;
        if (me.inspector) return true;
        if ((detail.issue_leaders || []).includes(me.username)) return true;
        return (detail.lead_leaders || []).includes(me.username);
    }, [me, detail]);

    const myEditableLines = useMemo(() => {
        if (!me || !detail || detail.stage !== 'active') return [];
        const memberSet = new Set([
            ...(me.member_dept_ids || []),
            ...(me.dept_head_of || []),
            ...(me.dept_admin_of || []),
        ]);
        return (detail.lines || []).filter(
            (ln) =>
                ln.kind === 'resp' &&
                ln.line_status === 'active' &&
                (ln.executor === me.username || memberSet.has(ln.dept_id)),
        );
    }, [me, detail]);

    const canManageLinks = useMemo(() => {
        if (!me || !detail) return false;
        if (isInspector || isAdmin) return true;
        const memberSet = new Set([
            ...(me.member_dept_ids || []),
            ...(me.dept_head_of || []),
            ...(me.dept_admin_of || []),
        ]);
        return (detail.lines || []).some((ln) => ln.executor === me.username || memberSet.has(ln.dept_id));
    }, [me, detail, isInspector, isAdmin]);

    const timelineItems = useMemo(() => buildTaskTimeline(detail), [detail]);

    const canSynthesizeLeaderReport = Boolean(
        detail &&
            detail.stage !== 'archived' &&
            (detail.issue_leaders || []).length > 0 &&
            (detail.can_leader_report || isInspector),
    );

    const handleSynthesizeLeaderReport = useCallback(() => {
        if (!detail) return;
        const allLines = detail.lines || [];
        const respCnt = allLines.filter((l) => l.kind === 'resp').length;
        const coopCnt = allLines.filter((l) => l.kind !== 'resp').length;
        const doneCnt = allLines.filter(
            (l) => l.line_status === 'line_completed' || l.line_status === 'archived' || l.line_status === 'coop_acked',
        ).length;
        const linesOut = [
            `整体推进概况：共涉及主办 ${respCnt} 个部门${coopCnt > 0 ? `、配合 ${coopCnt} 个部门` : ''}（已完结/协同到位 ${doneCnt} 个）。`,
        ];
        for (const ln of allLines) {
            const tag = ln.kind === 'resp' ? '主办' : '配合';
            const pct = ln.kind === 'resp' && ln.progress_pct != null ? `（${Math.round(ln.progress_pct)}%）` : '';
            const note = String(
                (ln.kind === 'coop' ? ln.coop_note || ln.progress_note : ln.progress_note) || '',
            ).trim();
            linesOut.push(`【${tag}·${ln.dept_name}】${note || '推进中（待更新本期进展）'}${pct}`);
        }
        setLeaderReportPrefill(linesOut.join('\n'));
        setLeaderReportOpen(true);
    }, [detail]);

    const eyebrow = detail ? (
        <span>
            <span className="q-mono" data-testid="sup-detail-code">{displayCode(detail)}</span>
            {detail.category_name ? ` · ${detail.category_name}` : ''}
            {detail.stage ? ` · ${STAGE_LABELS[detail.stage] || detail.stage}` : ''}
        </span>
    ) : '加载中…';

    // 高频二级动作显式外露在抽屉头部操作区
    const tools = detail ? (
        <>
            {myEditableLines.length > 0 ? (
                <Button
                    size="sm"
                    variant="secondary"
                    icon="clock"
                    onClick={() => setChangeOpen(true)}
                    data-testid="sup-detail-change-btn"
                >
                    申请变更
                </Button>
            ) : null}
            {detail.can_leader_report ? (
                <Button
                    size="sm"
                    variant="secondary"
                    icon="send"
                    onClick={() => setLeaderReportOpen(true)}
                    data-testid="sup-detail-leader-report-btn"
                >
                    向任务下达领导汇报
                </Button>
            ) : null}
            {canDirect ? (
                <Button
                    size="sm"
                    variant="secondary"
                    icon="message"
                    onClick={() => setDirectiveOpen(true)}
                    data-testid="sup-detail-directive-btn"
                >
                    下达要求
                </Button>
            ) : null}
            {isInspector ? (
                <Button
                    size="sm"
                    variant="secondary"
                    icon="shield"
                    onClick={() => setAssessOpen(true)}
                    data-testid="sup-detail-assess-btn"
                >
                    发起考核
                </Button>
            ) : null}
            {(isInspector || isAdmin) ? (
                <>
                    <Button
                        size="sm"
                        variant="secondary"
                        icon="pencil"
                        onClick={() => setEditOpen(true)}
                        data-testid="sup-detail-edit-btn"
                    >
                        维护任务
                    </Button>
                    <Button
                        size="sm"
                        variant="danger"
                        icon="trash"
                        onClick={() => setDeleteOpen(true)}
                        data-testid="sup-detail-delete-btn"
                    >
                        删除任务
                    </Button>
                </>
            ) : null}
        </>
    ) : null;

    return (
        <>
            <Drawer
                open={Boolean(taskId)}
                size="l"
                eyebrow={eyebrow}
                title={detail?.title || '督办任务详情'}
                holdBar={detail ? <HoldBar detail={detail} /> : null}
                tools={tools}
                dirty={dirty}
                onClose={onClose}
                testId="sup-task-drawer"
            >
                {loading && !detail ? (
                    <TableSkeleton rows={5} />
                ) : err ? (
                    <EmptyState
                        icon="alert"
                        title="任务详情加载失败"
                        desc={err}
                        action={<Button size="sm" onClick={fetchDetail}>重试</Button>}
                    />
                ) : detail ? (
                    <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
                        <TaskStageBar detail={detail} />

                        <MyActionCard
                            detail={detail}
                            depts={depts}
                            personList={personList}
                            onDone={handleActionDone}
                            onCloseAfterAction={handleCloseAfterAction}
                            onOpenEdit={() => setEditOpen(true)}
                            onDirtyChange={setDirty}
                            onPreviewAttachment={setPreviewAtt}
                        />

                        <OverviewSection
                            detail={detail}
                            isInspector={isInspector}
                            canManageLinks={canManageLinks}
                            onOpenOtherTask={(id) => openTask(id)}
                            onReloadDetail={handleActionDone}
                        />

                        <BranchesSection
                            detail={detail}
                            me={me}
                            isInspector={isInspector}
                            canViewQc={Boolean(detail.can_view_qc)}
                            canSynthesizeLeaderReport={canSynthesizeLeaderReport}
                            onSynthesizeLeaderReport={handleSynthesizeLeaderReport}
                            onReloadDetail={handleActionDone}
                            onPreviewAttachment={setPreviewAtt}
                        />

                        <DirectivesSection
                            detail={detail}
                            createOpen={directiveOpen}
                            onCloseCreate={() => setDirectiveOpen(false)}
                            leaderReportOpen={leaderReportOpen}
                            prefillSummary={leaderReportPrefill}
                            onClearPrefill={() => setLeaderReportPrefill('')}
                            onCloseLeaderReport={() => setLeaderReportOpen(false)}
                            onReload={() => handleCloseAfterAction()}
                        />

                        <ChangesAssessSection
                            detail={detail}
                            myEditableLines={myEditableLines}
                            changeModalOpen={changeOpen}
                            onCloseChangeModal={() => setChangeOpen(false)}
                            assessModalOpen={assessOpen}
                            onCloseAssessModal={() => setAssessOpen(false)}
                            onPreviewAttachment={setPreviewAtt}
                            onReload={() => handleCloseAfterAction()}
                        />

                        <AttachmentsSection detail={detail} onPreview={setPreviewAtt} />

                        <section className="sup-section-card">
                            <Timeline items={timelineItems} title="流转记录" defaultCount={3} testId="sup-detail-timeline" />
                        </section>
                    </div>
                ) : null}
            </Drawer>

            {editOpen && detail ? (
                <InspectorEditDrawer
                    open={editOpen}
                    detail={detail}
                    cats={cats}
                    depts={depts}
                    dictItems={dictItems}
                    personList={personList}
                    onClose={() => setEditOpen(false)}
                    onSaved={async () => {
                        setEditOpen(false);
                        await handleCloseAfterAction();
                    }}
                />
            ) : null}

            {deleteOpen && detail ? (
                <DeleteTaskModal
                    open={deleteOpen}
                    detail={detail}
                    onClose={() => setDeleteOpen(false)}
                    onDeleted={async () => {
                        setDeleteOpen(false);
                        onClose();
                        await reload();
                    }}
                />
            ) : null}

            <AttachmentPreviewModal
                attachment={previewAtt}
                onClose={() => setPreviewAtt(null)}
            />
        </>
    );
}
