import React, { useMemo, useState } from 'react';
import { Button, CountBadge, EmptyState, greetingNow, Icon, StatusDot, TableSkeleton, Tag, useToast } from '@dsh-web/ui';
import { useSupData } from '../../app/DataProvider.jsx';
import { supApi } from '../../app/api.js';
import { uName } from '../../lib/helpers.js';
import { TodoGroup } from './TodoGroup.jsx';

export function TodoView({ onNavigateTab }) {
    const { me, tasks, todos, deptNames, loading, openTask, reload, setJumpMReportId } = useSupData();
    const toast = useToast();
    const [ackingId, setAckingId] = useState(null);
    const [showUndertaken, setShowUndertaken] = useState(false);

    const groups = useMemo(() => {
        const decide = [];
        const fill = [];
        const ack = [];
        for (const td of todos || []) {
            if (td.kind && td.kind.endsWith('_approve')) {
                decide.push(td);
            } else if (td.kind === 'directive') {
                ack.push(td);
            } else {
                fill.push(td);
            }
        }
        return { decide, fill, ack };
    }, [todos]);

    const undertakenTasks = useMemo(() => {
        const uname = me?.username;
        if (!uname) return [];
        const todoTaskIds = new Set((todos || []).map((td) => td.task_id).filter(Boolean));
        const out = [];
        for (const t of tasks || []) {
            if (!t || t.stage === 'archived' || todoTaskIds.has(t.id)) continue;
            const myBranches = (t.branches_summary || []).filter(
                (b) => b.executor === uname && b.line_status !== 'archived',
            );
            if (myBranches.length === 0) continue;
            const primaryBranch = myBranches.find((b) => b.kind === 'resp') || myBranches[0];
            out.push({ task: t, branch: primaryBranch });
        }
        return out;
    }, [me, tasks, todos]);

    const handleItemClick = (item) => {
        if (item.kind === 'mr_urge' && item.mreport_id) {
            setJumpMReportId(item.mreport_id);
            if (onNavigateTab) onNavigateTab('mreport');
            return;
        }
        if (item.task_id) {
            openTask(item.task_id);
        }
    };

    const handleQuickAck = async (directiveId) => {
        setAckingId(directiveId);
        try {
            await supApi(`/directives/${directiveId}/ack`, { method: 'POST', body: {} });
            toast?.('已签收最新要求');
            await reload();
        } catch (err) {
            toast?.(err.message || '操作失败', 'danger');
        } finally {
            setAckingId(null);
        }
    };

    const total = (todos || []).length;

    if (loading && total === 0 && undertakenTasks.length === 0) {
        return <TableSkeleton rows={5} />;
    }

    return (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 20, maxWidth: 960 }} data-testid="sup-view-body-todo">
            <div style={{ display: 'flex', alignItems: 'baseline', justifyContent: 'space-between', gap: 12 }}>
                <div>
                    <div style={{ fontSize: 'var(--q-fs-title)', fontWeight: 600 }}>
                        {greetingNow()}，{me?.username ? uName(me.username) : ''}
                    </div>
                    <div className="q-subtle" style={{ marginTop: 2 }}>
                        {total > 0 ? `当前共有 ${total} 项待您处理的督办工作` : '所有指派、填报与签批均已处理完毕'}
                    </div>
                </div>
            </div>

            {total === 0 ? (
                <EmptyState
                    icon="checkCircle"
                    title="当前没有待处理事项"
                    desc="指派承接、周期填报、节点签批及领导最新要求会实时汇集在此处。"
                />
            ) : (
                <div style={{ display: 'flex', flexDirection: 'column', gap: 24 }}>
                    <TodoGroup title="需要我决定" items={groups.decide} onItemClick={handleItemClick} />
                    <TodoGroup title="需要我填报" items={groups.fill} onItemClick={handleItemClick} />
                    <TodoGroup
                        title="需要我知晓"
                        items={groups.ack}
                        onItemClick={handleItemClick}
                        onQuickAck={handleQuickAck}
                        ackingId={ackingId}
                    />
                </div>
            )}

            {undertakenTasks.length > 0 ? (
                <section
                    style={{ display: 'flex', flexDirection: 'column', gap: 8 }}
                    data-testid="sup-todo-undertaken-section"
                >
                    <button
                        type="button"
                        className="sup-collapse-toggle"
                        aria-expanded={showUndertaken ? 'true' : 'false'}
                        data-testid="sup-todo-undertaken-toggle"
                        onClick={() => setShowUndertaken((p) => !p)}
                    >
                        <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                            <span className="q-section-title">我承办的在办事项</span>
                            <CountBadge count={undertakenTasks.length} />
                            <span className="q-subtle">点击可查阅任务进展或发起中途变更</span>
                        </div>
                        <span
                            className="q-subtle"
                            style={{ display: 'inline-flex', alignItems: 'center', gap: 4, flexShrink: 0 }}
                        >
                            <span>{showUndertaken ? '收起' : '展开'}</span>
                            <Icon name={showUndertaken ? 'chevronUp' : 'chevronDown'} size={14} />
                        </span>
                    </button>

                    {showUndertaken ? (
                        <div className="sup-todo-list" data-testid="sup-todo-undertaken-list">
                            {undertakenTasks.map(({ task: t, branch: b }) => {
                                const deptLabel = deptNames?.[b.dept_id] || '';
                                const dl = b.deadline || t.deadline || '';
                                const tone =
                                    t.status === '延期' || (t.overdue_resp_depts || []).length > 0
                                        ? 'danger'
                                        : t.status === '滞后' || (t.coop_lag_depts || []).length > 0
                                          ? 'warn'
                                          : 'active';
                                return (
                                    <div
                                        key={`undertaken-${t.id}`}
                                        className="sup-todo-row"
                                        role="button"
                                        tabIndex={0}
                                        data-testid={`sup-undertaken-row-${t.id}`}
                                        onClick={() => openTask(t.id)}
                                        onKeyDown={(e) => {
                                            if (e.key === 'Enter') openTask(t.id);
                                        }}
                                    >
                                        <div style={{ minWidth: 0, flex: 1 }}>
                                            <div className="q-cell-title">{t.title}</div>
                                            <div className="q-cell-meta" style={{ marginTop: 4 }}>
                                                {t.code ? <span className="q-mono">{t.code}</span> : null}
                                                {deptLabel ? (
                                                    <>
                                                        <span>·</span>
                                                        <span>{deptLabel}</span>
                                                    </>
                                                ) : null}
                                                <span>·</span>
                                                <Tag>{b.kind === 'coop' ? '配合' : '主办'}</Tag>
                                                {dl ? (
                                                    <>
                                                        <span>·</span>
                                                        <span>{`时限 ${dl}`}</span>
                                                    </>
                                                ) : null}
                                                <span>·</span>
                                                <StatusDot tone={tone} label={t.status || '推进中'} />
                                                {t.held_label ? (
                                                    <>
                                                        <span>·</span>
                                                        <span>{`当前：${t.held_label}`}</span>
                                                    </>
                                                ) : null}
                                            </div>
                                        </div>
                                        <div onClick={(e) => e.stopPropagation()}>
                                            <Button
                                                size="sm"
                                                variant="secondary"
                                                onClick={() => openTask(t.id)}
                                            >
                                                查看详情
                                            </Button>
                                        </div>
                                    </div>
                                );
                            })}
                        </div>
                    ) : null}
                </section>
            ) : null}
        </div>
    );
}
