// 智慧督办 2.0「我的待办」视图：主办/配合双标识筛选、1.2承接指派/拟定、2.1定时填报、差异化集中审批与双推批示知晓
import React, { useMemo, useState } from 'react';
import { api } from '../api.js';
import {
    STEP_ROLE_NAMES,
    TODO_KIND_NAMES,
    TODO_TONES,
} from '../constants.js';
import { CategoryStepAccordion } from '../components/CategoryStepAccordion.jsx';
import { CleanTaskTable, Pill, applyFilters } from '../components/primitives.jsx';

export const APPROVE_KINDS = [
    'accept_approve',
    'report_approve',
    'completion_approve',
    'change_approve',
    'assess_approve',
];

export function ApproveGroups({ todos, tasks, cats, stats, deptNames, onActed, onPickTask }) {
    const [busy, setBusy] = useState(false);
    const [err, setErr] = useState(null);

    const taskById = useMemo(() => new Map((tasks || []).map((x) => [x.id, x])), [tasks]);

    const items = (todos || []).filter((td) => APPROVE_KINDS.includes(td.kind));
    const reads = (todos || []).filter((td) => td.kind === 'read');

    const byCat = useMemo(() => {
        const m = new Map();
        for (const td of items) {
            const tk = taskById.get(td.task_id);
            const cid = tk ? tk.category_id : (td.category_id || 0);
            if (!m.has(cid)) m.set(cid, []);
            m.get(cid).push({ td, tk });
        }
        return [...m.entries()];
    }, [items, taskById]);

    const quickRead = async (stepId) => {
        setBusy(true); setErr(null);
        try {
            await api(`/steps/${stepId}`, {
                method: 'POST',
                body: JSON.stringify({ action: 'read' }),
            });
            onActed();
        } catch (e) {
            setErr(e.message);
        } finally {
            setBusy(false);
        }
    };

    if (!items.length && !reads.length) return null;

    return (
        <div data-testid="sup-approve-groups" style={{ marginBottom: 14 }}>
            {err && <div className="dws-err">{err}</div>}
            {byCat.length > 0 && (
                <CategoryStepAccordion
                    cats={cats}
                    groups={byCat}
                    rates={stats?.rates || {}}
                    deptNames={deptNames}
                    groupTestIdPrefix="sup-approve-group"
                    batchTestIdPrefix="sup-approve-batch"
                    rateTestIdPrefix="sup-approve-rate"
                    fallbackTitle="督办审批事项"
                    getStepId={({ td }) => td.step_id}
                    getCode={({ td }) => td.code}
                    getDeptLabel={({ td }) => td.dept_name || deptNames?.[td.dept_id]}
                    needsScoring={({ td }) => Boolean(td.score_required)}
                    onActed={onActed}
                    renderRow={({ td, tk }, { busy: rowBusy, approveOne }) => (
                        <div key={td.step_id} className="dws-todo" style={{ cursor: 'pointer' }}
                            data-testid={`sup-todo-${td.kind}-${td.step_id}`}
                            onClick={(e) => {
                                if (e.target.tagName === 'BUTTON') return;
                                onPickTask(tk || { id: td.task_id, code: td.code, title: td.title });
                            }}>
                            <Pill tone={TODO_TONES[td.kind] || 'info'}>
                                {TODO_KIND_NAMES[td.kind] || td.kind}
                            </Pill>
                            {td.branch_label && (
                                <Pill tone={td.branch_kind === 'coop' ? 'muted' : 'info'}>
                                    {td.branch_label}{td.dept_name ? `·${td.dept_name}` : ''}
                                </Pill>
                            )}
                            <span className="dws-todo-text">
                                <span className="dws-code">{td.code}</span>{' '}
                                {td.title}
                                {td.role ? `（${STEP_ROLE_NAMES[td.role] || td.role}）` : ''}
                                {td.period_end ? <span className="dws-muted"> · 截止 {td.period_end}</span> : ''}
                                {td.late && <span className="dws-late"> · 未按时反馈</span>}
                            </span>
                            {!td.score_required && (
                                <button type="button" className="dws-mini pri" disabled={rowBusy}
                                    onClick={() => approveOne(td.step_id)}>
                                    通过
                                </button>
                            )}
                            <button type="button" className="dws-mini"
                                onClick={() => onPickTask(tk || { id: td.task_id, code: td.code, title: td.title })}>
                                {td.score_required ? '去四档打分' : '详情'}
                            </button>
                        </div>
                    )} />
            )}

            {reads.length > 0 && (
                <div className="dws-approve-group" data-testid="sup-approve-reads">
                    <div className="dws-approve-head" style={{ cursor: 'default', marginBottom: 6 }}>
                        <b>抄送待阅</b>
                        <span className="dws-count">{reads.length}</span>
                    </div>
                    {reads.map((td) => (
                        <div key={td.step_id} className="dws-todo">
                            <Pill tone="muted">待阅</Pill>
                            <span className="dws-todo-text"><span className="dws-code">{td.code}</span> {td.title}</span>
                            <button type="button" className="dws-mini" disabled={busy} onClick={() => quickRead(td.step_id)}>
                                标为已阅
                            </button>
                        </div>
                    ))}
                </div>
            )}
        </div>
    );
}

