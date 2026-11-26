// 智慧督办 2.0 驾驶舱底部行动坞（左40%内嵌智能问答 + 右60%重点任务行动卡）与「本周应办」差异化批量审批抽屉
import React, { useMemo, useState } from 'react';
import { api } from '../api.js';
import { STEP_ROLE_NAMES, uNames } from '../constants.js';
import { Button, Drawer, FailLoudBanner, Pill } from '../components/primitives.jsx';

const QA_PRESETS = [
    '哪些部门主办任务存在超期？',
    '各部门配合协同滞后情况如何？',
    '本周有哪些重点督办事项临期？',
];

export function CockpitQA({ scopeParams, filter, roleMode, visibleCatIds, allTasksByCode, onPickTask }) {
    const [q, setQ] = useState('');
    const [lastQ, setLastQ] = useState('');
    const [ans, setAns] = useState(null);
    const [busy, setBusy] = useState(false);
    const [err, setErr] = useState(null);

    const ask = async (questionText) => {
        const text = (questionText ?? q).trim();
        if (!text) return;
        setLastQ(text);
        setBusy(true);
        setErr(null);
        try {
            const b = await api('/cockpit/qa', {
                method: 'POST',
                body: JSON.stringify({
                    question: text,
                    scope: scopeParams?.scope || 'company',
                    view_mode: scopeParams?.view_mode || 'all',
                    leader_mode: scopeParams?.view_mode || 'all',
                    dept_id: scopeParams?.dept_id || undefined,
                    role_mode: roleMode || 'resp',
                    filter: {
                        ...(filter || {}),
                        roleMode: roleMode || 'resp',
                        visibleCatIds: visibleCatIds ? [...visibleCatIds] : undefined,
                    },
                }),
            });
            setAns(b);
        } catch (e) {
            setErr(e.message || '督办智能问答服务异常，请稍后点击重试');
        } finally {
            setBusy(false);
        }
    };

    return (
        <div className="dws-ck-box" data-testid="sup-ck-qa">
            <div className="dws-ck-box-hd">
                <span className="dws-ck-box-t">
                    <span className="dws-ck-dot" />
                    督办智能问答（实时台账穿透）
                </span>
                <span className="dws-muted" style={{ fontSize: 11 }}>引用唯一任务编号直达详情</span>
            </div>

            <div style={{ display: 'flex', gap: 5, flexWrap: 'wrap', marginBottom: 7 }}>
                {QA_PRESETS.map((p) => (
                    <button key={p} type="button" className="dws-mini" disabled={busy}
                        style={{ height: 24, fontSize: 11, padding: '0 8px' }}
                        onClick={() => { setQ(p); ask(p); }}>
                        {p}
                    </button>
                ))}
            </div>

            <form style={{ display: 'flex', gap: 6, marginBottom: 8 }}
                onSubmit={(e) => { e.preventDefault(); ask(q); }}>
                <input className="dws-in sm" style={{ flex: 1 }}
                    data-testid="sup-ck-qa-in"
                    placeholder="输入管理问题，如：技术发展部主办任务进展如何？"
                    value={q}
                    onChange={(e) => setQ(e.target.value)} />
                <button type="submit" className="dws-mini pri" disabled={busy || !q.trim()}
                    data-testid="sup-ck-qa-btn">
                    {busy ? '分析中…' : '提问'}
                </button>
            </form>

            <FailLoudBanner error={err} onRetry={() => ask(lastQ)} busy={busy} testid="sup-ck-qa-err" />

            {ans ? (
                <div className="dws-ck-qa-ans" data-testid="sup-ck-qa-ans">
                    <div style={{ whiteSpace: 'pre-wrap' }}>{ans.answer}</div>
                    {Array.isArray(ans.tasks) && ans.tasks.length > 0 && (
                        <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginTop: 7, paddingTop: 6, borderTop: '1px dashed rgba(128,150,145,0.35)' }}>
                            {ans.tasks.map((tRef) => (
                                <button key={tRef.code} type="button" className="dws-mini"
                                    style={{ height: 24, fontSize: 11 }}
                                    data-testid={`sup-ck-qa-cite-${tRef.code}`}
                                    onClick={() => {
                                        const full = allTasksByCode.get(tRef.code) || tRef;
                                        onPickTask(full);
                                    }}>
                                    <span className="dws-code">{tRef.code}</span>
                                    <span>{(tRef.title || '').slice(0, 14)}</span>
                                </button>
                            ))}
                        </div>
                    )}
                </div>
            ) : !err && (
                <div className="dws-muted" style={{ fontSize: 12, padding: '14px 4px' }}>
                    点击上方快捷问题或输入自然语言，基于当前权限范围实时汇总主办/配合进度并标注超期风险。
                </div>
            )}
        </div>
    );
}

