// 统一对称「我的待办」视图（部门共享待办池填报 + 负责人审核 + 领导批示/待阅）
import React, { useState } from 'react';
import { api } from '../api.js';
import { STEP_ROLE_NAMES, TODO_TONES } from '../constants.js';
import { Button, CleanTaskTable, Pill, applyFilters } from '../components/primitives.jsx';
import { TaskDetail } from '../drawers/TaskDetailDrawer.jsx';

export const APPROVE_KINDS = ['report_approve',
    'completion_approve', 'change_approve', 'assess_approve'];

export function ApproveGroups({ todos, tasks, cats, stats, deptNames, me, today, t, onActed, onPickTask }) {
    const [closed, setClosed] = useState({});
    const [openTask, setOpenTask] = useState(null);
    const [busy, setBusy] = useState(false);
    const [err, setErr] = useState(null);
    const taskById = new Map((tasks || []).map((x) => [x.id, x]));
    const catById = new Map((cats || []).map((c) => [c.id, c]));
    const items = (todos || []).filter(
        (td) => APPROVE_KINDS.includes(td.kind));
    const reads = (todos || []).filter((td) => td.kind === 'read');
    const byCat = new Map();
    for (const td of items) {
        const tk = taskById.get(td.task_id);
        const cid = tk ? tk.category_id : 0;
        if (!byCat.has(cid)) byCat.set(cid, []);
        byCat.get(cid).push({ td, tk });
    }
    const quickApprove = async (stepId) => {
        setBusy(true); setErr(null);
        try {
            await api(`/steps/${stepId}`, {
                method: 'POST',
                body: JSON.stringify({ action: 'approve' }),
            });
            onActed();
        } catch (e) { setErr(e.message); }
        setBusy(false);
    };
    const quickRead = async (stepId) => {
        setBusy(true); setErr(null);
        try {
            await api(`/steps/${stepId}`, {
                method: 'POST',
                body: JSON.stringify({ action: 'read' }),
            });
            onActed();
        } catch (e) { setErr(e.message); }
        setBusy(false);
    };
    if (!items.length && !reads.length) return <div className="dws-empty">{t('vNone')}</div>;
    const batch = async (cid, rows) => {
        setBusy(true); setErr(null);
        const failed = [];
        for (const { td } of rows) {
            if (td.score_required) { failed.push(`${td.code}: 需打分，逐条审`); continue; }
            try {
                await api(`/steps/${td.step_id}`, {
                    method: 'POST',
                    body: JSON.stringify({ action: 'approve' }),
                });
            } catch (e) { failed.push(`${td.code}: ${e.message}`); }
        }
        if (failed.length) setErr(`${t('batchFailed')} ${failed.join('；')}`);
        setBusy(false);
        onActed();
    };
    return <div data-testid="sup-approve-groups">
        {err && <div className="dws-err">{err}</div>}
        {[...byCat.entries()].map(([cid, rows]) => {
            const cat = catById.get(cid);
            const weekly = (cat?.config?.report?.periods || [])
                .some((p) => p.period === 'weekly');
            const rate = (stats?.rates || {})[cid];
            const pct = rate && rate.total > 0 ? Math.round((rate.reported * 100) / rate.total) : null;
            const open = closed[cid] !== false;
            return (
                <div key={cid} className={weekly ? '' : 'dws-approve-group'}
                    data-testid={`sup-approve-group-${cid}`}>
                    {!weekly && (
                        <div className="dws-approve-head"
                            onClick={() => setClosed({ ...closed, [cid]: !open })}>
                            <span className="dws-caret">{open ? '▾' : '▸'}</span>
                            <b>{(cat && cat.name) || t('uncategorized')}</b>
                            {rate && rate.total > 0 && (
                                <span className="dws-rate"
                                    data-testid={`sup-approve-rate-${cid}`}>
                                    {t('vRateUp')} {pct}%（{rate.reported}/{rate.total}）
                                </span>
                            )}
                            <span className="dws-muted">
                                {rows.length} {t('vApproveUnit')}</span>
                            <span style={{ flex: 1 }} />
                            <button className="dws-mini pri"
                                data-testid={`sup-approve-batch-${cid}`}
                                disabled={busy}
                                onClick={(e) => {
                                    e.stopPropagation();
                                    batch(cid, rows);
                                }}>{t('vBatchG')}</button>
                        </div>
                    )}
                    {(weekly || open) && rows.map(({ td, tk }) => (
                        <React.Fragment key={td.step_id}>
                        <div className="dws-todo" style={{ cursor: 'pointer' }}
                            onClick={(e) => {
                                if (e.target.tagName === 'BUTTON') return;
                                if (onPickTask) onPickTask(tk || { id: td.task_id, code: td.code, title: td.title });
                                else setOpenTask(openTask === td.task_id ? null : td.task_id);
                            }}>
                            <Pill tone={TODO_TONES[td.kind] || 'muted'}>
                                {{                                     report_approve: t('todoApprove'),
                                    completion_approve: t('todoApprove'),
                                    change_approve: t('todoApprove'),
                                    assess_approve: '考核审批' }[td.kind]
                                    || td.kind}
                            </Pill>
                            <span className="dws-todo-text">
                                <b>{td.code}</b> {td.title}
                                {td.role ? `（${STEP_ROLE_NAMES[td.role] || td.role}）` : ''}
                                {td.period_end
                                    ? <span className="dws-muted"> · {t('due')} {td.period_end}</span> : ''}
                                {td.late && <span className="dws-late"> · {t('late')}</span>}
                            </span>
                            {!td.score_required && (
                                <button className="dws-mini pri" disabled={busy}
                                    onClick={() => quickApprove(td.step_id)}>
                                    {t('approve')}
                                </button>
                            )}
                            <button className="dws-mini"
                                onClick={() => {
                                    if (onPickTask) onPickTask(tk || { id: td.task_id, code: td.code, title: td.title });
                                    else setOpenTask(openTask === td.task_id ? null : td.task_id);
                                }}>
                                详情
                            </button>
                        </div>
                        {openTask === td.task_id && (
                            <div className="dws-detail-td" style={{ margin: '6px 0 8px 4px', borderRadius: 8 }}>
                                <TaskDetail task={{ id: td.task_id }}
                                    me={me} t={t} cat={cat} today={today}
                                    onChanged={onActed} />
                            </div>
                        )}
                        </React.Fragment>
                    ))}
                </div>
            );
        })}
        {reads.length > 0 && (
            <div className="dws-approve-group" data-testid="sup-approve-reads" style={{ marginTop: 12 }}>
                <div className="dws-approve-head" style={{ cursor: 'default', marginBottom: 6 }}>
                    <b>{t('todoRead')}</b>
                    <span className="dws-count">{reads.length}</span>
                    <span className="dws-muted" style={{ fontSize: 12 }}>领导批示与抄送查阅，不进审批流</span>
                </div>
                {reads.map((td) => (
                    <div key={td.step_id} className="dws-todo">
                        <Pill tone="muted">{t('todoRead')}</Pill>
                        <span className="dws-todo-text">
                            <b>{td.code}</b> {td.title}
                        </span>
                        <button className="dws-mini" disabled={busy}
                            onClick={() => quickRead(td.step_id)}>
                            {t('markRead')}
                        </button>
                    </div>
                ))}
            </div>
        )}
    </div>;
}

