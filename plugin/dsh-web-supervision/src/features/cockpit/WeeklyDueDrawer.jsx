import React, { useMemo, useState } from 'react';
import { Button, Drawer, EmptyState, StatusDot, Tag, useToast } from '@dsh-web/ui';
import { supApi } from '../../app/api.js';
import { useSupData } from '../../app/DataProvider.jsx';

export function WeeklyDueDrawer({ open, items = [], onClose, onOpenTask, onRefresh }) {
    const toast = useToast();
    const { refreshAll } = useSupData();
    const [busyId, setBusyId] = useState(null);
    const [batchBusy, setBatchBusy] = useState(false);

    const myApprovable = useMemo(
        () => items.filter((r) => r.my_step_id),
        [items],
    );

    const handleApproveOne = async (e, stepId) => {
        e.stopPropagation();
        setBusyId(stepId);
        try {
            await supApi(`/steps/${stepId}`, {
                method: 'POST',
                body: { action: 'approve', comment: '同意' },
            });
            toast?.('已签批通过');
            await refreshAll();
            if (onRefresh) await onRefresh();
        } catch (err) {
            toast?.(err.message || '签批失败', 'danger');
        } finally {
            setBusyId(null);
        }
    };

    const handleBatchApprove = async () => {
        if (!myApprovable.length) return;
        setBatchBusy(true);
        try {
            await supApi('/steps/batch-approve', {
                method: 'POST',
                body: {
                    step_ids: myApprovable.map((r) => r.my_step_id),
                    comment: '批量审阅同意',
                },
            });
            toast?.(`已批量签批 ${myApprovable.length} 条周期填报`);
            await refreshAll();
            if (onRefresh) await onRefresh();
        } catch (err) {
            toast?.(err.message || '批量签批失败', 'danger');
        } finally {
            setBatchBusy(false);
        }
    };

    return (
        <Drawer
            open={open}
            size="m"
            title="本周应办周期反馈清单"
            onClose={onClose}
            testId="sup-weekly-due-drawer"
            footer={
                myApprovable.length > 0 ? (
                    <Button
                        variant="primary"
                        busy={batchBusy}
                        onClick={handleBatchApprove}
                        data-testid="sup-weekly-batch-approve"
                    >
                        批量签批待我审（{myApprovable.length}）
                    </Button>
                ) : null
            }
        >
            {items.length === 0 ? (
                <EmptyState icon="checkCircle" title="本周暂无待办周期反馈单" />
            ) : (
                <div className="sup-flat-list">
                    {items.map((r) => {
                        const statusText =
                            r.status === 'done'
                                ? '本期已审结'
                                : r.status === 'flow'
                                  ? '签批审核中'
                                  : r.late
                                    ? '逾期未填报'
                                    : '待执行人填报';
                        const tone =
                            r.status === 'done'
                                ? 'done'
                                : r.late
                                  ? 'danger'
                                  : r.status === 'flow'
                                    ? 'active'
                                    : 'warn';
                        return (
                            <div
                                key={r.report_id}
                                className="sup-todo-row"
                                onClick={() => {
                                    onClose();
                                    onOpenTask(r.task_id);
                                }}
                            >
                                <div style={{ minWidth: 0, flex: 1 }}>
                                    <div className="q-cell-title">{r.title}</div>
                                    <div className="q-cell-meta">
                                        <span className="q-mono">{r.code}</span>
                                        <span>·</span>
                                        <Tag>{r.branch_kind === 'coop' ? '配合' : '主办'}</Tag>
                                        <span>{r.dept_name}</span>
                                        <span>·</span>
                                        <span>截止 {r.period_end}</span>
                                    </div>
                                    {r.progress_note ? <div className="q-subtle">{r.progress_note}</div> : null}
                                </div>
                                <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                                    <StatusDot tone={tone} label={statusText} />
                                    {r.my_step_id ? (
                                        <Button
                                            size="sm"
                                            variant="secondary"
                                            busy={busyId === r.my_step_id}
                                            onClick={(e) => handleApproveOne(e, r.my_step_id)}
                                        >
                                            通过
                                        </Button>
                                    ) : null}
                                    <Button size="sm" variant="ghost">查看</Button>
                                </div>
                            </div>
                        );
                    })}
                </div>
            )}
        </Drawer>
    );
}
