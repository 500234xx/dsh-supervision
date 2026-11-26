// 智慧督办 2.0：1.1 手工交办立项抽屉、Fail-Loud 文档智能抽取 / Excel 幂等导入抽屉与穿透清单抽屉
import React, { useEffect, useMemo, useState } from 'react';
import { api } from '../api.js';
import { _dirUsersMap, API } from '../constants.js';
import {
    Button,
    CleanTaskTable,
    ComboSelect,
    CustomInput,
    Drawer,
    FailLoudBanner,
    Field,
    FileDropField,
    MultiUserSelect,
    Pill,
    Section,
} from '../components/primitives.jsx';

function DeptMultiPicker({
    depts,
    valueNames,
    onChangeNames,
    unresolvedNames = [],
    onChangeUnresolved,
    excludeNames = [],
    required = false,
    placeholder = '+ 选择部门',
}) {
    const enabledNameSet = useMemo(
        () => new Set((depts || []).filter((d) => d.enabled).map((d) => d.name)),
        [depts],
    );
    const selected = Array.isArray(valueNames) ? valueNames.filter(Boolean) : [];
    const unresolved = Array.isArray(unresolvedNames) ? unresolvedNames.filter(Boolean) : [];
    const avail = (depts || []).filter(
        (d) => d.enabled && !selected.includes(d.name) && !(excludeNames || []).includes(d.name),
    );
    return (
        <div style={{ display: 'flex', gap: 4, flexWrap: 'wrap', alignItems: 'center' }}>
            {selected.map((nm) => {
                const known = enabledNameSet.size === 0 || enabledNameSet.has(nm);
                return (
                    <span key={nm} className={`dws-pill ${known ? 'info' : 'danger'}`} style={{ gap: 3 }}
                        title={known ? undefined : '该部门名称未在当前接入组织名录中匹配，请移除并重新选择标准部门'}>
                        <span>{known ? nm : `⚠️ 未识别：${nm}`}</span>
                        <button type="button" className="dws-chip-rm"
                            onClick={() => onChangeNames(selected.filter((x) => x !== nm))}>×</button>
                    </span>
                );
            })}
            {unresolved.map((bad) => (
                <span key={`bad-${bad}`} className="dws-pill danger" style={{ gap: 3 }}
                    title="导入原文中的部门简称未能自动识别，请手动选择对应标准部门">
                    <span>⚠️ 未匹配：{bad}</span>
                    {onChangeUnresolved && (
                        <button type="button" className="dws-chip-rm"
                            onClick={() => onChangeUnresolved(unresolved.filter((x) => x !== bad))}>×</button>
                    )}
                </span>
            ))}
            {required && selected.length === 0 && unresolved.length === 0 && (
                <Pill tone="warn">待指定主办部门</Pill>
            )}
            {avail.length > 0 && (
                <select className="dws-in sm auto" style={{ width: 112 }} value=""
                    onChange={(e) => {
                        if (e.target.value) onChangeNames([...selected, e.target.value]);
                    }}>
                    <option value="">{placeholder}</option>
                    {avail.map((d) => <option key={d.id} value={d.name}>{d.name}</option>)}
                </select>
            )}
        </div>
    );
}

