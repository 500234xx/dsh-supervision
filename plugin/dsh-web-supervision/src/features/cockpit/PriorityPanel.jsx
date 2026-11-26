import React, { useMemo } from 'react';
import { Button, EmptyState, StatusDot } from '@dsh-web/ui';

export function PriorityPanel({ tasks = [], onOpenTask, onOpenAll }) {
    const activeTasks = useMemo(() => tasks.filter((t) => !t.done), [tasks]);

    const top4 = useMemo(() => {
        return [...activeTasks]
            .sort((a, b) => {
                const aRank = a.overdue ? 0 : (a.coop_lag_depts || []).length > 0 ? 1 : 2;
                const bRank = b.overdue ? 0 : (b.coop_lag_depts || []).length > 0 ? 1 : 2;
                if (aRank !== bRank) return aRank - bRank;
                return String(a.deadline || '9999').localeCompare(String(b.deadline || '9999'));
            })
            .slice(0, 4);
    }, [activeTasks]);

    return (
        <div className="sup-panel" data-testid="sup-ck-priority">
            <div className="sup-panel__head">
                <span className="sup-panel__title">重点关注事项 Top 4</span>
                {activeTasks.length > 4 ? (
                    <Button
                        size="sm"
                        variant="ghost"
                        onClick={() => onOpenAll?.('当前筛选在办事项', activeTasks)}
                    >
                        查看全部 {activeTasks.length} 项
                    </Button>
                ) : null}
            </div>

            {top4.length === 0 ? (
                <EmptyState icon="checkCircle" title="当前筛选下无在办风险事项" />
            ) : (
                <div className="sup-flat-list">
                    {top4.map((t) => {
                        const tone = t.overdue
                            ? 'danger'
                            : (t.coop_lag_depts || []).length > 0
                              ? 'warn'
                              : 'active';
                        const label = t.overdue
                            ? '主办超期'
                            : (t.coop_lag_depts || []).length > 0
                              ? '配合滞后'
                              : t.status || '推进中';
                        return (
                            <div
                                key={t.id}
                                className="sup-todo-row"
                                onClick={() => onOpenTask(t.id)}
                            >
                                <div style={{ minWidth: 0, flex: 1 }}>
                                    <div className="q-cell-title">{t.title}</div>
                                    <div className="q-cell-meta">
                                        <span className="q-mono">{t.code}</span>
                                        {t.resp_dept_label ? <span>· {t.resp_dept_label}</span> : null}
                                        {t.deadline ? <span>· 时限 {t.deadline}</span> : null}
                                    </div>
                                </div>
                                <StatusDot tone={tone} label={label} />
                            </div>
                        );
                    })}
                </div>
            )}
        </div>
    );
}