// ---------- 组织管理（3 步向导：灵活选根组织锚点 + 保留完整人员层级 + 督办管理员分权）----------


export function TodosBlock({
    items, collapsible = false, todosExpanded, setTodosExpanded,
    picked, setPicked, setErr, setMrOpen, setDetailTask, tasks, t, load,
}) {
    if (!Array.isArray(items) || items.length === 0) return null;
    if (collapsible && !todosExpanded) {
        return (
            <div className="dws-notice-bar" data-testid="sup-todos">
                <Pill tone="warn">待办 {items.length}</Pill>
                <span style={{ color: '#243330', fontWeight: 500 }}>
                    您当前有 {items.length} 项待填报或待知晓事项
                </span>
                <span className="dws-muted" style={{ fontSize: 12 }}>
                    （如：{items[0]?.code || items[0]?.month || ''} {items[0]?.title || items[0]?.dept_name || ''}）
                </span>
                <span style={{ flex: 1 }} />
                <button type="button" className="dws-mini pri" onClick={() => setTodosExpanded(true)}>
                    展开处理
                </button>
            </div>
        );
    }
    return (
        <div className="dws-card" data-testid="sup-todos">
            <div className="dws-card-head static">
                <span className="dws-card-title">{collapsible ? '待我处理的事项' : '待我填报与知晓'}</span>
                <span className="dws-count">{items.length}</span>
                {picked.length > 0 && (
                    <Button variant="primary" data-testid="sup-batch-approve"
                        onClick={async () => {
                            const failed = [];
                            for (const id of picked) {
                                try {
                                    await api(`/steps/${id}`, {
                                        method: 'POST',
                                        body: JSON.stringify({ action: 'approve' }),
                                    });
                                } catch (e) {
                                    failed.push(`${id}: ${e.message}`);
                                }
                            }
                            if (failed.length) setErr(`${t('batchFailed')} ${failed.join('；')}`);
                            else setErr(null);
                            load();
                        }}>
                        {t('batchApprove')}（{picked.length}）
                    </Button>
                )}
                <span style={{ flex: 1 }} />
                {collapsible && (
                    <button type="button" className="dws-mini" onClick={() => setTodosExpanded(false)}>
                        收起待办
                    </button>
                )}
            </div>
            <div style={{ padding: '4px 16px 12px' }}>
                {items.map((td, i) => (
                    <div key={i} className="dws-todo" style={{ cursor: 'pointer' }}
                        data-testid={`sup-todo-${td.kind}-${td.report_id || td.step_id || td.task_id}`}
                        onClick={(e) => {
                            if (e.target.tagName === 'INPUT' || e.target.tagName === 'BUTTON') return;
                            if (td.kind === 'mr_urge' && td.report_id) {
                                setMrOpen(td.report_id);
                                return;
                            }
                            if (!td.task_id) return;
                            const tk = tasks.find((x) => x.id === td.task_id) || { id: td.task_id, code: td.code, title: td.title };
                            setDetailTask(tk);
                        }}>
                        {td.step_id && td.kind !== 'read' && !td.score_required && (
                            <input type="checkbox"
                                data-testid={`sup-todo-check-${td.step_id}`}
                                checked={picked.includes(td.step_id)}
                                onChange={() => setPicked(
                                    picked.includes(td.step_id)
                                        ? picked.filter((x) => x !== td.step_id)
                                        : [...picked, td.step_id])} />
                        )}
                        <Pill tone={TODO_TONES[td.kind] || 'muted'}>{
                            {
                                directive: t('todoDirective'),
                                mr_urge: t('todoMrUrge'),
                                report_fill: t('todoReport'),
                                report_approve: t('todoApprove'),
                                completion_approve: t('todoApprove'),
                                change_approve: t('todoApprove'),
                                assess_approve: '考核审批',
                                read: t('todoRead'),
                            }[td.kind] || td.kind}
                        </Pill>
                        <span className="dws-todo-text">
                            {td.kind === 'mr_urge'
                                ? `${t('mrUrgeTodo')} ${td.month} · ${td.dept_name}`
                                : `${td.code} ${td.title}`}
                            {td.role ? `（${STEP_ROLE_NAMES[td.role] || td.role}）` : ''}
                            {td.period_end ? <span className="dws-muted"> · {t('due')} {td.period_end}</span> : ''}
                            {td.late && <span className="dws-late"> · {t('late')}</span>}
                        </span>
                        {td.kind === 'directive' && (
                            <button type="button" className="dws-mini"
                                data-testid={`sup-ack-${td.directive_id}`}
                                onClick={() => api(`/directives/${td.directive_id}/ack`, { method: 'POST' }).then(load)}>
                                {t('ack')}
                            </button>
                        )}
                        {td.task_id && (
                            <button type="button" className="dws-mini pri"
                                onClick={() => {
                                    const tk = tasks.find((x) => x.id === td.task_id) || { id: td.task_id, code: td.code, title: td.title };
                                    setDetailTask(tk);
                                }}>
                                {td.kind === 'report_fill' ? '去填报' : '处理'}
                            </button>
                        )}
                    </div>
                ))}
            </div>
        </div>
    );
}

