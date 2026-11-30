// 驾驶舱底部满宽动态联动事项表（取代局促 4 行重点卡；已办结/100%事项绝不打超期滞后标且不弹催办要求）
import React, { useMemo, useState } from 'react';
import {
    Button,
    DataTable,
    Field,
    Modal,
    SearchInput,
    StatusDot,
    Tag,
    Textarea,
    useToast,
} from '@dsh-web/ui';
import { supApi } from '../../app/api.js';
import { displayCode } from '../../lib/helpers.js';
import {
    daysUntil,
    getActiveCoopLagDepts,
    isTaskDueSoon,
    isTaskEffectivelyDone,
    isTaskRespOverdue,
    resolveTaskStatusMeta,
    todayIsoCn,
} from '../../lib/status.js';

function computeRiskRank(task, today) {
    if (isTaskEffectivelyDone(task)) return 5;
    if (isTaskRespOverdue(task, today)) return 0;
    if (getActiveCoopLagDepts(task).length > 0) return 1;
    if (isTaskDueSoon(task, today)) return 2;
    if (task.stage === 'active') return 3;
    return 4; // pending_accept
}

export function CockpitTaskTable({
    tasks = [],
    me,
    activeFilterTags = [],
    onClearAllFilters,
    onOpenTask,
    onDirectiveSent,
}) {
    const toast = useToast();
    const today = todayIsoCn();
    const [kw, setKw] = useState('');
    const [cmdTask, setCmdTask] = useState(null);
    const [cmdText, setCmdText] = useState('');
    const [cmdBusy, setCmdBusy] = useState(false);

    const canDirectTask = (tk) => {
        if (isTaskEffectivelyDone(tk)) return false;
        const u = me?.username;
        if (!u) return false;
        if (me?.principal || me?.inspector || (me?.dept_leader_of || []).length > 0) return true;
        if ((tk.issue_leaders || []).includes(u)) return true;
        if ((tk.resp_branches || []).some((b) => (b.lead_leaders || []).includes(u))) return true;
        if ((tk.coop_branches || []).some((b) => (b.lead_leaders || []).includes(u))) return true;
        return false;
    };

    const sortedRows = useMemo(() => {
        const q = kw.trim().toLowerCase();
        const matched = q
            ? tasks.filter((t) =>
                  `${t.display_code || ''} ${t.code || ''} ${t.title || ''} ${t.category_name || ''} ${t.resp_dept_label || ''} ${t.coop_dept_label || ''}`
                      .toLowerCase()
                      .includes(q),
              )
            : tasks;
        return [...matched].sort((a, b) => {
            const ra = computeRiskRank(a, today);
            const rb = computeRiskRank(b, today);
            if (ra !== rb) return ra - rb;
            return String(a.deadline || '9999').localeCompare(String(b.deadline || '9999'));
        });
    }, [tasks, kw, today]);

    const submitDirective = async () => {
        if (!cmdTask || !cmdText.trim()) return;
        setCmdBusy(true);
        try {
            await supApi(`/tasks/${cmdTask.id}/directives`, {
                method: 'POST',
                body: { text: cmdText.trim(), note: cmdText.trim() },
            });
            toast?.(`已向「${displayCode(cmdTask)}」督办专责及各支线执行人同步下达最新要求`);
            setCmdTask(null);
            setCmdText('');
            if (onDirectiveSent) await onDirectiveSent();
        } catch (err) {
            toast?.(err.message || '下达要求失败', 'danger');
        } finally {
            setCmdBusy(false);
        }
    };

    const columns = useMemo(
        () => [
            {
                key: 'title',
                title: '督办事项',
                render: (row) => {
                    const shown = displayCode(row);
                    const cls = [row.l1_name, row.l2_name].filter(Boolean).join(' / ');
                    return (
                        <div>
                            <div className="q-cell-title">{row.title}</div>
                            <div className="q-cell-meta">
                                <span className="q-mono">{shown}</span>
                                {row.category_name ? <span>· {row.category_name}</span> : null}
                                {cls ? <span>· {cls}</span> : null}
                            </div>
                        </div>
                    );
                },
            },
            {
                key: 'depts',
                title: '主办 / 配合部门',
                priority: 2,
                width: '22%',
                render: (row) => (
                    <div>
                        <div>{row.resp_dept_label || '—'}</div>
                        {row.coop_dept_label ? (
                            <div className="q-cell-meta">{`配合：${row.coop_dept_label}`}</div>
                        ) : null}
                    </div>
                ),
            },
            {
                key: 'deadline',
                title: '完成时限',
                priority: 3,
                width: '14%',
                render: (row) => {
                    if (!row.deadline) return <span className="q-muted">—</span>;
                    const done = isTaskEffectivelyDone(row);
                    const diff = done ? null : daysUntil(row.deadline, today);
                    let sub = '';
                    if (!done && diff != null) {
                        if (diff < 0) sub = `超期 ${Math.abs(diff)} 天`;
                        else if (diff === 0) sub = '今日到期';
                        else if (diff <= 7) sub = `剩 ${diff} 天`;
                    }
                    return (
                        <div>
                            <div className="q-mono">{row.deadline}</div>
                            {sub ? <div className="q-cell-meta">{sub}</div> : null}
                        </div>
                    );
                },
            },
            {
                key: 'status',
                title: '风险状态与进度',
                width: '20%',
                render: (row) => {
                    const st = resolveTaskStatusMeta(row, today);
                    const done = isTaskEffectivelyDone(row);
                    const coopLag = getActiveCoopLagDepts(row);
                    return (
                        <div style={{ display: 'flex', flexDirection: 'column', gap: 3 }}>
                            <div>
                                <StatusDot tone={st.tone} label={st.label} />
                                {row.progress_pct != null ? (
                                    <span className="q-mono q-subtle" style={{ marginLeft: 8 }}>
                                        {`${Math.round(row.progress_pct)}%`}
                                    </span>
                                ) : null}
                            </div>
                            {!done && coopLag.length > 0 ? (
                                <StatusDot tone="warn" label={`配合滞后：${coopLag.join('、')}`} />
                            ) : null}
                        </div>
                    );
                },
            },
            {
                key: 'actions',
                title: '',
                width: 176,
                isActions: true,
                alwaysShowActions: (row) => !isTaskEffectivelyDone(row) && isTaskRespOverdue(row, today),
                render: (row) => (
                    <div
                        style={{ display: 'flex', gap: 6, justifyContent: 'flex-end' }}
                        onClick={(e) => e.stopPropagation()}
                    >
                        {canDirectTask(row) ? (
                            <Button
                                size="sm"
                                variant="secondary"
                                data-testid={`sup-prio-cmd-${row.code}`}
                                onClick={() => {
                                    setCmdTask(row);
                                    setCmdText('');
                                }}
                            >
                                下达要求
                            </Button>
                        ) : null}
                        <Button size="sm" variant="ghost" onClick={() => onOpenTask(row.id)}>
                            查看详情
                        </Button>
                    </div>
                ),
            },
        ],
        [today, me, onOpenTask],
    );

    return (
        <>
            <section style={{ display: 'flex', flexDirection: 'column', gap: 12 }} data-testid="sup-ck-task-table">
                <div className="sup-toolbar">
                    <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                        <span className="q-section-title">{`督办事项明细 · 共 ${sortedRows.length} 项`}</span>
                        {activeFilterTags.map((tg) => (
                            <Tag key={tg.key} onRemove={tg.clear}>
                                {tg.label}
                            </Tag>
                        ))}
                        {activeFilterTags.length > 0 ? (
                            <Button size="sm" variant="ghost" onClick={onClearAllFilters} data-testid="sup-ck-clear-filters">
                                清除筛选
                            </Button>
                        ) : null}
                    </div>
                    <SearchInput
                        value={kw}
                        onChange={setKw}
                        placeholder="搜索编号、事项名称或部门…"
                        style={{ width: 240 }}
                    />
                </div>

                <DataTable
                    columns={columns}
                    rows={sortedRows}
                    rowKey="id"
                    onRowClick={(row) => onOpenTask(row.id)}
                    emptyTitle="当前筛选条件下暂无匹配督办事项"
                    emptyDesc="可点击「清除筛选」恢复当前视角全部督办事项。"
                    emptyAction={
                        activeFilterTags.length > 0 ? (
                            <Button size="sm" variant="secondary" onClick={onClearAllFilters}>
                                清除筛选
                            </Button>
                        ) : null
                    }
                    ariaLabel="驾驶舱联动事项明细表"
                />
            </section>

            <Modal
                open={Boolean(cmdTask)}
                size="s"
                title={cmdTask ? `下达最新要求 · ${displayCode(cmdTask)}` : '下达最新要求'}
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
