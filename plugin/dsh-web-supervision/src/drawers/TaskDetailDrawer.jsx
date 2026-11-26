// 智慧督办 2.0 全周期任务详情抽屉：上主办/下协办对称分区、1.2/2.1 收口终审与四档打分、2.2 专责直改/变更/双推批示、2.3 考核
import React, { useEffect, useMemo, useState } from 'react';
import { api, fileToAttachmentPayload } from '../api.js';
import {
    _dirUsersMap,
    API,
    ASSESS_STATE_NAMES,
    ASSESS_TONES,
    CHANGE_STATE_NAMES,
    CHANGE_TONES,
    fmtTime,
    FREQ_NAMES,
    FREQ_SHORT,
    SCORE_OPTIONS,
    STAGE_NAMES,
    STAGE_TONES,
    uName,
    uNames,
} from '../constants.js';
import {
    AttachmentList,
    AttachmentPreviewModal,
    Button,
    ComboSelect,
    CustomInput,
    Drawer,
    Field,
    FileDropField,
    MultiUserSelect,
    Pill,
    ScopedUserSelect,
    Section,
    StepChain,
} from '../components/primitives.jsx';
import { BranchPartitionCard } from './TaskDetailParts.jsx';

function InspectorDirectEditBox({ detail, catFields, catCustomFields, allDepts, dirUsers, dictItems, onSaved, onDeleted, onCancel }) {
    const [form, setForm] = useState({
        title: detail.title || '',
        l1_cat: detail.l1_cat || '',
        l2_cat: detail.l2_cat || '',
        l3_cat: detail.l3_cat || '',
        assign_date: detail.assign_date || '',
        included: detail.included !== false,
        remark: detail.remark || '',
        issue_leaders: detail.issue_leaders || [],
        extra: { ...(detail.extra || {}) },
    });
    const [branches, setBranches] = useState(() =>
        (detail.lines || []).map((ln) => ({
            dept_id: ln.dept_id,
            dept_name: ln.dept_name,
            kind: ln.kind || 'resp',
            executor: ln.executor || '',
            supervisor_head: ln.supervisor_head || '',
            dept_head: ln.dept_head || '',
            lead_leaders: ln.lead_leaders || [],
            standard: ln.standard || '',
            deadline: ln.deadline || '',
            freq: ln.freq || 'monthly',
        })),
    );
    const [addDeptId, setAddDeptId] = useState('');
    const [addKind, setAddKind] = useState('coop');
    const [busy, setBusy] = useState(false);
    const [err, setErr] = useState(null);

    const usedIds = new Set(branches.map((b) => b.dept_id));
    const availDepts = (allDepts || []).filter((d) => d.enabled && !usedIds.has(d.id));
    const l1Opts = [...new Set((dictItems || []).map((x) => x.l1_name).filter(Boolean))];
    const l2Opts = [...new Set((dictItems || []).filter((x) => !form.l1_cat || x.l1_name === form.l1_cat).map((x) => x.l2_name).filter(Boolean))];

    const setBr = (idx, patch) =>
        setBranches((prev) => prev.map((b, i) => (i === idx ? { ...b, ...patch } : b)));

    const addBranch = () => {
        const dp = (allDepts || []).find((d) => String(d.id) === String(addDeptId));
        if (!dp) return;
        setBranches([
            ...branches,
            {
                dept_id: dp.id,
                dept_name: dp.name,
                kind: addKind,
                executor: '',
                supervisor_head: '',
                dept_head: dp.roles?.head || '',
                lead_leaders: dp.roles?.leader ? [dp.roles.leader] : [],
                standard: '',
                deadline: detail.deadline || '',
                freq: 'monthly',
            },
        ]);
        setAddDeptId('');
    };

    const save = async () => {
        const respBrs = branches.filter((b) => b.kind === 'resp');
        const coopBrs = branches.filter((b) => b.kind === 'coop');
        if (!respBrs.length) {
            setErr('至少需要保留一个责任部门（主办）');
            return;
        }
        setBusy(true); setErr(null);
        try {
            await api(`/tasks/${detail.id}`, {
                method: 'PATCH',
                body: JSON.stringify({
                    title: form.title.trim(),
                    l1_cat: form.l1_cat.trim(),
                    l2_cat: form.l2_cat.trim(),
                    l3_cat: form.l3_cat.trim(),
                    assign_date: form.assign_date || null,
                    included: Boolean(form.included),
                    remark: form.remark.trim(),
                    issue_leaders: form.issue_leaders,
                    extra: form.extra || {},
                    resp_branches: respBrs,
                    coop_branches: coopBrs,
                }),
            });
            onSaved();
        } catch (e) {
            setErr(e.message);
        } finally {
            setBusy(false);
        }
    };

    return (
        <div className="dws-card" style={{ padding: 14, background: '#F7FBF9', borderColor: '#BDDAD4' }}
            data-testid="sup-insp-edit-box">
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 10 }}>
                <span style={{ fontWeight: 700, color: '#005447' }}>
                    2.2 督办专责全字段直接维护（唯一编号 <span className="dws-code">{detail.code}</span> 系统锁定不可修改）
                </span>
                <button type="button" className="dws-mini" onClick={onCancel}>收起编辑</button>
            </div>

            <Field label="任务内容 *">
                <textarea className="dws-in" style={{ minHeight: 58 }} data-testid="sup-edit-title"
                    value={form.title}
                    onChange={(e) => setForm({ ...form, title: e.target.value })} />
            </Field>

            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr 1fr 1fr', gap: 8 }}>
                <Field label="Ⅰ级分类">
                    <ComboSelect compact options={l1Opts} value={form.l1_cat}
                        placeholder="选择或输入Ⅰ级分类"
                        onChange={(v) => setForm({ ...form, l1_cat: v })} />
                </Field>
                <Field label="Ⅱ级分类">
                    <ComboSelect compact options={l2Opts} value={form.l2_cat}
                        placeholder="选择或输入Ⅱ级分类"
                        onChange={(v) => setForm({ ...form, l2_cat: v })} />
                </Field>
                <Field label="Ⅲ级分类">
                    <input className="dws-in sm" value={form.l3_cat}
                        data-testid="sup-edit-l3"
                        onChange={(e) => setForm({ ...form, l3_cat: e.target.value })} />
                </Field>
                <Field label="交办时间">
                    <input type="date" className="dws-in sm" value={form.assign_date}
                        onChange={(e) => setForm({ ...form, assign_date: e.target.value })} />
                </Field>
            </div>

            <div style={{ display: 'grid', gridTemplateColumns: '1.5fr 1fr', gap: 10, alignItems: 'end' }}>
                <Field label="备注">
                    <input className="dws-in sm" value={form.remark}
                        onChange={(e) => setForm({ ...form, remark: e.target.value })} />
                </Field>
                <div className="dws-fld" style={{ paddingBottom: 4 }}>
                    <label style={{ display: 'inline-flex', alignItems: 'center', gap: 6, cursor: 'pointer', fontWeight: 600 }}>
                        <input type="checkbox" checked={form.included} data-testid="sup-edit-included"
                            onChange={(e) => setForm({ ...form, included: e.target.checked })} />
                        纳入正式督办统计
                    </label>
                </div>
            </div>

            {catFields.issue_leader !== false && (
                <Field label="任务下达领导（串行顺序）">
                    <MultiUserSelect values={form.issue_leaders} users={dirUsers}
                        onChange={(vals) => setForm({ ...form, issue_leaders: vals })} />
                </Field>
            )}

            {Array.isArray(catCustomFields) && catCustomFields.length > 0 && (
                <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(180px,1fr))', gap: 8 }}>
                    {catCustomFields.map((fd) => (
                        <Field key={fd.key} label={`${fd.label}${fd.required ? ' *' : ''}`}>
                            <CustomInput
                                fd={fd}
                                value={(form.extra || {})[fd.key] || ''}
                                deptNames={Object.fromEntries((allDepts || []).map((d) => [d.id, d.name]))}
                                orgUsers={(dirUsers || []).map((u) => u.username)}
                                testid={`sup-edit-extra-${fd.key}`}
                                onChange={(v) => setForm({ ...form, extra: { ...(form.extra || {}), [fd.key]: v } })} />
                        </Field>
                    ))}
                </div>
            )}

            <div className="dws-lab" style={{ marginTop: 6 }}>各主办/配合支线角色与口径（修改人员将实时同步在途待审节点）：</div>
            {branches.map((b, idx) => (
                <div key={b.dept_id} className="dws-subcard">
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 6 }}>
                        <div style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
                            <select className="dws-in sm auto" value={b.kind}
                                onChange={(e) => setBr(idx, { kind: e.target.value })}>
                                <option value="resp">主办</option>
                                <option value="coop">配合</option>
                            </select>
                            <b>{b.dept_name}</b>
                        </div>
                        <button type="button" className="dws-mini danger"
                            onClick={() => {
                                if (window.confirm(`确认从当前任务移除「${b.dept_name}」支线？`)) {
                                    setBranches(branches.filter((_, j) => j !== idx));
                                }
                            }}>
                            移除支线
                        </button>
                    </div>
                    <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(160px,1fr))', gap: 8 }}>
                        <Field label="具体执行人">
                            <ScopedUserSelect compact value={b.executor} users={dirUsers} preferDeptName={b.dept_name}
                                onChange={(v) => setBr(idx, { executor: v })} />
                        </Field>
                        <Field label="任务监管主任(选填)">
                            <ScopedUserSelect compact value={b.supervisor_head} users={dirUsers} preferDeptName={b.dept_name}
                                onChange={(v) => setBr(idx, { supervisor_head: v })} />
                        </Field>
                        <Field label="部门负责人">
                            <ScopedUserSelect compact value={b.dept_head} users={dirUsers} preferDeptName={b.dept_name}
                                onChange={(v) => setBr(idx, { dept_head: v })} />
                        </Field>
                        <Field label="完成时限">
                            <input type="date" className="dws-in sm" value={b.deadline}
                                onChange={(e) => setBr(idx, { deadline: e.target.value })} />
                        </Field>
                        <Field label="反馈频率">
                            <select className="dws-in sm" value={b.freq}
                                onChange={(e) => setBr(idx, { freq: e.target.value })}>
                                {Object.entries(FREQ_SHORT).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
                            </select>
                        </Field>
                    </div>
                    {catFields.standard !== false && (
                        <Field label="本支线完成标准">
                            <input className="dws-in sm" value={b.standard || ''}
                                data-testid={`sup-edit-std-${b.dept_id}`}
                                placeholder="选填或修订本支线量化完成标准…"
                                onChange={(e) => setBr(idx, { standard: e.target.value })} />
                        </Field>
                    )}
                    {catFields.lead_leader !== false && (
                        <Field label="本支线牵头领导（串行）">
                            <MultiUserSelect values={b.lead_leaders} users={dirUsers}
                                onChange={(vals) => setBr(idx, { lead_leaders: vals })} />
                        </Field>
                    )}
                </div>
            ))}

            {availDepts.length > 0 && (
                <div style={{ display: 'flex', gap: 6, alignItems: 'center', marginBottom: 10 }}>
                    <select className="dws-in sm auto" value={addKind} onChange={(e) => setAddKind(e.target.value)}>
                        <option value="resp">新增主办部门</option>
                        <option value="coop">新增配合部门</option>
                    </select>
                    <select className="dws-in sm auto" value={addDeptId} onChange={(e) => setAddDeptId(e.target.value)}>
                        <option value="">选择部门…</option>
                        {availDepts.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
                    </select>
                    <button type="button" className="dws-mini" onClick={addBranch}>+ 加入任务</button>
                </div>
            )}

            {err && <div className="dws-err">{err}</div>}
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                <div style={{ display: 'flex', gap: 8 }}>
                    <Button variant="primary" disabled={busy} data-testid="sup-insp-edit-save" onClick={save}>
                        {busy ? '保存中…' : '保存修改（任务编号保持不变）'}
                    </Button>
                    <Button variant="outline" onClick={onCancel}>取消</Button>
                </div>
                <Button variant="danger" disabled={busy} data-testid="sup-insp-delete-task"
                    onClick={async () => {
                        const typed = window.prompt(
                            `危险操作：删除后该督办事项及全部流转记录不可恢复。\n请输入本单唯一任务编号「${detail.code}」确认删除：`,
                        );
                        if (typed === null) return;
                        if (typed.trim() !== detail.code) {
                            setErr(`输入的任务编号与「${detail.code}」不一致，已取消删除`);
                            return;
                        }
                        setBusy(true); setErr(null);
                        try {
                            await api(`/tasks/${detail.id}`, { method: 'DELETE' });
                            if (onDeleted) onDeleted();
                        } catch (e) {
                            setErr(e.message || '删除任务失败');
                            setBusy(false);
                        }
                    }}>
                    删除误建任务
                </Button>
            </div>
        </div>
    );
}

