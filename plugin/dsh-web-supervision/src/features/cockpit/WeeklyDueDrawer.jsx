import React, { useMemo, useState } from 'react';
import { Button, Drawer, EmptyState, Icon, StatusDot, Tag, useToast } from '@dsh-web/ui';
import { supApi } from '../../app/api.js';
import { useSupData } from '../../app/DataProvider.jsx';

export function WeeklyDueDrawer({ open, items = [], onClose, onOpenTask, onRefresh }) {
    const toast = useToast();
    const { reload } = useSupData();
    const [busyId, setBusyId] = useState(null);
    const [batchBusy, setBatchBusy] = useState(false);
    const [expandedCats, setExpandedCats] = useState(() => new Set());

    const myApprovable = useMemo(
        () => items.filter((r) => r.my_step_id),
        [items],
    );

    // 规格六.2.①：周部署/批示逐条审，年度/月度/1388（cockpit_collapse=true）聚合折叠批量审
    const { directItems, collapsedGroups } = useMemo(() => {
        const direct = [];
        const grpMap = new Map();
        for (const r of items) {
            if (r.cockpit_collapse) {
                const key = String(r.category_id || r.category_name || 'group');
                if (!grpMap.has(key)) {
                    grpMap.set(key, {
                        key,
                        categoryName: r.category_name || '长周期督办任务',
                        rows: [],
                        reportedCount: 0,
                        approvableIds: [],
                    });
                }
                const g = grpMap.get(key);
                g.rows.push(r);
                if (r.reported) g.reportedCount += 1;
                if (r.my_step_id) g.approvableIds.push(r.my_step_id);
            } else {
                direct.push(r);
            }
        }
        return { directItems: direct, collapsedGroups: [...grpMap.values()] };
    }, [items]);

    const toggleGroup = (key) => {
        setExpandedCats((prev) => {
            const next = new Set(prev);
            if (next.has(key)) next.delete(key);
            else next.add(key);
            return next;
        });
    };

    const handleApproveOne = async (e, stepId) => {
        e.stopPropagation();
        setBusyId(stepId);
        try {
            await supApi(`/steps/${stepId}`, {
                method: 'POST',
                body: { action: 'approve', comment: '同意' },
            });
            toast?.('已签批通过');
            await reload();
            if (onRefresh) await onRefresh();
        } catch (err) {
            toast?.(err.message || '签批失败', 'danger');
        } finally {
            setBusyId(null);
        }
    };

    const runBatchSteps = async (stepIds) => {
        if (!stepIds.length) return;
        setBatchBusy(true);
        try {
            const res = await supApi('/steps/batch-approve', {
                method: 'POST',
                body: {
                    step_ids: stepIds,
                    comment: '批量审阅同意',
                },
            });
            toast?.(`已批量签批 ${res?.approved_count ?? stepIds.length} 条周期填报`);
            await reload();
            if (onRefresh) await onRefresh();
        } catch (err) {
            toast?.(err.message || '批量签批失败', 'danger');
        } finally {
            setBatchBusy(false);
        }
    };

    const renderRow = (r) => {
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
                        onClick={() => runBatchSteps(myApprovable.map((r) => r.my_step_id))}
                        data-testid="sup-weekly-batch-approve"
                    >
                        批量签批待我审（{myApprovable.length}）
                    </Button>
                ) : null
            }
        >
            {items.length === 0 ? (
                <EmptyState icon="checkCircle" title="本周暂无待办周期反馈单" desc="当期在办支线暂无待填报或待审阅的周期反馈事项。" />
            ) : (
                <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
                    {directItems.length > 0 ? (
                        <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                            {collapsedGroups.length > 0 ? (
                                <div className="q-section-title">重点部署与批示事项 · {directItems.length} 单</div>
                            ) : null}
                            <div className="sup-flat-list">{directItems.map(renderRow)}</div>
                        </div>
                    ) : null}

                    {collapsedGroups.map((grp) => {
                        const expanded = expandedCats.has(grp.key);
                        return (
                            <div key={grp.key} className="sup-branch-card">
                                <div
                                    style={{
                                        display: 'flex',
                                        alignItems: 'center',
                                        justifyContent: 'space-between',
                                        gap: 12,
                                        cursor: 'pointer',
                                    }}
                                    onClick={() => toggleGroup(grp.key)}
                                >
                                    <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                                        <Icon name={expanded ? 'chevronDown' : 'chevronRight'} size={15} />
                                        <span style={{ fontWeight: 600 }}>{grp.categoryName}</span>
                                        <span className="q-subtle">
                                            已提报 {grp.reportedCount}/{grp.rows.length} 单
                                        </span>
                                    </div>
                                    <div
                                        style={{ display: 'flex', alignItems: 'center', gap: 8 }}
                                        onClick={(e) => e.stopPropagation()}
                                    >
                                        {grp.approvableIds.length > 0 ? (
                                            <Button
                                                size="sm"
                                                variant="secondary"
                                                busy={batchBusy}
                                                onClick={() => runBatchSteps(grp.approvableIds)}
                                            >
                                                本类批量签批（{grp.approvableIds.length}）
                                            </Button>
                                        ) : null}
                                        <Button size="sm" variant="ghost" onClick={() => toggleGroup(grp.key)}>
                                            {expanded ? '收起' : '展开明细'}
                                        </Button>
                                    </div>
                                </div>
                                {expanded ? <div className="sup-flat-list">{grp.rows.map(renderRow)}</div> : null}
                            </div>
                        );
                    })}
                </div>
            )}
        </Drawer>
    );
}
