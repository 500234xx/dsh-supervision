// 智慧督办 2.0：5大预置+自定义任务类别字段矩阵配置抽屉 & 一二级分类标准词库维护抽屉
import React, { useEffect, useMemo, useState } from 'react';
import { api } from '../api.js';
import {
    API,
    CUSTOM_TYPES,
    CUSTOM_TYPE_NAMES,
    FIELD_META,
    FREQ_NAMES,
} from '../constants.js';
import { Button, Drawer, Field, Pill } from '../components/primitives.jsx';

function CustomFieldsEditor({ fields, onChange }) {
    const nextKey = () => {
        let n = 1;
        const used = new Set((fields || []).map((f) => f.key));
        while (used.has(`cf${n}`)) n += 1;
        return `cf${n}`;
    };
    const setF = (i, k, v) =>
        onChange((fields || []).map((f, x) => (x === i ? { ...f, [k]: v } : f)));
    return (
        <div data-testid="sup-cf-editor">
            {(fields || []).map((f, i) => (
                <div key={i} className="dws-subcard">
                    <div style={{ display: 'flex', gap: 6, marginBottom: 6, alignItems: 'center', flexWrap: 'wrap' }}>
                        <input className="dws-in auto" style={{ width: 96 }} value={f.key} placeholder="字段键"
                            data-testid={`sup-cf-key-${i}`}
                            onChange={(e) => setF(i, 'key', e.target.value)} />
                        <input className="dws-in" style={{ flex: 1, minWidth: 130 }} value={f.label} placeholder="显示名称"
                            data-testid={`sup-cf-label-${i}`}
                            onChange={(e) => setF(i, 'label', e.target.value)} />
                        <select className="dws-in auto" style={{ width: 92 }} value={f.type}
                            data-testid={`sup-cf-type-${i}`}
                            onChange={(e) => setF(i, 'type', e.target.value)}>
                            {CUSTOM_TYPES.map((ty) => (
                                <option key={ty} value={ty}>{CUSTOM_TYPE_NAMES[ty]}</option>
                            ))}
                        </select>
                        <label style={{ fontSize: 12, whiteSpace: 'nowrap' }}>
                            <input type="checkbox" checked={Boolean(f.required)}
                                onChange={(e) => setF(i, 'required', e.target.checked)} /> 必填
                        </label>
                        <button type="button" className="dws-mini"
                            onClick={() => onChange(fields.filter((_, x) => x !== i))}>✕</button>
                    </div>
                    {f.type === 'select' && (
                        <input className="dws-in" placeholder="单选候选项（逗号分隔）"
                            value={(f.options || []).join('，')}
                            data-testid={`sup-cf-opts-${i}`}
                            onChange={(e) => setF(i, 'options',
                                e.target.value.split(/[,，]/).map((s) => s.trim()).filter(Boolean))} />
                    )}
                </div>
            ))}
            <Button variant="outline" data-testid="sup-add-cf"
                onClick={() => onChange([...(fields || []), { key: nextKey(), label: '', type: 'text' }])}>
                + 添加自定义扩展字段
            </Button>
        </div>
    );
}

