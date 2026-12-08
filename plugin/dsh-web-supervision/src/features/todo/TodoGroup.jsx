import React from 'react';
import { Button, CountBadge, StatusDot, Tag } from '@dsh-web/ui';
import { ROLE_LABELS } from '../../lib/status.js';
import { displayCode, uName } from '../../lib/helpers.js';

function describeTodoMeta(item) {
    const parts = [];
    const shown = displayCode(item);
    if (shown) parts.push({ mono: true, text: shown });
    if (item.dept_name) parts.push({ text: item.dept_name });
    if (item.branch_kind === 'resp') parts.push({ tag: '主办' });
    else if (item.branch_kind === 'coop') parts.push({ tag: '配合' });

    if (item.kind === 'branch_assign') {
        parts.push({ text: item.branch_kind === 'coop' ? '指派配合人员' : '承接指派执行人' });
    } else if (item.kind === 'coop_ack') {
        parts.push({ text: '配合事项待知晓' });
    } else if (item.kind === 'branch_plan') {
        if (item.is_returned) {
            parts.push({ tone: 'danger', text: '标准退回重提' });
        } else {
            parts.push({ text: item.deadline ? `确认完成标准 · 时限 ${item.deadline}` : '确认完成标准' });
        }
    } else if (item.kind === 'branch_returned') {
        parts.push({
            tone: 'danger',
            text: item.bounced_by ? `${uName(item.bounced_by)}退回重派` : '错派退回重派',
        });
    } else if (item.kind === 'return_notice') {
        parts.push({
            tone: 'danger',
            text: `${item.ref_stage_label || '任务退回'} · ${item.actor_name || uName(item.actor)}`,
        });
    } else if (item.kind === 'report_fill') {
        if (item.is_returned) {
            parts.push({ tone: 'danger', text: '退回整改重提' });
        } else if (item.periods_count > 1) {
            parts.push({
                tone: item.late ? 'danger' : 'warn',
                text: item.late_count > 0 ? `累计待报 ${item.periods_count} 期（逾期 ${item.late_count} 期）` : `累计待报 ${item.periods_count} 期`,
            });
        } else if (item.late) {
            parts.push({ tone: 'danger', text: `逾期未报 · 截止 ${item.period_end}` });
        } else if (item.period_end) {
            parts.push({ text: `本周期至 ${item.period_end}` });
        }
    } else if (item.kind === 'mr_urge') {
        parts.push({ tone: 'warn', text: `${item.month || item.period || ''} 期部门汇报催办`.trim() });
    } else if (item.kind === 'mreport_signoff') {
        parts.push({
            tone: 'warn',
            text: `${item.period || item.month || ''} 期部门汇报待主任签发`.trim(),
        });
    } else if (item.kind === 'mreport_input') {
        const cnt = Array.isArray(item.task_updates) ? item.task_updates.length : 0;
        parts.push({
            tone: 'active',
            text:
                cnt > 0
                    ? `${item.period || item.month || ''} 期周月报素材征集 · ${cnt} 项关联工作`.trim()
                    : `${item.period || item.month || ''} 期周月报素材征集`.trim(),
        });
    } else if (item.kind === 'directive') {
        parts.push({ text: `${uName(item.author)}下达最新要求` });
    } else if (item.role) {
        parts.push({ text: `${ROLE_LABELS[item.role] || ''}待签批` });
    }
    return parts;
}

function actionLabelFor(item) {
    if (item.kind === 'completion_approve' && item.score_required) return '评定';
    if (item.kind && item.kind.endsWith('_approve')) return '签批';
    if (item.kind === 'branch_assign') return '指派';
    if (item.kind === 'coop_ack') return '已知晓';
    if (item.kind === 'branch_plan') return item.is_returned ? '修改重提' : '确认标准';
    if (item.kind === 'branch_returned') return '改派';
    if (item.kind === 'return_notice') return '知晓';
    if (item.kind === 'report_fill') return item.is_returned ? '整改重提' : '填报';
    if (item.kind === 'mr_urge') return '去编写';
    if (item.kind === 'mreport_signoff') return '去审签';
    if (item.kind === 'mreport_input') return '填报素材';
    if (item.kind === 'directive') return '知晓';
    return '处理';
}