export function PriorityActionCards({
    tasks, pendingSteps, deptNames, me, onPickTask, onDirectiveSent,
}) {
    const [cmdCode, setCmdCode] = useState(null);
    const [cmdText, setCmdText] = useState('');
    const [busy, setBusy] = useState(false);
    const [msg, setMsg] = useState(null);
    const [err, setErr] = useState(null);

    const canDirect = Boolean(
        me?.principal || me?.inspector || (me?.dept_leader_of || []).length > 0,
    );

    const pendingTaskIds = useMemo(
        () => new Set((pendingSteps || []).map((s) => s.task_id)),
        [pendingSteps],
    );

    // 按唯一 code 去重并排序取 Top 4 重点任务行动卡
    const topCards = useMemo(() => {
        const seen = new Set();
        const uniq = [];
        for (const tk of tasks || []) {
            if (!tk.code || seen.has(tk.code) || tk.stage === 'archived') continue;
            seen.add(tk.code);
            uniq.push(tk);
        }
        const scoreOf = (tk) => {
            let w = 0;
            if (pendingTaskIds.has(tk.id)) w += 100;
            if ((tk.overdue_resp_depts || []).length > 0) w += 80;
            if ((tk.lagging_coop_depts || []).length > 0) w += 45;
            if (tk.stage === 'pending_accept') w += 20;
            return w;
        };
        return uniq
            .sort((a, b) => scoreOf(b) - scoreOf(a) || String(a.deadline || '9999').localeCompare(String(b.deadline || '9999')))
            .slice(0, 4);
    }, [tasks, pendingTaskIds]);

    const sendCmd = async (tk) => {
        if (!cmdText.trim()) return;
        setBusy(true); setErr(null); setMsg(null);
        try {
            await api(`/tasks/${tk.id}/directives`, {
                method: 'POST',
                body: JSON.stringify({ note: cmdText.trim() }),
            });
            setCmdCode(null);
            setCmdText('');
            setMsg(`已向「${tk.code}」督办专责及全体执行人同步下达指令`);
            setTimeout(() => setMsg(null), 2600);
            if (onDirectiveSent) onDirectiveSent();
        } catch (e) {
            setErr(e.message);
        } finally {
            setBusy(false);
        }
    };

    return (
        <div className="dws-ck-box" data-testid="sup-ck-prio-box">
            <div className="dws-ck-box-hd">
                <span className="dws-ck-box-t">
                    <span className="dws-ck-dot" />
                    重点关注与行动卡（随图表筛选实时联动）
                </span>
                <span className="dws-muted" style={{ fontSize: 11 }}>Top {topCards.length} 项高优事项</span>
            </div>

            {msg && <div className="dws-info" style={{ margin: '0 0 6px', padding: '5px 10px', fontSize: 11.5 }}>{msg}</div>}
            {err && <div className="dws-err" style={{ margin: '0 0 6px', padding: '5px 10px', fontSize: 11.5 }}>{err}</div>}

            {topCards.length === 0 ? (
                <div className="dws-empty" style={{ padding: '26px 10px' }}>当前筛选视角下暂无在办重点事项</div>
            ) : (
                <div className="dws-prio-grid">
                    {topCards.map((tk) => {
                        const respOverdue = (tk.overdue_resp_depts || []).length > 0;
                        const coopLag = (tk.lagging_coop_depts || []).length > 0;
                        const mainDepts = (tk.dept_ids || []).map((id) => deptNames?.[id] || `#${id}`).join('、');
                        return (
                            <div key={tk.code} className="dws-prio-card" data-testid={`sup-prio-card-${tk.code}`}>
                                <div>
                                    <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 6, marginBottom: 4 }}>
                                        <span className="dws-code">{tk.code}</span>
                                        <div style={{ display: 'flex', gap: 4, flexWrap: 'wrap' }}>
                                            {pendingTaskIds.has(tk.id) && <Pill tone="info">待我签批</Pill>}
                                            {respOverdue && <Pill tone="danger">主办超期</Pill>}
                                            {!respOverdue && coopLag && <Pill tone="warn">配合滞后</Pill>}
                                            {!respOverdue && !coopLag && <Pill tone="ok">主办 {tk.resp_progress_pct ?? 0}%</Pill>}
                                        </div>
                                    </div>
                                    <div className="dws-prio-title" title={tk.title}>{tk.title}</div>
                                    <div className="dws-muted" style={{ fontSize: 11, marginTop: 3 }}>
                                        主办：{mainDepts || '—'} · 时限：{tk.deadline || '待定'}
                                    </div>
                                </div>

                                {cmdCode === tk.code ? (
                                    <div style={{ display: 'flex', gap: 5, marginTop: 4 }} data-testid={`sup-prio-cmd-form-${tk.code}`}>
                                        <input className="dws-in sm" placeholder="输入最新要求（双推专责与执行人）…"
                                            data-testid={`sup-prio-cmd-in-${tk.code}`}
                                            value={cmdText}
                                            onChange={(e) => setCmdText(e.target.value)} />
                                        <button type="button" className="dws-mini pri" disabled={busy || !cmdText.trim()}
                                            data-testid={`sup-prio-cmd-send-${tk.code}`}
                                            onClick={() => sendCmd(tk)}>
                                            发送
                                        </button>
                                        <button type="button" className="dws-mini" onClick={() => setCmdCode(null)}>✕</button>
                                    </div>
                                ) : (
                                    <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 6, marginTop: 2 }}>
                                        {canDirect && (
                                            <button type="button" className="dws-mini"
                                                data-testid={`sup-prio-cmd-${tk.code}`}
                                                onClick={() => { setCmdCode(tk.code); setCmdText(''); }}>
                                                下达指令
                                            </button>
                                        )}
                                        <button type="button" className="dws-mini pri"
                                            data-testid={`sup-prio-detail-${tk.code}`}
                                            onClick={() => onPickTask(tk)}>
                                            查看详情
                                        </button>
                                    </div>
                                )}
                            </div>
                        );
                    })}
                </div>
            )}
        </div>
    );
}

