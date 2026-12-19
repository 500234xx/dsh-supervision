import React, { useState } from 'react';
import { Button, InlineNotice, Tabs, Tag } from '@dsh-web/ui';
import { useSupData } from '../../app/DataProvider.jsx';
import { AssignForm } from './actions/AssignForm.jsx';
import { PlanForm } from './actions/PlanForm.jsx';
import { ReportForm } from './actions/ReportForm.jsx';
import { WithdrawReportCard } from './actions/WithdrawReportCard.jsx';
import { ApproveForm } from './actions/ApproveForm.jsx';
import { ScoreForm } from './actions/ScoreForm.jsx';
import { AckForm } from './actions/AckForm.jsx';

const ACTION_TITLES = {
    assign: '首次承接 · 指派执行人',
    returned_reassign: '错派退回 · 核实改派部门',
    plan: '首次填报 · 完成标准与首次进展',
    report: '填报工作进展',
    withdraw_report: '本期填报正在签批流转中',
    approve_accept: '首次审核 · 核定完成标准与进展',
    approve_report: '审核进展填报',
    approve_completion: '销项归档审批',
    score_completion: '销项评定',
    approve_change: '签批任务变更',
    approve_assess: '签批专项考核',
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

export function MyActionCard({
    detail,
    depts = [],
    personList,
    onDone,
    onRefreshDetailQuiet,
    onAfterAlreadyReloaded,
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
    const finishAfterAck = () => (onAfterAlreadyReloaded ? onAfterAlreadyReloaded() : finishAndClose());

    return (
        <div className="sup-action-card" data-testid="sup-my-action-card">
            {actions.length > 1 ? (
                <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                    <Tabs
                        size="sm"
                        value={String(idx)}
                        onChange={setActiveIdx}
                        items={actions.map((a, i) => ({
                            value: String(i),
                            label: `${a.is_proxy ? '代办 · ' : ''}${ACTION_TITLES[a.kind] || '待处理'}${a.dept_name ? ` · ${a.dept_name}` : ''}`,
                        }))}
                    />
                    {(cur.is_first_report || cur.is_proxy || cur.dept_name || cur.branch_kind) ? (
                        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8, flexWrap: 'wrap' }}>
                            <div>
                                {cur.is_first_report ? (
                                    <span className="sup-first-badge" data-testid="sup-action-first-badge">
                                        {cur.kind === 'approve_accept' ? '首次 · 请重点核定完成标准' : '首次'}
                                    </span>
                                ) : null}
                            </div>
                            <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                                {cur.is_proxy ? <Tag>部门代办</Tag> : null}
                                {cur.dept_name ? <Tag>{cur.dept_name}</Tag> : null}
                                {cur.branch_kind === 'resp' ? <Tag>主办</Tag> : cur.branch_kind === 'coop' ? <Tag>配合</Tag> : null}
                            </div>
                        </div>
                    ) : null}
                </div>
            ) : (
                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8, flexWrap: 'wrap' }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                        <span style={{ fontWeight: 600, fontSize: 'var(--q-fs-title-sm)', color: 'var(--q-brand-text)' }}>
                            {`${cur.is_proxy ? '代办 · ' : ''}${ACTION_TITLES[cur.kind] || '待您处理'}`}
                        </span>
                        {cur.is_first_report ? (
                            <span className="sup-first-badge" data-testid="sup-action-first-badge">
                                {cur.kind === 'approve_accept' ? '首次 · 请重点核定完成标准' : '首次'}
                            </span>
                        ) : null}
                    </div>
                    <div style={{ display: 'flex', gap: 6 }}>
                        {cur.is_proxy ? <Tag>部门代办</Tag> : null}
                        {cur.dept_name ? <Tag>{cur.dept_name}</Tag> : null}
                        {cur.branch_kind === 'resp' ? <Tag>主办</Tag> : cur.branch_kind === 'coop' ? <Tag>配合</Tag> : null}
                    </div>
                </div>
            )}

            {cur.bounced_comment ? (
                <InlineNotice
                    tone="warn"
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
                    title="月报进展已提示办结，请同步更新台账状态"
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

            {cur.kind === 'plan' ? (
                <PlanForm
                    key={`plan-${cur.dept_id}`}
                    taskId={detail.id}
                    action={cur}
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
                    linkedReferences={detail.linked_references || []}
                    priorReport={
                        (detail.resp_lines || [])
                            .find((l) => Number(l.dept_id) === Number(cur.dept_id))?.prior || null
                    }
                    onDone={finishAndClose}
                    onReloadDetail={onRefreshDetailQuiet || onDone}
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

            {cur.kind === 'score_completion' ? (
                <ScoreForm
                    key={`score-${cur.step_id}`}
                    action={cur}
                    lines={detail.lines || []}
                    onDone={finishAndClose}
                />
            ) : null}

            {cur.kind === 'ack_directive' ? (
                <AckForm key={`ack-${cur.directive_id}`} action={cur} onDone={finishAfterAck} />
            ) : null}

            {cur.kind === 'ack_return_notice' ? (
                <ReturnNoticeAckForm key={`notice-${cur.notice_id}`} action={cur} onDone={finishAfterAck} />
            ) : null}
        </div>
    );
}
