// 督办任务详情抽屉与全生命周期原位操作表单（填报、AI起草、审批、批示、变更、相似关联、考核）
import React, { useEffect, useState } from 'react';
import { api } from '../api.js';
import {
    API,
    ASSESS_STATE_NAMES,
    ASSESS_TONES,
    CHANGE_STATE_NAMES,
    CHANGE_TONES,
    LINE_STATUS_NAMES,
    LINE_TONES,
    PERIOD_NAMES,
    REPORT_STATE_NAMES,
    REPORT_STATUS_OPTIONS,
    REP_STATE_TONES,
    SCORE_OPTIONS,
    STAGE_NAMES,
    STAGE_TONES,
    STATUS_TONES,
    STEP_ROLE_NAMES,
    fmtTime,
    levelValue,
    uName,
} from '../constants.js';
import { Button, CustomInput, Drawer, Field, Pill, Section, StepChain } from '../components/primitives.jsx';

function ApproveBox({ step, t, onDone, scoreRequired, principal }) {
    const [comment, setComment] = useState('');
    const [score, setScore] = useState('');
    const [included, setIncluded] = useState(true);
    const [err, setErr] = useState(null);
    const [busy, setBusy] = useState(false);
    const isCompletion = step.stage === 'completion';
    // 主要负责人步：同人合并时按实际审批人识别
    const principalStep = step.stage === 'accept'
        && (step.role === 'principal' || step.approver === principal);
    const act = async (action) => {
        setBusy(true); setErr(null);
        try {
            const body = { action, comment, score };
            if (principalStep && !included) {
                body.included = false;
            }
            await api(`/steps/${step.id}`, {
                method: 'POST',
                body: JSON.stringify(body),
            });
            onDone();
        } catch (e) { setErr(e.message); } finally { setBusy(false); }
    };
    return (
        <div className="dws-subcard" data-testid="sup-approve-box">
            <div className="dws-lab" style={{ marginBottom: 6 }}>
                {t('myStep')}：{STEP_ROLE_NAMES[step.role] || step.role}
                {isCompletion ? `（${t('completionStage')}）` : ''}
            </div>
            {principalStep && (
                <label style={{ display: 'block', fontSize: 13, marginBottom: 6 }}
                    data-testid="sup-include-check">
                    <input type="checkbox" checked={included}
                        onChange={(e) => setIncluded(e.target.checked)} />
                    {' '}{t('includeInSup')}
                </label>
            )}
            {isCompletion && scoreRequired && (
                <Field label={t('score')}>
                    <select className="dws-in" value={score} onChange={(e) => setScore(e.target.value)} data-testid="sup-score">
                        <option value="">{t('pickScore')}</option>
                        {SCORE_OPTIONS.map((o) => <option key={o} value={o}>{o}</option>)}
                    </select>
                </Field>
            )}
            <Field label={t('comment')}>
                <input className="dws-in" value={comment} onChange={(e) => setComment(e.target.value)} />
            </Field>
            {err && <div className="dws-err">{err}</div>}
            <div style={{ display: 'flex', gap: 8 }}>
                <Button variant="primary" disabled={busy} onClick={() => act('approve')} data-testid="sup-approve">{t('approve')}</Button>
                <Button variant="outline" disabled={busy} onClick={() => act('reject')} data-testid="sup-reject">{t('reject')}</Button>
            </div>
        </div>
    );
}

// 配合部门补充本部门进展：不走审批，追加到本部门线（S7）
function DirectiveForm({ task, t, onDone }) {
    const [text, setText] = useState('');
    const [err, setErr] = useState(null);
    const submit = async () => {
        setErr(null);
        try {
            await api(`/tasks/${task.id}/directives`, {
                method: 'POST', body: JSON.stringify({ text }),
            });
            onDone();
        } catch (e) { setErr(e.message); }
    };
    return (
        <div style={{ margin: '8px 0' }} data-testid="sup-directive-form">
            <div style={{ display: 'flex', gap: 6 }}>
                <input className="dws-in" value={text} placeholder={t('directivePh')}
                    onChange={(e) => setText(e.target.value)} />
                <Button variant="outline" onClick={submit}
                    data-testid="sup-directive-add">{t('addDirective')}</Button>
            </div>
            {err && <span className="dws-err"> {err}</span>}
        </div>
    );
}

function NoteForm({ task, line, t, onDone }) {
    const [note, setNote] = useState('');
    const [err, setErr] = useState(null);
    const [busy, setBusy] = useState(false);
    const submit = async () => {
        setBusy(true); setErr(null);
        try {
            await api(`/tasks/${task.id}/notes`, {
                method: 'POST',
                body: JSON.stringify({ note, dept_id: line?.dept_id }),
            });
            onDone();
        } catch (e) { setErr(e.message); } finally { setBusy(false); }
    };
    return (
        <div data-testid="sup-note-form" style={{ marginTop: 6 }}>
            <div style={{ display: 'flex', gap: 6 }}>
                <input className="dws-in" value={note} placeholder={t('assistNotePh')}
                    data-testid="sup-note-input"
                    onChange={(e) => setNote(e.target.value)} />
                <button className="dws-mini" disabled={busy || !note.trim()}
                    onClick={submit} data-testid="sup-note-submit">
                    {t('assistNote')}
                </button>
            </div>
            {err && <div className="dws-err">{err}</div>}
        </div>
    );
}

