// 督办任务手工立项抽屉、AI 文档/台账智能识别导入抽屉与穿透清单抽屉
import React, { useEffect, useState } from 'react';
import { api, fetchOrg } from '../api.js';
import { _dirUsersMap, API, BUILTIN_FIELDS, FLOW_REQUIRED, REPORT_STATUS_OPTIONS, SOURCE_NAMES, uName } from '../constants.js';
import { Button, CleanTaskTable, CustomInput, Drawer, Field, Pill, ScopedUserSelect, Section } from '../components/primitives.jsx';

export function CreateDrawer({ t, categories, onClose, onCreated, me, deptNames: deptNamesProp }) {
    const declaring = !me?.inspector;
    const [depts, setDepts] = useState(null);
    const [form, setForm] = useState({
        category_id: categories[0]?.id, assign_date: '', title: '',
        dept_id: '', lead_leader: '', dept_admin: '', dept_head: '',
        issue_leader: '', principal: '', executor: '',
        deadline: '', progress: '', status: '推进中', remark: '',
    });
    // S7 多责任部门：resp 勾选集 / "各部门" / 配合部门勾选集
    const [resp, setResp] = useState([]);
    const [allDepts, setAllDepts] = useState(false);
    const [assist, setAssist] = useState([]);
    const [err, setErr] = useState(null);
    const [busy, setBusy] = useState(false);
    const [classify, setClassify] = useState({});
    const [extra, setExtra] = useState({});
    const [org, setOrg] = useState(null);
    const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });
    // 字段显隐/必填随所选类别配置（角色字段属流程不受限）
    const curCat = categories.find((c) => c.id === Number(form.category_id));
    const cols = curCat?.config?.columns || BUILTIN_FIELDS;
    const req = curCat?.config?.required || [];
    const levels = curCat?.config?.levels || [];
    const cfields = curCat?.config?.custom_fields || [];
    const show = (label) => cols.includes(label);
    const star = (label) => (req.includes(label) ? ' *' : '');

    useEffect(() => {
        // 申报模式：部门管理员只能申报本部门，名单由 me+面板部门名凑
        if (declaring) {
            setDepts({
                departments: (me?.dept_admin_of || []).map(
                    (id) => ({ id, name: deptNamesProp?.[id] || `#${id}`, enabled: true })),
            });
        } else {
            api('/depts').then((b) => setDepts(b)).catch((e) => setErr(e.message));
        }
        // 人员型自定义字段的候选名单（登录即可查组织）
        fetch('/services/supervision/api/org', { credentials: 'same-origin' })
            .then((r) => (r.ok ? r.json() : null))
            .then((b) => b && setOrg(b)).catch(() => {});
    }, []);
    const deptNames = Object.fromEntries(
        (depts?.departments || []).map((d) => [d.id, d.name]));
    const orgUsers = (() => {
        const s = new Set();
        for (const d of org?.departments || []) {
            for (const u of d.members || []) s.add(u);
            for (const u of Object.values(d.roles || {})) if (u) s.add(u);
        }
        if (org?.principal) s.add(org.principal);
        for (const u of org?.inspectors || []) s.add(u);
        return [...s].sort();
    })();
    const toggleId = (list, setList, id) =>
        setList(list.includes(id)
            ? list.filter((x) => x !== id) : [...list, id]);
    // 只选一个责任部门时角色字段仍可手改（与旧行为一致）；多选
    // 时各部门角色由后端按 dept_roles 带出
    const effResp = allDepts
        ? (depts?.departments || []).filter((d) => d.enabled).map((d) => d.id)
        : resp;
    const single = !allDepts && resp.length === 1;
    useEffect(() => {
        if (declaring && resp.length === 0 && (me?.dept_admin_of || []).length > 0) {
            setResp([me.dept_admin_of[0]]);
        }
    }, [declaring, me, resp.length]);
    const submit = async () => {
        setBusy(true); setErr(null);
        try {
            if (declaring && resp.length !== 1) {
                throw new Error(t('declOneDept'));
            }
            const body = { ...form };
            if (allDepts) {
                body.all_depts = true;
            } else {
                body.dept_ids = resp;
            }
            delete body.dept_id;
            if (!single) {
                // 多部门：各线角色由部门自带，不带主部门角色覆盖
                delete body.lead_leader;
                delete body.dept_admin;
                delete body.dept_head;
            }
            if (assist.length) body.assist_dept_ids = assist;
            if (levels.length) {
                // classify 与 levels 位置对齐；field:"dept" 级由后端
                // 按责任部门带出，这里只收自填级
                body.classify = levels.map(
                    (lv, i) => (lv.field ? '' : (classify[i] || '')));
            }
            const ex = {};
            for (const fd of cfields) {
                if (extra[fd.key] !== '' && extra[fd.key] != null) {
                    ex[fd.key] = extra[fd.key];
                }
            }
            if (Object.keys(ex).length) body.extra = ex;
            await api('/tasks', { method: 'POST', body: JSON.stringify(body) });
            onCreated();
        } catch (e) { setErr(e.message); } finally { setBusy(false); }
    };
    return (
        <Drawer testid="sup-drawer"
            title={declaring ? t('declareTask') : t('createTask')}
            onClose={onClose}
            foot={<>
                <Button variant="primary" disabled={busy} onClick={submit}>{t('submit')}</Button>
                <Button variant="outline" onClick={onClose}>{t('cancel')}</Button>
            </>}>
            <Field label={t('category')}>
                <select className="dws-in" value={form.category_id} onChange={set('category_id')}>
                    {categories.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
                </select>
            </Field>
            {show('交办时间') && <Field label={t('assignDate') + star('交办时间')}><input type="date" className="dws-in" value={form.assign_date} onChange={set('assign_date')} /></Field>}
            <Field label={t('title')}><textarea className="dws-in" style={{ minHeight: 64 }} value={form.title} onChange={set('title')} /></Field>
            <Field label={t('dept')}>
                <div data-testid="sup-resp-depts">
                    {!declaring && (
                        <label className={`dws-chip ${allDepts ? 'on' : ''}`}>
                            <input type="checkbox" checked={allDepts}
                                data-testid="sup-all-depts"
                                onChange={(e) => setAllDepts(e.target.checked)} />
                            {t('allDepts')}
                        </label>
                    )}
                    {!allDepts && (depts?.departments || []).map((d) => (
                        <label key={d.id}
                            className={`dws-chip ${resp.includes(d.id) ? 'on' : ''}`}>
                            <input type="checkbox" checked={resp.includes(d.id)}
                                data-testid={`sup-resp-${d.id}`}
                                onChange={() => {
                                    const next = resp.includes(d.id)
                                        ? resp.filter((x) => x !== d.id)
                                        : [...resp, d.id];
                                    setResp(next);
                                    // 恰好一个时带出该部门角色供修改
                                    if (next.length === 1) {
                                        const dd = (depts?.departments || [])
                                            .find((x) => x.id === next[0]);
                                        setForm({
                                            ...form,
                                            dept_admin: dd?.roles?.admin || '',
                                            dept_head: dd?.roles?.head || '',
                                            lead_leader: dd?.roles?.leader || '',
                                            principal: depts?.principal || '',
                                        });
                                    }
                                }} />
                            {d.name}
                        </label>
                    ))}
                </div>
            </Field>
            {single && !declaring && (() => {
                const dirList = Object.values(_dirUsersMap);
                return dirList.length > 0 ? (
                    <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(190px,1fr))', gap: '0 10px' }}>
                        <Field label={t('deptAdmin')}>
                            <ScopedUserSelect value={form.dept_admin} onChange={(v) => setForm({ ...form, dept_admin: v })} users={dirList} includeOutOfScope placeholder={t('mUnset')} />
                        </Field>
                        <Field label={t('deptHead')}>
                            <ScopedUserSelect value={form.dept_head} onChange={(v) => setForm({ ...form, dept_head: v })} users={dirList} includeOutOfScope placeholder={t('mUnset')} />
                        </Field>
                        <Field label={t('leadLeader')}>
                            <ScopedUserSelect value={form.lead_leader} onChange={(v) => setForm({ ...form, lead_leader: v })} users={dirList} includeOutOfScope placeholder={t('mUnset')} />
                        </Field>
                    </div>
                ) : (
                    <>
                        <Field label={t('deptAdmin')}><input className="dws-in" value={form.dept_admin} onChange={set('dept_admin')} /></Field>
                        <Field label={t('deptHead')}><input className="dws-in" value={form.dept_head} onChange={set('dept_head')} /></Field>
                        <Field label={t('leadLeader')}><input className="dws-in" value={form.lead_leader} onChange={set('lead_leader')} /></Field>
                    </>
                );
            })()}
            {!single && effResp.length > 0 && (
                <div className="dws-info" data-testid="sup-resp-roles">
                    {effResp.map((id) => {
                        const d = (depts?.departments || []).find((x) => x.id === id);
                        return d ? (
                            <div key={id}>
                                <b>{d.name}</b>：{uName(d.roles?.admin)} / {uName(d.roles?.head)} / {uName(d.roles?.leader)}
                            </div>
                        ) : null;
                    })}
                </div>
            )}
            {!declaring && (
                <Field label={t('assistDepts')}>
                    <div data-testid="sup-assist-depts">
                        {(depts?.departments || []).filter((d) => !effResp.includes(d.id)).map((d) => (
                            <label key={d.id}
                                className={`dws-chip ${assist.includes(d.id) ? 'on' : ''}`}>
                                <input type="checkbox" checked={assist.includes(d.id)}
                                    data-testid={`sup-assist-${d.id}`}
                                    onChange={() => toggleId(assist, setAssist, d.id)} />
                                {d.name}
                            </label>
                        ))}
                    </div>
                </Field>
            )}
            {!declaring && (() => {
                const dirList = Object.values(_dirUsersMap);
                return dirList.length > 0 ? (
                    <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '0 10px' }}>
                        <Field label={t('issueLeader')}>
                            <ScopedUserSelect value={form.issue_leader} onChange={(v) => setForm({ ...form, issue_leader: v })} users={dirList} includeOutOfScope placeholder={t('mUnset')} />
                        </Field>
                        <Field label={t('principal')}>
                            <ScopedUserSelect value={form.principal} onChange={(v) => setForm({ ...form, principal: v })} users={dirList} includeOutOfScope placeholder={t('mUnset')} />
                        </Field>
                    </div>
                ) : (
                    <>
                        <Field label={t('issueLeader')}><input className="dws-in" value={form.issue_leader} onChange={set('issue_leader')} /></Field>
                        <Field label={t('principal')}><input className="dws-in" value={form.principal} onChange={set('principal')} /></Field>
                    </>
                );
            })()}
            <Field label={t('deadline')}><input type="date" className="dws-in" value={form.deadline} onChange={set('deadline')} /></Field>
            {show('完成情况') && <Field label={t('progress') + star('完成情况')}><input className="dws-in" value={form.progress} onChange={set('progress')} data-testid="sup-create-progress" /></Field>}
            {show('备注') && <Field label={t('remark') + star('备注')}><input className="dws-in" value={form.remark} onChange={set('remark')} /></Field>}
            {levels.map((lv, i) => !lv.field && (
                <Field key={i} label={lv.name}>
                    <input className="dws-in" value={classify[i] || ''}
                        data-testid={`sup-cl-${i}`}
                        onChange={(e) => setClassify({ ...classify, [i]: e.target.value })} />
                </Field>
            ))}
            {cfields.map((fd) => (
                <Field key={fd.key} label={fd.label + (fd.required ? ' *' : '')}>
                    <CustomInput fd={fd} value={extra[fd.key] || ''} deptNames={deptNames}
                        orgUsers={orgUsers} testid={`sup-x-${fd.key}`}
                        onChange={(v) => setExtra({ ...extra, [fd.key]: v })} />
                </Field>
            ))}
            {err && <div className="dws-err">{err}</div>}
        </Drawer>
    );
}

