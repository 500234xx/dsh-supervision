import React, { useMemo } from 'react';
import { Button, CountBadge, StatusDot, Tag, useConfirm } from '@dsh-web/ui';
import { ROLE_LABELS } from '../../lib/status.js';
import { displayCode, getTodoBatchSpec, uName } from '../../lib/helpers.js';
import { Pagination, usePagination } from '../../shared/Pagination.jsx';
import { ProgressBadge } from '../../shared/ProgressBadge.jsx';

function describeTodoMeta(item) {
    const parts = [];
    const shown = displayCode(item);
    if (shown) parts.push({ mono: true, text: shown });
    if (item.dept_name) parts.push({ text: item.dept_name });
    if (item.branch_kind === 'resp') parts.push({ tag: '主办' });
    else if (item.branch_kind === 'coop') parts.push({ tag: '配合' });

    if (item.kind === 'branch_assign') {
        parts.push({ text: '承接指派执行人' });
    } else if (item.kind === 'branch_plan') {
        if (item.is_returned) {
            parts.push({ tone: 'warn', text: '标准退回重提' });
        } else {
            parts.push({ text: item.deadline ? `确认完成标准 · 时限 ${item.deadline}` : '确认完成标准' });
        }
    } else if (item.kind === 'branch_returned') {
        parts.push({
            tone: 'warn',
            text: item.bounced_by ? `${uName(item.bounced_by)}退回重派` : '错派退回重派',
        });
    } else if (item.kind === 'return_notice') {
        parts.push({
            tone: 'warn',
            text: `${item.ref_stage_label || '任务退回'} · ${item.actor_name || uName(item.actor)}`,
        });
    } else if (item.kind === 'report_fill') {
        if (item.is_returned) {
            parts.push({ tone: 'warn', text: '退回整改重提' });
        } else if (item.periods_count > 1) {
            parts.push({
                tone: 'warn',
                text: item.late_count > 0 ? `累计待报 ${item.periods_count} 期（逾期 ${item.late_count} 期）` : `累计待报 ${item.periods_count} 期`,
            });
        } else if (item.late) {
            parts.push({ tone: 'warn', text: `逾期未报 · 截止 ${item.period_end}` });
        } else if (item.period_end) {
            parts.push({ text: `填报截止 ${item.period_end}` });
        }
    } else if (item.kind === 'directive') {
        parts.push({ text: `${uName(item.author)}下达最新要求` });
    } else if (item.role) {
        parts.push({ text: `${ROLE_LABELS[item.role] || ''}待签批` });
    }
    return parts;
}

function actionLabelFor(item) {
    if (item.kind && item.kind.endsWith('_approve')) return '签批';
    if (item.kind === 'branch_assign') return '指派';
    if (item.kind === 'branch_plan') return item.is_returned ? '修改重提' : '首次填报';
    if (item.kind === 'branch_returned') return '改派';
    if (item.kind === 'return_notice') return '知晓';
    if (item.kind === 'report_fill') return item.is_returned ? '整改重提' : '填报';
    if (item.kind === 'directive') return '知晓';
    return '处理';
}

