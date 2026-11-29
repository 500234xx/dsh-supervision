import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { Button, Drawer, DropdownMenu, EmptyState, TableSkeleton, Timeline } from '@dsh-web/ui';
import { useSupData } from '../../app/DataProvider.jsx';
import { supApi } from '../../app/api.js';
import { STAGE_LABELS } from '../../lib/status.js';
import { buildTaskTimeline } from '../../lib/helpers.js';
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

export function TaskDrawer({ taskId, onClose }) {
    const { me, cats, depts, dictItems, personList, reload, openTask } = useSupData();
    const [detail, setDetail] = useState(null);
    const [loading, setLoading] = useState(true);
    const [err, setErr] = useState(null);
    const [dirty, setDirty] = useState(false);

    const [editOpen, setEditOpen] = useState(false);
    const [deleteOpen, setDeleteOpen] = useState(false);
    const [directiveOpen, setDirectiveOpen] = useState(false);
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

    const isInspector = Boolean(me?.inspector);
    const isAdmin = Boolean(me?.sup_admin || me?.platform_admin);

    const canDirect = useMemo(() => {
        if (!me || !detail) return false;
        if (me.principal || me.inspector) return true;
        if ((me.dept_leader_of || []).length > 0) return true;
        if ((detail.issue_leaders || []).includes(me.username)) return true;
        return (detail.lead_leaders || []).includes(me.username);
    }, [me, detail]);

    const myEditableLines = useMemo(() => {
        if (!me || !detail || detail.stage !== 'active') return [];
        const memberSet = new Set([...(me.member_dept_ids || []), ...(me.dept_head_of || []), ...(me.dept_admin_of || [])]);
        return (detail.lines || []).filter(
            (ln) => ln.line_status === 'active' && (ln.executor === me.username || memberSet.has(ln.dept_id)),
        );
    }, [me, detail]);

    const canManageLinks = useMemo(() => {
        if (!me || !detail) return false;
        if (isInspector || isAdmin) return true;
        const memberSet = new Set([...(me.member_dept_ids || []), ...(me.dept_head_of || []), ...(me.dept_admin_of || [])]);
        return (detail.lines || []).some((ln) => ln.executor === me.username || memberSet.has(ln.dept_id));
    }, [me, detail, isInspector, isAdmin]);

    const moreMenuItems = useMemo(() => {
        if (!detail) return [];
        const items = [];
        if (canDirect) {
            items.push({
                key: 'directive',
                icon: 'message',
                label: '下达最新要求',
                onClick: () => setDirectiveOpen(true),
            });
        }
        if (myEditableLines.length > 0) {
            items.push({
                key: 'change',
                icon: 'clock',
                label: '申请任务变更',
                onClick: () => setChangeOpen(true),
            });
        }
        if (isInspector) {
            items.push({
                key: 'assess',
                icon: 'shield',
                label: '发起任务考核',
                onClick: () => setAssessOpen(true),
            });
        }
        if (isInspector || isAdmin) {
            if (items.length > 0) items.push({ divider: true });
            items.push({
                key: 'delete',
                icon: 'trash',
                tone: 'danger',
                label: '删除任务',
                onClick: () => setDeleteOpen(true),
            });
        }
        return items;
    }, [detail, canDirect, myEditableLines.length, isInspector, isAdmin]);

    const timelineItems = useMemo(() => buildTaskTimeline(detail), [detail]);

    const eyebrow = detail ? (
        <span>
            <span className="q-mono" data-testid="sup-detail-code">{detail.code}</span>
            {detail.category_name ? ` · ${detail.category_name}` : ''}
            {detail.stage ? ` · ${STAGE_LABELS[detail.stage] || detail.stage}` : ''}
        </span>
    ) : '加载中…';

    const tools = detail ? (
        <>
            {(isInspector || isAdmin) ? (
                <Button
                    size="sm"
                    variant="secondary"
                    icon="pencil"
                    onClick={() => setEditOpen(true)}
                    data-testid="sup-detail-edit-btn"
                >
                    维护任务
                </Button>
            ) : null}
            {moreMenuItems.length > 0 ? (
                <DropdownMenu items={moreMenuItems} testId="sup-detail-more" />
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
                    <div style={{ display: 'flex', flexDirection: 'column', gap: 22 }}>
                        <MyActionCard
                            detail={detail}
                            personList={personList}
                            onDone={handleActionDone}
                            onDirtyChange={setDirty}
                            onPreviewAttachment={setPreviewAtt}
                        />

                        <OverviewSection
                            detail={detail}
                            canManageLinks={canManageLinks}
                            onOpenOtherTask={(id) => openTask(id)}
                            onReloadDetail={handleActionDone}
                        />

                        <BranchesSection
                            detail={detail}
                            isInspector={isInspector}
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

                        <Timeline items={timelineItems} title="流转记录" defaultCount={3} testId="sup-detail-timeline" />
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

            <AttachmentPreviewModal
                attachment={previewAtt}
                onClose={() => setPreviewAtt(null)}
            />
        </>
    );
}