export function TodosBlock({
    items, collapsible = false, todosExpanded, setTodosExpanded,
    setMrOpen, setDetailTask, tasks, load,
}) {
    const [ackMsg, setAckMsg] = useState(null);
    const [ackErr, setAckErr] = useState(null);

    const handleAck = async (directiveId, code) => {
        setAckErr(null);
        try {
            await api(`/directives/${directiveId}/ack`, { method: 'POST' });
            setAckMsg(`已确认知晓「${code || ''}」领导最新要求`);
            setTimeout(() => setAckMsg(null), 2400);
            if (load) load();
        } catch (e) {
            setAckErr(e.message || '确认知晓失败，请重试');
        }
    };

    if (!Array.isArray(items) || items.length === 0) {
        return ackMsg ? <div className="dws-info">{ackMsg}</div> : null;
    }
    if (collapsible && !todosExpanded) {
        return (
            <div className="dws-notice-bar" data-testid="sup-todos">
                <Pill tone="warn">待办 {items.length}</Pill>
                <span style={{ color: '#243330', fontWeight: 500 }}>
                    您当前有 {items.length} 项待处理或领导最新要求待知晓事项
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
                <span className="dws-card-title">待我经办与知晓</span>
                <span className="dws-count">{items.length}</span>
                <span style={{ flex: 1 }} />
                {collapsible && (
                    <button type="button" className="dws-mini" onClick={() => setTodosExpanded(false)}>
                        收起
                    </button>
                )}
            </div>
            <div style={{ padding: '4px 16px 12px' }}>
                {ackMsg && <div className="dws-info">{ackMsg}</div>}
                {ackErr && <div className="dws-err">{ackErr}</div>}
                {items.map((td, i) => (
                    <div key={i} className="dws-todo" style={{ cursor: 'pointer' }}
                        data-testid={`sup-todo-${td.kind}-${td.report_id || td.directive_id || td.dept_id || td.task_id}`}
                        onClick={(e) => {
                            if (e.target.tagName === 'BUTTON') return;
                            if (td.kind === 'mr_urge' && td.report_id) {
                                setMrOpen(td.report_id);
                                return;
                            }
                            if (!td.task_id) return;
                            const tk = (tasks || []).find((x) => x.id === td.task_id) || { id: td.task_id, code: td.code, title: td.title };
                            setDetailTask(tk);
                        }}>
                        <Pill tone={TODO_TONES[td.kind] || 'info'}>
                            {TODO_KIND_NAMES[td.kind] || td.kind}
                        </Pill>
                        {td.branch_label && (
                            <Pill tone={td.branch_kind === 'coop' ? 'muted' : 'info'}>
                                {td.branch_label}{td.dept_name ? `·${td.dept_name}` : ''}
                            </Pill>
                        )}
                        <span className="dws-todo-text">
                            {td.kind === 'mr_urge' ? (
                                <span>月报催办：<b>{td.month}</b> · {td.dept_name}</span>
                            ) : (
                                <>
                                    <span className="dws-code">{td.code}</span>{' '}
                                    <span>{td.title}</span>
                                    {td.note && <span style={{ color: '#8A5200' }}> — 「{td.note}」</span>}
                                    {td.period_end && <span className="dws-muted"> · 截止 {td.period_end}</span>}
                                    {td.late && <span className="dws-late"> · 未按时反馈</span>}
                                </>
                            )}
                        </span>
                        {td.kind === 'directive' && (
                            <button type="button" className="dws-mini pri"
                                data-testid={`sup-ack-${td.directive_id}`}
                                onClick={() => handleAck(td.directive_id, td.code)}>
                                确认知晓
                            </button>
                        )}
                        {td.kind === 'mr_urge' && td.report_id && (
                            <button type="button" className="dws-mini pri"
                                onClick={() => setMrOpen(td.report_id)}>
                                编写月报
                            </button>
                        )}
                        {td.task_id && td.kind !== 'directive' && (
                            <button type="button" className="dws-mini pri"
                                onClick={() => {
                                    const tk = (tasks || []).find((x) => x.id === td.task_id) || { id: td.task_id, code: td.code, title: td.title };
                                    setDetailTask(tk);
                                }}>
                                {td.kind === 'branch_assign' ? '去指派'
                                    : td.kind === 'branch_plan' ? '拟定方案'
                                        : td.kind === 'report_fill' ? '去填报' : '查阅'}
                            </button>
                        )}
                    </div>
                ))}
            </div>
        </div>
    );
}

export function TodoView({
    todos, tasks, cats, stats, deptNames, me, today, isLeader,
    statF, fDept, fStatus, ledgerKw, renderFilterBar,
    todosProps, onActed, onPickTask,
}) {
    const [roleTab, setRoleTab] = useState('all'); // 'all' | 'resp' | 'coop'
    const allTodos = Array.isArray(todos) ? todos : [];
    const filteredTodos = allTodos.filter((td) => {
        if (roleTab === 'all') return true;
        if (!td.branch_kind) return true; // 通用待办（最新要求知晓、月报催办、全单汇总终审）常驻不隐藏
        return td.branch_kind === roleTab;
    });

    const fillItems = filteredTodos.filter((td) => !APPROVE_KINDS.includes(td.kind) && td.kind !== 'read');
    const approveAndReadItems = filteredTodos.filter((td) => APPROVE_KINDS.includes(td.kind) || td.kind === 'read');

    const mdepts = new Set([
        ...(me?.member_dept_ids || []),
        ...(me?.dept_admin_of || []),
        ...(me?.dept_head_of || []),
        ...(me?.supervisor_dept_ids || []),
    ]);
    const workTasks = (tasks || []).filter((x) =>
        x.executor === me?.username
        || (x.line_executors || []).includes(me?.username)
        || (x.dept_ids || []).some((d) => mdepts.has(d))
        || (x.assist_ids || []).some((d) => mdepts.has(d)));

    const roleFilteredWork = workTasks.filter((tk) => {
        if (roleTab === 'resp') return (tk.dept_ids || []).some((d) => mdepts.has(d)) || tk.executor === me?.username;
        if (roleTab === 'coop') return (tk.assist_ids || []).some((d) => mdepts.has(d));
        return true;
    });

    // 待办视图不继承台账专属 KPI 指标筛选 statF，杜绝跨页签隐式过滤
    const shownWork = applyFilters(roleFilteredWork, null, stats, fDept, fStatus).filter((tk) => {
        const q = ledgerKw.trim().toLowerCase();
        return !q || `${tk.code || ''} ${tk.title || ''} ${tk.l1_cat || ''} ${tk.progress || ''}`.toLowerCase().includes(q);
    });

    const showDeptTasksCard = workTasks.length > 0 || mdepts.size > 0 || !isLeader;

    return (
        <div data-testid="sup-view-body-todo">
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 10, flexWrap: 'wrap', gap: 8 }}>
                <div className="dws-tabs-sm" data-testid="sup-todo-role-filter">
                    <button type="button" className={roleTab === 'all' ? 'on' : ''} onClick={() => setRoleTab('all')}>
                        全部待办（{allTodos.length}）
                    </button>
                    <button type="button" className={roleTab === 'resp' ? 'on' : ''} onClick={() => setRoleTab('resp')}>
                        主办履约
                    </button>
                    <button type="button" className={roleTab === 'coop' ? 'on' : ''} onClick={() => setRoleTab('coop')}>
                        配合协同
                    </button>
                </div>
            </div>

            {filteredTodos.length === 0 ? (
                <div className="dws-notice-bar" data-testid="sup-todos-empty">
                    <Pill tone="ok">无待办</Pill>
                    <span style={{ color: '#243330', fontWeight: 500 }}>
                        当前筛选视角下没有待您指派、拟定、填报、审核或知晓的事项
                    </span>
                </div>
            ) : (
                <>
                    {fillItems.length > 0 && <TodosBlock {...todosProps} items={fillItems} collapsible={false} />}
                    {approveAndReadItems.length > 0 && (
                        <ApproveGroups
                            todos={approveAndReadItems}
                            tasks={tasks}
                            cats={cats}
                            stats={stats}
                            deptNames={deptNames}
                            onActed={onActed}
                            onPickTask={onPickTask} />
                    )}
                </>
            )}

            {showDeptTasksCard && (
                <div className="dws-card" style={{ marginTop: 12 }}>
                    <div className="dws-card-head static" style={{ gap: 10 }}>
                        <span className="dws-card-title">我承办 / 协办的督办事项</span>
                        <span className="dws-count">{shownWork.length}</span>
                        <span style={{ flex: 1 }} />
                        {renderFilterBar(true)}
                    </div>
                    <CleanTaskTable
                        tasks={shownWork}
                        deptNames={deptNames}
                        cats={cats}
                        today={today}
                        onPickTask={onPickTask} />
                </div>
            )}
        </div>
    );
}
