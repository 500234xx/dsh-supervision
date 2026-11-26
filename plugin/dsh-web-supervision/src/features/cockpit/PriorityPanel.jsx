import React, { useMemo, useState } from 'react';
import { Button, EmptyState, Field, Modal, StatusDot, Textarea, useToast } from '@dsh-web/ui';
import { supApi } from '../../app/api.js';

export function PriorityPanel({ tasks = [], me, onOpenTask, onOpenAll, onDirectiveSent }) {
    const toast = useToast();
    const [cmdTask, setCmdTask] = useState(null);
    const [cmdText, setCmdText] = useState('');
    const [cmdBusy, setCmdBusy] = useState(false);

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

    const canDirectTask = (tk) => {
        const u = me?.username;
        if (!u) return false;
        if (me?.principal || me?.inspector || (me?.dept_leader_of || []).length > 0) return true;
        if ((tk.issue_leaders || []).includes(u) || (tk.lead_leaders || []).includes(u)) return true;
        if ((tk.resp_branches || []).some((b) => (b.lead_leaders || []).includes(u))) return true;
        if ((tk.coop_branches || []).some((b) => (b.lead_leaders || []).includes(u))) return true;
        return false;
    };

    const submitDirective = async () => {
        if (!cmdTask || !cmdText.trim()) return;
        setCmdBusy(true);
        try {
            await supApi(`/tasks/${cmdTask.id}/directives`, {
                method: 'POST',
                body: { note: cmdText.trim() },
            });
            toast?.(`已向「${cmdTask.code}」督办专责及各支线执行人同步下达最新要求`);
            setCmdTask(null);
            setCmdText('');
            if (onDirectiveSent) await onDirectiveSent();
        } catch (err) {
            toast?.(err.message || '下达要求失败', 'danger');
        } finally {
            setCmdBusy(false);
        }
    };

    return (
        <>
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
                                    style={{ padding: '9px 6px' }}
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
                                    <div
                                        style={{ display: 'flex', alignItems: 'center', gap: 8, flexShrink: 0 }}
                                        onClick={(e) => e.stopPropagation()}
                                    >
                                        <StatusDot tone={tone} label={label} />
                                        {canDirectTask(t) ? (
                                            <Button
                                                size="sm"
                                                variant="ghost"
                                                data-testid={`sup-prio-cmd-${t.code}`}
                                                onClick={() => {
                                                    setCmdTask(t);
                                                    setCmdText('');
                                                }}
                                            >
                                                下达要求
                                            </Button>
                                        ) : null}
                                    </div>
                                </div>
                            );
                        })}
                    </div>
                )}
            </div>

            <Modal
                open={Boolean(cmdTask)}
                size="s"
                title={cmdTask ? `下达最新要求 · ${cmdTask.code}` : '下达最新要求'}
                onClose={() => setCmdTask(null)}
                footer={
                    <>
                        <Button variant="ghost" onClick={() => setCmdTask(null)}>
                            取消
                        </Button>
                        <Button
                            variant="primary"
                            icon="send"
                            busy={cmdBusy}
                            disabled={!cmdText.trim()}
                            onClick={submitDirective}
                        >
                            确认双推下发
                        </Button>
                    </>
                }
            >
                {cmdTask ? (
                    <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
                        <div className="q-subtle">{cmdTask.title}</div>
                        <Field
                            label="最新要求内容"
                            hint="确认后将同步推送至督办专责与各支线具体执行人待办"
                            required
                        >
                            <Textarea
                                rows={3}
                                value={cmdText}
                                onChange={(e) => setCmdText(e.target.value)}
                                placeholder="请输入具体推进要求或整改指示…"
                            />
                        </Field>
                    </div>
                ) : null}
            </Modal>
        </>
    );
}
