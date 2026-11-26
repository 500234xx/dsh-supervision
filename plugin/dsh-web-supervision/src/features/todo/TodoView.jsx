import React, { useMemo, useState } from 'react';
import { EmptyState, greetingNow, TableSkeleton, useToast } from '@dsh-web/ui';
import { useSupData } from '../../app/DataProvider.jsx';
import { supApi } from '../../app/api.js';
import { uName } from '../../lib/helpers.js';
import { TodoGroup } from './TodoGroup.jsx';

export function TodoView({ onNavigateTab }) {
    const { me, todos, loading, openTask, reload, setJumpMReportId } = useSupData();
    const toast = useToast();
    const [ackingId, setAckingId] = useState(null);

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

    if (loading && total === 0) {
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
        </div>
    );
}
