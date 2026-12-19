// 任务详情抽屉（4 阶段流转可视化进度条 + 头部显式外露二级动作与删除任务按钮）
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { Button, Drawer, EmptyState, Icon, Modal, StatusDot, TableSkeleton, Timeline } from '@dsh-web/ui';
import { useSupData } from '../../app/DataProvider.jsx';
import { supApi } from '../../app/api.js';
import { buildTaskTimeline, displayCode, uName } from '../../lib/helpers.js';
import { HoldBar } from './HoldBar.jsx';
import { MyActionCard } from './MyActionCard.jsx';
import { ApproveForm } from './actions/ApproveForm.jsx';
import { ScoreForm } from './actions/ScoreForm.jsx';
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
            doneSub: detail.created_by ? `${uName(detail.created_by)} 下发` : '已下发',
        },
        {
            title: '标准确认/变更',
            currentSub: hasPendingChange ? '变更审批中' : '标准确认中',
            doneSub: '标准已生效',
            pendingSub: '待确认',
        },
        {
            title: '常态推进',
            currentSub:
                detail.progress_pct != null
                    ? `进度 ${Math.round(detail.progress_pct)}%`
                    : '推进填报中',
            doneSub: '已报完成',
            pendingSub: '生效后推进',
        },
        {
            title: '销项归档',
            currentSub: '待销项归档',
            doneSub: detail.final_score || detail.score ? `已归档 · ${detail.final_score || detail.score}` : '已归档',
            pendingSub: '完成后归档',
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
    const [changeOpen, setChangeOpen] = useState(false);
    const [assessOpen, setAssessOpen] = useState(false);
    const [proxyModalOpen, setProxyModalOpen] = useState(false);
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

    const refreshDetailQuiet = useCallback(async () => {
        if (!taskId) return;
        try {
            const d = await supApi(`/tasks/${taskId}`);
            setDetail(d);
        } catch {
            // 静默局部刷新失败时保留现有表单草稿状态
        }
    }, [taskId]);

    const handleActionDone = async () => {
        setDirty(false);
        await Promise.all([fetchDetail(), reload()]);
    };

    const handleAfterAlreadyReloaded = async () => {
        setDirty(false);
        if ((detail?.my_actions || []).length > 1) {
            await fetchDetail();
            return;
        }
        onClose();
    };

    const handleCloseAfterAction = async (deptId = null) => {
        setDirty(false);
        if (dismissBranchTodo && taskId) {
            dismissBranchTodo(taskId, deptId);
        }
        if ((detail?.my_actions || []).length > 1) {
            await Promise.all([fetchDetail(), reload()]);
            return;
        }
        onClose();
        await reload();
    };

    const isInspector = Boolean(me?.inspector);

    // 严格收窄「下达要求」权限：仅任务下达领导与牵头领导，督办专责不可见且后端 403
    const canDirect = useMemo(() => {
        if (!me || !detail || detail.stage === 'archived') return false;
        if (typeof detail.can_direct === 'boolean') return detail.can_direct;
        if ((detail.issue_leaders || []).includes(me.username)) return true;
        return (detail.lead_leaders || []).includes(me.username);
    }, [me, detail]);

    // 督办专责独有「发起考核」（正向/负向 + 必填佐证 → 牵头/下达领导合并审批归档，不限是否超期）
    const canAssess = useMemo(() => {
        if (!me || !detail || detail.readonly_supervision) return false;
        if (typeof detail.can_assess === 'boolean') return detail.can_assess;
        return Boolean(me.inspector);
    }, [me, detail]);

    const myEditableLines = useMemo(() => {
        if (!me || !detail || detail.stage !== 'active' || detail.readonly_supervision) return [];
        const isLeaderRole = Boolean(me.is_leader || (me.dept_leader_of || []).length > 0);
        const memberSet = new Set([
            ...(isLeaderRole ? [] : me.member_dept_ids || []),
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
        if (!me || !detail || detail.readonly_supervision) return false;
        if (isInspector) return true;
        const isLeaderRole = Boolean(me.is_leader || (me.dept_leader_of || []).length > 0);
        const memberSet = new Set([
            ...(isLeaderRole ? [] : me.member_dept_ids || []),
            ...(me.dept_head_of || []),
            ...(me.dept_admin_of || []),
        ]);
        return (detail.lines || []).some(
            (ln) => ln.kind === 'resp' && (ln.executor === me.username || memberSet.has(ln.dept_id)),
        );
    }, [me, detail, isInspector]);

    const timelineItems = useMemo(() => buildTaskTimeline(detail), [detail]);

    const leaderProxyActions = useMemo(
        () => (isInspector && Array.isArray(detail?.leader_proxy_actions) ? detail.leader_proxy_actions : []),
        [isInspector, detail?.leader_proxy_actions],
    );

    const eyebrow = detail ? (
        <span>
            <span className="q-mono" data-testid="sup-detail-code">{displayCode(detail)}</span>
            {detail.category_name ? ` · ${detail.category_name}` : ''}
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
            {canAssess ? (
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
            {isInspector ? (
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
                holdBar={
                    detail ? (
                        <HoldBar
                            detail={detail}
                            proxyActions={leaderProxyActions}
                            onOpenProxy={() => setProxyModalOpen(true)}
                        />
                    ) : null
                }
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
                            onRefreshDetailQuiet={refreshDetailQuiet}
                            onAfterAlreadyReloaded={handleAfterAlreadyReloaded}
                            onCloseAfterAction={handleCloseAfterAction}
                            onOpenEdit={() => setEditOpen(true)}
                            onDirtyChange={setDirty}
                            onPreviewAttachment={setPreviewAtt}
                        />

                        <OverviewSection
                            detail={detail}
                            canManageLinks={canManageLinks}
                            onOpenOtherTask={(id) => openTask(id)}
                            onReloadDetail={refreshDetailQuiet}
                        />

                        <BranchesSection
                            detail={detail}
                            isInspector={isInspector}
                            canViewQc={Boolean(detail.can_view_qc)}
                            onReloadDetail={handleActionDone}
                            onPreviewAttachment={setPreviewAtt}
                        />

                        <DirectivesSection
                            detail={detail}
                            createOpen={directiveOpen}
                            onCloseCreate={() => setDirectiveOpen(false)}
                            onReload={handleActionDone}
                        />

                        <ChangesAssessSection
                            detail={detail}
                            myEditableLines={myEditableLines}
                            changeModalOpen={changeOpen}
                            onCloseChangeModal={() => setChangeOpen(false)}
                            assessModalOpen={assessOpen}
                            onCloseAssessModal={() => setAssessOpen(false)}
                            onPreviewAttachment={setPreviewAtt}
                            onReload={handleActionDone}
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
                        await handleActionDone();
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

            {proxyModalOpen && leaderProxyActions.length > 0 ? (
                <Modal
                    open={proxyModalOpen}
                    size="l"
                    title={`流程推进 · ${[...new Set(leaderProxyActions.map((a) => a.target_approver_name || uName(a.target_approver)).filter(Boolean))].join('、') || '当前节点'}`}
                    onClose={() => setProxyModalOpen(false)}
                    testId="sup-leader-proxy-modal"
                >
                    <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
                        {leaderProxyActions.map((act) => {
                            const brLine = (detail?.lines || []).find(
                                (l) => Number(l.dept_id) === Number(act.dept_id),
                            );
                            return (
                                <div key={`proxy-step-${act.step_id}`} className="sup-branch-card">
                                    <div className="q-cell-meta" style={{ marginBottom: 6 }}>
                                        <strong>{act.target_approver_name || uName(act.target_approver)}</strong>
                                        {act.role_label ? <span>{`· ${act.role_label}`}</span> : null}
                                        {act.dept_name ? <span>{`· ${act.dept_name}`}</span> : null}
                                    </div>
                                    {act.score_required ? (
                                        <ScoreForm
                                            action={act}
                                            lines={detail?.lines || []}
                                            onDone={async () => {
                                                setProxyModalOpen(false);
                                                await handleActionDone();
                                            }}
                                        />
                                    ) : (
                                        <ApproveForm
                                            action={act}
                                            branchStandard={brLine?.standard || detail?.accept_criteria || ''}
                                            canViewQc={Boolean(detail?.can_view_qc)}
                                            onPreviewAttachment={setPreviewAtt}
                                            onDone={async () => {
                                                setProxyModalOpen(false);
                                                await handleActionDone();
                                            }}
                                        />
                                    )}
                                </div>
                            );
                        })}
                    </div>
                </Modal>
            ) : null}

            <AttachmentPreviewModal
                attachment={previewAtt}
                onClose={() => setPreviewAtt(null)}
            />
        </>
    );
}