export function CreateDrawer({ t, categories, onClose, onCreated, me }) {
    const [deptsData, setDeptsData] = useState(null);
    const [dictItems, setDictItems] = useState([]);
    const [org, setOrg] = useState(null);
    const [form, setForm] = useState({
        category_id: categories[0]?.id || '',
        l1_cat: '',
        l2_cat: '',
        l3_cat: '',
        assign_date: '',
        title: '',
        deadline: '',
        included: true,
        remark: '',
    });
    const [respIds, setRespIds] = useState([]);
    const [allDepts, setAllDepts] = useState(false);
    const [coopIds, setCoopIds] = useState([]);
    const [branchLeads, setBranchLeads] = useState({}); // { [deptId]: [username, ...] }
    const [issueLeaders, setIssueLeaders] = useState([]);
    const [extra, setExtra] = useState({});
    const [err, setErr] = useState(null);
    const [busy, setBusy] = useState(false);

    useEffect(() => {
        api('/depts').then((b) => {
            setDeptsData(b);
            if (b?.principal) setIssueLeaders((prev) => (prev.length ? prev : [b.principal]));
        }).catch((e) => setErr(e.message));
        api('/dict').then((b) => setDictItems(b.items || [])).catch(() => {});
        fetch('/services/supervision/api/org', { credentials: 'same-origin' })
            .then((r) => (r.ok ? r.json() : null))
            .then((b) => b && setOrg(b))
            .catch(() => {});
    }, []);

    const curCat = useMemo(
        () => (categories || []).find((c) => Number(c.id) === Number(form.category_id)) || categories[0],
        [categories, form.category_id],
    );
    const flds = curCat?.config?.fields || {};
    const cfields = curCat?.config?.custom_fields || [];
    const enabledDepts = (deptsData?.departments || []).filter((d) => d.enabled);
    const deptById = useMemo(
        () => Object.fromEntries(enabledDepts.map((d) => [d.id, d])),
        [enabledDepts],
    );
    const deptNames = useMemo(
        () => Object.fromEntries(enabledDepts.map((d) => [d.id, d.name])),
        [enabledDepts],
    );
    const dirUsers = useMemo(() => Object.values(_dirUsersMap), [org, deptsData]);
    const orgUsers = useMemo(() => {
        const s = new Set();
        for (const d of org?.departments || []) {
            for (const u of d.members || []) s.add(u);
            for (const u of Object.values(d.roles || {})) if (u) s.add(u);
        }
        if (org?.principal) s.add(org.principal);
        return [...s].sort();
    }, [org]);

    const l1Options = useMemo(
        () => [...new Set(dictItems.map((x) => x.l1_name).filter(Boolean))],
        [dictItems],
    );
    const l2Options = useMemo(
        () => [...new Set(
            dictItems
                .filter((x) => !form.l1_cat || x.l1_name === form.l1_cat)
                .map((x) => x.l2_name)
                .filter(Boolean),
        )],
        [dictItems, form.l1_cat],
    );

    const effRespIds = allDepts ? enabledDepts.map((d) => d.id) : respIds;
    const effCoopIds = coopIds.filter((id) => !effRespIds.includes(id));

    const ensureDefaultLead = (did, nextMap) => {
        if (!nextMap[did]) {
            const ldr = deptById[did]?.roles?.leader;
            nextMap[did] = ldr ? [ldr] : [];
        }
    };

    const toggleResp = (id) => {
        const next = respIds.includes(id) ? respIds.filter((x) => x !== id) : [...respIds, id];
        setRespIds(next);
        setCoopIds((prev) => prev.filter((x) => x !== id));
        const bm = { ...branchLeads };
        if (next.includes(id)) ensureDefaultLead(id, bm);
        setBranchLeads(bm);
    };

    const toggleCoop = (id) => {
        const next = coopIds.includes(id) ? coopIds.filter((x) => x !== id) : [...coopIds, id];
        setCoopIds(next);
        const bm = { ...branchLeads };
        if (next.includes(id)) ensureDefaultLead(id, bm);
        setBranchLeads(bm);
    };

    const submit = async () => {
        if (!form.title.trim()) {
            setErr('请填写任务内容');
            return;
        }
        if (!effRespIds.length) {
            setErr('请至少选择一个责任部门（主办）');
            return;
        }
        setBusy(true); setErr(null);
        try {
            const buildBranches = (ids) => ids.map((did) => {
                const dp = deptById[did] || {};
                const defaultLead = dp.roles?.leader ? [dp.roles.leader] : [];
                return {
                    dept_id: did,
                    lead_leaders: flds.lead_leader !== false
                        ? (branchLeads[did] ?? defaultLead)
                        : [],
                };
            });
            const ex = {};
            for (const fd of cfields) {
                if (extra[fd.key] !== '' && extra[fd.key] != null) ex[fd.key] = extra[fd.key];
            }
            const body = {
                category_id: Number(form.category_id),
                l1_cat: form.l1_cat.trim(),
                l2_cat: form.l2_cat.trim(),
                l3_cat: form.l3_cat.trim(),
                assign_date: form.assign_date || null,
                title: form.title.trim(),
                deadline: form.deadline || null,
                included: me?.inspector ? Boolean(form.included) : true,
                remark: form.remark.trim(),
                resp_branches: buildBranches(effRespIds),
                coop_branches: buildBranches(effCoopIds),
                issue_leaders: flds.issue_leader !== false ? issueLeaders : [],
                ...(Object.keys(ex).length ? { extra: ex } : {}),
            };
            await api('/tasks', { method: 'POST', body: JSON.stringify(body) });
            onCreated();
        } catch (e) {
            setErr(e.message);
        } finally {
            setBusy(false);
        }
    };

    const allBranchIds = [...effRespIds, ...effCoopIds];

    return (
        <Drawer testid="sup-drawer" kind="mid" width={660}
            title="1.1 新建督办交办任务"
            onClose={onClose}
            foot={<>
                <Button variant="primary" disabled={busy} data-testid="sup-create-submit" onClick={submit}>
                    {busy ? '发布中…' : '发布并推送承接 (1.2)'}
                </Button>
                <Button variant="outline" onClick={onClose}>{t('cancel')}</Button>
            </>}>
            <div style={{ display: 'grid', gridTemplateColumns: '1.2fr 1fr', gap: 10 }}>
                <Field label="任务类别 *">
                    <select className="dws-in" data-testid="sup-create-cat" value={form.category_id}
                        onChange={(e) => setForm({ ...form, category_id: e.target.value })}>
                        {(categories || []).map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
                    </select>
                </Field>
                <Field label="交办时间（选填）">
                    <input type="date" className="dws-in" data-testid="sup-create-assign-date"
                        value={form.assign_date}
                        onChange={(e) => setForm({ ...form, assign_date: e.target.value })} />
                </Field>
            </div>

            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr 1fr', gap: 10 }}>
                <Field label="Ⅰ级分类（标准词库 / 可自填）">
                    <ComboSelect
                        testid="sup-create-l1"
                        options={l1Options}
                        placeholder="选择或输入Ⅰ级分类"
                        value={form.l1_cat}
                        onChange={(v) => setForm({ ...form, l1_cat: v })} />
                </Field>
                <Field label="Ⅱ级分类（标准词库联动）">
                    <ComboSelect
                        testid="sup-create-l2"
                        options={l2Options}
                        placeholder="选择或输入Ⅱ级分类"
                        value={form.l2_cat}
                        onChange={(v) => setForm({ ...form, l2_cat: v })} />
                </Field>
                <Field label="Ⅲ级分类（专责手填细项）">
                    <input className="dws-in" data-testid="sup-create-l3"
                        placeholder="选填Ⅲ级专项分类" value={form.l3_cat}
                        onChange={(e) => setForm({ ...form, l3_cat: e.target.value })} />
                </Field>
            </div>

            <Field label="任务内容 *（唯一任务编号将在创建时自动生成且全周期锁定）">
                <textarea className="dws-in" style={{ minHeight: 72 }} data-testid="sup-create-title"
                    placeholder="填写原子化督办事项要求…"
                    value={form.title}
                    onChange={(e) => setForm({ ...form, title: e.target.value })} />
            </Field>

            <Field label="责任部门（主办，可多选）*">
                <div data-testid="sup-resp-depts">
                    <label className={`dws-chip ${allDepts ? 'on' : ''}`}>
                        <input type="checkbox" checked={allDepts} data-testid="sup-all-depts"
                            onChange={(e) => setAllDepts(e.target.checked)} />
                        各部门全选
                    </label>
                    {!allDepts && enabledDepts.map((d) => (
                        <label key={d.id} className={`dws-chip ${respIds.includes(d.id) ? 'on' : ''}`}>
                            <input type="checkbox" checked={respIds.includes(d.id)}
                                data-testid={`sup-resp-${d.id}`}
                                onChange={() => toggleResp(d.id)} />
                            {d.name}
                        </label>
                    ))}
                </div>
            </Field>

            {!allDepts && (
                <Field label="配合部门（协办，可多选，与主办走对称承接与独立进度流转）">
                    <div data-testid="sup-assist-depts">
                        {enabledDepts.filter((d) => !effRespIds.includes(d.id)).map((d) => (
                            <label key={d.id} className={`dws-chip ${coopIds.includes(d.id) ? 'on' : ''}`}>
                                <input type="checkbox" checked={coopIds.includes(d.id)}
                                    data-testid={`sup-assist-${d.id}`}
                                    onChange={() => toggleCoop(d.id)} />
                                {d.name}
                            </label>
                        ))}
                    </div>
                </Field>
            )}

            {flds.lead_leader !== false && allBranchIds.length > 0 && !allDepts && (
                <Field label="各支线牵头领导（支持多人按序串行审批；同人跨级自动后置合并）">
                    <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                        {allBranchIds.map((did) => {
                            const dp = deptById[did];
                            if (!dp) return null;
                            const isResp = effRespIds.includes(did);
                            const curLeads = branchLeads[did] ?? (dp.roles?.leader ? [dp.roles.leader] : []);
                            return (
                                <div key={did} className="dws-subcard" style={{ marginBottom: 0 }}>
                                    <div style={{ display: 'flex', alignItems: 'center', gap: 6, marginBottom: 6 }}>
                                        <Pill tone={isResp ? 'info' : 'muted'}>{isResp ? '主办' : '配合'}</Pill>
                                        <b>{dp.name}</b>
                                    </div>
                                    <MultiUserSelect
                                        values={curLeads}
                                        users={dirUsers}
                                        testid={`sup-branch-leads-${did}`}
                                        placeholder="添加该支线牵头领导…"
                                        onChange={(vals) => setBranchLeads({ ...branchLeads, [did]: vals })} />
                                </div>
                            );
                        })}
                    </div>
                </Field>
            )}

            {flds.issue_leader !== false && (
                <Field label="任务下达领导（全单收口终审与四档办结打分，支持多人串行）">
                    <MultiUserSelect
                        values={issueLeaders}
                        users={dirUsers}
                        testid="sup-create-issue-leaders"
                        placeholder="添加任务下达领导…"
                        onChange={setIssueLeaders} />
                </Field>
            )}

            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 10, alignItems: 'end' }}>
                <Field label="要求完成时限（选填，也可由执行人在 1.2 承接拟定）">
                    <input type="date" className="dws-in" data-testid="sup-create-deadline"
                        value={form.deadline}
                        onChange={(e) => setForm({ ...form, deadline: e.target.value })} />
                </Field>
                {me?.inspector && (
                    <div className="dws-fld" style={{ paddingBottom: 6 }}>
                        <label style={{ display: 'inline-flex', alignItems: 'center', gap: 7, cursor: 'pointer', fontWeight: 600, color: '#005447' }}>
                            <input type="checkbox" checked={form.included} data-testid="sup-create-included"
                                onChange={(e) => setForm({ ...form, included: e.target.checked })} />
                            纳入正式督办统计（仅督办专责可设定）
                        </label>
                    </div>
                )}
            </div>

            <Field label="备注">
                <input className="dws-in" data-testid="sup-create-remark"
                    placeholder="选填交办背景、纪要文号等说明…"
                    value={form.remark}
                    onChange={(e) => setForm({ ...form, remark: e.target.value })} />
            </Field>

            {cfields.map((fd) => (
                <Field key={fd.key} label={`${fd.label}${fd.required ? ' *' : ''}`}>
                    <CustomInput fd={fd} value={extra[fd.key] || ''} deptNames={deptNames}
                        orgUsers={orgUsers} testid={`sup-x-${fd.key}`}
                        onChange={(v) => setExtra({ ...extra, [fd.key]: v })} />
                </Field>
            ))}

            {err && <div className="dws-err">{err}</div>}
        </Drawer>
    );
}