export function TodoGroup({
    title,
    items,
    onItemClick,
    onQuickAck,
    ackingId,
    onQuickNoticeAck,
    ackingNoticeId,
    onBatchHandle,
    batchBusy = false,
    batchLabel,
}) {
    const confirm = useConfirm();
    const batchSpecs = useMemo(() => {
        if (!onBatchHandle || !items || items.length < 2) return [];
        const seen = new Set();
        const out = [];
        for (const it of items) {
            const spec = getTodoBatchSpec(it);
            if (spec && !seen.has(spec.key)) {
                seen.add(spec.key);
                out.push(spec);
            }
        }
        return out;
    }, [items, onBatchHandle]);

    const groupPag = usePagination(items || [], {
        defaultPageSize: 10,
        pageSizeOptions: [10, 20, 50],
        resetKey: `${title}:${(items || []).length}`,
    });

    const handleBatchClick = async () => {
        if (!onBatchHandle || !batchSpecs.length) return;
        const stepCount = batchSpecs.filter((s) => s.kind === 'step').length;
        if (stepCount > 0 && confirm) {
            const ok = await confirm({
                title: `确认一键处理「${title}」？`,
                body: `将批量审批通过当前分组内 ${stepCount} 项待审节点（审批意见默认「同意」）。`,
                confirmText: `确认通过（${batchSpecs.length}）`,
                cancelText: '取消',
            });
            if (!ok) return;
        }
        onBatchHandle(batchSpecs, title);
    };

    if (!items || items.length === 0) return null;

    return (
        <section style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
            <div className="q-section-head" style={{ marginBottom: 0 }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                    <span className="q-section-title">{title}</span>
                    <CountBadge count={items.length} />
                </div>
                {onBatchHandle && batchSpecs.length > 1 ? (
                    <Button
                        size="sm"
                        variant="secondary"
                        busy={batchBusy}
                        onClick={handleBatchClick}
                        data-testid={`sup-todo-group-batch-${title}`}
                    >
                        {batchLabel ? `${batchLabel}（${batchSpecs.length}）` : `一键处理全部（${batchSpecs.length}）`}
                    </Button>
                ) : null}
            </div>
            <div className="sup-todo-list">
                {groupPag.pageItems.map((item, idx) => {
                    const meta = describeTodoMeta(item);
                    const key = `${item.kind}-${item.notice_id || item.task_id || 'td'}-${item.step_id || item.report_id || item.directive_id || item.dept_id || idx}`;
                    const mainTitle = item.title;

                    return (
                        <div
                            key={key}
                            className={`sup-todo-row sup-stagger-item${item.is_expired ? ' sup-todo-row--expired' : ''}`}
                            style={{ '--sup-i': idx }}
                            role="button"
                            tabIndex={0}
                            data-testid={`sup-todo-row-${item.task_id || item.notice_id || idx}`}
                            onClick={() => onItemClick(item)}
                            onKeyDown={(e) => {
                                if (e.key === 'Enter') onItemClick(item);
                            }}
                        >
                            <div style={{ minWidth: 0, flex: 1 }}>
                                <div className="q-cell-title">{mainTitle}</div>
                                <div className="q-cell-meta" style={{ marginTop: 4, flexWrap: 'wrap' }}>
                                    {item.is_expired ? (
                                        <span className="sup-meta-seg">
                                            <span className="sup-expired-badge" data-testid={`sup-todo-expired-${item.task_id || idx}`}>
                                                {item.expired_label || '上周未办 · 已过期'}
                                            </span>
                                        </span>
                                    ) : null}
                                    {item.is_first_report ? (
                                        <span className="sup-meta-seg">
                                            <span className="sup-first-badge" data-testid={`sup-todo-first-${item.task_id || idx}`}>
                                                {item.kind === 'accept_approve'
                                                    ? '首次 · 请重点核定完成标准'
                                                    : '首次填报 · 含完成标准核定'}
                                            </span>
                                        </span>
                                    ) : null}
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
                                    {item.progress_pct != null ? (
                                        <span className="sup-meta-seg">
                                            <ProgressBadge pct={item.progress_pct} size="sm" showTrack={false} />
                                        </span>
                                    ) : null}
                                </div>
                                {item.kind === 'accept_approve' && item.branch_standard ? (
                                    <div className="q-subtle" style={{ marginTop: 4 }}>
                                        {`拟定标准：${item.branch_standard.length > 84 ? `${item.branch_standard.slice(0, 84)}…` : item.branch_standard}`}
                                    </div>
                                ) : null}
                                {(item.kind === 'report_approve' || item.kind === 'completion_approve') && item.progress_note ? (
                                    <div className="q-subtle" style={{ marginTop: 4 }}>
                                        {`填报进展：${item.progress_note.length > 84 ? `${item.progress_note.slice(0, 84)}…` : item.progress_note}`}
                                    </div>
                                ) : null}
                                {item.kind === 'directive' && item.text ? (
                                    <div className="q-subtle" style={{ marginTop: 4 }}>
                                        最新要求：{item.text}
                                    </div>
                                ) : null}
                                {(item.kind === 'return_notice' || item.kind === 'branch_returned' || item.is_returned) && (item.comment || item.bounced_comment) ? (
                                    <div className="q-subtle" style={{ marginTop: 4, color: 'var(--q-warning)' }}>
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
            <Pagination
                total={groupPag.total}
                page={groupPag.page}
                pageSize={groupPag.pageSize}
                pageSizeOptions={groupPag.pageSizeOptions}
                onPageChange={groupPag.setPage}
                onPageSizeChange={groupPag.setPageSize}
                testId={`sup-todo-group-pagination-${title}`}
            />
        </section>
    );
}