// 落实表单：部门管理员填执行人/完成标准/完成时限/反馈频率后提交，


export function TaskListDrawer({ modal, deptNames, cats, today, onClose, onPickTask }) {
    const [kw, setKw] = useState('');
    const [deptF, setDeptF] = useState('');
    if (!modal) return null;
    const baseTasks = Array.isArray(modal.tasks) ? modal.tasks : [];
    const q = kw.trim().toLowerCase();
    const shown = baseTasks.filter((tk) => {
        if (deptF && !(tk.dept_ids || [tk.dept_id]).map(String).includes(deptF)) return false;
        if (q) {
            const hay = `${tk.code || ''} ${tk.title || ''} ${tk.progress || ''}`.toLowerCase();
            if (!hay.includes(q)) return false;
        }
        return true;
    });
    return (
        <Drawer testid="sup-list-drawer" kind="wide" width={880}
            title={<span style={{ display: 'inline-flex', alignItems: 'center', gap: 8 }}>
                <span>{modal.title || '督办事项明细'}</span>
                <span className="dws-count">{shown.length} 项</span>
            </span>}
            onClose={onClose}>
            <div className="dws-toolbar" style={{ marginBottom: 12 }}>
                <input className="dws-in auto" style={{ width: 240 }}
                    placeholder="搜索事项名称 / 编号 / 进展…"
                    value={kw} onChange={(e) => setKw(e.target.value)} />
                <select className="dws-in auto" value={deptF} onChange={(e) => setDeptF(e.target.value)}>
                    <option value="">全部责任部门</option>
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

// S11 台账导入抽屉：上传 Excel → 平台规整 → 智能体经实例
// 导入立项（纪要 Word/PDF 或 Excel 台账）：选类别 → 上传规整 →
// 一键拉起智能体识别条目（或手动补录）→ 页面核对入库。
export function ImportDrawer({ t, cat: initialCat, cats, onClose, onDone }) {
    const selectableCats = (cats || []).filter(
        (c) => c.enabled && ((c.config?.sources || []).includes('upload') || (c.config?.sources || []).includes('doc') || (c.config?.sources || []).includes('sheet')),
    );
    const fallbackCats = (cats || []).filter((c) => c.enabled);
    const catList = selectableCats.length ? selectableCats : fallbackCats;
    const [catId, setCatId] = useState(
        initialCat ? String(initialCat.id) : (catList[0] ? String(catList[0].id) : ''),
    );
    const cat = initialCat || catList.find((c) => String(c.id) === String(catId)) || catList[0] || { id: 0, name: '', config: {} };
    const sources = cat.config?.sources || [];
    const allowDoc = sources.includes('upload') || sources.includes('doc') || !sources.includes('sheet');
    const allowSheet = sources.includes('sheet');
    const [imp, setImp] = useState(null);   // {id,status,normalized,candidates,...}
    const [cands, setCands] = useState(null);
    const [err, setErr] = useState(null);
    const [busy, setBusy] = useState(false);
    const [done, setDone] = useState(null);
    const upload = async (e) => {
        const f = e.target.files && e.target.files[0];
        if (!f || !cat.id) return;
        setBusy(true); setErr(null);
        try {
            const fd = new FormData();
            fd.append('file', f);
            fd.append('category_id', String(cat.id));
            const r = await fetch(`${API}/imports`, {
                method: 'POST', credentials: 'same-origin', body: fd,
            });
            const b = await r.json().catch(() => ({}));
            if (!r.ok) throw new Error(b.error || `HTTP ${r.status}`);
            setImp({
                ...b, status: 'pending',
                normalized: b.kind === 'doc'
                    ? { kind: 'doc', text: b.text } : b.sheets,
            });
            setCands(null);
        } catch (e2) { setErr(e2.message); }
        setBusy(false);
    };
    const triggerAgentExtract = async () => {
        if (!imp) return;
        setBusy(true); setErr(null);
        try {
            const b = await api(`/imports/${imp.id}/ai-extract`, { method: 'POST', body: '{}' });
            const list = b.candidates || [];
            setImp((prev) => ({ ...prev, status: 'candidates', candidates: list }));
            setCands(list.map((c) => ({
                ...c,
                title: c.title || '',
                dept_names: (c.dept_names || []).join('/'),
                assist_names: (c.assist_names || []).join('/'),
                assign_date: c.assign_date || '',
                classify: (c.classify || []).join('/'),
                deadline: c.deadline || '',
                status: c.status || '推进中',
                progress_pct: c.progress?.progress_pct ?? '',
                progress_note: c.progress?.progress_note || '',
                report_status: c.progress?.report_status || '',
                delay_note: c.progress?.delay_note || '',
            })));
        } catch (e2) {
            setErr(e2.message || '自动识别失败');
        } finally {
            setBusy(false);
        }
    };
    const refresh = async () => {
        if (!imp) return;
        try {
            const b = await api(`/imports/${imp.id}`);
            setImp(b);
            if (b.status === 'candidates' && cands === null) {
                // ...c 保留 classify/extra 等未编辑字段，
                // 确认时原样回传，不丢层级和自定义列
                setCands(b.candidates.map((c) => ({
                    ...c,
                    title: c.title || '',
                    dept_names: (c.dept_names || []).join('/'),
                    assist_names: (c.assist_names || []).join('/'),
                    assign_date: c.assign_date || '',
                    classify: (c.classify || []).join('/'),
                    deadline: c.deadline || '',
                    status: c.status || '推进中',
                    progress_pct: c.progress?.progress_pct ?? '',
                    progress_note: c.progress?.progress_note || '',
                    report_status: c.progress?.report_status || '',
                    delay_note: c.progress?.delay_note || '',
                })));
            }
        } catch (e2) { setErr(e2.message); }
    };
    const edit = (i, k) => (e) => {
        const next = cands.slice();
        next[i] = { ...next[i], [k]: e.target.value };
        setCands(next);
    };
    const confirm = async () => {
        setBusy(true); setErr(null);
        try {
            const body = cands.map((c) => {
                const {
                    dept_names, assist_names, classify,
                    progress_pct, progress_note,
                    report_status, delay_note,
                    progress: origProgress, ...rest
                } = c;
                const hasProgress = progress_pct !== '' || progress_note
                    || report_status || delay_note;
                const names = (v) => String(v || '')
                    .split(/[/,，、]/).map((x) => x.trim())
                    .filter(Boolean);
                return {
                    ...rest,
                    dept_names: names(dept_names),
                    assist_names: names(assist_names),
                    classify: names(classify),
                    progress: hasProgress
                        ? {
                            ...(origProgress || {}),
                            progress_pct: progress_pct === ''
                                ? null : Number(progress_pct),
                            progress_note,
                            report_status: report_status
                                || origProgress?.report_status || null,
                            delay_note,
                        }
                        : null,
                };
            });
            await api(`/imports/${imp.id}`, {
                method: 'POST', body: JSON.stringify({ candidates: body }),
            });
            const b = await api(`/imports/${imp.id}/confirm`, { method: 'POST' });
            setDone(b.created || []);
        } catch (e2) { setErr(e2.message); }
        setBusy(false);
    };
    const discard = async () => {
        await api(`/imports/${imp.id}/discard`, { method: 'POST' })
            .catch(() => {});
        onClose();
    };
    const stepNum = done ? 3 : cands ? 3 : imp ? 2 : 1;
    return (
        <Drawer testid="sup-import" kind="wide"
            title={initialCat ? `导入立项 · ${cat.name}` : '导入立项（纪要 / Excel / 批示件）'}
            onClose={onClose}>
            <div className="dws-steps-bar">
                <span className={stepNum === 1 ? 'cur' : 'dws-muted'}>1. 选择类别并上传文件</span>
                <span className="dws-muted">/</span>
                <span className={stepNum === 2 ? 'cur' : 'dws-muted'}>2. 智能识别条目</span>
                <span className="dws-muted">/</span>
                <span className={stepNum === 3 ? 'cur' : 'dws-muted'}>3. 核对并确认入库</span>
            </div>
            {!imp && (
                <>
                    {!initialCat && (
                        <Field label="导入目标类别">
                            <select className="dws-in" data-testid="sup-import-cat" value={catId}
                                onChange={(e) => setCatId(e.target.value)}>
                                {catList.map((c) => {
                                    const srcs = (c.config?.sources || []).map((s) => SOURCE_NAMES[s] || s).join(' / ');
                                    return <option key={c.id} value={c.id}>{c.name}（{srcs || '文档/台账'}）</option>;
                                })}
                            </select>
                        </Field>
                    )}
                    <Field label={allowDoc && allowSheet ? '上传会议纪要（Word / PDF）或 Excel 台账'
                        : allowSheet ? t('pickXlsx') : t('pickDoc')}>
                        <input type="file" accept=".xlsx,.xlsm,.docx,.pdf" className="dws-in"
                            data-testid="sup-import-file" onChange={upload} disabled={busy} />
                    </Field>
                </>
            )}
            {imp && !done && (
                <>
                    <div className="dws-muted" style={{ fontSize: 12, margin: '8px 0' }}>
                        {imp.kind === 'doc' ? t('normText') : t('normPreview')}
                        {imp.kind !== 'doc' && `（${(imp.normalized || []).length} ${t('sheetCount')}）`}
                    </div>
                    {imp.kind === 'doc' && (
                        <pre style={{ whiteSpace: 'pre-wrap', fontSize: 12.5, lineHeight: 1.6, maxHeight: 220,
                            overflowY: 'auto', margin: 0, background: '#F8FAFA',
                            border: '1px solid #E5EBE9', borderRadius: 8,
                            padding: '10px 12px' }}
                            data-testid="sup-import-text">
                            {(imp.normalized || {}).text}
                        </pre>
                    )}
                    {imp.kind !== 'doc' && (imp.normalized || []).map((sh, si) => (
                        <div key={si} style={{ marginBottom: 10, fontSize: 12 }}>
                            <b>{sh.sheet}</b>
                            <div style={{ overflowX: 'auto' }}>
                                <table className="dws-table">
                                    <thead><tr>{sh.headers.map((h, hi) => (
                                        <th key={hi}>{h}</th>))}</tr></thead>
                                    <tbody>{sh.rows.slice(0, 3).map((r, ri) => (
                                        <tr key={ri}>{r.map((c, ci) => (
                                            <td key={ci}>{String(c ?? '')}</td>))}
                                        </tr>))}</tbody>
                                </table>
                            </div>
                        </div>
                    ))}
                    {imp.status === 'pending' && (
                        <div style={{ margin: '10px 0', display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }} data-testid="sup-import-wait">
                            <Button variant="primary" disabled={busy} onClick={triggerAgentExtract}
                                data-testid="sup-import-agent">{busy ? '识别中…' : '自动识别条目'}</Button>
                            <Button variant="outline" disabled={busy} onClick={refresh}
                                data-testid="sup-import-refresh">刷新候选表</Button>
                            <span className="dws-muted" style={{ fontSize: 12 }}>批次 #{imp.id} · 原位识别后可直接核对入库</span>
                        </div>
                    )}
                    {imp.status === 'candidates' && (
                        <Button variant="outline" onClick={refresh}
                            data-testid="sup-import-refresh2">{t('refresh')}</Button>
                    )}
                    {cands && (
                        <>
                            <Section>{t('candidates')}</Section>
                            <div style={{ overflowX: 'auto' }}>
                                <table className="dws-table" data-testid="sup-import-cands">
                                    <thead><tr>
                                        <th>{t('colTitle')}</th>
                                        <th>{t('colDept')}</th>
                                        <th>{t('colAssist')}</th>
                                        <th>{t('colAssign')}</th>
                                        <th>{t('colClassify')}</th>
                                        <th>{t('colDeadline')}</th>
                                        <th>{t('colStatus')}</th>
                                        <th>{t('colPct')}</th>
                                        <th>{t('colNote')}</th>
                                        <th></th>
                                    </tr></thead>
                                    <tbody>
                                        {cands.map((c, i) => (
                                            <tr key={i}>
                                                <td style={{ minWidth: 200 }}><input className="dws-in sm" value={c.title} onChange={edit(i, 'title')} /></td>
                                                <td style={{ minWidth: 120 }}><input className="dws-in sm" value={c.dept_names} onChange={edit(i, 'dept_names')} /></td>
                                                <td style={{ minWidth: 100 }}><input className="dws-in sm" value={c.assist_names} onChange={edit(i, 'assist_names')} /></td>
                                                <td style={{ minWidth: 105 }}><input className="dws-in sm" value={c.assign_date} onChange={edit(i, 'assign_date')} /></td>
                                                <td style={{ minWidth: 90 }}><input className="dws-in sm" value={c.classify} onChange={edit(i, 'classify')} /></td>
                                                <td style={{ minWidth: 105 }}><input className="dws-in sm" value={c.deadline} onChange={edit(i, 'deadline')} /></td>
                                                <td style={{ minWidth: 92 }}>
                                                    <select className="dws-in sm" value={c.status} onChange={edit(i, 'status')}>
                                                        {REPORT_STATUS_OPTIONS.map((o) => <option key={o} value={o}>{o}</option>)}
                                                    </select>
                                                </td>
                                                <td style={{ width: 72 }}><input className="dws-in sm" value={c.progress_pct} onChange={edit(i, 'progress_pct')} /></td>
                                                <td style={{ minWidth: 140 }}><input className="dws-in sm" value={c.progress_note} onChange={edit(i, 'progress_note')} /></td>
                                                <td>
                                                    <button className="dws-mini" data-testid={`sup-import-del-${i}`}
                                                        onClick={() => setCands(cands.filter((_, j) => j !== i))}>×</button>
                                                </td>
                                            </tr>
                                        ))}
                                    </tbody>
                                </table>
                            </div>
                            <div style={{ display: 'flex', gap: 8, marginTop: 10 }}>
                                <Button variant="outline" data-testid="sup-import-add"
                                    onClick={() => setCands([...cands, {
                                        title: '', dept_names: '', assist_names: '',
                                        assign_date: '', classify: '', deadline: '',
                                        status: '推进中', progress_pct: '',
                                        progress_note: '',
                                    }])}>{t('addRow')}</Button>
                                <Button variant="primary" disabled={busy || !cands.length}
                                    data-testid="sup-import-confirm"
                                    onClick={confirm}>{t('confirmImport')}</Button>
                                <Button variant="outline" onClick={discard}
                                    data-testid="sup-import-discard">{t('discardImport')}</Button>
                            </div>
                        </>
                    )}
                </>
            )}
            {done && (
                <div data-testid="sup-import-done" style={{ marginTop: 12 }}>
                    <div className="dws-info">
                        {t('importDone')}{done.length}：<span className="dws-code">{done.map((d) => d.code).join('、')}</span>
                    </div>
                    <div style={{ marginTop: 10 }}>
                        <Button variant="primary" onClick={() => { onDone(); }}>{t('close')}</Button>
                    </div>
                </div>
            )}
            {err && <div data-testid="sup-import-err" className="dws-err">{err}</div>}
        </Drawer>
    );
}