function CatForm({ cat, onClose, onSaved }) {
    const isNew = !cat;
    const initFields = cat?.config?.fields || {
        standard: true,
        progress_pct: true,
        dept_head: true,
        lead_leader: true,
        issue_leader: true,
    };
    const [form, setForm] = useState({
        name: cat?.name || '',
        code: cat?.code || '',
        enabled: cat?.enabled ?? true,
        in_cockpit_chart: cat?.in_cockpit_chart ?? (cat?.config?.in_cockpit_chart ?? true),
        default_freq: cat?.config?.default_freq || 'monthly',
        fields: { ...initFields },
        customFields: cat?.config?.custom_fields || [],
    });
    const [err, setErr] = useState(null);
    const [busy, setBusy] = useState(false);

    const toggleField = (k) => {
        setForm({
            ...form,
            fields: { ...form.fields, [k]: !form.fields[k] },
        });
    };

    const save = async () => {
        if (!form.name.trim()) {
            setErr('请填写任务类别名称');
            return;
        }
        setBusy(true);
        setErr(null);
        const config = {
            ...(cat?.config || {}),
            fields: form.fields,
            in_cockpit_chart: Boolean(form.in_cockpit_chart),
            default_freq: form.default_freq,
            sources: cat?.config?.sources || ['upload', 'doc', 'sheet', 'manual'],
            custom_fields: (form.customFields || [])
                .filter((f) => f.key.trim() && f.label.trim())
                .map((f) => {
                    const out = { key: f.key.trim(), label: f.label.trim(), type: f.type };
                    if (f.type === 'select') out.options = f.options || [];
                    if (f.required) out.required = true;
                    return out;
                }),
        };
        try {
            if (isNew) {
                await api('/categories', {
                    method: 'POST',
                    body: JSON.stringify({
                        name: form.name.trim(),
                        code: form.code.trim() || undefined,
                        in_cockpit_chart: Boolean(form.in_cockpit_chart),
                        config,
                    }),
                });
            } else {
                await api(`/categories/${cat.id}`, {
                    method: 'PATCH',
                    body: JSON.stringify({
                        name: form.name.trim(),
                        enabled: Boolean(form.enabled),
                        in_cockpit_chart: Boolean(form.in_cockpit_chart),
                        config,
                    }),
                });
            }
            onSaved();
        } catch (e) {
            setErr(e.message);
        } finally {
            setBusy(false);
        }
    };

    return (
        <div data-testid="sup-cat-form">
            <div style={{ display: 'grid', gridTemplateColumns: isNew ? '1.4fr 1fr' : '1fr', gap: 10 }}>
                <Field label="任务类别名称 *">
                    <input className="dws-in" value={form.name} data-testid="sup-cat-name"
                        placeholder="如：专项攻坚督办任务"
                        onChange={(e) => setForm({ ...form, name: e.target.value })} />
                </Field>
                {isNew && (
                    <Field label="类别编码（可选，留空自动生成）">
                        <input className="dws-in" value={form.code} data-testid="sup-cat-code"
                            placeholder="如 ZXGJ"
                            onChange={(e) => setForm({ ...form, code: e.target.value })} />
                    </Field>
                )}
            </div>

            <div style={{ display: 'flex', gap: 18, flexWrap: 'wrap', margin: '4px 0 12px' }}>
                {!isNew && (
                    <label style={{ fontSize: 12.5, display: 'inline-flex', alignItems: 'center', gap: 6, cursor: 'pointer' }}>
                        <input type="checkbox" checked={form.enabled} data-testid="sup-cat-enabled"
                            onChange={(e) => setForm({ ...form, enabled: e.target.checked })} />
                        启用该任务类别
                    </label>
                )}
                <label style={{ fontSize: 12.5, display: 'inline-flex', alignItems: 'center', gap: 6, cursor: 'pointer' }}>
                    <input type="checkbox" checked={form.in_cockpit_chart} data-testid="sup-cat-in-chart"
                        onChange={(e) => setForm({ ...form, in_cockpit_chart: e.target.checked })} />
                    计入驾驶舱「任务类别分布环图」
                </label>
            </div>

            <Field label="默认周期填报频率（执行人在 1.2 承接时可按支线微调）">
                <select className="dws-in" value={form.default_freq}
                    data-testid="sup-cat-default-freq"
                    onChange={(e) => setForm({ ...form, default_freq: e.target.value })}>
                    {Object.entries(FREQ_NAMES).map(([k, v]) => (
                        <option key={k} value={k}>{v}</option>
                    ))}
                </select>
            </Field>

            <Field label="差异化字段显隐与审批角色矩阵（√ 启用 / - 不设）">
                <div className="dws-card" style={{ margin: 0 }}>
                    <table className="dws-table">
                        <thead>
                            <tr>
                                <th>受控字段 / 角色</th>
                                <th>作用说明</th>
                                <th style={{ width: 95, textAlign: 'center' }}>当前状态</th>
                            </tr>
                        </thead>
                        <tbody>
                            {FIELD_META.map((fm) => {
                                const on = Boolean(form.fields[fm.key]);
                                return (
                                    <tr key={fm.key}>
                                        <td style={{ fontWeight: 600 }}>{fm.label}</td>
                                        <td className="dws-muted" style={{ fontSize: 12 }}>{fm.desc}</td>
                                        <td style={{ textAlign: 'center' }}>
                                            <button type="button"
                                                data-testid={`sup-cat-fld-${fm.key}`}
                                                className={`dws-mini ${on ? 'pri' : ''}`}
                                                onClick={() => toggleField(fm.key)}>
                                                {on ? '√ 启用' : '- 不设'}
                                            </button>
                                        </td>
                                    </tr>
                                );
                            })}
                        </tbody>
                    </table>
                </div>
                <div className="dws-muted" style={{ fontSize: 11.5, marginTop: 6 }}>
                    注：任务编号（系统自动生成不可改）、一/二/三级分类、交办时间、任务内容、责任/配合部门、执行人、监管主任（选填）、完成时限、完成情况、完成状态、是否纳入督办、备注为全类别公共底座字段。
                </div>
            </Field>

            <Field label="自定义扩展字段（可选）">
                <CustomFieldsEditor fields={form.customFields}
                    onChange={(cf) => setForm({ ...form, customFields: cf })} />
            </Field>

            {err && <div className="dws-err">{err}</div>}
            <div style={{ display: 'flex', gap: 8, marginTop: 12 }}>
                <Button variant="primary" disabled={busy} onClick={save} data-testid="sup-cat-save">
                    {busy ? '保存中…' : '保存配置'}
                </Button>
                <Button variant="outline" onClick={onClose}>取消</Button>
            </div>
        </div>
    );
}