export function TaskDetail({ task, me, cats, today, t, onChanged, onDeleted }) {
    const [detail, setDetail] = useState(null);
    const [allDepts, setAllDepts] = useState([]);
    const [dictItems, setDictItems] = useState([]);
    const [previewAtt, setPreviewAtt] = useState(null);
    const [inspEdit, setInspEdit] = useState(false);
    const [changeOpen, setChangeOpen] = useState(false);
    const [assessOpen, setAssessOpen] = useState(false);
    const [busy, setBusy] = useState(false);
    const [err, setErr] = useState(null);

    // 按 step.id 独立维护各审批卡意见，杜绝多卡串字
    const [stepComments, setStepComments] = useState({});
    const getStepCm = (sid) => stepComments[sid] || '';
    const setStepCm = (sid, val) => setStepComments((prev) => ({ ...prev, [sid]: val }));
    const [branchScores, setBranchScores] = useState({});
    const [ackToast, setAckToast] = useState(null);

    // 2.2 Executor Change state
    const [chgForm, setChgForm] = useState({
        dept_id: '',
        new_criteria: '',
        new_deadline: '',
        new_freq: '',
        reason: '',
    });
    const [chgFiles, setChgFiles] = useState([]);

    // 2.2 Leader Directive Dual-Push state
    const [dirNote, setDirNote] = useState('');

    // 2.3 Assessment state
    const [assNote, setAssNote] = useState('');
    const [assFile, setAssFile] = useState(null);

    const isBranchLocked = (ln) => Boolean(
        ln?.score_locked
        || (ln?.line_status === 'line_completed' && ['优秀', '良好', '合格'].includes(ln?.score)),
    );

    const load = () => {
        setErr(null);
        api(`/tasks/${task.id}`)
            .then((d) => {
                setDetail(d);
                const initScores = {};
                for (const ln of d.lines || []) {
                    initScores[ln.dept_id] = isBranchLocked(ln) ? ln.score : '';
                }
                setBranchScores(initScores);
                if (d.lines?.length) {
                    const editable = d.lines.filter((ln) =>
                        me?.inspector
                        || ln.executor === me?.username
                        || (me?.dept_admin_of || []).includes(ln.dept_id)
                        || (me?.dept_head_of || []).includes(ln.dept_id),
                    );
                    const defDept = editable[0]?.dept_id || d.lines[0]?.dept_id;
                    setChgForm((p) => {
                        const validIds = new Set((editable.length ? editable : d.lines).map((x) => String(x.dept_id)));
                        if (p.dept_id && validIds.has(String(p.dept_id))) return p;
                        return { ...p, dept_id: defDept ? String(defDept) : '' };
                    });
                }
            })
            .catch((e) => setErr(e.message));
    };

    useEffect(() => {
        load();
        api('/depts').then((b) => setAllDepts(b.departments || [])).catch(() => {});
        api('/dict').then((b) => setDictItems(b.items || [])).catch(() => {});
    }, [task.id]);

    const reloadAll = () => {
        load();
        if (onChanged) onChanged();
    };

    const dirUsers = useMemo(() => Object.values(_dirUsersMap), [detail]);

    if (!detail) {
        return err ? <div className="dws-err">{err}</div> : <div className="dws-muted">{t ? t('loading') : '加载中…'}</div>;
    }

    const catObj = detail.category || (cats || []).find((c) => c.id === detail.category_id) || {};
    const catFields = catObj?.config?.fields || {};
    const respLines = (detail.lines || []).filter((l) => l.kind !== 'coop');
    const coopLines = (detail.lines || []).filter((l) => l.kind === 'coop');

    // Whole-task summary steps (dept_id == null)
    const summaryAcceptSteps = (detail.accept_steps || []).filter((s) => !s.dept_id);
    const mySummaryAcceptStep = summaryAcceptSteps.find((s) => s.status === 'active' && s.approver === me?.username);

    const compSteps = detail.completion_steps || [];
    const myCompStep = compSteps.find((s) => s.status === 'active' && s.approver === me?.username);

    const canPostDirective = Boolean(
        me?.principal
        || me?.inspector
        || (detail.issue_leaders || []).includes(me?.username)
        || (detail.lead_leaders || []).includes(me?.username)
        || (me?.dept_leader_of || []).length > 0,
    );

    const myEditableLines = (detail.lines || []).filter((ln) =>
        me?.inspector
        || ln.executor === me?.username
        || (me?.dept_admin_of || []).includes(ln.dept_id)
        || (me?.dept_head_of || []).includes(ln.dept_id),
    );

    const actSummaryAccept = async (action) => {
        if (!mySummaryAcceptStep) return;
        const cm = getStepCm(mySummaryAcceptStep.id);
        if (action === 'reject' && !cm.trim()) {
            setErr('退回重拟须填写退回意见');
            return;
        }
        setBusy(true); setErr(null);
        try {
            await api(`/steps/${mySummaryAcceptStep.id}`, {
                method: 'POST',
                body: JSON.stringify({ action, comment: cm }),
            });
            setStepCm(mySummaryAcceptStep.id, '');
            reloadAll();
        } catch (e) {
            setErr(e.message);
        } finally {
            setBusy(false);
        }
    };

    const actCompletionScore = async () => {
        if (!myCompStep) return;
        const cm = getStepCm(myCompStep.id);
        const missingBranch = (detail.lines || []).find(
            (ln) => !isBranchLocked(ln) && !SCORE_OPTIONS.includes(branchScores[ln.dept_id]),
        );
        if (missingBranch) {
            setErr(`请先为「${missingBranch.dept_name}」选择四档评定结果`);
            return;
        }
        const unlockedFailed = (detail.lines || []).some(
            (ln) => !isBranchLocked(ln) && branchScores[ln.dept_id] === '未完成',
        );
        if (unlockedFailed && !cm.trim()) {
            setErr('存在评为「未完成」退回整改的支线时，请填写整改意见');
            return;
        }
        const effectiveScores = {};
        const summaryLines = [];
        for (const ln of detail.lines || []) {
            const sc = isBranchLocked(ln) ? ln.score : branchScores[ln.dept_id];
            effectiveScores[ln.dept_id] = sc;
            summaryLines.push(`· [${ln.kind === 'coop' ? '配合' : '主办'}] ${ln.dept_name}：${sc}${isBranchLocked(ln) ? '（前轮锁定）' : ''}`);
        }
        const confirmMsg = unlockedFailed
            ? `确认提交本次四档评定？\n\n${summaryLines.join('\n')}\n\n评为「未完成」的支线将单独退回继续整改，已达标支线保持锁定结项。`
            : `确认提交本次四档评定并正式归档结项（归档后不可逆）？\n\n${summaryLines.join('\n')}`;
        if (!window.confirm(confirmMsg)) return;

        setBusy(true); setErr(null);
        try {
            const respScs = (detail.lines || [])
                .filter((ln) => ln.kind !== 'coop')
                .map((ln) => effectiveScores[ln.dept_id]);
            const topScore = unlockedFailed
                ? '未完成'
                : (respScs[0] || Object.values(effectiveScores)[0]);
            await api(`/steps/${myCompStep.id}`, {
                method: 'POST',
                body: JSON.stringify({
                    action: 'approve',
                    comment: cm,
                    score: topScore,
                    branch_scores: effectiveScores,
                }),
            });
            setStepCm(myCompStep.id, '');
            reloadAll();
        } catch (e) {
            setErr(e.message);
        } finally {
            setBusy(false);
        }
    };

    const submitChange = async () => {
        if (!chgForm.reason.trim()) {
            setErr('请填写变更申请理由');
            return;
        }
        if (!chgForm.new_criteria.trim() && !chgForm.new_deadline && !chgForm.new_freq) {
            setErr('请至少填写一项变更内容（新完成标准 / 新时限 / 新反馈频率）');
            return;
        }
        setBusy(true); setErr(null);
        try {
            await api(`/tasks/${detail.id}/changes`, {
                method: 'POST',
                body: JSON.stringify({
                    dept_id: Number(chgForm.dept_id),
                    new_criteria: chgForm.new_criteria.trim() || null,
                    new_deadline: chgForm.new_deadline || null,
                    new_freq: chgForm.new_freq || null,
                    reason: chgForm.reason.trim(),
                    attachments: chgFiles,
                }),
            });
            setChangeOpen(false);
            setChgForm({ ...chgForm, new_criteria: '', new_deadline: '', new_freq: '', reason: '' });
            setChgFiles([]);
            reloadAll();
        } catch (e) {
            setErr(e.message);
        } finally {
            setBusy(false);
        }
    };

    const postDirective = async () => {
        if (!dirNote.trim()) return;
        setBusy(true); setErr(null);
        try {
            await api(`/tasks/${detail.id}/directives`, {
                method: 'POST',
                body: JSON.stringify({ note: dirNote.trim() }),
            });
            setDirNote('');
            reloadAll();
        } catch (e) {
            setErr(e.message);
        } finally {
            setBusy(false);
        }
    };

    const ackDirective = async (did) => {
        setErr(null);
        try {
            await api(`/directives/${did}/ack`, { method: 'POST' });
            setAckToast('已确认知晓领导最新要求');
            setTimeout(() => setAckToast(null), 2400);
            reloadAll();
        } catch (e) {
            setErr(e.message);
        }
    };

    const submitAssess = async () => {
        if (!assNote.trim()) {
            setErr('请填写考核说明');
            return;
        }
        if (!assFile) {
            setErr('发起任务考核必须上传考核依据文件');
            return;
        }
        setBusy(true); setErr(null);
        try {
            const fd = new FormData();
            fd.append('note', assNote.trim());
            fd.append('file', assFile);
            const r = await fetch(`${API}/tasks/${detail.id}/assess`, {
                method: 'POST',
                credentials: 'same-origin',
                body: fd,
            });
            const b = await r.json().catch(() => ({}));
            if (!r.ok) throw new Error(b.error || `HTTP ${r.status}`);
            setAssessOpen(false);
            setAssNote('');
            setAssFile(null);
            reloadAll();
        } catch (e) {
            setErr(e.message);
        } finally {
            setBusy(false);
        }
    };

    const actGenericStep = async (stepId, action) => {
        const comment = getStepCm(stepId);
        if (action === 'reject' && !comment.trim()) {
            setErr('退回须填写意见');
            return;
        }
        setBusy(true); setErr(null);
        try {
            await api(`/steps/${stepId}`, {
                method: 'POST',
                body: JSON.stringify({ action, comment }),
            });
            setStepCm(stepId, '');
            reloadAll();
        } catch (e) {
            setErr(e.message);
        } finally {
            setBusy(false);
        }
    };

    const jumpTo = (secId) => {
        const el = document.getElementById(secId);
        if (el) el.scrollIntoView({ behavior: 'smooth', block: 'start' });
    };

    const clsTags = [detail.l1_cat, detail.l2_cat, detail.l3_cat].filter(Boolean);
    const respOverdue = Array.isArray(detail.overdue_resp_depts) && detail.overdue_resp_depts.length > 0;
    const coopLag = Array.isArray(detail.lagging_coop_depts) && detail.lagging_coop_depts.length > 0;
    const catCustomFields = catObj?.config?.custom_fields || [];
    const allBranchesScored = (detail.lines || []).every(
        (ln) => isBranchLocked(ln) || SCORE_OPTIONS.includes(branchScores[ln.dept_id]),
    );
    const hasFailedBranch = (detail.lines || []).some(
        (ln) => !isBranchLocked(ln) && branchScores[ln.dept_id] === '未完成',
    );
    const activeChanges = (detail.changes || []).filter((c) => c.state === 'flow');
    const historyChanges = (detail.changes || []).filter((c) => c.state !== 'flow');
    const activeAssess = (detail.assessments || []).filter((a) => a.state === 'flow');
    const historyAssess = (detail.assessments || []).filter((a) => a.state !== 'flow');

    // 计算当前登录人本单待处理动作与一键锚点定位
    const myActionTargets = [];
    if (mySummaryAcceptStep) myActionTargets.push({ label: '汇总终审', sec: 'sup-sec-summary-accept' });
    if (myCompStep) myActionTargets.push({ label: '四档评定', sec: 'sup-sec-comp-score' });
    for (const ln of detail.lines || []) {
        const sec = ln.kind === 'coop' ? 'sup-sec-coop' : 'sup-sec-resp';
        const hasMyBrStep = (detail.steps || []).some(
            (s) => s.dept_id === ln.dept_id && s.status === 'active' && s.approver === me?.username,
        );
        const hasMyOpenRep = (ln.open_reports || []).some((rp) => rp.status === 'open')
            && (ln.executor ? ln.executor === me?.username : ln.can_report);
        if (ln.can_assign || (ln.can_plan && ln.executor === me?.username) || hasMyOpenRep || hasMyBrStep) {
            myActionTargets.push({ label: ln.dept_name, sec });
        }
    }
    if ((detail.directives || []).some((d) => d.my_unacked)) {
        myActionTargets.push({ label: '最新要求待阅', sec: 'sup-sec-directives' });
    }
    if (activeChanges.some((c) => (c.steps || []).some((s) => s.status === 'active' && s.approver === me?.username))) {
        myActionTargets.push({ label: '变更待审', sec: 'sup-sec-changes' });
    }
    if (activeAssess.some((a) => (a.steps || []).some((s) => s.status === 'active' && s.approver === me?.username))) {
        myActionTargets.push({ label: '考核待审', sec: 'sup-sec-assess' });
    }
    const heldNames = detail.held_by
        ? detail.held_by.split('、').filter(Boolean).map(uName).join('、')
        : '';

    return (
        <div data-testid="sup-task-detail">
            {/* 顶部吸顶快速分区锚点栏 */}
            <div className="dws-jump-bar" data-testid="sup-detail-jumpbar">
                {myActionTargets.length > 0 && (
                    <button type="button" className="dws-jump-pill"
                        style={{ background: '#006B5B', color: '#FFFFFF', borderColor: '#006B5B', fontWeight: 600 }}
                        data-testid="sup-jump-my-todo"
                        onClick={() => jumpTo(myActionTargets[0].sec)}>
                        待我处理 ({myActionTargets.length})
                    </button>
                )}
                <button type="button" className="dws-jump-pill" onClick={() => jumpTo('sup-sec-overview')}>全单概览</button>
                <button type="button" className="dws-jump-pill" onClick={() => jumpTo('sup-sec-resp')}>
                    主办支线 ({respLines.length})
                </button>
                {coopLines.length > 0 && (
                    <button type="button" className="dws-jump-pill" onClick={() => jumpTo('sup-sec-coop')}>
                        协办支线 ({coopLines.length})
                    </button>
                )}
                {(canPostDirective || (detail.directives || []).length > 0) && (
                    <button type="button" className="dws-jump-pill" onClick={() => jumpTo('sup-sec-directives')}>
                        领导要求 ({(detail.directives || []).length})
                    </button>
                )}
                {(changeOpen || (detail.changes || []).length > 0) && (
                    <button type="button" className="dws-jump-pill" onClick={() => jumpTo('sup-sec-changes')}>
                        任务变更 ({(detail.changes || []).length})
                    </button>
                )}
                {(assessOpen || (detail.assessments || []).length > 0) && (
                    <button type="button" className="dws-jump-pill" onClick={() => jumpTo('sup-sec-assess')}>
                        督办考核 ({(detail.assessments || []).length})
                    </button>
                )}
            </div>

            {/* 当前卡点 / 轮到本人处理横幅（S1） */}
            {detail.stage !== 'archived' && (myActionTargets.length > 0 || heldNames) && (
                <div style={{
                    display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 10, flexWrap: 'wrap',
                    padding: '8px 12px', marginBottom: 10, borderRadius: 8,
                    background: myActionTargets.length > 0 ? '#EEF6F4' : '#F8FAFA',
                    border: myActionTargets.length > 0 ? '1px solid #B6DDD5' : '1px solid #E3ECE9',
                    borderLeft: `3px solid ${myActionTargets.length > 0 ? '#006B5B' : '#687673'}`,
                    fontSize: 12.5,
                }} data-testid="sup-detail-held-banner">
                    <span>
                        {myActionTargets.length > 0 ? (
                            <>
                                <b style={{ color: '#006B5B' }}>轮到您办理：</b>
                                {myActionTargets.map((x) => x.label).join('、')}
                                {detail.held_label ? `（${detail.held_label}）` : ''}
                            </>
                        ) : (
                            <>
                                <span className="dws-muted">当前卡点责任人：</span>
                                <b>{heldNames}</b>
                                {detail.held_label ? ` · ${detail.held_label}` : ''}
                            </>
                        )}
                    </span>
                    {myActionTargets.length > 0 && (
                        <button type="button" className="dws-mini pri"
                            onClick={() => jumpTo(myActionTargets[0].sec)}>
                            定位待办区 →
                        </button>
                    )}
                </div>
            )}

            {/* 顶部全单总览卡片 */}
            <div id="sup-sec-overview" className="dws-subcard" style={{ background: '#F8FBF9', borderColor: '#D6E5E0' }}>
                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8, flexWrap: 'wrap', marginBottom: 6 }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
                        <span className="dws-code" data-testid="sup-detail-code">{detail.code}</span>
                        <Pill tone="muted">{catObj?.name || '督办任务'}</Pill>
                        <Pill tone={STAGE_TONES[detail.stage] || 'info'}>{STAGE_NAMES[detail.stage] || detail.stage}</Pill>
                        {detail.included === false && <Pill tone="warn">未纳入督办统计</Pill>}
                        {detail.lead_eq_issue && <Pill tone="info" testid="sup-lead-eq-issue">同人跨级后置合并</Pill>}
                        {respOverdue && <Pill tone="danger">超期（主办：{detail.overdue_resp_depts.join('、')}）</Pill>}
                        {coopLag && <Pill tone="warn">配合滞后：{detail.lagging_coop_depts.join('、')}</Pill>}
                    </div>
                    <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                        {me?.inspector && (
                            <button type="button" className="dws-mini" data-testid="sup-insp-edit-btn"
                                onClick={() => setInspEdit(!inspEdit)}>
                                ✎ 专责维护任务
                            </button>
                        )}
                        {detail.stage === 'active' && myEditableLines.length > 0 && (
                            <button type="button" className="dws-mini" data-testid="sup-change-open-btn"
                                onClick={() => setChangeOpen(!changeOpen)}>
                                申请任务变更
                            </button>
                        )}
                        {me?.inspector && (
                            <button type="button" className="dws-mini danger" data-testid="sup-assess-open-btn"
                                onClick={() => setAssessOpen(!assessOpen)}>
                                发起督办考核
                            </button>
                        )}
                    </div>
                </div>

                <div style={{ fontSize: 14.5, fontWeight: 600, color: '#111B19', lineHeight: 1.5, marginBottom: 6 }}>
                    {detail.title}
                </div>

                <div className="dws-kv" style={{ margin: 0 }}>
                    {clsTags.length > 0 && <div><span className="dws-kv-k">三级分类：</span><b>{clsTags.join(' / ')}</b></div>}
                    {detail.assign_date && <div><span className="dws-kv-k">交办时间：</span>{detail.assign_date}</div>}
                    <div><span className="dws-kv-k">整单时限(主办最晚)：</span>{detail.deadline || '待承接拟定'}</div>
                    {catFields.issue_leader !== false && (
                        <div><span className="dws-kv-k">任务下达领导：</span>{uNames(detail.issue_leaders)}</div>
                    )}
                    {catFields.progress_pct !== false && (
                        <div>
                            <span className="dws-kv-k">双轨独立进度：</span>
                            <b>主办 {detail.resp_progress_pct ?? 0}%</b>
                            {coopLines.length > 0 && <span className="dws-muted"> · 配合 {detail.coop_progress_pct ?? 0}%</span>}
                        </div>
                    )}
                    {detail.remark && <div><span className="dws-kv-k">备注：</span>{detail.remark}</div>}
                </div>
            </div>

            {ackToast && <div className="dws-info">{ackToast}</div>}
            {err && <div className="dws-err">{err}</div>}

            {/* 2.2 专责全字段直接维护面板 */}
            {inspEdit && me?.inspector && (
                <InspectorDirectEditBox
                    detail={detail}
                    catFields={catFields}
                    catCustomFields={catCustomFields}
                    allDepts={allDepts}
                    dirUsers={dirUsers}
                    dictItems={dictItems}
                    onCancel={() => setInspEdit(false)}
                    onDeleted={() => {
                        setInspEdit(false);
                        if (onChanged) onChanged();
                        if (onDeleted) onDeleted();
                    }}
                    onSaved={() => { setInspEdit(false); reloadAll(); }} />
            )}

            {/* 1.2 全单汇总终审面板（各支线审毕后汇总至任务下达领导一次拍板） */}
            {summaryAcceptSteps.length > 0 && (
                <div id="sup-sec-summary-accept" className="dws-card" style={{ padding: 14, borderColor: '#006B5B', background: '#F4FAF8' }}
                    data-testid="sup-summary-accept-card">
                    <div style={{ fontWeight: 700, color: '#005447', marginBottom: 6 }}>
                        1.2 全单汇总终审（各主办/配合部门已完成支线审核，汇总呈批）
                    </div>
                    <StepChain steps={summaryAcceptSteps} t={t} />
                    {mySummaryAcceptStep && (
                        <div style={{ marginTop: 10 }} data-testid={`sup-my-summary-step-${mySummaryAcceptStep.id}`}>
                            <input className="dws-in sm" placeholder="填写终审意见（退回时必填）…"
                                data-testid={`sup-step-cm-${mySummaryAcceptStep.id}`}
                                value={getStepCm(mySummaryAcceptStep.id)}
                                onChange={(e) => setStepCm(mySummaryAcceptStep.id, e.target.value)} />
                            <div style={{ display: 'flex', gap: 8, marginTop: 8 }}>
                                <Button variant="primary" disabled={busy}
                                    data-testid={`sup-step-approve-${mySummaryAcceptStep.id}`}
                                    onClick={() => actSummaryAccept('approve')}>
                                    终审通过并转入正式推进 (2.1)
                                </Button>
                                <Button variant="danger" disabled={busy}
                                    data-testid={`sup-step-reject-${mySummaryAcceptStep.id}`}
                                    onClick={() => actSummaryAccept('reject')}>
                                    退回各支线重拟
                                </Button>
                            </div>
                        </div>
                    )}
                </div>
            )}

            {/* 2.1 全单办结收口四档打分面板（上主办、下协办分区独立评定，二审自动锁定前轮已达标部门） */}
            {compSteps.length > 0 && (
                <div id="sup-sec-comp-score" className="dws-card" style={{ padding: 14, borderColor: '#006B5B', background: '#F4FAF8' }}
                    data-testid="sup-completion-score-card">
                    <div style={{ fontWeight: 700, color: '#005447', marginBottom: 6 }}>
                        2.1 全单办结收口四档评定（若某部门评为「未完成」，仅退回该部门继续整改，已达标部门保持结项）
                    </div>
                    <StepChain steps={compSteps} t={t} />
                    {myCompStep && (
                        <div style={{ marginTop: 10 }} data-testid={`sup-my-comp-step-${myCompStep.id}`}>
                            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(240px,1fr))', gap: 8, marginBottom: 10 }}>
                                {(detail.lines || []).map((ln) => {
                                    const locked = isBranchLocked(ln);
                                    return (
                                        <div key={ln.dept_id} className="dws-subcard"
                                            style={{
                                                marginBottom: 0,
                                                display: 'flex',
                                                alignItems: 'center',
                                                justifyContent: 'space-between',
                                                gap: 8,
                                                background: locked ? '#EEF6F4' : '#FFFFFF',
                                            }}>
                                            <span>
                                                <Pill tone={ln.kind === 'coop' ? 'muted' : 'info'}>{ln.kind === 'coop' ? '配合' : '主办'}</Pill>
                                                {' '}<b>{ln.dept_name}</b>
                                            </span>
                                            <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                                                {locked && (
                                                    <Pill tone="ok" testid={`sup-score-locked-${ln.dept_id}`}>
                                                        前轮已达标锁定
                                                    </Pill>
                                                )}
                                                <select className="dws-in sm auto"
                                                    disabled={locked}
                                                    data-testid={`sup-score-sel-${ln.dept_id}`}
                                                    value={locked ? ln.score : (branchScores[ln.dept_id] || '')}
                                                    onChange={(e) => setBranchScores({ ...branchScores, [ln.dept_id]: e.target.value })}>
                                                    {!locked && <option value="">请选择评定档次…</option>}
                                                    {SCORE_OPTIONS.map((sc) => <option key={sc} value={sc}>{sc}</option>)}
                                                </select>
                                            </span>
                                        </div>
                                    );
                                })}
                            </div>
                            <input className="dws-in sm"
                                placeholder={hasFailedBranch ? '填写对未完成支线的整改要求 *（必填）…' : '填写办结评定意见（选填）…'}
                                data-testid={`sup-step-cm-${myCompStep.id}`}
                                value={getStepCm(myCompStep.id)}
                                onChange={(e) => setStepCm(myCompStep.id, e.target.value)} />
                            <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginTop: 8, flexWrap: 'wrap' }}>
                                <Button variant="primary" disabled={busy || !allBranchesScored}
                                    data-testid={`sup-step-approve-${myCompStep.id}`}
                                    onClick={actCompletionScore}>
                                    {!allBranchesScored
                                        ? '请先为所有待评定部门选择档次'
                                        : hasFailedBranch
                                            ? '确认评定（未完成支线单独退回整改，其余结项）'
                                            : '确认四档评定并归档结项'}
                                </Button>
                            </div>
                        </div>
                    )}
                </div>
            )}

            {/* ==================== 分区一：【责任部门（主办）】 ==================== */}
            <div id="sup-sec-resp" className="dws-partition" data-testid="sup-partition-resp">
                <div className="dws-partition-hd">
                    <span>【责任部门（主办）】· {respLines.length} 个支线</span>
                    {catFields.progress_pct !== false && (
                        <span>主办平均进度：{detail.resp_progress_pct ?? 0}%</span>
                    )}
                </div>
                <div className="dws-partition-bd">
                    {respLines.map((ln) => (
                        <BranchPartitionCard
                            key={ln.dept_id}
                            ln={ln}
                            detail={detail}
                            catFields={catFields}
                            dirUsers={dirUsers}
                            me={me}
                            today={today}
                            t={t}
                            onReload={reloadAll}
                            onPreviewAtt={setPreviewAtt} />
                    ))}
                </div>
            </div>

            {/* ==================== 分区二：【配合部门（协办）】 ==================== */}
            {coopLines.length > 0 && (
                <div id="sup-sec-coop" className="dws-partition coop" data-testid="sup-partition-coop">
                    <div className="dws-partition-hd">
                        <span>【配合部门（协办）】· {coopLines.length} 个支线（独立进度展示，不稀释主办均值）</span>
                        {catFields.progress_pct !== false && (
                            <span>协办平均进度：{detail.coop_progress_pct ?? 0}%</span>
                        )}
                    </div>
                    <div className="dws-partition-bd">
                        {coopLines.map((ln) => (
                            <BranchPartitionCard
                                key={ln.dept_id}
                                ln={ln}
                                detail={detail}
                                catFields={catFields}
                                dirUsers={dirUsers}
                                me={me}
                                today={today}
                                t={t}
                                onReload={reloadAll}
                                onPreviewAtt={setPreviewAtt} />
                        ))}
                    </div>
                </div>
            )}

            {/* 已绑定的相似任务总览 */}
            {(detail.linked_tasks || []).length > 0 && (
                <div className="dws-subcard" data-testid="sup-detail-links">
                    <div style={{ fontWeight: 600, marginBottom: 6 }}>🔗 已双向绑定的相似关联任务</div>
                    <div style={{ display: 'flex', flexDirection: 'column', gap: 5 }}>
                        {detail.linked_tasks.map((lt) => (
                            <div key={lt.code} style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 12.5 }}>
                                <span className="dws-code">{lt.code}</span>
                                <span style={{ flex: 1 }}>{lt.title}</span>
                                {lt.latest_report?.progress_note && (
                                    <span className="dws-muted" style={{ maxWidth: 260, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                                        最新：{lt.latest_report.progress_note}
                                    </span>
                                )}
                            </div>
                        ))}
                    </div>
                </div>
            )}

            {/* ==================== 2.2 领导最新要求（双推：同步推送督办专责 + 全部具体执行人） ==================== */}
            {(canPostDirective || (detail.directives || []).length > 0) && (
                <div id="sup-sec-directives" className="dws-subcard" data-testid="sup-directives-box">
                    <Section>
                        <span>领导批示与最新要求（同步双推督办专责与各支线具体执行人）</span>
                    </Section>
                    {canPostDirective && (
                        <div style={{ display: 'flex', gap: 8, marginBottom: 10 }}>
                            <input className="dws-in" placeholder="下达最新推进要求（提交后实时推送督办专责及所有主协办执行人待办）…"
                                data-testid="sup-directive-in"
                                value={dirNote}
                                onChange={(e) => setDirNote(e.target.value)} />
                            <Button variant="primary" disabled={busy || !dirNote.trim()}
                                data-testid="sup-directive-submit"
                                onClick={postDirective}>
                                下达要求
                            </Button>
                        </div>
                    )}
                    {(detail.directives || []).map((dr) => {
                        const myTarget = (dr.targets || []).find((tg) => tg.username === me?.username);
                        const needAck = (myTarget && !myTarget.acked_at) || (!dr.targets?.length && !dr.acked_at);
                        return (
                            <div key={dr.id} className="dws-directive" data-testid={`sup-directive-${dr.id}`}>
                                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                                    <span><b>{uName(dr.author)}</b> · {fmtTime(dr.created_at)}：{dr.note}</span>
                                    {needAck && (
                                        <button type="button" className="dws-mini pri"
                                            data-testid={`sup-ack-${dr.id}`}
                                            onClick={() => ackDirective(dr.id)}>
                                            确认知晓
                                        </button>
                                    )}
                                </div>
                                {(dr.targets || []).length > 0 && (
                                    <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginTop: 6 }}>
                                        {dr.targets.map((tg) => (
                                            <Pill key={`${tg.username}-${tg.target_role}`} tone={tg.acked_at ? 'ok' : 'warn'}>
                                                {tg.target_role === 'inspector' ? '专责' : '执行人'}·{uName(tg.username)}：{tg.acked_at ? '已阅' : '待知晓'}
                                            </Pill>
                                        ))}
                                    </div>
                                )}
                            </div>
                        );
                    })}
                </div>
            )}

            {/* ==================== 2.2 执行人变更申请 ==================== */}
            {(changeOpen || (detail.changes || []).length > 0) && (
                <div id="sup-sec-changes" className="dws-subcard" data-testid="sup-changes-box">
                    <Section><span>2.2 任务变更申请记录</span></Section>
                    {changeOpen && (
                        <div className="dws-subcard" style={{ background: '#F9FCFB' }} data-testid="sup-change-form">
                            <Field label="变更所属支线">
                                <select className="dws-in sm" value={chgForm.dept_id}
                                    onChange={(e) => setChgForm({ ...chgForm, dept_id: e.target.value })}>
                                    {myEditableLines.map((ln) => (
                                        <option key={ln.dept_id} value={ln.dept_id}>
                                            [{ln.kind === 'coop' ? '配合' : '主办'}] {ln.dept_name}
                                        </option>
                                    ))}
                                </select>
                            </Field>
                            {catFields.standard !== false && (
                                <Field label="新完成标准（不改留空）">
                                    <input className="dws-in sm" data-testid="sup-change-std"
                                        value={chgForm.new_criteria}
                                        onChange={(e) => setChgForm({ ...chgForm, new_criteria: e.target.value })} />
                                </Field>
                            )}
                            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 8 }}>
                                <Field label="新完成时限（不改留空）">
                                    <input type="date" className="dws-in sm" data-testid="sup-change-ddl"
                                        value={chgForm.new_deadline}
                                        onChange={(e) => setChgForm({ ...chgForm, new_deadline: e.target.value })} />
                                </Field>
                                <Field label="新反馈频率（不改留空）">
                                    <select className="dws-in sm" data-testid="sup-change-freq"
                                        value={chgForm.new_freq}
                                        onChange={(e) => setChgForm({ ...chgForm, new_freq: e.target.value })}>
                                        <option value="">（保持原频率）</option>
                                        {Object.entries(FREQ_NAMES).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
                                    </select>
                                </Field>
                            </div>
                            <Field label="变更申请理由 *">
                                <textarea className="dws-in sm" data-testid="sup-change-reason"
                                    value={chgForm.reason}
                                    onChange={(e) => setChgForm({ ...chgForm, reason: e.target.value })} />
                            </Field>
                            <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap', marginBottom: 8 }}>
                                <div style={{ minWidth: 230 }}>
                                    <FileDropField
                                        compact
                                        multiple
                                        label="上传变更依据附件（选填）"
                                        onFiles={async (files) => {
                                            const fs = await Promise.all(files.map(fileToAttachmentPayload));
                                            setChgFiles((p) => [...p, ...fs]);
                                        }} />
                                </div>
                                {chgFiles.map((f, idx) => (
                                    <span key={idx} className="dws-pill muted">
                                        {f.filename}
                                        <button type="button" className="dws-chip-rm"
                                            onClick={() => setChgFiles(chgFiles.filter((_, j) => j !== idx))}>×</button>
                                    </span>
                                ))}
                            </div>
                            <div style={{ display: 'flex', gap: 8 }}>
                                <Button variant="primary" disabled={busy} data-testid="sup-change-submit" onClick={submitChange}>
                                    提交变更送审
                                </Button>
                                <Button variant="outline" onClick={() => setChangeOpen(false)}>取消</Button>
                            </div>
                        </div>
                    )}

                    {activeChanges.map((ch) => {
                        const myStep = (ch.steps || []).find((s) => s.status === 'active' && s.approver === me?.username);
                        return (
                            <div key={ch.id} className="dws-subcard" data-testid={`sup-change-item-${ch.id}`}>
                                <div style={{ display: 'flex', gap: 6, alignItems: 'center', flexWrap: 'wrap' }}>
                                    <Pill tone={CHANGE_TONES[ch.state] || 'info'}>{CHANGE_STATE_NAMES[ch.state] || ch.state}</Pill>
                                    {ch.dept_name && <Pill tone="muted">{ch.dept_name}</Pill>}
                                    <span>申请人：{uName(ch.proposer)}</span>
                                    {ch.new_deadline && <span>· 新时限：<b>{ch.new_deadline}</b></span>}
                                    {ch.new_freq && <span>· 新频率：<b>{FREQ_SHORT[ch.new_freq] || ch.new_freq}</b></span>}
                                </div>
                                {ch.new_criteria && <div style={{ marginTop: 4 }}>新完成标准：{ch.new_criteria}</div>}
                                <div className="dws-muted" style={{ marginTop: 4 }}>申请理由：{ch.reason}</div>
                                <AttachmentList items={ch.attachments} onPreview={setPreviewAtt} />
                                <StepChain steps={ch.steps || []} t={t} />
                                {myStep && (
                                    <div style={{ marginTop: 8 }}>
                                        <input className="dws-in sm" placeholder="审批意见（退回时必填）…"
                                            data-testid={`sup-step-cm-${myStep.id}`}
                                            value={getStepCm(myStep.id)}
                                            onChange={(e) => setStepCm(myStep.id, e.target.value)} />
                                        <div style={{ display: 'flex', gap: 8, marginTop: 6 }}>
                                            <Button variant="primary" disabled={busy}
                                                data-testid={`sup-step-approve-${myStep.id}`}
                                                onClick={() => actGenericStep(myStep.id, 'approve')}>
                                                同意变更
                                            </Button>
                                            <Button variant="danger" disabled={busy}
                                                data-testid={`sup-step-reject-${myStep.id}`}
                                                onClick={() => actGenericStep(myStep.id, 'reject')}>
                                                退回变更
                                            </Button>
                                        </div>
                                    </div>
                                )}
                            </div>
                        );
                    })}

                    {historyChanges.length > 0 && (
                        <details style={{ marginTop: 6, fontSize: 12.5 }}>
                            <summary className="dws-muted" style={{ cursor: 'pointer', fontWeight: 500 }}>
                                历史已办结变更记录（{historyChanges.length} 条）
                            </summary>
                            <div style={{ marginTop: 8 }}>
                                {historyChanges.map((ch) => (
                                    <div key={ch.id} className="dws-subcard" data-testid={`sup-change-item-${ch.id}`}>
                                        <div style={{ display: 'flex', gap: 6, alignItems: 'center', flexWrap: 'wrap' }}>
                                            <Pill tone={CHANGE_TONES[ch.state] || 'info'}>{CHANGE_STATE_NAMES[ch.state] || ch.state}</Pill>
                                            {ch.dept_name && <Pill tone="muted">{ch.dept_name}</Pill>}
                                            <span>申请人：{uName(ch.proposer)}</span>
                                            {ch.new_deadline && <span>· 新时限：<b>{ch.new_deadline}</b></span>}
                                            {ch.new_freq && <span>· 新频率：<b>{FREQ_SHORT[ch.new_freq] || ch.new_freq}</b></span>}
                                        </div>
                                        {ch.new_criteria && <div style={{ marginTop: 4 }}>新完成标准：{ch.new_criteria}</div>}
                                        <div className="dws-muted" style={{ marginTop: 4 }}>申请理由：{ch.reason}</div>
                                        <AttachmentList items={ch.attachments} onPreview={setPreviewAtt} />
                                        <StepChain steps={ch.steps || []} t={t} />
                                    </div>
                                ))}
                            </div>
                        </details>
                    )}
                </div>
            )}

            {/* ==================== 2.3 督办考核 ==================== */}
            {(assessOpen || (detail.assessments || []).length > 0) && (
                <div id="sup-sec-assess" className="dws-subcard" data-testid="sup-assessments-box">
                    <Section><span>2.3 督办考核记录</span></Section>
                    {assessOpen && me?.inspector && (
                        <div className="dws-subcard" style={{ background: '#FDF8F7', borderColor: '#F4CECB' }} data-testid="sup-assess-form">
                            <Field label="考核原因与处理建议 *">
                                <textarea className="dws-in sm" data-testid="sup-assess-note"
                                    placeholder="说明超期不力、虚报敷衍等具体问题及考核意见…"
                                    value={assNote}
                                    onChange={(e) => setAssNote(e.target.value)} />
                            </Field>
                            <Field label="上传正式考核依据文件 *（必传）">
                                <FileDropField
                                    compact
                                    testid="sup-assess-file"
                                    label={assFile ? `已选择：${assFile.name}` : '拖拽正式考核依据文件至此处，或点击选择上传'}
                                    onFiles={(fs) => setAssFile(fs[0] || null)} />
                            </Field>
                            <div style={{ display: 'flex', gap: 8 }}>
                                <Button variant="danger" disabled={busy} data-testid="sup-assess-submit" onClick={submitAssess}>
                                    提交考核呈批（牵头领导 → 下达领导）
                                </Button>
                                <Button variant="outline" onClick={() => setAssessOpen(false)}>取消</Button>
                            </div>
                        </div>
                    )}

                    {activeAssess.map((as) => {
                        const myStep = (as.steps || []).find((s) => s.status === 'active' && s.approver === me?.username);
                        const attItems = as.attachments?.length ? as.attachments : (as.filename ? [{
                            id: `assess-${as.id}`,
                            filename: as.filename,
                            content_type: as.content_type || '',
                            url: `/api/supervision/assessments/${as.id}/file`,
                        }] : []);
                        return (
                            <div key={as.id} className="dws-subcard" data-testid={`sup-assess-item-${as.id}`}>
                                <div style={{ display: 'flex', gap: 6, alignItems: 'center', flexWrap: 'wrap' }}>
                                    <Pill tone={ASSESS_TONES[as.state] || 'warn'}>{ASSESS_STATE_NAMES[as.state] || as.state}</Pill>
                                    <span>发起人：{uName(as.proposer)} · {fmtTime(as.created_at)}</span>
                                </div>
                                <div style={{ marginTop: 4 }}>{as.note}</div>
                                <AttachmentList items={attItems} onPreview={setPreviewAtt} />
                                <StepChain steps={as.steps || []} t={t} />
                                {myStep && (
                                    <div style={{ marginTop: 8 }}>
                                        <input className="dws-in sm" placeholder="考核审批意见（退回时必填）…"
                                            data-testid={`sup-step-cm-${myStep.id}`}
                                            value={getStepCm(myStep.id)}
                                            onChange={(e) => setStepCm(myStep.id, e.target.value)} />
                                        <div style={{ display: 'flex', gap: 8, marginTop: 6 }}>
                                            <Button variant="primary" disabled={busy}
                                                data-testid={`sup-step-approve-${myStep.id}`}
                                                onClick={() => actGenericStep(myStep.id, 'approve')}>
                                                审定通过
                                            </Button>
                                            <Button variant="danger" disabled={busy}
                                                data-testid={`sup-step-reject-${myStep.id}`}
                                                onClick={() => actGenericStep(myStep.id, 'reject')}>
                                                退回考核
                                            </Button>
                                        </div>
                                    </div>
                                )}
                            </div>
                        );
                    })}

                    {historyAssess.length > 0 && (
                        <details style={{ marginTop: 6, fontSize: 12.5 }}>
                            <summary className="dws-muted" style={{ cursor: 'pointer', fontWeight: 500 }}>
                                历史已归档考核记录（{historyAssess.length} 条）
                            </summary>
                            <div style={{ marginTop: 8 }}>
                                {historyAssess.map((as) => {
                                    const attItems = as.attachments?.length ? as.attachments : (as.filename ? [{
                                        id: `assess-${as.id}`,
                                        filename: as.filename,
                                        content_type: as.content_type || '',
                                        url: `/api/supervision/assessments/${as.id}/file`,
                                    }] : []);
                                    return (
                                        <div key={as.id} className="dws-subcard" data-testid={`sup-assess-item-${as.id}`}>
                                            <div style={{ display: 'flex', gap: 6, alignItems: 'center', flexWrap: 'wrap' }}>
                                                <Pill tone={ASSESS_TONES[as.state] || 'warn'}>{ASSESS_STATE_NAMES[as.state] || as.state}</Pill>
                                                <span>发起人：{uName(as.proposer)} · {fmtTime(as.created_at)}</span>
                                            </div>
                                            <div style={{ marginTop: 4 }}>{as.note}</div>
                                            <AttachmentList items={attItems} onPreview={setPreviewAtt} />
                                            <StepChain steps={as.steps || []} t={t} />
                                        </div>
                                    );
                                })}
                            </div>
                        </details>
                    )}
                </div>
            )}

            <AttachmentPreviewModal att={previewAtt} onClose={() => setPreviewAtt(null)} />
        </div>
    );
}

export function TaskDetailDrawer({ task, me, t, cats, today, onBack, onClose, onChanged }) {
    return (
        <Drawer testid="sup-detail-drawer" kind="wide" width={880}
            title={<span style={{ display: 'inline-flex', alignItems: 'center', gap: 8 }}>
                {onBack && (
                    <button type="button" className="dws-mini" onClick={onBack}>← 返回列表</button>
                )}
                <span>督办事项全周期台账</span>
                {task?.code && <span className="dws-code">{task.code}</span>}
            </span>}
            onClose={onClose}>
            <TaskDetail task={task} me={me} cats={cats} today={today} t={t} onChanged={onChanged} onDeleted={onClose} />
        </Drawer>
    );
}
