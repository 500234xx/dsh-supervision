import React from 'react';
import { Button, Drawer, EmptyState, StatusDot } from '@dsh-web/ui';
import { resolveTaskStatusMeta, todayIsoCn } from '../../lib/status.js';
import { displayCode } from '../../lib/helpers.js';

export function TaskListDrawer({ modal, onClose, onOpenTask }) {
    if (!modal) return null;
    const today = todayIsoCn();
    const list = modal.tasks || [];

    return (
        <Drawer
            open={Boolean(modal)}
            size="m"
            title={modal.title || '事项列表'}
            onClose={onClose}
            testId="sup-task-list-drawer"
        >
            {list.length === 0 ? (
                <EmptyState icon="inbox" title="当前分类下暂无事项" desc="可关闭抽屉后调整筛选条件查看更多督办事项。" />
            ) : (
                <div className="sup-flat-list">
                    {list.map((t, idx) => {
                        const st = resolveTaskStatusMeta(t, today);
                        const openItem = () => {
                            onClose();
                            onOpenTask(t.id);
                        };
                        return (
                            <div
                                key={t.id}
                                role="button"
                                tabIndex={0}
                                className="sup-todo-row sup-stagger-item"
                                style={{ '--sup-i': idx }}
                                onClick={openItem}
                                onKeyDown={(e) => {
                                    if (e.key === 'Enter' || e.key === ' ') {
                                        e.preventDefault();
                                        openItem();
                                    }
                                }}
                            >
                                <div style={{ minWidth: 0, flex: 1 }}>
                                    <div className="q-cell-title">{t.title}</div>
                                    <div className="q-cell-meta">
                                        <span className="q-mono">{displayCode(t)}</span>
                                        {t.resp_dept_label ? <span>· {t.resp_dept_label}</span> : null}
                                        {t.deadline ? <span>· 时限 {t.deadline}</span> : null}
                                    </div>
                                </div>
                                <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                                    <StatusDot tone={st.tone} label={st.label} />
                                    <Button
                                        size="sm"
                                        variant="ghost"
                                        onClick={(e) => {
                                            e.stopPropagation();
                                            openItem();
                                        }}
                                    >
                                        查看
                                    </Button>
                                </div>
                            </div>
                        );
                    })}
                </div>
            )}
        </Drawer>
    );
}