// 变更/延期申请（S9）：部门线执行人对本线提出新标准或新时限，
// 至少填一项 + 理由必填；走类别 change.steps 审批
function ChangeForm({ task, line, t, onDone }) {
    const [form, setForm] = useState({
        new_criteria: '', new_deadline: '', reason: '',
    });
    const [err, setErr] = useState(null);
    const [busy, setBusy] = useState(false);
    const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });
    const submit = async () => {
        setBusy(true); setErr(null);
        try {
            await api(`/tasks/${task.id}/changes`, {
                method: 'POST',
                body: JSON.stringify({ ...form, dept_id: line.dept_id }),
            });
            onDone();
        } catch (e) { setErr(e.message); } finally { setBusy(false); }
    };
    return (
        <div className="dws-subcard" data-testid={`sup-change-form-${line.dept_id}`}>
            <div className="dws-lab" style={{ marginBottom: 8 }}>
                {line.dept_name} · {t('submitChange')}
            </div>
            <Field label={t('newCriteria')}>
                <input className="dws-in" value={form.new_criteria}
                    data-testid="sup-change-criteria"
                    onChange={set('new_criteria')} />
            </Field>
            <Field label={t('newDeadline')}>
                <input type="date" className="dws-in" value={form.new_deadline}
                    data-testid="sup-change-deadline"
                    onChange={set('new_deadline')} />
            </Field>
            <Field label={`${t('changeReason')} *`}>
                <input className="dws-in" value={form.reason}
                    data-testid="sup-change-reason"
                    onChange={set('reason')} />
            </Field>
            {err && <div className="dws-err">{err}</div>}
            <Button variant="primary" disabled={busy}
                onClick={submit} data-testid="sup-change-submit">
                {t('submitChange')}
            </Button>
        </div>
    );
}

// 查阅步骤：进待阅不卡流程，点"已阅"消失
function ReadBox({ step, t, onDone }) {
    const [busy, setBusy] = useState(false);
    const [err, setErr] = useState(null);
    const mark = async () => {
        setBusy(true); setErr(null);
        try {
            await api(`/steps/${step.id}`, {
                method: 'POST', body: JSON.stringify({ action: 'read' }),
            });
            onDone();
        } catch (e) { setErr(e.message); } finally { setBusy(false); }
    };
    return (
        <div data-testid="sup-read-box" style={{ margin: '8px 0' }}>
            {err && <div className="dws-err">{err}</div>}
            <Button variant="outline" disabled={busy} onClick={mark} data-testid="sup-read">{t('markRead')}</Button>
        </div>
    );
}


function SimilarBox({ task, t, onDone }) {
    const cands = task.similar_candidates || [];
    const links = task.links || [];
    const [other, setOther] = useState('');
    return (
        <div data-testid="sup-similar" style={{ marginTop: 8 }}>
            <Section>{t('similar')}</Section>
            {cands.map((c) => (
                <div key={c.id} data-testid={`sup-sim-${c.id}`}
                    className="dws-todo">
                    <span className="dws-code">{c.other_code || `#${c.other_id}`}</span>
                    <span className="dws-todo-text">{c.reason}</span>
                    <button className="dws-mini"
                        data-testid={`sup-sim-ok-${c.id}`}
                        onClick={() => api(
                            `/tasks/${task.id}/similar/${c.other_id}`, {
                                method: 'POST',
                                body: JSON.stringify({ action: 'confirm' }),
                            }).then(onDone)}>{t('simConfirm')}</button>
                    <button className="dws-mini"
                        data-testid={`sup-sim-no-${c.id}`}
                        onClick={() => api(
                            `/tasks/${task.id}/similar/${c.other_id}`, {
                                method: 'POST',
                                body: JSON.stringify({ action: 'dismiss' }),
                            }).then(onDone)}>{t('simDismiss')}</button>
                </div>
            ))}
            {links.map((l) => (
                <div key={l.task_id} data-testid={`sup-linked-${l.task_id}`}
                    className="dws-todo">
                    <span className="dws-todo-text">
                        {t('linked')} <span className="dws-code">{l.code || `#${l.task_id}`}</span> {l.title}
                    </span>
                    <button className="dws-mini"
                        data-testid={`sup-unlink-${l.task_id}`}
                        onClick={() => api(`/tasks/${task.id}/links/${l.task_id}`, {
                            method: 'DELETE',
                        }).then(onDone)}>{t('unlink')}</button>
                </div>
            ))}
            <div style={{ display: 'flex', gap: 6, marginTop: 6 }}>
                <input className="dws-in" style={{ width: 160 }} placeholder={t('linkById')}
                    value={other} data-testid="sup-link-input"
                    onChange={(e) => setOther(e.target.value)} />
                <button className="dws-mini" data-testid="sup-link-add"
                    onClick={() => api(`/tasks/${task.id}/links`, {
                        method: 'POST',
                        body: JSON.stringify(
                            /^\d+$/.test(other.trim())
                                ? { other_id: Number(other.trim()) }
                                : { other_code: other.trim() }),
                    }).then(onDone).catch(() => {})}>{t('linkAdd')}</button>
            </div>
        </div>
    );
}

