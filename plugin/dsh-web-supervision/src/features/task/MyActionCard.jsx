import React, { useState } from 'react';
import { Button, CollapseBox, Field, InlineNotice, Switch, Tabs, Tag, Textarea, useToast } from '@dsh-web/ui';
import { supApi } from '../../app/api.js';
import { useSupData } from '../../app/DataProvider.jsx';
import { AssignForm } from './actions/AssignForm.jsx';
import { PlanForm } from './actions/PlanForm.jsx';
import { ReportForm } from './actions/ReportForm.jsx';
import { WithdrawReportCard } from './actions/WithdrawReportCard.jsx';
import { ApproveForm } from './actions/ApproveForm.jsx';
import { ScoreForm } from './actions/ScoreForm.jsx';
import { AckForm } from './actions/AckForm.jsx';

const ACTION_TITLES = {
    assign: '指派本部门人员',
    coop_ack: '配合事项知晓确认',
    returned_reassign: '错派退回 · 核实改派部门',
    plan: '确认完成标准',
    report: '填报工作进展',
    withdraw_report: '本期填报正在签批流转中',
    approve_accept: '审核完成标准',
    approve_report: '审核进展填报',
    approve_completion: '牵头领导完结把关呈报',
    score_completion: '销项四档评定',
    approve_change: '签批任务变更',
    approve_assess: '签批任务考核',
    review_leader_report: '审阅牵头领导阶段汇报',
    ack_directive: '签收领导最新要求',
    ack_return_notice: '退回知晓',
};

function parseMreportSyncHint(raw) {
    if (!raw) return null;
    if (typeof raw === 'object') return raw;
    if (typeof raw === 'string') {
        try {
            const parsed = JSON.parse(raw);
            return parsed && typeof parsed === 'object' ? parsed : null;
        } catch {
            return null;
        }
    }
    return null;
}

function ReturnNoticeAckForm({ action, onDone }) {
    const { ackingNoticeId, ackNotice } = useSupData();
    const busy = ackingNoticeId === action.notice_id;

    return (
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 16, flexWrap: 'wrap' }}>
            <span className="q-subtle">
                {`${action.ref_stage_label || '任务退回'}（${action.notice_actor_name || ''}退回），请及时关注整改并确认知晓。`}
            </span>
            <Button
                variant="primary"
                icon="check"
                busy={busy}
                onClick={() => ackNotice(action.notice_id, { onAfter: onDone })}
                data-testid={`sup-return-notice-ack-${action.notice_id}`}
            >
                已知晓
            </Button>
        </div>
    );
}

function CoopAckForm({ taskId, action, onDone }) {
    const toast = useToast();
    const [busy, setBusy] = useState(false);

    const handleAck = async () => {
        setBusy(true);
        try {
            await supApi(`/tasks/${taskId}/branches/${action.dept_id}/coop-ack`, {
                method: 'POST',
                body: {},
            });
            toast?.('已确认知晓，配合任务已归入工作台账（只读）');
            await onDone();
        } catch (err) {
            toast?.(err.message || '确认知晓失败', 'danger');
        } finally {
            setBusy(false);
        }
    };

    return (
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 16, flexWrap: 'wrap' }}>
            <span className="q-subtle">
                您在本任务中担任配合部门执行人，点击「已知晓」后将自动移入个人工作台账（只读查阅），不阻塞主办部门推进。
            </span>
            <Button
                variant="primary"
                icon="check"
                busy={busy}
                onClick={handleAck}
                data-testid="sup-coop-ack-btn"
            >
                已知晓
            </Button>
        </div>
    );
}