export function CatAdmin({ cats, onClose, onSaved }) {
    const [editing, setEditing] = useState(undefined);
    return (
        <Drawer testid="sup-cat-admin" kind="wide" width={780}
            title="任务类别与字段矩阵配置"
            onClose={onClose}>
            {editing === undefined ? (
                <>
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 10, flexWrap: 'wrap', gap: 8 }}>
                        <span className="dws-muted" style={{ fontSize: 12.5 }}>
                            系统预置 5 大标准督办类别，支持按类别精确控制字段显隐与审批层级，也可按需新增自定义任务类别。
                        </span>
                        <Button variant="primary" data-testid="sup-cat-new" onClick={() => setEditing(null)}>
                            + 新建任务类别
                        </Button>
                    </div>
                    <div className="dws-card" style={{ margin: 0, overflowX: 'auto' }}>
                        <table className="dws-table">
                            <thead>
                                <tr>
                                    <th>任务类别</th>
                                    <th style={{ textAlign: 'center' }}>完成标准</th>
                                    <th style={{ textAlign: 'center' }}>完成进度%</th>
                                    <th style={{ textAlign: 'center' }}>部门负责人</th>
                                    <th style={{ textAlign: 'center' }}>牵头领导</th>
                                    <th style={{ textAlign: 'center' }}>下达领导</th>
                                    <th style={{ textAlign: 'center' }}>驾驶舱环图</th>
                                    <th style={{ textAlign: 'right' }}>操作</th>
                                </tr>
                            </thead>
                            <tbody>
                                {(cats || []).map((c) => {
                                    const f = c.config?.fields || {};
                                    const cell = (v) => (v !== false
                                        ? <span style={{ color: '#006B5B', fontWeight: 700 }}>√</span>
                                        : <span className="dws-muted">-</span>);
                                    return (
                                        <tr key={c.id} data-testid={`sup-cat-row-${c.id}`}>
                                            <td>
                                                <span style={{ fontWeight: 600 }}>{c.name}</span>
                                                {!c.enabled && <Pill tone="muted" style={{ marginLeft: 6 }}>已停用</Pill>}
                                            </td>
                                            <td style={{ textAlign: 'center' }}>{cell(f.standard)}</td>
                                            <td style={{ textAlign: 'center' }}>{cell(f.progress_pct)}</td>
                                            <td style={{ textAlign: 'center' }}>{cell(f.dept_head)}</td>
                                            <td style={{ textAlign: 'center' }}>{cell(f.lead_leader)}</td>
                                            <td style={{ textAlign: 'center' }}>{cell(f.issue_leader)}</td>
                                            <td style={{ textAlign: 'center' }}>
                                                {c.in_cockpit_chart !== false ? <Pill tone="info">计入</Pill> : <Pill tone="muted">隐藏</Pill>}
                                            </td>
                                            <td style={{ textAlign: 'right' }}>
                                                <button type="button" className="dws-mini"
                                                    data-testid={`sup-cat-edit-${c.id}`}
                                                    onClick={() => setEditing(c)}>
                                                    配置
                                                </button>
                                            </td>
                                        </tr>
                                    );
                                })}
                            </tbody>
                        </table>
                    </div>
                </>
            ) : (
                <CatForm cat={editing}
                    onClose={() => setEditing(undefined)}
                    onSaved={() => { setEditing(undefined); onSaved(); }} />
            )}
        </Drawer>
    );
}