export function TaskListDrawer({ modal, deptNames, cats, today, onClose, onPickTask }) {
    const [kw, setKw] = useState('');
    const [deptF, setDeptF] = useState('');
    if (!modal) return null;
    const baseTasks = Array.isArray(modal.tasks) ? modal.tasks : [];
    const q = kw.trim().toLowerCase();
    const shown = baseTasks.filter((tk) => {
        if (deptF) {
            const allD = [...(tk.dept_ids || []), ...(tk.assist_ids || []), tk.dept_id].filter(Boolean).map(String);
            if (!allD.includes(String(deptF))) return false;
        }
        if (q) {
            const hay = `${tk.code || ''} ${tk.title || ''} ${tk.l1_cat || ''} ${tk.l2_cat || ''} ${tk.progress || ''}`.toLowerCase();
            if (!hay.includes(q)) return false;
        }
        return true;
    });
    return (
        <Drawer testid="sup-list-drawer" kind="wide" width={900}
            title={<span style={{ display: 'inline-flex', alignItems: 'center', gap: 8 }}>
                <span>{modal.title || '督办事项穿透清单'}</span>
                <span className="dws-count">{shown.length} 项</span>
            </span>}
            onClose={onClose}>
            <div className="dws-toolbar" style={{ marginBottom: 12 }}>
                <input className="dws-in auto" style={{ width: 240 }}
                    placeholder="搜索任务编号 / 事项内容 / 分类…"
                    value={kw} onChange={(e) => setKw(e.target.value)} />
                <select className="dws-in auto" value={deptF} onChange={(e) => setDeptF(e.target.value)}>
                    <option value="">全部关联部门</option>
                    {Object.entries(deptNames || {}).map(([id, nm]) => (
                        <option key={id} value={id}>{nm}</option>
                    ))}
                </select>
                {(kw || deptF) && (
                    <button type="button" className="dws-mini" onClick={() => { setKw(''); setDeptF(''); }}>
                        清空筛选
                    </button>
                )}
            </div>
            <div className="dws-card" style={{ marginBottom: 0 }}>
                <CleanTaskTable tasks={shown} deptNames={deptNames} cats={cats}
                    today={today} showCat={!modal.hideCat}
                    onPickTask={(tk) => onPickTask(tk)} />
            </div>
        </Drawer>
    );
}