function AssessForm({ task, t, onDone, onClose }) {
    const [note, setNote] = useState('');
    const [file, setFile] = useState(null);
    const [err, setErr] = useState(null);
    const submit = async () => {
        setErr(null);
        let fileData = null;
        if (file) {
            const buf = await file.arrayBuffer();
            const bytes = new Uint8Array(buf);
            let bin = '';
            for (let i = 0; i < bytes.length; i += 8192) {
                bin += String.fromCharCode(...bytes.subarray(i, i + 8192));
            }
            fileData = btoa(bin);
        }
        try {
            await api(`/tasks/${task.id}/assess`, {
                method: 'POST',
                body: JSON.stringify({
                    note, file_name: file ? file.name : null,
                    file_data: fileData,
                }),
            });
            setNote(''); setFile(null); onDone();
        } catch (e) { setErr(e.message); }
    };
    return (
        <div className="dws-subcard" data-testid="sup-assess-form">
            <div className="dws-lab" style={{ marginBottom: 8 }}>{t('assessGo')}</div>
            <Field label={t('assessNote')}>
                <input className="dws-in" value={note} data-testid="sup-assess-note"
                    onChange={(e) => setNote(e.target.value)} />
            </Field>
            <Field label="附件">
                <input type="file" className="dws-in" data-testid="sup-assess-file"
                    onChange={(e) => setFile(e.target.files[0] || null)} />
            </Field>
            {err && <div className="dws-err">{err}</div>}
            <div style={{ display: 'flex', gap: 8 }}>
                <Button variant="primary" onClick={submit}
                    data-testid="sup-assess-submit">{t('assessGo')}</Button>
                <Button variant="outline" onClick={onClose}>{t('cancel')}</Button>
            </div>
        </div>
    );
}

function ReportForm({ report, t, directive, hideDirective, links, prior, onDone }) {
    const [form, setForm] = useState(() => {
        const base = {
            report_status: '推进中', progress_note: '',
            progress_pct: '', delay_note: '',
        };
        if (!report.draft) return base;
        try {
            const d = JSON.parse(report.draft);
            for (const k of Object.keys(base)) {
                if (d[k] !== undefined && d[k] !== null) base[k] = String(d[k]);
            }
        } catch (e) { /* 坏草稿按空白处理 */ }
        return base;
    });
    const [err, setErr] = useState(null);
    const [busy, setBusy] = useState(false);
    const [drafting, setDrafting] = useState(false);
    // 原位智能起草：直接调用督办后端走模型网关生成本期进展回填当前表单，不跳转会话页
    const askAgent = async () => {
        setDrafting(true); setErr(null);
        try {
            const b = await api(`/reports/${report.id}/ai-draft`, { method: 'POST', body: '{}' });
            const d = b.draft || {};
            setForm((prev) => ({
                ...prev,
                report_status: d.report_status || prev.report_status,
                progress_note: d.progress_note || prev.progress_note,
                progress_pct: d.progress_pct != null ? String(d.progress_pct) : prev.progress_pct,
                delay_note: d.delay_note || prev.delay_note,
            }));
        } catch (e) {
            setErr(e.message || '智能起草失败');
        } finally {
            setDrafting(false);
        }
    };
    const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });
    const submit = async () => {
        setBusy(true); setErr(null);
        try {
            await api(`/reports/${report.id}/submit`, {
                method: 'POST',
                body: JSON.stringify({
                    ...form,
                    progress_pct: form.progress_pct === '' ? null : Number(form.progress_pct),
                }),
            });
            onDone();
        } catch (e) { setErr(e.message); } finally { setBusy(false); }
    };
    // S24「带入上期」：进展大多是增量，复制上期改一改是常态
    const fillPrior = () => setForm({
        ...form,
        report_status: prior.report_status || '推进中',
        progress_note: prior.progress_note || form.progress_note,
        progress_pct: prior.progress_pct != null
            ? String(prior.progress_pct) : form.progress_pct,
        delay_note: prior.delay_note || '',
    });
    return (
        <div className="dws-subcard" data-testid="sup-report-form">
            <div style={{ fontWeight: 600, marginBottom: 6, display: 'flex', gap: 8, alignItems: 'center' }}>
                {t('reportTitle')} {report.period_start} ~ {report.period_end}
                {report.late && <Pill tone="danger">{t('late')}</Pill>}
                <span style={{ flex: 1 }} />
                {prior && prior.progress_note != null && (
                    <button className="dws-mini" type="button"
                        data-testid="sup-prior"
                        onClick={fillPrior}>{t('fillPrior')}</button>
                )}
            </div>
            {(links || []).map((l) => l.latest && (
                <div key={l.task_id} className="dws-info" data-testid={`sup-link-${l.task_id}`}>
                    {t('linkedLatest')} {l.title}（{l.code}）：
                    {l.latest.progress_note}
                    {l.latest.progress_pct != null && ` ${l.latest.progress_pct}%`}
                    <button className="dws-mini" style={{ marginLeft: 8 }}
                        data-testid={`sup-cite-${l.task_id}`}
                        onClick={() => setForm({
                            ...form,
                            progress_note: l.latest.progress_note || form.progress_note,
                            progress_pct: l.latest.progress_pct != null
                                ? String(l.latest.progress_pct) : form.progress_pct,
                        })}>{t('cite')}</button>
                </div>
            ))}
            {directive && !hideDirective && (
                <div className="dws-directive" data-testid="sup-report-directive">
                    {t('directiveBy')}（{STEP_ROLE_NAMES[directive.role] || directive.role} {uName(directive.author)}）：{directive.text}
                    <span className="dws-muted"> {fmtTime(directive.created_at)}</span>
                </div>
            )}
            <Field label={t('reportStatus')}>
                <select className="dws-in" value={form.report_status} onChange={set('report_status')} data-testid="sup-report-status">
                    {REPORT_STATUS_OPTIONS.map((o) => <option key={o} value={o}>{o}</option>)}
                </select>
            </Field>
            <Field label={t('progressNote')}><textarea className="dws-in" value={form.progress_note} onChange={set('progress_note')} data-testid="sup-progress-note" /></Field>
            <Field label={t('progressPct')}><input type="number" min="0" max="100" className="dws-in" value={form.progress_pct} onChange={set('progress_pct')} /></Field>
            {form.report_status === '延期' && (
                <Field label={t('delayNote')}><textarea className="dws-in" value={form.delay_note} onChange={set('delay_note')} data-testid="sup-delay-note" /></Field>
            )}
            {err && <div className="dws-err">{err}</div>}
            <div style={{ display: 'flex', gap: 8 }}>
                <Button variant="primary" disabled={busy || drafting} onClick={submit} data-testid="sup-report-submit">{t('reportSubmit')}</Button>
                <Button variant="outline" disabled={busy || drafting} onClick={askAgent}
                    data-testid="sup-report-draft-by-agent">{drafting ? '起草中…' : '智能起草'}</Button>
            </div>
        </div>
    );
}