export function DictAdminDrawer({ onClose, onChanged }) {
    const [items, setItems] = useState([]);
    const [l1Filter, setL1Filter] = useState('');
    const [newL1, setNewL1] = useState('');
    const [newL2, setNewL2] = useState('');
    const [editId, setEditId] = useState(null);
    const [editRow, setEditRow] = useState({ l1_name: '', l2_name: '' });
    const [busy, setBusy] = useState(false);
    const [msg, setMsg] = useState(null);
    const [err, setErr] = useState(null);

    const load = () => {
        api('/dict')
            .then((b) => setItems(b.items || []))
            .catch((e) => setErr(e.message));
    };
    useEffect(load, []);

    const l1List = useMemo(
        () => [...new Set(items.map((x) => x.l1_name).filter(Boolean))],
        [items],
    );
    const shown = items.filter((x) => !l1Filter || x.l1_name === l1Filter);

    const addItem = async () => {
        if (!newL1.trim() || !newL2.trim()) {
            setErr('请同时填写 Ⅰ级分类 与 Ⅱ级分类');
            return;
        }
        setBusy(true); setErr(null); setMsg(null);
        try {
            await api('/dict', {
                method: 'POST',
                body: JSON.stringify({ l1_name: newL1.trim(), l2_name: newL2.trim() }),
            });
            setNewL2('');
            load();
            if (onChanged) onChanged();
        } catch (e) {
            setErr(e.message);
        } finally {
            setBusy(false);
        }
    };

    const saveEdit = async (id) => {
        setBusy(true); setErr(null);
        try {
            await api(`/dict/${id}`, {
                method: 'PATCH',
                body: JSON.stringify(editRow),
            });
            setEditId(null);
            load();
            if (onChanged) onChanged();
        } catch (e) {
            setErr(e.message);
        } finally {
            setBusy(false);
        }
    };

    const delItem = async (id) => {
        setErr(null);
        try {
            await api(`/dict/${id}`, { method: 'DELETE' });
            load();
            if (onChanged) onChanged();
        } catch (e) {
            setErr(e.message);
        }
    };

    const importXlsx = async (e) => {
        const f = e.target.files && e.target.files[0];
        if (!f) return;
        setBusy(true); setErr(null); setMsg(null);
        try {
            const fd = new FormData();
            fd.append('file', f);
            const r = await fetch(`${API}/dict/import`, {
                method: 'POST',
                credentials: 'same-origin',
                body: fd,
            });
            const b = await r.json().catch(() => ({}));
            if (!r.ok) throw new Error(b.error || `HTTP ${r.status}`);
            setMsg(`成功批量导入/更新 ${b.imported || 0} 条分类词条（当前共 ${(b.items || []).length} 条）`);
            setItems(b.items || []);
            if (onChanged) onChanged();
        } catch (e2) {
            setErr(e2.message);
        } finally {
            setBusy(false);
            e.target.value = '';
        }
    };

    return (
        <Drawer testid="sup-dict-admin" kind="mid" width={680}
            title="一、二级分类标准词库维护"
            onClose={onClose}>
            <div className="dws-notice-bar" style={{ justifyContent: 'space-between' }}>
                <span className="dws-muted" style={{ fontSize: 12 }}>
                    1.1 纪要 AI 智能抽取优先从本词库匹配 Ⅰ、Ⅱ级分类；支持下载标准模板批量导入或在线增删改。
                </span>
                <div style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
                    <a href={`${API}/dict/template`} data-testid="sup-dict-template"
                        className="dws-mini" style={{ textDecoration: 'none' }}>
                        ⬇ 下载标准模板 (.xlsx)
                    </a>
                    <label className="dws-mini pri" style={{ cursor: 'pointer' }}>
                        ⬆ 批量导入 (.xlsx)
                        <input type="file" accept=".xlsx,.xlsm" style={{ display: 'none' }}
                            data-testid="sup-dict-import" onChange={importXlsx} disabled={busy} />
                    </label>
                </div>
            </div>

            {msg && <div className="dws-info">{msg}</div>}
            {err && <div className="dws-err">{err}</div>}

            <div className="dws-subcard" style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
                <input className="dws-in sm auto" list="sup-dict-l1-datalist" style={{ width: 170 }}
                    placeholder="Ⅰ级分类（如：安全生产）" value={newL1}
                    data-testid="sup-dict-new-l1"
                    onChange={(e) => setNewL1(e.target.value)} />
                <datalist id="sup-dict-l1-datalist">
                    {l1List.map((n) => <option key={n} value={n} />)}
                </datalist>
                <input className="dws-in sm" style={{ flex: 1, minWidth: 170 }}
                    placeholder="Ⅱ级分类（如：网络安全）" value={newL2}
                    data-testid="sup-dict-new-l2"
                    onChange={(e) => setNewL2(e.target.value)} />
                <Button variant="primary" disabled={busy} data-testid="sup-dict-add" onClick={addItem}>
                    + 新增词条
                </Button>
            </div>

            <div className="dws-cat-tabs" style={{ marginBottom: 10 }}>
                <button type="button" className={`dws-cat-tab ${!l1Filter ? 'on' : ''}`}
                    onClick={() => setL1Filter('')}>
                    全部（{items.length}）
                </button>
                {l1List.map((n) => (
                    <button key={n} type="button" className={`dws-cat-tab ${l1Filter === n ? 'on' : ''}`}
                        onClick={() => setL1Filter(l1Filter === n ? '' : n)}>
                        {n}（{items.filter((x) => x.l1_name === n).length}）
                    </button>
                ))}
            </div>

            <div className="dws-card" style={{ margin: 0 }}>
                <table className="dws-table">
                    <thead>
                        <tr>
                            <th style={{ width: 170 }}>Ⅰ级分类</th>
                            <th>Ⅱ级分类</th>
                            <th style={{ width: 130, textAlign: 'right' }}>操作</th>
                        </tr>
                    </thead>
                    <tbody>
                        {shown.length === 0 && (
                            <tr><td colSpan={3} className="dws-empty">暂无分类词条</td></tr>
                        )}
                        {shown.map((it) => (
                            <tr key={it.id} data-testid={`sup-dict-row-${it.id}`}>
                                <td>
                                    {editId === it.id ? (
                                        <input className="dws-in sm" value={editRow.l1_name}
                                            onChange={(e) => setEditRow({ ...editRow, l1_name: e.target.value })} />
                                    ) : <Pill tone="info">{it.l1_name}</Pill>}
                                </td>
                                <td>
                                    {editId === it.id ? (
                                        <input className="dws-in sm" value={editRow.l2_name}
                                            onChange={(e) => setEditRow({ ...editRow, l2_name: e.target.value })} />
                                    ) : <span style={{ fontWeight: 500 }}>{it.l2_name}</span>}
                                </td>
                                <td style={{ textAlign: 'right' }}>
                                    {editId === it.id ? (
                                        <span style={{ display: 'inline-flex', gap: 5 }}>
                                            <button type="button" className="dws-mini pri" onClick={() => saveEdit(it.id)}>保存</button>
                                            <button type="button" className="dws-mini" onClick={() => setEditId(null)}>取消</button>
                                        </span>
                                    ) : (
                                        <span style={{ display: 'inline-flex', gap: 5 }}>
                                            <button type="button" className="dws-mini"
                                                onClick={() => { setEditId(it.id); setEditRow({ l1_name: it.l1_name, l2_name: it.l2_name }); }}>
                                                编辑
                                            </button>
                                            <button type="button" className="dws-mini danger"
                                                data-testid={`sup-dict-del-${it.id}`}
                                                onClick={() => delItem(it.id)}>
                                                删除
                                            </button>
                                        </span>
                                    )}
                                </td>
                            </tr>
                        ))}
                    </tbody>
                </table>
            </div>
        </Drawer>
    );
}
