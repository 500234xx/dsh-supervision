// 智慧督办 2.0 任务详情子组件：同构主办/协办支线卡片（1.2 三步承接 + 相似绑定 + 2.1 严格定时填报与质检）
import React, { useEffect, useState } from 'react';
import { api, fileToAttachmentPayload } from '../api.js';
import {
    fmtTime,
    FREQ_NAMES,
    FREQ_SHORT,
    LINE_STATUS_NAMES,
    LINE_STATUS_TONES,
    REPORT_STATE_NAMES,
    REPORT_STATUS_OPTIONS,
    STATUS_TONES,
    uName,
    uNames,
} from '../constants.js';
import {
    AttachmentList,
    Button,
    FailLoudBanner,
    Field,
    FileDropField,
    Pill,
    ScopedUserSelect,
    StepChain,
} from '../components/primitives.jsx';

export function SimilarSearchModal({ taskId, deptId, linkedCodes, onBind, onClose }) {
    const [q, setQ] = useState('');
    const [items, setItems] = useState([]);
    const [loading, setLoading] = useState(false);

    const search = (kw = q) => {
        setLoading(true);
        api(`/tasks/${taskId}/link-candidates?dept_id=${deptId}&q=${encodeURIComponent(kw)}`)
            .then((b) => setItems(b.items || []))
            .catch(() => setItems([]))
            .finally(() => setLoading(false));
    };

    useEffect(() => { search(''); }, [taskId, deptId]);

    return (
        <div className="dws-modal-mask" onClick={onClose} data-testid="sup-sim-more-modal">
            <div className="dws-modal" onClick={(e) => e.stopPropagation()}>
                <div className="dws-modal-hd">
                    <span>搜索绑定本部门关联任务（按唯一任务编号双向锚定）</span>
                    <button type="button" className="dws-mini" onClick={onClose}>✕</button>
                </div>
                <div className="dws-modal-bd">
                    <div style={{ display: 'flex', gap: 8, marginBottom: 10 }}>
                        <input className="dws-in" placeholder="输入任务编号、事项关键词、分类检索本部门全部任务…"
                            data-testid="sup-sim-search-in"
                            value={q}
                            onChange={(e) => setQ(e.target.value)}
                            onKeyDown={(e) => e.key === 'Enter' && search(q)} />
                        <Button variant="primary" onClick={() => search(q)}>检索</Button>
                    </div>
                    {loading ? (
                        <div className="dws-empty">检索中…</div>
                    ) : items.length === 0 ? (
                        <div className="dws-empty">本部门暂无其他可关联任务</div>
                    ) : (
                        <table className="dws-table">
                            <thead>
                                <tr>
                                    <th style={{ width: 115 }}>任务编号</th>
                                    <th>事项内容</th>
                                    <th style={{ width: 90 }}>本部门角色</th>
                                    <th style={{ width: 90 }}>状态</th>
                                    <th style={{ width: 90, textAlign: 'right' }}>操作</th>
                                </tr>
                            </thead>
                            <tbody>
                                {items.map((it) => {
                                    const bound = linkedCodes.has(it.code);
                                    return (
                                        <tr key={it.code}>
                                            <td><span className="dws-code">{it.code}</span></td>
                                            <td>
                                                <div>{it.title}</div>
                                                {it.latest_note && (
                                                    <div className="dws-muted" style={{ fontSize: 11.5 }}>
                                                        最新进展：{it.latest_note}
                                                    </div>
                                                )}
                                            </td>
                                            <td><Pill tone={it.branch_kind === 'resp' ? 'info' : 'muted'}>{it.branch_kind === 'resp' ? '主办' : '配合'}</Pill></td>
                                            <td><Pill tone={STATUS_TONES[it.status] || 'info'}>{it.status}</Pill></td>
                                            <td style={{ textAlign: 'right' }}>
                                                {bound ? (
                                                    <Pill tone="ok">已绑定</Pill>
                                                ) : (
                                                    <button type="button" className="dws-mini pri"
                                                        data-testid={`sup-sim-bind-${it.code}`}
                                                        onClick={() => onBind(it.code)}>
                                                        绑定
                                                    </button>
                                                )}
                                            </td>
                                        </tr>
                                    );
                                })}
                            </tbody>
                        </table>
                    )}
                </div>
            </div>
        </div>
    );
}