export function TaskDetail({ task, me, t, cat, onChanged, today }) {
    const [detail, setDetail] = useState(null);
    const [assessOpen, setAssessOpen] = useState(false);
    const [editing, setEditing] = useState(false);
    const [editForm, setEditForm] = useState(null);
    const [editDepts, setEditDepts] = useState([]);
    const [editErr, setEditErr] = useState(null);
    const [editBusy, setEditBusy] = useState(false);
    const load = () => api(`/tasks/${task.id}`).then(setDetail).catch(() => {});
    useEffect(() => { load(); }, [task.id]);
    if (!detail) return <div className="dws-muted">{t('loading')}</div>;
    const canEditTask = !!(me && (me.inspector || me.sup_admin || me.platform_admin));
    const startEdit = () => {
        const respIds = (detail.dept_lines || []).filter((l) => l.kind === 'resp').map((l) => l.dept_id);
        const assistIds = (detail.dept_lines || []).filter((l) => l.kind === 'assist').map((l) => l.dept_id);
        setEditForm({
            title: detail.title || '',
            deadline: detail.deadline || '',
            status: detail.status || '推进中',
            feedback_freq: detail.feedback_freq || '',
            accept_criteria: detail.accept_criteria || '',
            remark: detail.remark || '',
            included: detail.included !== false,
            dept_ids: respIds.length ? respIds : (detail.dept_id ? [detail.dept_id] : []),
            assist_ids: assistIds,
        });
        setEditErr(null);
        setEditing(true);
        fetch('/services/supervision/api/org', { credentials: 'same-origin' })
            .then((r) => (r.ok ? r.json() : null))
            .then((b) => { if (b && b.departments) setEditDepts(b.departments.filter((d) => d.enabled)); })
            .catch(() => {});
    };
    const saveEdit = async () => {
        setEditBusy(true); setEditErr(null);
        try {
            await api(`/tasks/${detail.id}`, {
                method: 'PATCH',
                body: JSON.stringify(editForm),
            });
            setEditing(false);
            load();
            onChanged();
        } catch (e) { setEditErr(e.message || '保存失败'); }
        finally { setEditBusy(false); }
    };
    const delTask = async () => {
        if (!window.confirm(`确认删除任务「${detail.title}」？删除后不可恢复。`)) return;
        setEditBusy(true); setEditErr(null);
        try {
            await api(`/tasks/${detail.id}`, { method: 'DELETE' });
            setEditing(false);
            onChanged();
        } catch (e) { setEditErr(e.message || '删除失败'); }
        finally { setEditBusy(false); }
    };
    const steps = detail.steps || [];
    // 落实环节最新一轮
    const acceptSteps = steps.filter((s) => s.stage === 'accept');
    // 轮次按部门线算——A 线重提到第 2 轮不盖掉 B 线还在的第 1 轮
    const accMax = new Map();
    for (const st of acceptSteps) {
        const k = st.dept_id || 0;
        accMax.set(k, Math.max(accMax.get(k) || 0, st.round));
    }
    const curAccept = acceptSteps.filter(
        (s) => s.round === accMax.get(s.dept_id || 0));
    // 未结填报（旧期 open/flow 与新一期可并存）：逐期渲染 +
    // 各自最新一轮审批，旧期也能补填/补批
    const rep = detail.current_report;
    const openReps = detail.open_reports || (rep ? [rep] : []);
    const directives = detail.directives || [];
    const latestDir = directives.length
        ? directives[directives.length - 1] : null;
    const canDirect = me && (
        [detail.lead_leader, detail.issue_leader, detail.principal]
            .includes(me.username)
        || (detail.dept_lines || [])
            .some((l) => l.lead_leader === me.username));
    const repRounds = openReps.map((rp) => {
        const rs = steps.filter(
            (s) => s.stage === 'report' && s.report_id === rp.id);
        const rr = Math.max(0, ...rs.map((s) => s.round));
        return { rep: rp, cur: rs.filter((s) => s.round === rr) };
    });
    const curRep = repRounds.flatMap((x) => x.cur);
    // 销项环节最新一轮（含查阅步骤）
    const compSteps = steps.filter((s) => s.stage === 'completion');
    const compRound = Math.max(0, ...compSteps.map((s) => s.round));
    const curComp = compSteps.filter((s) => s.round === compRound);
    const curChange = steps.filter(
        (s) => s.stage === 'change' && s.status === 'active');
    const curAssess = steps.filter(
        (s) => s.stage === 'assess' && s.status === 'active');
    const allCur = [...curAccept, ...curRep, ...curComp, ...curChange, ...curAssess];
    const myActiveStep = allCur.find(
        (s) => s.kind !== 'read' && s.status === 'active' &&
            s.approver === me?.username,
    );
    const isLastCompApprove = myActiveStep &&
        myActiveStep.stage === 'completion' &&
        !curComp.some(
            (s) => s.kind === 'approve' &&
                s.step_no > myActiveStep.step_no,
        );
    const myReadStep = allCur.find(
        (s) => s.kind === 'read' && s.status === 'active' &&
            s.approver === me?.username,
    );
    const lines = detail.dept_lines || [];
    const respLines = lines.filter((l) => l.kind === 'resp');
    const assistLines = lines.filter((l) => l.kind === 'assist');
    const multi = lines.length > 1;
    const myMemberDepts = me?.member_dept_ids || [];
    const reportable = (rp) =>
        rp.status === 'open' && (detail.executor === me?.username || myMemberDepts.includes(rp.dept_id));
    // 我可补充进展的配合部门线：mine 是后端按
    // admin+head 算的（负责人也有补充权）
    const noteLines = assistLines.filter((l) => l.mine);
    // 我可申请变更的责任线：线已生效 + 我是该线执行人 + 无在途申请
    const changes = detail.changes || [];
    const changeLines = respLines.filter(
        (l) => l.status === 'active' &&
            (l.executor === me?.username ||
                myMemberDepts.includes(l.dept_id) ||
                (me?.dept_admin_of || []).includes(l.dept_id) ||
                (me?.dept_head_of || []).includes(l.dept_id)) &&
            !changes.some(
                (c) => c.dept_id === l.dept_id && c.status === 'flow'),
    );
    const lineName = (d) =>
        (lines.find((l) => l.dept_id === d) || {}).dept_name || d;
    const lineSteps = (d) => {
        const acc = steps.filter(
            (s) => s.stage === 'accept' && s.dept_id === d);
        const r = Math.max(0, ...acc.map((s) => s.round));
        return acc.filter((s) => s.round === r);
    };
    const repStepsOf = (rid) => {
        const rs = steps.filter(
            (s) => s.stage === 'report' && s.report_id === rid);
        const rr = Math.max(0, ...rs.map((x) => x.round));
        return rs.filter((x) => x.round === rr);
    };
    const repReportContent = (rp) => rp.submitted_by && (
        <div data-testid={`sup-report-content-${rp.id}`} style={{ marginTop: 4 }}>
            <Pill tone={STATUS_TONES[rp.report_status] || 'info'}
                style={{ marginRight: 6 }}>{rp.report_status}</Pill>
            {rp.progress_pct != null && <>· {rp.progress_pct}%{' '}</>}
            {rp.progress_note && <>{rp.progress_note}{' '}</>}
            {rp.delay_note && <>· {t('delayNote')}：{rp.delay_note}{' '}</>}
            <span className="dws-muted">
                （{uName(rp.submitted_by)} · {fmtTime(rp.submitted_at)}）
            </span>
        </div>
    );
    return (
        <div data-testid={`sup-detail-${task.id}`}>
            <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
                <span className="dws-code">{t('code')} {detail.code}</span>
                <span className="dws-muted" style={{ fontSize: 12 }}>{t('seq')} {detail.seq} · {detail.category_name}</span>
                <Pill tone={STAGE_TONES[detail.stage] || 'muted'}
                    testid="sup-stage">{STAGE_NAMES[detail.stage] || detail.stage}</Pill>
                {detail.included === false && (
                    <Pill tone="warn" testid="sup-not-included">〔{t('notIncluded')}〕</Pill>
                )}
                <span style={{ flex: 1 }} />
                {canEditTask && !editing && (
                    <button type="button" className="dws-mini" data-testid="sup-task-edit-btn" onClick={startEdit}>
                        调整任务
                    </button>
                )}
            </div>
            {editing && editForm && (
                <div className="dws-subcard" style={{ marginTop: 10 }} data-testid="sup-task-edit-form">
                    <div style={{ fontWeight: 600, marginBottom: 8 }}>调整任务属性</div>
                    <Field label={t('title')}>
                        <textarea className="dws-in" value={editForm.title}
                            onChange={(e) => setEditForm({ ...editForm, title: e.target.value })} />
                    </Field>
                    <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(160px,1fr))', gap: 8 }}>
                        <Field label={t('deadline')}>
                            <input type="date" className="dws-in" value={editForm.deadline}
                                onChange={(e) => setEditForm({ ...editForm, deadline: e.target.value })} />
                        </Field>
                        <Field label={t('reportStatus')}>
                            <select className="dws-in" value={editForm.status}
                                onChange={(e) => setEditForm({ ...editForm, status: e.target.value })}>
                                {REPORT_STATUS_OPTIONS.map((o) => <option key={o} value={o}>{o}</option>)}
                            </select>
                        </Field>
                        <Field label={t('feedbackFreq')}>
                            <input className="dws-in" placeholder="如：每周五 / 每月25日" value={editForm.feedback_freq}
                                onChange={(e) => setEditForm({ ...editForm, feedback_freq: e.target.value })} />
                        </Field>
                    </div>
                    {editDepts.length > 0 && (
                        <>
                            <Field label="责任部门（可多选）">
                                <div>
                                    {editDepts.map((d) => {
                                        const on = editForm.dept_ids.includes(d.id);
                                        return (
                                            <label key={d.id} className={`dws-chip ${on ? 'on' : ''}`}>
                                                <input type="checkbox" checked={on} onChange={() => setEditForm({
                                                    ...editForm,
                                                    dept_ids: on
                                                        ? editForm.dept_ids.filter((x) => x !== d.id)
                                                        : [...editForm.dept_ids, d.id],
                                                })} />
                                                {d.name}
                                            </label>
                                        );
                                    })}
                                </div>
                            </Field>
                            <Field label="配合部门（可选）">
                                <div>
                                    {editDepts.map((d) => {
                                        const on = editForm.assist_ids.includes(d.id);
                                        return (
                                            <label key={d.id} className={`dws-chip ${on ? 'on' : ''}`}>
                                                <input type="checkbox" checked={on} onChange={() => setEditForm({
                                                    ...editForm,
                                                    assist_ids: on
                                                        ? editForm.assist_ids.filter((x) => x !== d.id)
                                                        : [...editForm.assist_ids, d.id],
                                                })} />
                                                {d.name}
                                            </label>
                                        );
                                    })}
                                </div>
                            </Field>
                        </>
                    )}
                    <Field label={t('acceptCriteria')}>
                        <textarea className="dws-in" value={editForm.accept_criteria}
                            onChange={(e) => setEditForm({ ...editForm, accept_criteria: e.target.value })} />
                    </Field>
                    <Field label={t('remark')}>
                        <input className="dws-in" value={editForm.remark}
                            onChange={(e) => setEditForm({ ...editForm, remark: e.target.value })} />
                    </Field>
                    <label className={`dws-chip ${editForm.included ? 'on' : ''}`}>
                        <input type="checkbox" checked={editForm.included}
                            onChange={(e) => setEditForm({ ...editForm, included: e.target.checked })} />
                        纳入督办统计
                    </label>
                    {editErr && <div className="dws-err">{editErr}</div>}
                    <div style={{ display: 'flex', gap: 8, marginTop: 8 }}>
                        <Button variant="primary" disabled={editBusy} onClick={saveEdit} data-testid="sup-task-edit-save">
                            {editBusy ? '保存中…' : '保存修改'}
                        </Button>
                        <Button variant="outline" disabled={editBusy} onClick={() => setEditing(false)}>取消</Button>
                        <span style={{ flex: 1 }} />
                        <button type="button" className="dws-mini" style={{ color: '#C9352B', borderColor: '#E9B1AD' }}
                            disabled={editBusy} onClick={delTask} data-testid="sup-task-delete">
                            删除任务
                        </button>
                    </div>
                </div>
            )}
            <div style={{ background: '#F8FAFA', border: '1px solid #E8EEEC', borderRadius: 8, padding: '10px 14px', marginTop: 10 }}>
                <div className="dws-kv" style={{ margin: 0 }}>
                    <div><span className="dws-kv-k">{t('deptAdmin')}：</span>{uName(detail.dept_admin)}</div>
                    <div><span className="dws-kv-k">{t('deptHead')}：</span>{uName(detail.dept_head)}</div>
                    <div><span className="dws-kv-k">{t('issueLeader')}：</span>{uName(detail.issue_leader)}</div>
                    <div><span className="dws-kv-k">{t('principal')}：</span>{uName(detail.principal)}</div>
                    <div><span className="dws-kv-k">{t('executor')}：</span>{uName(detail.executor)}</div>
                    <div><span className="dws-kv-k">{t('feedbackFreq')}：</span>{detail.feedback_freq || '—'}</div>
                </div>
                {detail.accept_criteria && (
                    <div style={{ fontSize: 12.5, marginTop: 8, paddingTop: 8, borderTop: '1px solid #ECEFEF' }}>
                        <span className="dws-kv-k">{t('acceptCriteria')}：</span>{detail.accept_criteria}
                    </div>
                )}
                {(cat?.config?.levels || []).length > 0 && (detail.classify || []).some(Boolean) && (
                    <div data-testid="sup-classify" style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginTop: 8 }}>
                        {cat.config.levels.map((lv, i) => detail.classify[i] ? (
                            <span key={i} className="dws-pill muted">
                                {lv.name}：{detail.classify[i]}
                            </span>
                        ) : null)}
                    </div>
                )}
                {(cat?.config?.custom_fields || []).length > 0 && (
                    <div data-testid="sup-extra" style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginTop: 8 }}>
                        {cat.config.custom_fields.map((fd) => (
                            <span key={fd.key} className="dws-pill muted">
                                {fd.label}：{detail.extra?.[fd.key] ?? '—'}
                            </span>
                        ))}
                    </div>
                )}
                <div className="dws-muted" style={{ fontSize: 11.5, marginTop: 8 }}>
                    {t('created')}：{uName(detail.created_by)} · {fmtTime(detail.created_at)}
                </div>
            </div>
            {(directives.length > 0 || canDirect) && (
                <div style={{ marginTop: 12 }} data-testid="sup-directives">
                    <Section>{t('directives')}</Section>
                    {directives.map((d) => (
                        <div key={d.id} className="dws-directive"
                            data-testid={`sup-directive-${d.id}`}>
                            <b>{STEP_ROLE_NAMES[d.role] || d.role} {uName(d.author)}</b>
                            <span className="dws-muted">（{fmtTime(d.created_at)}）</span>
                            ：{d.text}
                        </div>
                    ))}
                    {canDirect && <DirectiveForm task={detail} t={t}
                        onDone={() => { load(); onChanged(); }} />}
                </div>
            )}
            {multi && (
                <div data-testid="sup-dept-lines" style={{ marginTop: 10 }}>
                    {lines.map((l) => (
                        <div key={l.dept_id} data-testid={`sup-line-${l.dept_id}`}
                            className="dws-subcard">
                            <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
                                <b>{l.dept_name || l.dept_id}</b>
                                {l.kind === 'assist' && <Pill tone="muted">{t('assistDept')}</Pill>}
                                <Pill tone={LINE_TONES[l.status] || 'muted'}>
                                    {LINE_STATUS_NAMES[l.status] || l.status}
                                </Pill>
                                {l.executor && <span className="dws-muted" style={{ fontSize: 12 }}>{t('executor')}：{uName(l.executor)}</span>}
                            </div>
                            {l.accept_criteria && <div style={{ fontSize: 12, marginTop: 4 }}>
                                <span className="dws-kv-k">{t('acceptCriteria')}：</span>{l.accept_criteria}
                            </div>}
                            {(l.open_reports || []).map((rp) => {
                                const canFill = rp.status === 'open' && (l.executor === me?.username || myMemberDepts.includes(l.dept_id));
                                return (
                                    <div key={rp.id} style={{ fontSize: 12, marginTop: 8 }}
                                        data-testid={`sup-line-rep-${l.dept_id}-${rp.id}`}>
                                        {!canFill && (
                                            <div>
                                                {t('currentReport')}：{rp.period_start} ~ {rp.period_end}{' '}
                                                <Pill tone={REP_STATE_TONES[rp.status] || 'muted'} style={{ marginRight: 4 }}>
                                                    {REPORT_STATE_NAMES[rp.status] || rp.status}
                                                </Pill>
                                                {rp.late && <Pill tone="danger">{t('late')}</Pill>}
                                            </div>
                                        )}
                                        {repReportContent(rp)}
                                        <StepChain steps={repStepsOf(rp.id)} t={t}
                                            testid={`sup-line-rep-steps-${rp.id}`} />
                                        {canFill && (
                                            <ReportForm report={rp} t={t}
                                                prior={l.prior}
                                                directive={latestDir}
                                                hideDirective={directives.length > 0}
                                                links={detail.links}
                                                onDone={() => { load(); onChanged(); }} />
                                        )}
                                    </div>
                                );
                            })}
                            {!l.open_reports?.length && l.current_report && (
                                <div style={{ fontSize: 12, marginTop: 6 }} data-testid={`sup-line-rep-${l.dept_id}`}>
                                    {t('currentReport')} ~{l.current_report.period_end}{' '}
                                    <Pill tone={REP_STATE_TONES[l.current_report.status] || 'muted'}>
                                        {REPORT_STATE_NAMES[l.current_report.status] || l.current_report.status}
                                    </Pill>
                                    {l.current_report.late && <Pill tone="danger">{t('late')}</Pill>}
                                    {repReportContent(l.current_report)}
                                </div>
                            )}
                            <StepChain steps={lineSteps(l.dept_id)} t={t}
                                testid={`sup-line-steps-${l.dept_id}`} />
                            {(l.notes || []).map((n, i) => (
                                <div key={i} className="dws-muted" style={{ fontSize: 12, marginTop: 4 }}
                                    data-testid={`sup-note-${l.dept_id}-${i}`}>
                                    {uName(n.author)}：{n.note}
                                </div>
                            ))}
                            {noteLines.includes(l) && (
                                <NoteForm task={detail} line={l} t={t}
                                    onDone={() => { load(); onChanged(); }} />)}
                            {changeLines.includes(l) && (
                                <ChangeForm task={detail} line={l}
                                    t={t} onDone={() => { load(); onChanged(); }} />)}
                        </div>
                    ))}
                </div>
            )}
            {!multi && <StepChain steps={curAccept} t={t} testid="sup-steps" />}
            {!multi && repRounds.map(({ rep: rp, cur }) => {
                const canFill = reportable(rp);
                return (
                    <div key={rp.id} style={{ marginTop: 10 }} data-testid={`sup-report-${rp.id}`}>
                        {!canFill && (
                            <div>
                                {t('currentReport')}：{rp.period_start} ~ {rp.period_end}{' '}
                                <Pill tone={REP_STATE_TONES[rp.status] || 'muted'} style={{ marginRight: 4 }}>
                                    {REPORT_STATE_NAMES[rp.status] || rp.status}
                                </Pill>
                                {rp.late && <Pill tone="danger">{t('late')}</Pill>}
                                {rp.held_by && <span className="dws-muted"> · {t('heldBy')}：{uName(rp.held_by)}</span>}
                            </div>
                        )}
                        {repReportContent(rp)}
                        <StepChain steps={cur} t={t} testid={`sup-report-steps-${rp.id}`} />
                        {canFill && <ReportForm report={rp} t={t} links={detail.links}
                            directive={latestDir} hideDirective={directives.length > 0}
                            prior={(detail.last_submitted || {})[rp.dept_id]}
                            onDone={() => { load(); onChanged(); }} />}
                    </div>
                );
            })}
            {rep && !multi && rep.status === 'done' && !openReps.some((o) => o.id === rep.id) && (
                <div style={{ marginTop: 8 }} data-testid="sup-current-report">
                    {t('currentReport')}：{rep.period_start} ~ {rep.period_end}{' '}
                    <Pill tone={REP_STATE_TONES[rep.status] || 'muted'}
                        style={{ marginRight: 4 }}>
                        {REPORT_STATE_NAMES[rep.status] || rep.status}
                    </Pill>
                    {rep.late && <Pill tone="danger">{t('late')}</Pill>}
                    {rep.held_by && <span className="dws-muted"> · {t('heldBy')}：{uName(rep.held_by)}</span>}
                    {repReportContent(rep)}
                </div>
            )}
            {curComp.length > 0 && (
                <div style={{ marginTop: 6 }} data-testid="sup-completion">
                    <Section>{t('completionStage')}</Section>
                </div>
            )}
            <StepChain steps={curComp} t={t} testid="sup-completion-steps" />
            {detail.score && (
                <div style={{ marginTop: 4 }}>{t('score')}：
                    <Pill tone="ok" style={{ marginLeft: 4 }}>{detail.score}</Pill>
                </div>
            )}
            {changes.length > 0 && (
                <div data-testid="sup-changes" style={{ marginTop: 8 }}>
                    <Section>{t('changeHistory')}</Section>
                    {changes.map((c) => {
                        const rej = steps.find(
                            (st) => st.stage === 'change' &&
                                st.report_id === c.id &&
                                st.status === 'rejected');
                        return (
                            <div key={c.id}
                                data-testid={`sup-change-${c.id}`}
                                className="dws-todo">
                                <span className="dws-code">{lineName(c.dept_id)}</span>
                                <Pill tone={CHANGE_TONES[c.status] || 'muted'}>
                                    {CHANGE_STATE_NAMES[c.status] || c.status}
                                </Pill>
                                <span className="dws-todo-text">
                                    {c.new_criteria && ` · ${t('acceptCriteria')}→${c.new_criteria}`}
                                    {c.new_deadline && ` · ${t('deadline')}→${c.new_deadline}`}
                                    {` · ${c.submitted_by}`}
                                    {c.reason && ` · ${t('changeReason')}：${c.reason}`}
                                    {rej?.comment && ` · ${t('rejectReason')}：${rej.comment}`}
                                </span>
                            </div>
                        );
                    })}
                </div>
            )}
            {(detail.checks || []).length > 0 && (
                <div data-testid="sup-checks" style={{ marginTop: 8 }}>
                    <Section>{t('checks')}</Section>
                    {(detail.checks || []).map((c) => (
                        <div key={c.id} data-testid={`sup-check-${c.id}`}
                            className="dws-todo">
                            <span className="dws-code">填报#{c.report_id}</span>
                            {c.has_issue
                                ? <span className="dws-todo-text">
                                    <Pill tone="danger" style={{ marginRight: 6 }}>
                                        {c.category || '?'}
                                    </Pill>{c.opinion || ''}
                                </span>
                                : <Pill tone="ok">{t('checkOk')}</Pill>}
                        </div>
                    ))}
                </div>
            )}
            {(detail.assessments || []).length > 0 && (
                <div data-testid="sup-assessments" style={{ marginTop: 8 }}>
                    <Section>{t('assessments')}</Section>
                    {(detail.assessments || []).map((a) => (
                        <div key={a.id} data-testid={`sup-assessment-${a.id}`}
                            className="dws-todo">
                            <Pill tone={ASSESS_TONES[a.status] || 'muted'}>
                                {ASSESS_STATE_NAMES[a.status] || a.status}
                            </Pill>
                            <span className="dws-todo-text">
                                {a.note}
                                {a.file_name ? (
                                    <>
                                        {' · '}
                                        <a href={`${API}/assessments/${a.id}/file`}
                                            data-testid={`sup-assess-file-${a.id}`}
                                            download>{a.file_name}</a>
                                    </>
                                ) : ''}
                                {` · ${a.created_by}`}
                            </span>
                        </div>
                    ))}
                </div>
            )}
            {me?.inspector && (
                <SimilarBox task={detail} t={t} onDone={onChanged} />
            )}
            {me?.inspector && !assessOpen && (
                <Button variant="outline" data-testid="sup-assess-open"
                    style={{ marginTop: 8 }}
                    onClick={() => setAssessOpen(true)}>
                    {t('assessGo')}</Button>
            )}
            {me?.inspector && assessOpen && (
                <AssessForm task={detail} t={t}
                    onDone={() => { setAssessOpen(false); onChanged(); }}
                    onClose={() => setAssessOpen(false)} />
            )}
            {!multi && changeLines.map((l) => (
                <ChangeForm key={l.dept_id} task={detail} line={l}
                    t={t} onDone={() => { load(); onChanged(); }} />))}
            {myActiveStep && (
                <ApproveBox step={myActiveStep} t={t}
                    onDone={() => { load(); onChanged(); }}
                    principal={detail.principal}
                    scoreRequired={detail.completion_score_required && isLastCompApprove} />
            )}
            {myReadStep && <ReadBox step={myReadStep} t={t}
                onDone={() => { load(); onChanged(); }} />}
        </div>
    );
}

// 把任务按 levels 配置分组：返回扁平行列表（组头行 + 任务行），


export function TaskDetailDrawer({ task, me, t, cats, today, onClose, onBack, onChanged }) {
    if (!task) return null;
    const cat = (cats || []).find((c) => c.id === task.category_id) || null;
    return (
        <Drawer testid="sup-task-drawer" kind="wide" width={820}
            title={<span style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                {onBack && (
                    <button type="button" className="dws-mini" onClick={onBack}>
                        ← 返回清单
                    </button>
                )}
                <span className="dws-code">{task.code || `#${task.id}`}</span>
                <span>{task.title}</span>
            </span>}
            onClose={onClose}>
            <TaskDetail task={task} me={me} t={t} cat={cat} today={today} onChanged={onChanged} />
        </Drawer>
    );
}