function LeaderReportReviewForm({ action, onDone, onPreviewAttachment }) {
    const toast = useToast();
    const [reply, setReply] = useState('');
    const [syncDir, setSyncDir] = useState(false);
    const [busy, setBusy] = useState(false);

    const submit = async () => {
        setBusy(true);
        try {
            await supApi(`/leader-reports/${action.leader_report_id}/review`, {
                method: 'POST',
                body: {
                    reply_comment: reply.trim(),
                    sync_directive: Boolean(syncDir && reply.trim()),
                },
            });
            toast?.(syncDir && reply.trim() ? '已审阅批复并同步下发为最新工作要求' : '已审阅牵头领导阶段汇报');
            await onDone();
        } catch (err) {
            toast?.(err.message || '审阅提交失败', 'danger');
        } finally {
            setBusy(false);
        }
    };

    return (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
            <div style={{ background: 'var(--q-bg)', padding: '10px 12px', borderRadius: 'var(--q-r-md)' }}>
                <div className="q-cell-meta" style={{ marginBottom: 4 }}>
                    <strong>{`汇报牵头领导：${action.leader_report_author_name || action.leader_report_author || ''}`}</strong>
                </div>
                <div className="q-prose">{action.leader_report_summary || action.prefill_note}</div>
            </div>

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

            <Field label="审阅批复意见（可选）">
                <Textarea
                    rows={2}
                    value={reply}
                    onChange={(e) => setReply(e.target.value)}
                    placeholder="可填写审阅批示或协调意见，留空默认记录「已审阅知悉」…"
                    data-testid="sup-lr-review-comment"
                />
            </Field>

            <CollapseBox open={Boolean(reply.trim())}>
                <div
                    className="sup-switch-label"
                    onClick={() => setSyncDir((prev) => !prev)}
                >
                    <Switch
                        checked={syncDir}
                        onChange={setSyncDir}
                        label="将批复意见同步转为最新工作要求下发全链路"
                        testId="sup-lr-sync-directive"
                    />
                    <span>将批复意见同步转为最新工作要求下发至牵头领导、部门负责人、具体执行人与督办专责</span>
                </div>
            </CollapseBox>

            <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
                <Button
                    variant="primary"
                    icon="check"
                    busy={busy}
                    onClick={submit}
                    data-testid="sup-lr-review-submit"
                >
                    确认审阅批复
                </Button>
            </div>
        </div>
    );
}