export function BranchPartitionCard({
    ln, detail, catFields, dirUsers, me, today, t,
    onReload, onPreviewAtt,
}) {
    const isResp = ln.kind !== 'coop';
    const isDeptMgr = Boolean(
        me?.inspector
        || (me?.dept_head_of || []).includes(ln.dept_id)
        || (me?.dept_admin_of || []).includes(ln.dept_id)
        || ln.dept_head === me?.username
        || ln.dept_admin === me?.username,
    );
    const isBranchExec = Boolean(
        me?.inspector
        || ln.executor === me?.username
        || isDeptMgr
        || (me?.member_dept_ids || []).includes(ln.dept_id),
    );
    const [proxyFill, setProxyFill] = useState(false);
    const canFillPlan = ln.executor ? (ln.executor === me?.username || me?.inspector) : isBranchExec;
    const canFillReport = ln.executor
        ? (ln.executor === me?.username || proxyFill)
        : isBranchExec;

    // Step 1 state: 指派执行人与选填监管主任
    const [assignForm, setAssignForm] = useState({
        executor: ln.executor || '',
        supervisor_head: ln.supervisor_head || '',
        dept_head: ln.dept_head || '',
    });
    const [showReassign, setShowReassign] = useState(false);

    // Step 2 state: 拟定标准/时限/频率 + 相似任务推荐
    const [planForm, setPlanForm] = useState({
        standard: ln.standard || '',
        deadline: ln.deadline || detail.deadline || '',
        freq: ln.freq || 'monthly',
    });
    const [simItems, setSimItems] = useState(null);
    const [simBusy, setSimBusy] = useState(false);
    const [simErr, setSimErr] = useState(null);
    const [moreModal, setMoreModal] = useState(false);

    // 按 step.id 独立维护审批意见，杜绝多卡串字
    const [stepComments, setStepComments] = useState({});
    const getStepCm = (sid) => stepComments[sid] || '';
    const setStepCm = (sid, val) => setStepComments((prev) => ({ ...prev, [sid]: val }));

    // 2.1 Scheduled Periodic Report state
    const branchReports = (detail.reports || []).filter((r) => r.dept_id === ln.dept_id && r.state !== 'voided');
    const openRep = branchReports.find((r) => r.state === 'open');
    const flowRep = branchReports.find((r) => r.state === 'flow');
    const doneReps = branchReports.filter((r) => r.state === 'done');
    const priorRep = doneReps[0] || ln.prior || null;

    const bounceComment = openRep?.bounced_comment || ln.bounced_comment || '';
    const bounceBy = openRep?.bounced_by || ln.bounced_by || '';
    const bounceAt = openRep?.bounced_at || ln.bounced_at || '';
    const isBounced = Boolean(bounceComment || ln.score === '未完成');

    const buildInitialRepForm = () => ({
        report_status: openRep?.report_status || (isBounced ? (priorRep?.report_status || '已完成') : '推进中'),
        progress_note: openRep?.progress_note || (isBounced ? (priorRep?.progress_note || ln.progress_note || '') : ''),
        progress_pct: openRep?.progress_pct ?? (isBounced ? (priorRep?.progress_pct ?? ln.progress_pct ?? '') : (ln.progress_pct ?? '')),
        delay_note: openRep?.delay_note || (isBounced ? (priorRep?.delay_note || '') : ''),
        sync_linked: false,
    });

    const [repForm, setRepForm] = useState(buildInitialRepForm);
    const [repFiles, setRepFiles] = useState([]);
    const [aiDraftBusy, setAiDraftBusy] = useState(false);
    const [aiDraftErr, setAiDraftErr] = useState(null);
    const [qcBusy, setQcBusy] = useState(false);
    const [qcErr, setQcErr] = useState(null);
    const [busy, setBusy] = useState(false);
    const [err, setErr] = useState(null);

    useEffect(() => {
        setAssignForm({
            executor: ln.executor || '',
            supervisor_head: ln.supervisor_head || '',
            dept_head: ln.dept_head || '',
        });
        setPlanForm({
            standard: ln.standard || '',
            deadline: ln.deadline || detail.deadline || '',
            freq: ln.freq || 'monthly',
        });
    }, [ln.dept_id, ln.executor, ln.supervisor_head, ln.dept_head, ln.standard, ln.deadline, ln.freq, detail.deadline]);

    // 当填报单被退回重填（含 2.1 四档「未完成」局部退回）或切换单据时，自动预填上轮草稿内容与状态防丢失
    useEffect(() => {
        if (!openRep) return;
        setRepForm((prev) => ({
            ...prev,
            report_status: openRep.report_status || (isBounced ? (priorRep?.report_status || '已完成') : '推进中'),
            progress_note: openRep.progress_note || (isBounced ? (priorRep?.progress_note || ln.progress_note || '') : ''),
            progress_pct: openRep.progress_pct ?? (isBounced ? (priorRep?.progress_pct ?? ln.progress_pct ?? '') : (ln.progress_pct ?? '')),
            delay_note: openRep.delay_note || (isBounced ? (priorRep?.delay_note || '') : ''),
        }));
    }, [openRep?.id, openRep?.status, isBounced, priorRep?.id]);

    const linkedTasks = detail.linked_tasks || [];
    const linkedCodes = new Set(linkedTasks.map((x) => x.code));

    const branchAcceptSteps = (detail.accept_steps || []).filter((s) => s.dept_id === ln.dept_id);
    const myAcceptStep = branchAcceptSteps.find((s) => s.status === 'active' && s.approver === me?.username);

    const flowRepSteps = flowRep
        ? (detail.report_steps || []).filter((s) => s.report_id === flowRep.id)
        : [];
    const myRepStep = flowRepSteps.find((s) => s.status === 'active' && s.approver === me?.username);
    const canSeeQc = Boolean(
        me?.inspector
        || myRepStep
        || isDeptMgr
        || ln.supervisor_head === me?.username
        || (ln.lead_leaders || []).includes(me?.username)
        || (detail.issue_leaders || []).includes(me?.username)
        || me?.principal,
    );

    const submitAssign = async () => {
        if (!assignForm.executor) {
            setErr('请指派具体执行人');
            return;
        }
        setBusy(true); setErr(null);
        try {
            await api(`/tasks/${detail.id}/branches/${ln.dept_id}/assign`, {
                method: 'POST',
                body: JSON.stringify(assignForm),
            });
            setShowReassign(false);
            onReload();
        } catch (e) {
            setErr(e.message);
        } finally {
            setBusy(false);
        }
    };

    const runSimilarAI = async () => {
        setSimBusy(true); setSimErr(null);
        try {
            const b = await api(`/tasks/${detail.id}/similar-recommend?dept_id=${ln.dept_id}`, {
                method: 'POST',
                body: '{}',
            });
            setSimItems(b.items || []);
        } catch (e) {
            setSimErr(e.message || 'AI 相似任务推荐失败');
        } finally {
            setSimBusy(false);
        }
    };

    const bindLink = async (code) => {
        setErr(null);
        try {
            await api(`/tasks/${detail.id}/links`, {
                method: 'POST',
                body: JSON.stringify({ other_code: code }),
            });
            onReload();
        } catch (e) {
            setErr(e.message);
        }
    };

    const unbindLink = async (code) => {
        if (!window.confirm(`确认解除与任务「${code}」的双向关联？`)) return;
        setErr(null);
        try {
            await api(`/tasks/${detail.id}/links/${encodeURIComponent(code)}`, {
                method: 'DELETE',
            });
            onReload();
        } catch (e) {
            setErr(e.message);
        }
    };

    const submitPlan = async () => {
        if (catFields.standard !== false && !planForm.standard.trim()) {
            setErr('请填写量化完成标准');
            return;
        }
        if (!planForm.deadline) {
            setErr('请设定完成时限');
            return;
        }
        setBusy(true); setErr(null);
        try {
            await api(`/tasks/${detail.id}/branches/${ln.dept_id}/plan`, {
                method: 'POST',
                body: JSON.stringify(planForm),
            });
            onReload();
        } catch (e) {
            setErr(e.message);
        } finally {
            setBusy(false);
        }
    };

    const actStep = async (stepId, action) => {
        const cm = getStepCm(stepId);
        if (action === 'reject' && !cm.trim()) {
            setErr('退回修改须填写退回意见');
            return;
        }
        setBusy(true); setErr(null);
        try {
            await api(`/steps/${stepId}`, {
                method: 'POST',
                body: JSON.stringify({ action, comment: cm }),
            });
            setStepCm(stepId, '');
            onReload();
        } catch (e) {
            setErr(e.message);
        } finally {
            setBusy(false);
        }
    };

    const handleRepFileList = async (files) => {
        if (!files?.length) return;
        try {
            const converted = await Promise.all(files.map(fileToAttachmentPayload));
            setRepFiles((prev) => [...prev, ...converted]);
        } catch (e2) {
            setErr(e2.message);
        }
    };

    const runReportAiDraft = async () => {
        if (!openRep) return;
        setAiDraftBusy(true); setAiDraftErr(null);
        try {
            const b = await api(`/reports/${openRep.id}/ai-draft`, {
                method: 'POST',
                body: JSON.stringify({ rough_note: repForm.progress_note }),
            });
            const d = b?.draft || b || {};
            setRepForm((prev) => ({
                ...prev,
                progress_note: d.progress_note || prev.progress_note,
                ...(d.progress_pct != null ? { progress_pct: d.progress_pct } : {}),
                ...(d.report_status ? { report_status: d.report_status } : {}),
                ...(d.delay_note !== undefined ? { delay_note: d.delay_note || prev.delay_note } : {}),
            }));
        } catch (e) {
            setAiDraftErr(e.message || 'AI 进展润色失败');
        } finally {
            setAiDraftBusy(false);
        }
    };

    const importLinkedContent = () => {
        const withNote = linkedTasks.find((x) => x.latest_report?.progress_note);
        if (!withNote) {
            setErr('关联任务尚无已提交的填报内容可带入');
            return;
        }
        const lr = withNote.latest_report;
        setRepForm((prev) => ({
            ...prev,
            progress_note: lr.progress_note || prev.progress_note,
            report_status: lr.report_status || prev.report_status,
            progress_pct: lr.progress_pct ?? prev.progress_pct,
            delay_note: lr.delay_note || prev.delay_note,
        }));
    };

    const submitReport = async () => {
        if (!openRep) return;
        if (!repForm.progress_note.trim()) {
            setErr('请填写本期完成情况');
            return;
        }
        if (repForm.report_status === '延期' && !repForm.delay_note.trim()) {
            setErr('状态为「延期」时必须填写延期原因与后续措施');
            return;
        }
        setBusy(true); setErr(null);
        try {
            await api(`/reports/${openRep.id}/submit`, {
                method: 'POST',
                body: JSON.stringify({
                    report_status: repForm.report_status,
                    progress_note: repForm.progress_note.trim(),
                    progress_pct: catFields.progress_pct !== false && repForm.progress_pct !== ''
                        ? Number(repForm.progress_pct) : null,
                    delay_note: repForm.delay_note.trim() || null,
                    attachments: repFiles,
                    sync_linked: Boolean(repForm.sync_linked),
                }),
            });
            setRepFiles([]);
            onReload();
        } catch (e) {
            setErr(e.message);
        } finally {
            setBusy(false);
        }
    };

    const triggerManualQc = async (repId) => {
        setQcBusy(true); setQcErr(null);
        try {
            await api(`/reports/${repId}/ai-check`, { method: 'POST', body: '{}' });
            onReload();
        } catch (e) {
            setQcErr(e.message || 'AI 填报质检失败');
        } finally {
            setQcBusy(false);
        }
    };

    const branchOverdue = Boolean(
        today && ln.deadline && ln.deadline < today
        && !['line_completed', 'archived'].includes(ln.line_status),
    );

    return (
        <div className="dws-branch-card" data-testid={`sup-branch-${ln.dept_id}`}>
            {/* 支线头部状态栏 */}
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8, flexWrap: 'wrap', marginBottom: 8 }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
                    <Pill tone={isResp ? 'info' : 'muted'}>{isResp ? '主办' : '配合'}</Pill>
                    <b style={{ fontSize: 13.5 }}>{ln.dept_name}</b>
                    <Pill tone={LINE_STATUS_TONES[ln.line_status] || 'info'} testid={`sup-branch-st-${ln.dept_id}`}>
                        {LINE_STATUS_NAMES[ln.line_status] || ln.line_status}
                    </Pill>
                    {branchOverdue && (
                        <Pill tone={isResp ? 'danger' : 'warn'}>
                            {isResp ? '主办已超期' : '配合已滞后'}
                        </Pill>
                    )}
                    {ln.score && (
                        <Pill tone={ln.score === '未完成' ? 'danger' : 'ok'} testid={`sup-branch-score-${ln.dept_id}`}>
                            销项评定：{ln.score}
                        </Pill>
                    )}
                </div>
                <div style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 12 }}>
                    {catFields.progress_pct !== false && (
                        <span className="dws-count">进度 {ln.progress_pct ?? 0}%</span>
                    )}
                    {isDeptMgr && ln.line_status === 'pending_plan' && (
                        <button type="button" className="dws-mini" onClick={() => setShowReassign(!showReassign)}>
                            {showReassign ? '收起改派' : '改派执行人'}
                        </button>
                    )}
                </div>
            </div>

            {/* 支线人员与承接口径摘要 */}
            <div className="dws-kv" style={{ margin: '4px 0 8px' }}>
                <div><span className="dws-kv-k">具体执行人：</span><b>{uName(ln.executor)}</b></div>
                {ln.supervisor_head && <div><span className="dws-kv-k">任务监管主任：</span>{uName(ln.supervisor_head)}</div>}
                {catFields.dept_head !== false && <div><span className="dws-kv-k">部门负责人：</span>{uName(ln.dept_head)}</div>}
                {catFields.lead_leader !== false && <div><span className="dws-kv-k">牵头领导：</span>{uNames(ln.lead_leaders)}</div>}
                <div><span className="dws-kv-k">完成时限：</span><span className={branchOverdue ? 'dws-late' : ''}>{ln.deadline || '待拟定'}</span></div>
                <div><span className="dws-kv-k">反馈频率：</span>{FREQ_SHORT[ln.freq] || ln.freq || '—'}</div>
            </div>
            {catFields.standard !== false && ln.standard && (
                <div style={{ fontSize: 12, color: '#2B3B38', background: '#F6F9F8', padding: '6px 10px', borderRadius: 6, marginBottom: 8 }}>
                    <span className="dws-muted">完成标准：</span>{ln.standard}
                </div>
            )}

            {/* ==================== 1.2 Step 1：指派具体执行人与选填任务监管主任 ==================== */}
            {(ln.line_status === 'pending_assign' || showReassign) && isDeptMgr && (
                <div className="dws-subcard" data-testid={`sup-assign-box-${ln.dept_id}`} style={{ background: '#F9FCFB' }}>
                    <div style={{ fontWeight: 600, marginBottom: 8, color: '#005447' }}>
                        1.2 第一步：指派本部门具体执行人（可增选任务监管主任）
                    </div>
                    <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(185px,1fr))', gap: 8 }}>
                        <Field label="具体执行人 *">
                            <ScopedUserSelect compact value={assignForm.executor}
                                testid={`sup-assign-exec-${ln.dept_id}`}
                                users={dirUsers} preferDeptName={ln.dept_name} placeholder="选择具体执行人…"
                                onChange={(v) => setAssignForm({ ...assignForm, executor: v })} />
                        </Field>
                        <Field label="任务监管主任（选填，审核先于部门负责人）">
                            <ScopedUserSelect compact value={assignForm.supervisor_head}
                                testid={`sup-assign-sup-${ln.dept_id}`}
                                users={dirUsers} preferDeptName={ln.dept_name} placeholder="（不设监管主任）"
                                onChange={(v) => setAssignForm({ ...assignForm, supervisor_head: v })} />
                        </Field>
                        {catFields.dept_head !== false && (
                            <Field label="部门负责人">
                                <ScopedUserSelect compact value={assignForm.dept_head}
                                    testid={`sup-assign-head-${ln.dept_id}`}
                                    users={dirUsers} preferDeptName={ln.dept_name} placeholder="选择部门负责人…"
                                    onChange={(v) => setAssignForm({ ...assignForm, dept_head: v })} />
                            </Field>
                        )}
                    </div>
                    <Button variant="primary" disabled={busy} data-testid={`sup-assign-submit-${ln.dept_id}`}
                        onClick={submitAssign}>
                        {busy ? '指派中…' : '确认指派并转执行人拟定计划'}
                    </Button>
                </div>
            )}

            {/* ==================== 1.2 Step 2：具体执行人拟定标准/时限/频率 + 相似任务绑定 ==================== */}
            {ln.line_status === 'pending_plan' && canFillPlan && (
                <div className="dws-subcard" data-testid={`sup-plan-box-${ln.dept_id}`} style={{ background: '#F9FCFB' }}>
                    <div style={{ fontWeight: 600, marginBottom: 8, color: '#005447' }}>
                        1.2 第二步：拟定量化承接方案与相似任务绑定
                    </div>
                    {catFields.standard !== false && (
                        <Field label="量化完成标准 *">
                            <textarea className="dws-in" style={{ minHeight: 54 }}
                                data-testid={`sup-plan-std-${ln.dept_id}`}
                                placeholder="明确交付物、量化验收指标与里程碑节点…"
                                value={planForm.standard}
                                onChange={(e) => setPlanForm({ ...planForm, standard: e.target.value })} />
                        </Field>
                    )}
                    <div style={{ display: 'grid', gridTemplateColumns: '1fr 1.2fr', gap: 10 }}>
                        <Field label="本部门完成时限 *">
                            <input type="date" className="dws-in"
                                data-testid={`sup-plan-ddl-${ln.dept_id}`}
                                value={planForm.deadline}
                                onChange={(e) => setPlanForm({ ...planForm, deadline: e.target.value })} />
                        </Field>
                        <Field label="周期反馈频率 *（生效后严格定时推送填报单）">
                            <select className="dws-in"
                                data-testid={`sup-plan-freq-${ln.dept_id}`}
                                value={planForm.freq}
                                onChange={(e) => setPlanForm({ ...planForm, freq: e.target.value })}>
                                {Object.entries(FREQ_NAMES).map(([k, v]) => (
                                    <option key={k} value={k}>{v}</option>
                                ))}
                            </select>
                        </Field>
                    </div>

                    {/* 1.2 内嵌相似任务绑定（双向任务编号锚定，无生效后二次弹窗） */}
                    <div style={{ borderTop: '1px dashed #D6E4E0', paddingTop: 8, marginTop: 4, marginBottom: 10 }}>
                        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8, flexWrap: 'wrap', marginBottom: 6 }}>
                            <span style={{ fontSize: 12.5, fontWeight: 600 }}>
                                相似关联任务绑定（2.1 填报时支持一键带入与同步更新）
                            </span>
                            <div style={{ display: 'flex', gap: 6 }}>
                                <button type="button" className="dws-mini" disabled={simBusy}
                                    data-testid={`sup-sim-ai-${ln.dept_id}`}
                                    onClick={runSimilarAI}>
                                    {simBusy ? '推荐中…' : '✦ AI 推荐相似任务'}
                                </button>
                                <button type="button" className="dws-mini"
                                    data-testid={`sup-sim-more-${ln.dept_id}`}
                                    onClick={() => setMoreModal(true)}>
                                    更多本部门任务…
                                </button>
                            </div>
                        </div>

                        <FailLoudBanner error={simErr} onRetry={runSimilarAI} busy={simBusy} testid={`sup-sim-err-${ln.dept_id}`} />

                        {linkedTasks.length > 0 && (
                            <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginBottom: 6 }}>
                                {linkedTasks.map((lt) => (
                                    <span key={lt.code} className="dws-pill ok" data-testid={`sup-linked-${lt.code}`}>
                                        <span>🔗 {lt.code} {lt.title.slice(0, 22)}</span>
                                        <button type="button" className="dws-chip-rm"
                                            data-testid={`sup-unlink-${lt.code}`}
                                            onClick={() => unbindLink(lt.code)}>×</button>
                                    </span>
                                ))}
                            </div>
                        )}

                        {Array.isArray(simItems) && (
                            simItems.length === 0 ? (
                                <div className="dws-muted" style={{ fontSize: 12 }}>AI 未发现本部门高度相似任务，可点击「更多本部门任务」检索绑定。</div>
                            ) : (
                                <div style={{ display: 'flex', flexDirection: 'column', gap: 5 }}>
                                    {simItems.map((s) => (
                                        <div key={s.code} className="dws-todo" style={{ marginTop: 0, padding: '6px 10px' }}>
                                            <span className="dws-code">{s.code}</span>
                                            <span style={{ flex: 1 }}>{s.title} <span className="dws-muted">（{s.reason}）</span></span>
                                            {linkedCodes.has(s.code) ? (
                                                <Pill tone="ok">已绑定</Pill>
                                            ) : (
                                                <button type="button" className="dws-mini pri" onClick={() => bindLink(s.code)}>
                                                    绑定关联
                                                </button>
                                            )}
                                        </div>
                                    ))}
                                </div>
                            )
                        )}
                    </div>

                    <Button variant="primary" disabled={busy} data-testid={`sup-plan-submit-${ln.dept_id}`}
                        onClick={submitPlan}>
                        {busy ? '提交中…' : '提交承接方案并进入本支线审核'}
                    </Button>
                </div>
            )}

            {/* ==================== 1.2 Step 3：本支线承接审核链 ==================== */}
            {branchAcceptSteps.length > 0 && (
                <div style={{ marginTop: 6 }}>
                    <StepChain steps={branchAcceptSteps} t={t} testid={`sup-accept-chain-${ln.dept_id}`} />
                    {myAcceptStep && (
                        <div className="dws-subcard" style={{ marginTop: 8, background: '#EEF6F4', borderColor: '#CFE4DF' }}
                            data-testid={`sup-my-accept-step-${myAcceptStep.id}`}>
                            <div style={{ fontWeight: 600, marginBottom: 6, color: '#005447' }}>
                                轮到您审核本支线承接方案
                            </div>
                            <input className="dws-in sm" placeholder="填写审核意见（退回时必填）…"
                                data-testid={`sup-step-cm-${myAcceptStep.id}`}
                                value={getStepCm(myAcceptStep.id)}
                                onChange={(e) => setStepCm(myAcceptStep.id, e.target.value)} />
                            <div style={{ display: 'flex', gap: 8, marginTop: 8 }}>
                                <Button variant="primary" disabled={busy}
                                    data-testid={`sup-step-approve-${myAcceptStep.id}`}
                                    onClick={() => actStep(myAcceptStep.id, 'approve')}>
                                    审核通过
                                </Button>
                                <Button variant="danger" disabled={busy}
                                    data-testid={`sup-step-reject-${myAcceptStep.id}`}
                                    onClick={() => actStep(myAcceptStep.id, 'reject')}>
                                    退回执行人修改
                                </Button>
                            </div>
                        </div>
                    )}
                </div>
            )}

            {/* ==================== 2.1 严格定时周期填报（严禁提前自建填报按钮） ==================== */}
            {detail.stage === 'active' && ln.line_status === 'line_completed' && (
                <div className="dws-info" data-testid={`sup-line-done-${ln.dept_id}`}>
                    ✓ <b>本部门已结项</b>：本支线已完成阶段交付并通过本线领导审定，后续周期不再重复催报，待全单收口统一打分归档。
                </div>
            )}

            {detail.stage === 'active' && ln.line_status === 'active' && !openRep && !flowRep && (
                <div className="dws-muted" style={{ fontSize: 12, padding: '6px 10px', background: '#F8FAFA', borderRadius: 6, border: '1px solid #EBF0EE' }}
                    data-testid={`sup-wait-schedule-${ln.dept_id}`}>
                    ⏱ 本支线按「{FREQ_NAMES[ln.freq] || '定时周期'}」自动推送填报单（当前未到触发窗口或本期已审结）。
                </div>
            )}

            {detail.stage === 'active' && isBounced && !openRep && (
                <div style={{
                    marginTop: 8, padding: '9px 12px', borderRadius: 6,
                    background: '#FEF2F2', border: '1px solid #FECACA', borderLeft: '3px solid #DC2626',
                    color: '#991B1B', fontSize: 12.5, lineHeight: 1.55,
                }} data-testid={`sup-branch-bounced-${ln.dept_id}`}>
                    <div>
                        <b>退回整改通知</b>
                        {bounceBy && <span> · 退回人：{uName(bounceBy)}</span>}
                        {bounceAt && <span> · {fmtTime(bounceAt)}</span>}
                    </div>
                    <div style={{ marginTop: 2 }}>退回原因：「{bounceComment || '销项评定为未完成，请按要求继续整改'}」</div>
                </div>
            )}

            {openRep && !canFillReport && (
                <div style={{ marginTop: 8 }}>
                    {isBounced && (
                        <div style={{
                            margin: '0 0 8px', padding: '9px 12px', borderRadius: 6,
                            background: '#FEF2F2', border: '1px solid #FECACA', borderLeft: '3px solid #DC2626',
                            color: '#991B1B', fontSize: 12.5, lineHeight: 1.55,
                        }} data-testid={`sup-rep-bounced-ro-${openRep.id}`}>
                            <div>
                                <b>退回整改通知</b>
                                {bounceBy && <span> · 退回人：{uName(bounceBy)}</span>}
                                {bounceAt && <span> · {fmtTime(bounceAt)}</span>}
                            </div>
                            <div style={{ marginTop: 2 }}>退回原因：「{bounceComment || '销项评定为未完成，退回本支线继续整改'}」</div>
                        </div>
                    )}
                    <div style={{
                        display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8, flexWrap: 'wrap',
                        fontSize: 12.5, padding: '8px 12px', background: '#F8FAFA', borderRadius: 6, border: '1px solid #E5EBE9',
                    }} data-testid={`sup-rep-readonly-${openRep.id}`}>
                        <span>
                            本期定时填报单（{openRep.period_start} ～ 截止 {openRep.period_end}）· 待具体执行人 <b>{uName(ln.executor)}</b> 填报
                            {openRep.late && <span className="dws-late" style={{ marginLeft: 6 }}>· 未按时反馈</span>}
                        </span>
                        {(me?.inspector || isDeptMgr) && (
                            <button type="button" className="dws-mini" onClick={() => setProxyFill(true)}>
                                代为填报
                            </button>
                        )}
                    </div>
                </div>
            )}

            {openRep && canFillReport && (
                <div className="dws-subcard" style={{ marginTop: 8, background: '#F9FCFB', borderColor: '#CFE4DF' }}
                    data-testid={`sup-rep-form-${openRep.id}`}>
                    {isBounced && (
                        <div style={{
                            margin: '0 0 10px', padding: '9px 12px', borderRadius: 6,
                            background: '#FEF2F2', border: '1px solid #FECACA', borderLeft: '3px solid #DC2626',
                            color: '#991B1B', fontSize: 12.5, lineHeight: 1.55,
                        }} data-testid={`sup-rep-bounced-${openRep.id}`}>
                            <div>
                                <b>退回整改通知</b>
                                {bounceBy && <span> · 退回人：{uName(bounceBy)}</span>}
                                {bounceAt && <span> · {fmtTime(bounceAt)}</span>}
                            </div>
                            <div style={{ marginTop: 2 }}>
                                退回原因：「{bounceComment || '销项评定为未完成，退回本支线继续整改'}」（已自动带入上轮填报草稿与状态，请补充整改实绩后重新提交）
                            </div>
                        </div>
                    )}
                    <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8, flexWrap: 'wrap', marginBottom: 8 }}>
                        <span style={{ fontWeight: 600, color: '#005447' }}>
                            2.1 本期定时填报单（周期 {openRep.period_start} ～ 截止 {openRep.period_end}）
                            {openRep.late && <span className="dws-late" style={{ marginLeft: 6 }}>· 未按时反馈</span>}
                        </span>
                        <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                            {priorRep && (
                                <button type="button" className="dws-mini"
                                    data-testid={`sup-rep-prior-${openRep.id}`}
                                    onClick={() => setRepForm((p) => ({
                                        ...p,
                                        report_status: priorRep.report_status || p.report_status,
                                        progress_note: priorRep.progress_note || p.progress_note,
                                        progress_pct: priorRep.progress_pct ?? p.progress_pct,
                                    }))}>
                                    带入上期
                                </button>
                            )}
                            {linkedTasks.length > 0 && (
                                <button type="button" className="dws-mini"
                                    data-testid={`sup-rep-cite-linked-${openRep.id}`}
                                    onClick={importLinkedContent}>
                                    一键带入关联任务内容
                                </button>
                            )}
                            <button type="button" className="dws-mini pri" disabled={aiDraftBusy}
                                data-testid={`sup-rep-ai-${openRep.id}`}
                                onClick={runReportAiDraft}>
                                {aiDraftBusy ? '润色中…' : '✦ AI 辅助润色'}
                            </button>
                        </div>
                    </div>
                    <FailLoudBanner error={aiDraftErr} onRetry={runReportAiDraft} busy={aiDraftBusy} testid={`sup-rep-ai-err-${openRep.id}`} />

                    <div style={{ display: 'grid', gridTemplateColumns: catFields.progress_pct !== false ? '1fr 1fr' : '1fr', gap: 10 }}>
                        <Field label="本期完成状态 *（选「已完成」审核通过后即标记本部门已结项）">
                            <select className="dws-in" data-testid={`sup-rep-status-${openRep.id}`}
                                value={repForm.report_status}
                                onChange={(e) => setRepForm({ ...repForm, report_status: e.target.value })}>
                                {REPORT_STATUS_OPTIONS.map((o) => <option key={o} value={o}>{o}</option>)}
                            </select>
                        </Field>
                        {catFields.progress_pct !== false && (
                            <Field label="形象进度 %（0-100）">
                                <input type="number" min="0" max="100" className="dws-in"
                                    data-testid={`sup-rep-pct-${openRep.id}`}
                                    value={repForm.progress_pct}
                                    onChange={(e) => setRepForm({ ...repForm, progress_pct: e.target.value })} />
                            </Field>
                        )}
                    </div>

                    <Field label="本期完成情况 *（提炼量化成果与阶段交付物）">
                        <textarea className="dws-in" style={{ minHeight: 68 }}
                            data-testid={`sup-rep-note-${openRep.id}`}
                            placeholder="填写实质性推进数据与节点完成情况…"
                            value={repForm.progress_note}
                            onChange={(e) => setRepForm({ ...repForm, progress_note: e.target.value })} />
                    </Field>

                    {repForm.report_status === '延期' && (
                        <Field label="延期原因与追赶措施 *">
                            <textarea className="dws-in" style={{ minHeight: 50 }}
                                data-testid={`sup-rep-delay-${openRep.id}`}
                                value={repForm.delay_note}
                                onChange={(e) => setRepForm({ ...repForm, delay_note: e.target.value })} />
                        </Field>
                    )}

                    <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 10, flexWrap: 'wrap', marginBottom: 8 }}>
                        <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap', flex: 1, minWidth: 220 }}>
                            <div style={{ minWidth: 230 }}>
                                <FileDropField
                                    compact
                                    multiple
                                    testid={`sup-rep-file-${openRep.id}`}
                                    label="拖拽或点击上传佐证附件"
                                    onFiles={handleRepFileList} />
                            </div>
                            {repFiles.map((f, idx) => (
                                <span key={idx} className="dws-pill muted">
                                    {f.filename}
                                    <button type="button" className="dws-chip-rm"
                                        onClick={() => setRepFiles(repFiles.filter((_, j) => j !== idx))}>×</button>
                                </span>
                            ))}
                        </div>
                        {linkedTasks.length > 0 && (
                            <label style={{ fontSize: 12.5, fontWeight: 600, color: '#005447', cursor: 'pointer', display: 'inline-flex', alignItems: 'center', gap: 5 }}>
                                <input type="checkbox" checked={repForm.sync_linked}
                                    data-testid={`sup-rep-sync-linked-${openRep.id}`}
                                    onChange={(e) => setRepForm({ ...repForm, sync_linked: e.target.checked })} />
                                同步更新关联任务（{linkedTasks.map((x) => x.code).join('、')}）
                            </label>
                        )}
                    </div>

                    <Button variant="primary" disabled={busy} data-testid={`sup-rep-submit-${openRep.id}`}
                        onClick={submitReport}>
                        {busy ? '提交中…' : '提交本期填报并送审'}
                    </Button>
                </div>
            )}

            {/* 审核中的本期填报 + AI 质检诊断 */}
            {flowRep && (
                <div className="dws-subcard" style={{ marginTop: 8 }} data-testid={`sup-rep-flow-${flowRep.id}`}>
                    <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8, flexWrap: 'wrap' }}>
                        <span>
                            <b>本期填报审核中</b>（{flowRep.period_start} ～ {flowRep.period_end}）·
                            <Pill tone={STATUS_TONES[flowRep.report_status] || 'info'} style={{ marginLeft: 6 }}>{flowRep.report_status}</Pill>
                            {flowRep.progress_pct != null && <span className="dws-muted" style={{ marginLeft: 6 }}>{flowRep.progress_pct}%</span>}
                        </span>
                        {me?.inspector && (
                            <button type="button" className="dws-mini" disabled={qcBusy}
                                data-testid={`sup-rep-qc-btn-${flowRep.id}`}
                                onClick={() => triggerManualQc(flowRep.id)}>
                                {qcBusy ? '质检中…' : '✦ AI 填报质检'}
                            </button>
                        )}
                    </div>
                    <div style={{ marginTop: 6, fontSize: 12.5 }}>{flowRep.progress_note}</div>
                    {flowRep.delay_note && <div className="dws-late" style={{ fontSize: 12, marginTop: 3 }}>延期说明：{flowRep.delay_note}</div>}
                    <AttachmentList items={flowRep.attachments} onPreview={onPreviewAtt} />
                    {canSeeQc && flowRep.check && !flowRep.check.passed && (
                        <div className="dws-attn" style={{ margin: '8px 0 0', padding: '7px 10px' }} data-testid={`sup-rep-qc-warn-${flowRep.id}`}>
                            <b>⚠️ AI 进展质量检测风险提示：</b>{flowRep.check.note}
                        </div>
                    )}
                    <FailLoudBanner error={qcErr} onRetry={() => triggerManualQc(flowRep.id)} busy={qcBusy} />
                    <StepChain steps={flowRepSteps} t={t} />
                    {myRepStep && (
                        <div style={{ marginTop: 8, paddingTop: 8, borderTop: '1px solid #EEF2F1' }}>
                            <input className="dws-in sm" placeholder="审核意见（退回重填时必填）…"
                                data-testid={`sup-step-cm-${myRepStep.id}`}
                                value={getStepCm(myRepStep.id)}
                                onChange={(e) => setStepCm(myRepStep.id, e.target.value)} />
                            <div style={{ display: 'flex', gap: 8, marginTop: 8 }}>
                                <Button variant="primary" disabled={busy}
                                    data-testid={`sup-step-approve-${myRepStep.id}`}
                                    onClick={() => actStep(myRepStep.id, 'approve')}>
                                    通过填报
                                </Button>
                                <Button variant="danger" disabled={busy}
                                    data-testid={`sup-step-reject-${myRepStep.id}`}
                                    onClick={() => actStep(myRepStep.id, 'reject')}>
                                    退回重填
                                </Button>
                            </div>
                        </div>
                    )}
                </div>
            )}

            {/* 历史填报折叠条 */}
            {doneReps.length > 0 && (
                <details style={{ marginTop: 6, fontSize: 12 }}>
                    <summary className="dws-muted" style={{ cursor: 'pointer' }}>
                        历史已审结填报记录（{doneReps.length} 期）
                    </summary>
                    <div style={{ marginTop: 6, display: 'flex', flexDirection: 'column', gap: 6 }}>
                        {doneReps.map((r) => (
                            <div key={r.id} style={{ padding: '6px 10px', background: '#F8FAFA', borderRadius: 6, border: '1px solid #EBF0EE' }}>
                                <div style={{ display: 'flex', justifyContent: 'space-between', gap: 8 }}>
                                    <span><b>{r.period_end}</b> · {r.report_status}{r.progress_pct != null ? ` (${r.progress_pct}%)` : ''}</span>
                                    <span className="dws-muted">{REPORT_STATE_NAMES[r.state] || r.state}</span>
                                </div>
                                <div style={{ marginTop: 3 }}>{r.progress_note}</div>
                                <AttachmentList items={r.attachments} onPreview={onPreviewAtt} />
                                {canSeeQc && r.check && !r.check.passed && (
                                    <div style={{ color: '#C43228', marginTop: 3 }}>⚠️ AI 质检提示：{r.check.note}</div>
                                )}
                            </div>
                        ))}
                    </div>
                </details>
            )}

            {err && <div className="dws-err" style={{ marginTop: 8 }}>{err}</div>}
            {moreModal && (
                <SimilarSearchModal
                    taskId={detail.id}
                    deptId={ln.dept_id}
                    linkedCodes={linkedCodes}
                    onBind={(code) => { bindLink(code); setMoreModal(false); }}
                    onClose={() => setMoreModal(false)} />
            )}
        </div>
    );
}