export function TodoGroup({
    title,
    items,
    onItemClick,
    onQuickAck,
    ackingId,
    onQuickCoopAck,
    ackingCoopKey,
    onQuickNoticeAck,
    ackingNoticeId,
}) {
    if (!items || items.length === 0) return null;

    return (
        <section style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
            <div className="q-section-head">
                <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                    <span className="q-section-title">{title}</span>
                    <CountBadge count={items.length} />
                </div>
            </div>
            <div className="sup-todo-list">
                {items.map((item, idx) => {
                    const meta = describeTodoMeta(item);
                    const key = `${item.kind}-${item.notice_id || item.task_id || item.mreport_id || 'mr'}-${item.step_id || item.report_id || item.directive_id || item.input_id || item.dept_id || idx}`;
                    const mainTitle =
                        item.kind === 'mr_urge'
                            ? `${item.dept_name || ''} ${item.month || ''} 工作汇报待提交`
                            : item.kind === 'mreport_signoff'
                              ? item.title || `${item.dept_name || ''} ${item.period || item.month || ''} 汇报待您审签上报`
                              : item.kind === 'mreport_input'
                                ? item.title || `${item.dept_name || ''} 征集本期周月报进展与下期计划素材`
                                : item.title;

                    return (
                        <div
                            key={key}
                            className="sup-todo-row sup-stagger-item"
                            style={{ '--sup-i': idx }}
                            role="button"
                            tabIndex={0}
                            data-testid={`sup-todo-row-${item.task_id || item.mreport_id || item.input_id || item.notice_id || idx}`}
                            onClick={() => onItemClick(item)}
                            onKeyDown={(e) => {
                                if (e.key === 'Enter') onItemClick(item);
                            }}
                        >
                            <div style={{ minWidth: 0, flex: 1 }}>
                                <div className="q-cell-title">{mainTitle}</div>
                                <div className="q-cell-meta" style={{ marginTop: 4 }}>
                                    {meta.map((m, mi) => (
                                        <span key={mi} className="sup-meta-seg">
                                            {m.tag ? (
                                                <Tag>{m.tag}</Tag>
                                            ) : m.tone ? (
                                                <StatusDot tone={m.tone} label={m.text} />
                                            ) : (
                                                <span className={m.mono ? 'q-mono' : undefined}>{m.text}</span>
                                            )}
                                        </span>
                                    ))}
                                </div>
                                {item.kind === 'directive' && item.text ? (
                                    <div className="q-subtle" style={{ marginTop: 4 }}>
                                        最新要求：{item.text}
                                    </div>
                                ) : null}
                                {(item.kind === 'return_notice' || item.kind === 'branch_returned' || item.is_returned) && (item.comment || item.bounced_comment) ? (
                                    <div className="q-subtle" style={{ marginTop: 4, color: 'var(--q-danger)' }}>
                                        退回意见：{item.comment || item.bounced_comment}
                                    </div>
                                ) : null}
                            </div>
                            <div style={{ flexShrink: 0, whiteSpace: 'nowrap' }} onClick={(e) => e.stopPropagation()}>
                                {item.kind === 'directive' && onQuickAck ? (
                                    <div style={{ display: 'flex', gap: 8 }}>
                                        <Button
                                            size="sm"
                                            variant="ghost"
                                            onClick={() => onItemClick(item)}
                                        >
                                            查看
                                        </Button>
                                        <Button
                                            size="sm"
                                            variant="primary"
                                            busy={ackingId === item.directive_id}
                                            data-testid={`sup-ack-${item.directive_id}`}
                                            onClick={() => onQuickAck(item.directive_id)}
                                        >
                                            知晓
                                        </Button>
                                    </div>
                                ) : item.kind === 'return_notice' && onQuickNoticeAck ? (
                                    <div style={{ display: 'flex', gap: 8 }}>
                                        <Button
                                            size="sm"
                                            variant="ghost"
                                            onClick={() => onItemClick(item)}
                                        >
                                            查看
                                        </Button>
                                        <Button
                                            size="sm"
                                            variant="primary"
                                            busy={ackingNoticeId === item.notice_id}
                                            data-testid={`sup-notice-ack-${item.notice_id}`}
                                            onClick={() => onQuickNoticeAck(item.notice_id)}
                                        >
                                            知晓
                                        </Button>
                                    </div>
                                ) : item.kind === 'coop_ack' && onQuickCoopAck ? (
                                    <div style={{ display: 'flex', gap: 8 }}>
                                        <Button
                                            size="sm"
                                            variant="ghost"
                                            onClick={() => onItemClick(item)}
                                        >
                                            查看
                                        </Button>
                                        <Button
                                            size="sm"
                                            variant="primary"
                                            busy={ackingCoopKey === `${item.task_id}-${item.dept_id}`}
                                            data-testid={`sup-coop-ack-quick-${item.task_id}-${item.dept_id}`}
                                            onClick={() => onQuickCoopAck(item.task_id, item.dept_id)}
                                        >
                                            已知晓
                                        </Button>
                                    </div>
                                ) : (
                                    <Button
                                        size="sm"
                                        variant="secondary"
                                        onClick={() => onItemClick(item)}
                                    >
                                        {actionLabelFor(item)}
                                    </Button>
                                )}
                            </div>
                        </div>
                    );
                })}
            </div>
        </section>
    );
}