export function TodoView({
    todos, tasks, cats, stats, deptNames, me, today, t, isLeader,
    statF, fDept, fStatus, ledgerKw, renderFilterBar,
    todosProps, onActed, onPickTask,
}) {
    const allTodos = Array.isArray(todos) ? todos : [];
    const fillItems = allTodos.filter((td) => !APPROVE_KINDS.includes(td.kind) && td.kind !== 'read');
    const approveAndReadItems = allTodos.filter((td) => APPROVE_KINDS.includes(td.kind) || td.kind === 'read');
    const mdepts = new Set([
        ...(me?.member_dept_ids || []),
        ...(me?.dept_admin_of || []),
        ...(me?.dept_head_of || []),
    ]);
    const workTasks = tasks.filter((x) =>
        x.executor === me?.username
        || (x.line_executors || []).includes(me?.username)
        || mdepts.has(x.dept_id)
        || (x.dept_ids || []).some((d) => mdepts.has(d))
        || (x.assist_ids || []).some((d) => mdepts.has(d)));
    const shownWork = applyFilters(workTasks, statF, stats, fDept, fStatus).filter((tk) => {
        const q = ledgerKw.trim().toLowerCase();
        return !q || `${tk.code || ''} ${tk.title || ''} ${tk.progress || ''}`.toLowerCase().includes(q);
    });
    const showDeptTasksCard = workTasks.length > 0 || mdepts.size > 0 || !isLeader;
    return (
        <div data-testid="sup-view-body-todo">
            {allTodos.length === 0 ? (
                <div className="dws-notice-bar" data-testid="sup-todos-empty">
                    <Pill tone="ok">无待办</Pill>
                    <span style={{ color: '#243330', fontWeight: 500 }}>
                        当前没有待您填报、审核或知晓的事项
                    </span>
                </div>
            ) : (
                <>
                    {fillItems.length > 0 && <TodosBlock {...todosProps} items={fillItems} collapsible={false} />}
                    {approveAndReadItems.length > 0 && (
                        <ApproveGroups todos={approveAndReadItems} tasks={tasks} cats={cats} stats={stats}
                            deptNames={deptNames} me={me} today={today} t={t}
                            onActed={onActed} onPickTask={onPickTask} />
                    )}
                </>
            )}
            {showDeptTasksCard && (
                <div className="dws-card" style={{ marginTop: 14 }}>
                    <div className="dws-card-head static" style={{ gap: 10 }}>
                        <span className="dws-card-title">本部门督办任务</span>
                        <span className="dws-count">{shownWork.length}</span>
                        <span style={{ flex: 1 }} />
                        {renderFilterBar(true)}
                    </div>
                    <CleanTaskTable tasks={shownWork} deptNames={deptNames} cats={cats}
                        today={today} onPickTask={onPickTask} />
                </div>
            )}
        </div>
    );
}