export function WeeklyDueDrawer({
    cats, weeklyDueReports, pendingSteps, tasksByCode, rates, deptNames,
    onClose, onPickTask, onActed,
}) {
    const [collapsed, setCollapsed] = useState({});
    const [busy, setBusy] = useState(false);
    const [err, setErr] = useState(null);

    const catById = useMemo(() => new Map((cats || []).map((c) => [c.id, c])), [cats]);

    // 按类别分组待审批步骤
    const stepsByCat = useMemo(() => {
        const m = new Map();
        for (const s of pendingSteps || []) {
            const cid = s.category_id || 0;
            if (!m.has(cid)) m.set(cid, []);
            m.get(cid).push(s);
        }
        return m;
    }, [pendingSteps]);

    const batchApprove = async (rows) => {
        setBusy(true); setErr(null);
        const failed = [];
        for (const s of rows) {
            if (s.stage === 'completion') {
                failed.push(`${s.code}: 办结销项需逐单四档打分`);
                continue;
            }
            try {
                await api(`/steps/${s.step_id}`, {
                    method: 'POST',
                    body: JSON.stringify({ action: 'approve' }),
                });
            } catch (e) {
                failed.push(`${s.code}: ${e.message}`);
            }
        }
        if (failed.length) setErr(`部分事项需单独处理：${failed.join('；')}`);
        setBusy(false);
        if (onActed) onActed();
    };

    const approveOne = async (stepId) => {
        setBusy(true); setErr(null);
        try {
            await api(`/steps/${stepId}`, {
                method: 'POST',
                body: JSON.stringify({ action: 'approve' }),
            });
            if (onActed) onActed();
        } catch (e) {
            setErr(e.message);
        } finally {
            setBusy(false);
        }
    };

    return (
        <Drawer testid="sup-weekly-due-drawer" kind="wide" width={780}
            title="本周应办与差异化集中签批"
            onClose={onClose}>
            {err && <div className="dws-err">{err}</div>}

            {/* 1. 待我签批事项（周部署逐条展示；月/年度目标折叠展示上报率 + 部门摘要 + 一键批量通过） */}
            <div style={{ marginBottom: 16 }}>
                <div style={{ fontWeight: 700, fontSize: 13.5, marginBottom: 8 }}>
                    一、待我集中签批事项（{(pendingSteps || []).length} 件）
                </div>
                {stepsByCat.size === 0 ? (
                    <div className="dws-notice-bar">当前暂无待您签批的事项</div>
                ) : (
                    [...stepsByCat.entries()].map(([cid, rows]) => {
                        const cat = catById.get(cid);
                        const isWeeklyCat = cat?.config?.default_freq === 'weekly' || (cat?.name || '').includes('周月会');
                        const isOpen = collapsed[cid] === undefined ? isWeeklyCat : !collapsed[cid];
                        const rInfo = (rates || {})[cid] || (rates || {})[String(cid)];
                        const rPct = rInfo && rInfo.total > 0 ? Math.round((rInfo.reported * 100) / rInfo.total) : null;
                        const deptSummary = [...new Set(rows.map((r) => deptNames?.[r.dept_id]).filter(Boolean))].slice(0, 4).join('、');

                        return (
                            <div key={cid} className="dws-approve-group" data-testid={`sup-wk-group-${cid}`}>
                                <div className="dws-approve-head"
                                    onClick={() => setCollapsed({ ...collapsed, [cid]: isOpen })}>
                                    <span className="dws-caret">{isOpen ? '▾' : '▸'}</span>
                                    <b>{cat?.name || '督办事项'}</b>
                                    {rPct !== null && (
                                        <span className="dws-rate">
                                            上报率 {rPct}%（{rInfo.reported}/{rInfo.total}）
                                        </span>
                                    )}
                                    {deptSummary && (
                                        <span className="dws-muted" style={{ fontSize: 12 }}>
                                            涉及：{deptSummary}
                                        </span>
                                    )}
                                    <span className="dws-count">{rows.length} 件待审</span>
                                    <span style={{ flex: 1 }} />
                                    <button type="button" className="dws-mini pri" disabled={busy}
                                        data-testid={`sup-wk-batch-${cid}`}
                                        onClick={(e) => { e.stopPropagation(); batchApprove(rows); }}>
                                        收齐一键批量通过
                                    </button>
                                </div>
                                {isOpen && (
                                    <div style={{ marginTop: 8 }}>
                                        {rows.map((s) => (
                                            <div key={s.step_id} className="dws-todo">
                                                <span className="dws-code">{s.code}</span>
                                                <span className="dws-todo-text">
                                                    {s.title}
                                                    <span className="dws-muted"> · {STEP_ROLE_NAMES[s.role] || s.role}</span>
                                                </span>
                                                {s.stage !== 'completion' && (
                                                    <button type="button" className="dws-mini pri" disabled={busy}
                                                        onClick={() => approveOne(s.step_id)}>
                                                        通过
                                                    </button>
                                                )}
                                                <button type="button" className="dws-mini"
                                                    onClick={() => onPickTask(tasksByCode.get(s.code) || { id: s.task_id, code: s.code, title: s.title })}>
                                                    查阅详情
                                                </button>
                                            </div>
                                        ))}
                                    </div>
                                )}
                            </div>
                        );
                    })
                )}
            </div>

            {/* 2. 本周应交填报单跟踪 */}
            <div>
                <div style={{ fontWeight: 700, fontSize: 13.5, marginBottom: 8 }}>
                    二、本周窗口在途填报单（{(weeklyDueReports || []).length} 份）
                </div>
                {(weeklyDueReports || []).length === 0 ? (
                    <div className="dws-empty">本周暂无待提交或审核中的周期填报单</div>
                ) : (
                    <table className="dws-table">
                        <thead>
                            <tr>
                                <th>任务编号</th>
                                <th>督办事项</th>
                                <th>承办支线</th>
                                <th>截止日</th>
                                <th>状态</th>
                            </tr>
                        </thead>
                        <tbody>
                            {weeklyDueReports.map((r) => (
                                <tr key={r.report_id} className="dws-row"
                                    onClick={() => onPickTask(tasksByCode.get(r.code) || { id: r.task_id, code: r.code, title: r.title })}>
                                    <td><span className="dws-code">{r.code}</span></td>
                                    <td>{r.title}</td>
                                    <td>
                                        <Pill tone={r.branch_kind === 'coop' ? 'muted' : 'info'}>
                                            {r.branch_kind === 'coop' ? '配合' : '主办'}
                                        </Pill>{' '}
                                        {r.dept_name}
                                    </td>
                                    <td>
                                        <span className={r.late ? 'dws-late' : ''}>{r.period_end}</span>
                                    </td>
                                    <td>
                                        <Pill tone={r.state === 'open' ? 'warn' : r.state === 'done' ? 'ok' : 'info'}>
                                            {r.state === 'open' ? '待执行人填报' : r.state === 'done' ? '本期已审结' : '审核流转中'}
                                        </Pill>
                                    </td>
                                </tr>
                            ))}
                        </tbody>
                    </table>
                )}
            </div>
        </Drawer>
    );
}
