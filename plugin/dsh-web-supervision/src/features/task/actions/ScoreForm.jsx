// 四档销项打分表单（保留等第预填便利，显著标注「未完成」局部退回单支线指引）
import React, { useMemo, useState } from 'react';
import { Button, Field, InlineNotice, Segmented, StatusDot, Tag, Textarea, useConfirm, useToast } from '@dsh-web/ui';
import { supApi } from '../../../app/api.js';
import { SCORE_TIERS } from '../../../lib/status.js';

export function ScoreForm({ action, lines = [], onDone }) {
    const toast = useToast();
    const confirm = useConfirm();
    const scoreRequired = Boolean(action.score_required);

    const initialScores = useMemo(() => {
        const init = {};
        for (const ln of lines) {
            if (!ln.score_locked) {
                init[String(ln.dept_id)] = '优秀';
            }
        }
        return init;
    }, [lines]);

    const [branchScores, setBranchScores] = useState(initialScores);
    const [comment, setComment] = useState('');
    const [busy, setBusy] = useState('');

    const hasIncomplete = scoreRequired && Object.values(branchScores).some((v) => v === '未完成');

    const handleSubmit = async (decision) => {
        if ((decision === 'reject' || hasIncomplete) && !comment.trim()) {
            toast?.('评定含「未完成」或退回时必须填写具体整改要求', 'danger');
            return;
        }
        if (decision === 'approve' && scoreRequired && confirm) {
            const summaryLines = lines
                .map((l) => {
                    const sc = l.score_locked ? `${l.score}（前轮已锁）` : branchScores[String(l.dept_id)] || '优秀';
                    return `· [${l.kind === 'resp' ? '主办' : '配合'}] ${l.dept_name}：${sc}`;
                })
                .join('\n');
            const ok = await confirm({
                title: hasIncomplete ? '确认评定并退回未完成支线整改？' : '确认四档销项评定结果并归档？',
                body: `${summaryLines}\n\n${hasIncomplete ? '未完成支线将单独退回继续整改，已达标支线评分自动锁定。' : '全部支线均已达标，确认后本督办事项正式归档结项。'}`,
                confirmText: hasIncomplete ? '确认并局部退回' : '确认归档',
                cancelText: '返回核对',
            });
            if (!ok) return;
        }
        setBusy(decision);
        try {
            let payload;
            if (decision === 'approve') {
                if (!scoreRequired) {
                    payload = {
                        action: 'approve',
                        comment: comment.trim(),
                    };
                } else {
                    const allRespScores = lines
                        .filter((l) => l.kind === 'resp')
                        .map((l) => (l.score_locked ? l.score : branchScores[String(l.dept_id)]))
                        .filter(Boolean);
                    const mainScore = hasIncomplete
                        ? '未完成'
                        : allRespScores[0] || Object.values(branchScores)[0] || '优秀';
                    payload = {
                        action: 'approve',
                        score: mainScore,
                        branch_scores: branchScores,
                        comment: comment.trim(),
                    };
                }
            } else {
                payload = {
                    action: 'reject',
                    comment: comment.trim(),
                };
            }
            if (action.proxy_as_leader) {
                payload.proxy_as_leader = true;
            }
            const res = await supApi(`/steps/${action.step_id}`, {
                method: 'POST',
                body: payload,
            });
            const msg =
                decision === 'reject'
                    ? '已退回重报'
                    : res?.next === 'step'
                      ? '已提交评定意见，等待其他会签领导确认'
                      : res?.bounced || hasIncomplete
                        ? '已单独退回未达标部门继续整改'
                        : '已完成销项评定并归档';
            toast?.(msg);
            await onDone();
        } catch (err) {
            toast?.(err.message || '评定提交失败', 'danger');
        } finally {
            setBusy('');
        }
    };

    const respLines = useMemo(() => lines.filter((l) => l.kind === 'resp'), [lines]);
    const coopLines = useMemo(() => lines.filter((l) => l.kind !== 'resp'), [lines]);

    const renderScoreRow = (ln) => (
        <div
            key={ln.dept_id}
            style={{
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'space-between',
                gap: 12,
                padding: '8px 12px',
                background: 'var(--q-bg)',
                borderRadius: 'var(--q-r-md)',
                flexWrap: 'wrap',
            }}
        >
            <div style={{ display: 'flex', flexDirection: 'column', gap: 2, minWidth: 0, flex: '1 1 200px' }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                    <Tag>{ln.kind === 'resp' ? '主办' : '配合'}</Tag>
                    <span style={{ fontWeight: 500 }}>{ln.dept_name}</span>
                    {ln.deadline ? <span className="q-subtle">时限 {ln.deadline}</span> : null}
                </div>
                {ln.progress_note ? (
                    <div className="q-subtle" style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                        {ln.progress_note}
                    </div>
                ) : null}
            </div>
            {ln.score_locked ? (
                <StatusDot tone="done" label={`前轮已锁定 · ${ln.score}`} />
            ) : (
                <Segmented
                    items={SCORE_TIERS.map((s) => ({ value: s, label: s }))}
                    value={branchScores[String(ln.dept_id)] || '优秀'}
                    onChange={(v) =>
                        setBranchScores((prev) => ({ ...prev, [String(ln.dept_id)]: v }))
                    }
                    testId={`sup-score-${ln.dept_id}`}
                />
            )}
        </div>
    );

    const endorsements = action.leader_endorsements || [];

    return (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
            {endorsements.length > 0 ? (
                <InlineNotice tone="default" title="前序 / 同层领导把关意见" testId="sup-score-endorsements">
                    {endorsements.map((ed, i) => (
                        <div key={`${ed.approver}-${i}`}>
                            <strong>{ed.approver_name}</strong>：{ed.comment}
                        </div>
                    ))}
                </InlineNotice>
            ) : null}

            {scoreRequired ? (
                <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
                    <InlineNotice tone="default" title="局部退回补充整改指引" testId="sup-score-bounce-guide">
                        如需退回某部门补充整改，将该部门评为「未完成」并填写整改意见即可单独退回该支线，不影响其他达标部门。
                    </InlineNotice>
                    {respLines.length > 0 ? (
                        <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                            {coopLines.length > 0 ? <div className="q-subtle" style={{ fontWeight: 600 }}>责任部门（主办）</div> : null}
                            {respLines.map(renderScoreRow)}
                        </div>
                    ) : null}
                    {coopLines.length > 0 ? (
                        <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                            <div className="q-subtle" style={{ fontWeight: 600 }}>配合部门（协办）</div>
                            {coopLines.map(renderScoreRow)}
                        </div>
                    ) : null}
                </div>
            ) : null}

            <Field label={hasIncomplete ? '局部退回整改意见（必填）' : '销项评语（可选）'} required={hasIncomplete}>
                <Textarea
                    rows={2}
                    value={comment}
                    onChange={(e) => setComment(e.target.value)}
                    placeholder="请填写评定说明或针对未完成部门的具体整改要求…"
                    data-testid="sup-score-comment"
                />
            </Field>

            <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8 }}>
                {!scoreRequired ? (
                    <Button
                        variant="danger"
                        busy={busy === 'reject'}
                        disabled={Boolean(busy)}
                        onClick={() => handleSubmit('reject')}
                    >
                        退回修改
                    </Button>
                ) : null}
                <Button
                    variant="primary"
                    icon="check"
                    busy={busy === 'approve'}
                    disabled={Boolean(busy)}
                    onClick={() => handleSubmit('approve')}
                    data-testid="sup-score-submit"
                >
                    {scoreRequired ? (hasIncomplete ? '确认评定并局部退回' : '确认评定并归档') : '签批通过'}
                </Button>
            </div>
        </div>
    );
}