function normalizeCandidateRow(c) {
    return {
        ...c,
        code: c.code || '',
        title: c.title || '',
        l1_cat: c.l1_name || c.l1_cat || (c.classify && c.classify[0]) || '',
        l2_cat: c.l2_name || c.l2_cat || (c.classify && c.classify[1]) || '',
        l3_cat: c.l3_name ?? c.l3_cat ?? (c.classify && c.classify[2]) ?? '',
        dept_names: Array.isArray(c.dept_names) ? c.dept_names : [],
        assist_names: Array.isArray(c.assist_names) ? c.assist_names : [],
        unresolved_resp_depts: Array.isArray(c.unresolved_resp_depts) ? c.unresolved_resp_depts : [],
        unresolved_coop_depts: Array.isArray(c.unresolved_coop_depts) ? c.unresolved_coop_depts : [],
        assign_date: c.assign_date || '',
        deadline: c.deadline || '',
        included: c.included !== false,
        remark: c.remark || '',
    };
}

export function ImportDrawer({ t, cats, initialImportId = null, onClose, onDone }) {
    const catList = (cats || []).filter((c) => c.enabled);
    const [catId, setCatId] = useState(catList[0] ? String(catList[0].id) : '');
    const [depts, setDepts] = useState([]);
    const [dictItems, setDictItems] = useState([]);
    const [savedBatches, setSavedBatches] = useState([]);
    const [issueLeaders, setIssueLeaders] = useState([]);
    const [imp, setImp] = useState(null);
    const [cands, setCands] = useState(null);
    const [aiErr, setAiErr] = useState(null);
    const [err, setErr] = useState(null);
    const [busy, setBusy] = useState(false);
    const [done, setDone] = useState(null);

    const curCat = useMemo(
        () => catList.find((c) => String(c.id) === String(catId)) || catList[0],
        [catList, catId],
    );
    const showIssueLeader = curCat?.config?.fields?.issue_leader !== false;
    const dirUsers = useMemo(() => Object.values(_dirUsersMap), [depts]);

    const openSavedBatch = async (batchId) => {
        if (!batchId) return;
        setBusy(true); setErr(null); setAiErr(null);
        try {
            const b = await api(`/imports/${batchId}`);
            if (b?.category_id) setCatId(String(b.category_id));
            const preCands = Array.isArray(b.candidates) && b.candidates.length
                ? b.candidates.map(normalizeCandidateRow)
                : null;
            setImp(b);
            setCands(preCands);
        } catch (e2) {
            setErr(e2.message || '读取导入批次失败');
        } finally {
            setBusy(false);
        }
    };

    useEffect(() => {
        api('/depts').then((b) => {
            setDepts(b.departments || []);
            if (b?.principal) {
                setIssueLeaders((prev) => (prev.length ? prev : [b.principal]));
            }
        }).catch(() => {});
        api('/dict').then((b) => setDictItems(b.items || [])).catch(() => {});
        api('/imports').then((b) => {
            const pend = (b?.imports || []).filter((x) => x.status === 'pending' || x.status === 'candidates');
            setSavedBatches(pend);
        }).catch(() => {});
        if (initialImportId) {
            openSavedBatch(initialImportId);
        }
    }, [initialImportId]);

    const l1Options = useMemo(
        () => [...new Set(dictItems.map((x) => x.l1_name).filter(Boolean))],
        [dictItems],
    );
    const allL2ByL1 = useMemo(() => {
        const m = new Map();
        for (const it of dictItems) {
            if (!m.has(it.l1_name)) m.set(it.l1_name, []);
            if (!m.get(it.l1_name).includes(it.l2_name)) m.get(it.l1_name).push(it.l2_name);
        }
        return m;
    }, [dictItems]);

    const uploadFile = async (f) => {
        if (!f || !catId) return;
        setBusy(true); setErr(null); setAiErr(null);
        try {
            const fd = new FormData();
            fd.append('file', f);
            fd.append('category_id', String(catId));
            const r = await fetch(`${API}/imports`, {
                method: 'POST', credentials: 'same-origin', body: fd,
            });
            const b = await r.json().catch(() => ({}));
            if (!r.ok) throw new Error(b.error || `HTTP ${r.status}`);
            const preCands = Array.isArray(b.candidates) && b.candidates.length
                ? b.candidates.map(normalizeCandidateRow)
                : null;
            setImp({
                ...b,
                status: preCands ? 'candidates' : 'pending',
                normalized: b.kind === 'doc' ? { kind: 'doc', text: b.text } : b.sheets,
            });
            setCands(preCands);
        } catch (e2) {
            setErr(e2.message);
        } finally {
            setBusy(false);
        }
    };

    // Fail-Loud AI 抽取：严禁任何正则/硬编码静默兜底，失败直接暴露红底错误条与 [重试] 按钮
    const triggerAgentExtract = async () => {
        if (!imp) return;
        setBusy(true); setAiErr(null); setErr(null);
        try {
            const b = await api(`/imports/${imp.id}/ai-extract`, { method: 'POST', body: '{}' });
            const list = (b.candidates || []).map(normalizeCandidateRow);
            setImp((prev) => ({ ...prev, status: 'candidates', candidates: list }));
            setCands(list);
        } catch (e2) {
            setAiErr(e2.message || 'AI 智能抽取任务失败，请检查模型服务后点击重试');
        } finally {
            setBusy(false);
        }
    };

    const updateRow = (idx, patch) => {
        setCands((prev) => prev.map((r, i) => (i === idx ? { ...r, ...patch } : r)));
    };

    const confirm = async () => {
        if (!cands || !cands.length) return;
        for (let i = 0; i < cands.length; i += 1) {
            if (!cands[i].title.trim()) {
                setErr(`第 ${i + 1} 行任务内容不能为空`);
                return;
            }
            if (!cands[i].dept_names.length) {
                setErr(`第 ${i + 1} 行请至少选择一个责任部门（主办）`);
                return;
            }
        }
        setBusy(true); setErr(null);
        try {
            const payload = cands.map((c) => ({
                ...c,
                code: c.code || undefined,
                title: c.title.trim(),
                l1_cat: c.l1_cat.trim(),
                l2_cat: c.l2_cat.trim(),
                l3_cat: c.l3_cat.trim(),
                classify: [c.l1_cat.trim(), c.l2_cat.trim(), c.l3_cat.trim()],
                assign_date: c.assign_date || null,
                deadline: c.deadline || null,
                issue_leaders: showIssueLeader ? (c.issue_leaders?.length ? c.issue_leaders : issueLeaders) : [],
                included: Boolean(c.included),
                remark: (c.remark || '').trim(),
            }));
            await api(`/imports/${imp.id}`, {
                method: 'POST',
                body: JSON.stringify({ candidates: payload }),
            });
            const b = await api(`/imports/${imp.id}/confirm`, {
                method: 'POST',
                body: JSON.stringify({ issue_leaders: showIssueLeader ? issueLeaders : [] }),
            });
            setDone(b.items || b.created || []);
        } catch (e2) {
            setErr(e2.message);
        } finally {
            setBusy(false);
        }
    };

    const discard = async () => {
        if (!window.confirm('确认放弃当前导入候选批次？放弃后该批次将标记为已作废。')) return;
        if (imp?.id) {
            await api(`/imports/${imp.id}/discard`, { method: 'POST' }).catch(() => {});
        }
        onClose();
    };

    const stepNum = done ? 3 : cands ? 3 : imp ? 2 : 1;

    return (
        <Drawer testid="sup-import" kind="wide" width={1040}
            title="1.1 纪要文档 AI 智能抽取 / Excel 台账幂等导入"
            onClose={onClose}>
            <div className="dws-steps-bar">
                <span className={stepNum === 1 ? 'cur' : 'dws-muted'}>1. 选择任务类别并上传文件</span>
                <span className="dws-muted">/</span>
                <span className={stepNum === 2 ? 'cur' : 'dws-muted'}>2. AI 原文精准拆解（6条硬规则）</span>
                <span className="dws-muted">/</span>
                <span className={stepNum === 3 ? 'cur' : 'dws-muted'}>3. 专责核对（部门多选 · 纳入督办）并发布</span>
            </div>

            {!imp && (
                <>
                    {savedBatches.length > 0 && (
                        <div className="dws-subcard" style={{ background: '#F7FBF9', borderColor: '#BDDAD4', marginBottom: 12 }}
                            data-testid="sup-saved-imports">
                            <div style={{ fontWeight: 600, color: '#005447', marginBottom: 6 }}>
                                📥 待确认入库的导入立项候选批次（点击继续核对「是否纳入督办」并发布）：
                            </div>
                            <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                                {savedBatches.map((sb) => {
                                    const catNm = catList.find((c) => c.id === sb.category_id)?.name || '';
                                    return (
                                        <div key={sb.id} className="dws-todo" style={{ marginTop: 0 }}
                                            data-testid={`sup-saved-imp-${sb.id}`}>
                                            <Pill tone="info">{sb.status === 'candidates' ? '已抽取待核定' : '待抽取'}</Pill>
                                            {catNm && <Pill tone="muted">{catNm}</Pill>}
                                            <span className="dws-todo-text"><b>{sb.filename}</b></span>
                                            <button type="button" className="dws-mini pri"
                                                disabled={busy}
                                                onClick={() => openSavedBatch(sb.id)}>
                                                继续核对
                                            </button>
                                        </div>
                                    );
                                })}
                            </div>
                        </div>
                    )}
                    <Field label="导入目标任务类别 *">
                        <select className="dws-in" data-testid="sup-import-cat" value={catId}
                            onChange={(e) => setCatId(e.target.value)}>
                            {catList.map((c) => (
                                <option key={c.id} value={c.id}>{c.name}</option>
                            ))}
                        </select>
                    </Field>
                    <Field label="上传会议纪要（.docx / .pdf / .txt / .md）或督办台账（.xlsx，带任务编号自动原位更新）">
                        <FileDropField
                            accept=".xlsx,.xlsm,.docx,.pdf,.txt,.md"
                            disabled={busy}
                            testid="sup-import-file"
                            label="拖拽纪要批示文档（.docx/.pdf）或标准督办台账（.xlsx）至此处，或点击上传"
                            hint="首列带「任务编号」的 Excel 台账将按编号原位幂等更新，不重复建单"
                            onFiles={(fs) => uploadFile(fs[0])} />
                    </Field>
                </>
            )}

            {imp && !done && (
                <>
                    {imp.kind === 'doc' && (
                        <div style={{ marginBottom: 10 }}>
                            <div className="dws-muted" style={{ fontSize: 12, marginBottom: 4 }}>
                                已清洗提取全文（已自动剥离内嵌图片 Base64 噪点，共 {((imp.normalized || {}).text || '').length} 字）：
                            </div>
                            <pre style={{
                                whiteSpace: 'pre-wrap', fontSize: 12, lineHeight: 1.55, maxHeight: 165,
                                overflowY: 'auto', margin: 0, background: '#F8FAFA',
                                border: '1px solid #E5EBE9', borderRadius: 8, padding: '9px 12px',
                            }} data-testid="sup-import-text">
                                {(imp.normalized || {}).text}
                            </pre>
                        </div>
                    )}

                    <FailLoudBanner error={aiErr} onRetry={triggerAgentExtract} busy={busy} testid="sup-import-ai-err" />

                    {!cands && (
                        <div style={{ display: 'flex', gap: 8, alignItems: 'center', margin: '10px 0', flexWrap: 'wrap' }} data-testid="sup-import-wait">
                            {imp.kind === 'doc' && (
                                <Button variant="primary" disabled={busy} onClick={triggerAgentExtract}
                                    data-testid="sup-import-agent">
                                    {busy ? '正在调用大模型抽取…' : '✦ AI 智能抽取任务条目'}
                                </Button>
                            )}
                            <Button variant="outline" disabled={busy} data-testid="sup-import-add"
                                onClick={() => setCands([normalizeCandidateRow({})])}>
                                + 手工补录一行
                            </Button>
                            <Button variant="outline" disabled={busy} onClick={discard}>取消</Button>
                        </div>
                    )}

                    {cands && (
                        <>
                            {showIssueLeader && (
                                <div style={{ marginTop: 8, marginBottom: 6 }}>
                                    <Field label="本批任务下达领导（全单收口终审与四档办结打分，支持多人串行）">
                                        <MultiUserSelect
                                            values={issueLeaders}
                                            users={dirUsers}
                                            testid="sup-import-issue-leaders"
                                            placeholder="添加任务下达领导…"
                                            onChange={setIssueLeaders} />
                                    </Field>
                                </div>
                            )}
                            <Section>
                                <span>待发布任务预览表（共 {cands.length} 条）</span>
                                {imp.kind === 'doc' && (
                                    <button type="button" className="dws-mini" disabled={busy} onClick={triggerAgentExtract}>
                                        重新 AI 抽取
                                    </button>
                                )}
                            </Section>
                            <div style={{ overflowX: 'auto' }}>
                                <table className="dws-table" data-testid="sup-import-cands">
                                    <thead>
                                        <tr>
                                            <th style={{ width: 92 }}>编号动作</th>
                                            <th style={{ minWidth: 210 }}>任务内容 *</th>
                                            <th style={{ minWidth: 112 }}>Ⅰ级分类</th>
                                            <th style={{ minWidth: 112 }}>Ⅱ级分类</th>
                                            <th style={{ minWidth: 105 }}>Ⅲ级分类(手填)</th>
                                            <th style={{ minWidth: 150 }}>责任部门(主办) *</th>
                                            <th style={{ minWidth: 140 }}>配合部门(协办)</th>
                                            <th style={{ width: 122 }}>交办时间</th>
                                            <th style={{ width: 122 }}>完成时限</th>
                                            <th style={{ minWidth: 130 }}>备注</th>
                                            <th style={{ width: 72, textAlign: 'center' }}>纳入督办</th>
                                            <th style={{ width: 42 }} />
                                        </tr>
                                    </thead>
                                    <tbody>
                                        {cands.map((c, i) => {
                                            const rowL2s = allL2ByL1.get(c.l1_cat) || [...new Set(dictItems.map((x) => x.l2_name))];
                                            return (
                                                <tr key={i} data-testid={`sup-cand-row-${i}`}>
                                                    <td>
                                                        {c.code
                                                            ? <span className="dws-code" title="匹配已有唯一任务编号，确认后原位幂等更新">{c.code}</span>
                                                            : <Pill tone="info">新建生成</Pill>}
                                                    </td>
                                                    <td>
                                                        <textarea className="dws-in sm" style={{ minHeight: 46 }}
                                                            data-testid={`sup-cand-title-${i}`}
                                                            value={c.title}
                                                            onChange={(e) => updateRow(i, { title: e.target.value })} />
                                                    </td>
                                                    <td>
                                                        <ComboSelect
                                                            compact
                                                            testid={`sup-cand-l1-${i}`}
                                                            options={l1Options}
                                                            placeholder="Ⅰ级分类"
                                                            value={c.l1_cat}
                                                            onChange={(v) => updateRow(i, { l1_cat: v })} />
                                                    </td>
                                                    <td>
                                                        <ComboSelect
                                                            compact
                                                            testid={`sup-cand-l2-${i}`}
                                                            options={rowL2s}
                                                            placeholder="Ⅱ级分类"
                                                            value={c.l2_cat}
                                                            onChange={(v) => updateRow(i, { l2_cat: v })} />
                                                    </td>
                                                    <td>
                                                        <input className="dws-in sm"
                                                            data-testid={`sup-cand-l3-${i}`}
                                                            placeholder="专责手填…" value={c.l3_cat}
                                                            onChange={(e) => updateRow(i, { l3_cat: e.target.value })} />
                                                    </td>
                                                    <td>
                                                        <DeptMultiPicker
                                                            depts={depts}
                                                            required
                                                            valueNames={c.dept_names}
                                                            unresolvedNames={c.unresolved_resp_depts}
                                                            onChangeUnresolved={(urs) => updateRow(i, { unresolved_resp_depts: urs })}
                                                            excludeNames={c.assist_names}
                                                            placeholder="+ 主办部门"
                                                            onChangeNames={(nms) => updateRow(i, { dept_names: nms })} />
                                                    </td>
                                                    <td>
                                                        <DeptMultiPicker
                                                            depts={depts}
                                                            valueNames={c.assist_names}
                                                            unresolvedNames={c.unresolved_coop_depts}
                                                            onChangeUnresolved={(urs) => updateRow(i, { unresolved_coop_depts: urs })}
                                                            excludeNames={c.dept_names}
                                                            placeholder="+ 配合部门"
                                                            onChangeNames={(nms) => updateRow(i, { assist_names: nms })} />
                                                    </td>
                                                    <td>
                                                        <input type="date" className="dws-in sm"
                                                            value={c.assign_date || ''}
                                                            onChange={(e) => updateRow(i, { assign_date: e.target.value })} />
                                                    </td>
                                                    <td>
                                                        <input type="date" className="dws-in sm"
                                                            value={c.deadline || ''}
                                                            onChange={(e) => updateRow(i, { deadline: e.target.value })} />
                                                    </td>
                                                    <td>
                                                        <input className="dws-in sm"
                                                            data-testid={`sup-cand-remark-${i}`}
                                                            placeholder="备注…" value={c.remark || ''}
                                                            onChange={(e) => updateRow(i, { remark: e.target.value })} />
                                                    </td>
                                                    <td style={{ textAlign: 'center' }}>
                                                        <input type="checkbox" checked={Boolean(c.included)}
                                                            data-testid={`sup-cand-inc-${i}`}
                                                            onChange={(e) => updateRow(i, { included: e.target.checked })} />
                                                    </td>
                                                    <td>
                                                        <button type="button" className="dws-mini"
                                                            data-testid={`sup-import-del-${i}`}
                                                            onClick={() => setCands(cands.filter((_, j) => j !== i))}>×</button>
                                                    </td>
                                                </tr>
                                            );
                                        })}
                                    </tbody>
                                </table>
                            </div>
                            <div style={{ display: 'flex', gap: 8, marginTop: 12, flexWrap: 'wrap' }}>
                                <Button variant="outline" data-testid="sup-import-add"
                                    onClick={() => setCands([...cands, normalizeCandidateRow({})])}>
                                    + 手工补录一行
                                </Button>
                                <Button variant="primary" disabled={busy || !cands.length}
                                    data-testid="sup-import-confirm" onClick={confirm}>
                                    {busy ? '正在入库…' : '确认发布立项'}
                                </Button>
                                <Button variant="outline" data-testid="sup-import-discard" onClick={discard}>
                                    放弃批次
                                </Button>
                            </div>
                        </>
                    )}
                </>
            )}

            {done && (
                <div data-testid="sup-import-done" style={{ marginTop: 12 }}>
                    <div className="dws-info">
                        已完成导入发布（共 {done.length} 项）：
                        <span style={{ marginLeft: 6 }}>
                            {done.map((d) => (
                                <span key={d.code} className="dws-code" style={{ marginRight: 6 }}>
                                    {d.code}{d.updated ? ' (已更新)' : ''}
                                </span>
                            ))}
                        </span>
                    </div>
                    <div style={{ marginTop: 10 }}>
                        <Button variant="primary" onClick={onDone}>{t('close')}</Button>
                    </div>
                </div>
            )}

            {err && <div data-testid="sup-import-err" className="dws-err">{err}</div>}
        </Drawer>
    );
}
