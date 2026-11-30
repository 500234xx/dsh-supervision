import React, { useState } from 'react';
import { InlineNotice, Tabs, Tag } from '@dsh-web/ui';
import { AssignForm } from './actions/AssignForm.jsx';
import { PlanForm } from './actions/PlanForm.jsx';
import { ReportForm } from './actions/ReportForm.jsx';
import { WithdrawReportCard } from './actions/WithdrawReportCard.jsx';
import { ApproveForm } from './actions/ApproveForm.jsx';
import { ScoreForm } from './actions/ScoreForm.jsx';
import { AckForm } from './actions/AckForm.jsx';

const ACTION_TITLES = {
    assign: '指派本部门执行人',
    plan: '拟定承接方案',
    report: '填报工作进展',
    withdraw_report: '本期填报正在签批流转中',
    approve_accept: '签批承接方案',
    approve_report: '审核进展填报',
    score_completion: '销项四档评定',
    approve_change: '签批任务变更',
    approve_assess: '签批任务考核',
    ack_directive: '签收领导最新要求',
};

export function MyActionCard({ detail, personList, onDone, onDirtyChange, onPreviewAttachment }) {
    const actions = detail?.my_actions || [];
    const [activeIdx, setActiveIdx] = useState('0');

    if (actions.length === 0) return null;

    const idx = Math.min(Number(activeIdx) || 0, actions.length - 1);
    const cur = actions[idx];
    const catFields = detail.category_config?.fields || {};

    return (
        <div className="sup-action-card" data-testid="sup-my-action-card">
            {actions.length > 1 ? (
                <Tabs
                    size="sm"
                    value={String(idx)}
                    onChange={setActiveIdx}
                    items={actions.map((a, i) => ({
                        value: String(i),
                        label: `${ACTION_TITLES[a.kind] || '待处理'}${a.dept_name ? ` · ${a.dept_name}` : ''}`,
                    }))}
                />
            ) : (
                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
                    <span style={{ fontWeight: 600, fontSize: 'var(--q-fs-title-sm)', color: 'var(--q-brand-text)' }}>
                        {ACTION_TITLES[cur.kind] || '待您处理'}
                    </span>
                    <div style={{ display: 'flex', gap: 6 }}>
                        {cur.dept_name ? <Tag>{cur.dept_name}</Tag> : null}
                        {cur.branch_kind === 'resp' ? <Tag>主办</Tag> : cur.branch_kind === 'coop' ? <Tag>配合</Tag> : null}
                    </div>
                </div>
            )}

            {cur.bounced_comment ? (
                <InlineNotice tone="danger" title="退回修改意见">
                    {cur.bounced_by_name ? `${cur.bounced_by_name}：` : ''}
                    {cur.bounced_comment}
                </InlineNotice>
            ) : null}

            {cur.kind === 'assign' ? (
                <AssignForm
                    key={`assign-${cur.dept_id}`}
                    taskId={detail.id}
                    action={cur}
                    catFields={catFields}
                    personList={personList}
                    onDone={onDone}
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
                    onDirtyChange={onDirtyChange}
                />
            ) : null}

            {cur.kind === 'report' ? (
                <ReportForm
                    key={`report-${cur.dept_id}-${cur.report_id || 'instant'}`}
                    taskId={detail.id}
                    action={cur}
                    catFields={catFields}
                    linkedTasks={detail.links || []}
                    priorReport={
                        (detail.resp_lines || [])
                            .concat(detail.coop_lines || [])
                            .find((l) => Number(l.dept_id) === Number(cur.dept_id))?.prior || null
                    }
                    onDone={onDone}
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
                cur.kind === 'approve_change' ||
                cur.kind === 'approve_assess') ? (
                <ApproveForm
                    key={`approve-${cur.step_id}`}
                    action={cur}
                    onDone={onDone}
                    onPreviewAttachment={onPreviewAttachment}
                />
            ) : null}

            {cur.kind === 'score_completion' ? (
                <ScoreForm
                    key={`score-${cur.step_id}`}
                    action={cur}
                    lines={detail.lines || []}
                    onDone={onDone}
                />
            ) : null}

            {cur.kind === 'ack_directive' ? (
                <AckForm key={`ack-${cur.directive_id}`} action={cur} onDone={onDone} />
            ) : null}
        </div>
    );
}