export function MyActionCard({
    detail,
    depts = [],
    personList,
    onDone,
    onCloseAfterAction,
    onOpenEdit,
    onDirtyChange,
    onPreviewAttachment,
}) {
    const actions = detail?.my_actions || [];
    const [activeIdx, setActiveIdx] = useState('0');

    if (actions.length === 0) return null;

    const idx = Math.min(Number(activeIdx) || 0, actions.length - 1);
    const cur = actions[idx];
    const catFields = detail.category_config?.fields || {};
    const activeBranch = (detail.lines || []).find((l) => Number(l.dept_id) === Number(cur.dept_id)) || null;
    const activeSyncHint = parseMreportSyncHint(activeBranch?.mreport_sync_hint || cur.mreport_sync_hint);
    const finishAndClose = () => (onCloseAfterAction ? onCloseAfterAction(cur.dept_id) : onDone());

    return (
        <div className="sup-action-card" data-testid="sup-my-action-card">
            {actions.length > 1 ? (
                <Tabs
                    size="sm"
                    value={String(idx)}
                    onChange={setActiveIdx}
                    items={actions.map((a, i) => ({
                        value: String(i),
                        label: `${a.is_proxy ? '代办 · ' : ''}${ACTION_TITLES[a.kind] || '待处理'}${a.dept_name ? ` · ${a.dept_name}` : ''}`,
                    }))}
                />
            ) : (
                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
                    <span style={{ fontWeight: 600, fontSize: 'var(--q-fs-title-sm)', color: 'var(--q-brand-text)' }}>
                        {`${cur.is_proxy ? '代办 · ' : ''}${ACTION_TITLES[cur.kind] || '待您处理'}`}
                    </span>
                    <div style={{ display: 'flex', gap: 6 }}>
                        {cur.is_proxy ? <Tag>部门代办</Tag> : null}
                        {cur.dept_name ? <Tag>{cur.dept_name}</Tag> : null}
                        {cur.branch_kind === 'resp' ? <Tag>主办</Tag> : cur.branch_kind === 'coop' ? <Tag>配合</Tag> : null}
                    </div>
                </div>
            )}

            {cur.bounced_comment ? (
                <InlineNotice
                    tone="danger"
                    title={
                        cur.kind === 'returned_reassign'
                            ? '部门退回原因'
                            : cur.kind === 'ack_return_notice'
                              ? '退回意见'
                              : '退回修改意见'
                    }
                >
                    {cur.bounced_by_name ? `${cur.bounced_by_name}：` : ''}
                    {cur.bounced_comment}
                </InlineNotice>
            ) : null}

            {activeSyncHint?.suggest_done ? (
                <InlineNotice
                    tone="warn"
                    title="周月报进展已提示办结，请同步更新台账状态"
                    testId="sup-mreport-sync-hint"
                >
                    {activeSyncHint.period_label ? `在「${activeSyncHint.period_label}」统稿回写中，` : ''}
                    {`本支线进展已提示办结${activeSyncHint.note ? `（${activeSyncHint.note}）` : ''}，但台账仍处于在办状态，请核实后提报 100% / 已完成进入销项签批。`}
                </InlineNotice>
            ) : null}

            {cur.kind === 'returned_reassign' ? (
                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12, flexWrap: 'wrap' }}>
                    <span className="q-subtle">
                        原派部门已将该支线退回，请核实职责归口后改派正确的主办或配合部门。
                    </span>
                    {onOpenEdit ? (
                        <Button
                            variant="primary"
                            icon="pencil"
                            onClick={onOpenEdit}
                            data-testid="sup-returned-reassign-btn"
                        >
                            打开维护面板改派部门
                        </Button>
                    ) : null}
                </div>
            ) : null}

            {cur.kind === 'assign' ? (
                <AssignForm
                    key={`assign-${cur.dept_id}`}
                    taskId={detail.id}
                    action={cur}
                    depts={depts}
                    catFields={catFields}
                    personList={personList}
                    onDone={finishAndClose}
                    onCloseAfterAction={finishAndClose}
                />
            ) : null}

            {cur.kind === 'coop_ack' ? (
                <CoopAckForm
                    key={`coop-ack-${cur.dept_id}`}
                    taskId={detail.id}
                    action={cur}
                    onDone={finishAndClose}
                />
            ) : null}

            {cur.kind === 'plan' ? (
                <PlanForm
                    key={`plan-${cur.dept_id}`}
                    taskId={detail.id}
                    action={cur}
                    branchLine={activeBranch}
                    catFields={catFields}
                    initialLinks={detail.links || []}
                    onDone={onDone}
                    onSubmitted={finishAndClose}
                    onDirtyChange={onDirtyChange}
                />
            ) : null}

            {cur.kind === 'report' ? (
                <ReportForm
                    key={`report-${cur.dept_id}-${cur.report_id || 'instant'}`}
                    taskId={detail.id}
                    action={cur}
                    branchLine={activeBranch}
                    catFields={catFields}
                    linkedTasks={detail.links || []}
                    priorReport={
                        (detail.resp_lines || [])
                            .concat(detail.coop_lines || [])
                            .find((l) => Number(l.dept_id) === Number(cur.dept_id))?.prior || null
                    }
                    onDone={finishAndClose}
                    onDirtyChange={onDirtyChange}
                />
            ) : null}

            {cur.kind === 'withdraw_report' ? (
                <WithdrawReportCard
                    key={`withdraw-${cur.report_id}`}
                    action={cur}
                    onDone={onDone}
                />
            ) : null}

            {(cur.kind === 'approve_accept' ||
                cur.kind === 'approve_report' ||
                cur.kind === 'approve_completion' ||
                cur.kind === 'approve_change' ||
                cur.kind === 'approve_assess') ? (
                <ApproveForm
                    key={`approve-${cur.step_id}`}
                    action={cur}
                    branchStandard={
                        (detail.lines || []).find((l) => Number(l.dept_id) === Number(cur.dept_id))?.standard || ''
                    }
                    canViewQc={Boolean(detail.can_view_qc)}
                    onDone={finishAndClose}
                    onPreviewAttachment={onPreviewAttachment}
                />
            ) : null}

            {cur.kind === 'review_leader_report' ? (
                <LeaderReportReviewForm
                    key={`lr-review-${cur.leader_report_id}`}
                    action={cur}
                    onDone={finishAndClose}
                    onPreviewAttachment={onPreviewAttachment}
                />
            ) : null}

            {cur.kind === 'score_completion' ? (
                <ScoreForm
                    key={`score-${cur.step_id}`}
                    action={cur}
                    lines={detail.lines || []}
                    onDone={finishAndClose}
                />
            ) : null}

            {cur.kind === 'ack_directive' ? (
                <AckForm key={`ack-${cur.directive_id}`} action={cur} onDone={finishAndClose} />
            ) : null}

            {cur.kind === 'ack_return_notice' ? (
                <ReturnNoticeAckForm key={`notice-${cur.notice_id}`} action={cur} onDone={finishAndClose} />
            ) : null}
        </div>
    );
}
