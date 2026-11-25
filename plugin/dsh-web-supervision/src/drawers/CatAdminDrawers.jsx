// 督办类别配置抽屉（字段、层级、自定义字段、审批链与填报周期）
import React, { useState } from 'react';
import { api } from '../api.js';
import {
    BUILTIN_FIELDS,
    CUSTOM_TYPES,
    CUSTOM_TYPE_NAMES,
    FLOW_REQUIRED,
    PERIOD_NAMES,
    SOURCE_NAMES,
    STAGE_SECTIONS,
    STEP_ROLE_NAMES,
} from '../constants.js';
import { Button, Drawer, Field, Pill } from '../components/primitives.jsx';

function StepsEditor({ steps, onChange, t }) {
    const move = (i, d) => {
        const j = i + d;
        if (j < 0 || j >= steps.length) return;
        const next = [...steps];
        [next[i], next[j]] = [next[j], next[i]];
        onChange(next);
    };
    const setField = (i, k, v) =>
        onChange(steps.map((s, x) => (x === i ? { ...s, [k]: v } : s)));
    return (
        <div data-testid="sup-steps-editor">
            {steps.map((s, i) => (
                <div key={i} className="dws-todo" style={{ cursor: 'default' }}>
                    <select className="dws-in auto" style={{ width: 130 }} value={s.role}
                        onChange={(e) => setField(i, 'role', e.target.value)}>
                        {Object.entries(STEP_ROLE_NAMES).map(([k, v]) =>
                            <option key={k} value={k}>{v}</option>)}
                    </select>
                    <select className="dws-in auto" style={{ width: 90 }} value={s.kind || 'approve'}
                        onChange={(e) => setField(i, 'kind', e.target.value)}>
                        <option value="approve">{t('kindApprove')}</option>
                        <option value="read">{t('kindRead')}</option>
                    </select>
                    <span style={{ flex: 1 }} />
                    <button className="dws-mini" onClick={() => move(i, -1)}>↑</button>
                    <button className="dws-mini" onClick={() => move(i, 1)}>↓</button>
                    <button className="dws-mini"
                        onClick={() => onChange(steps.filter((_, x) => x !== i))}>✕</button>
                </div>
            ))}
            <Button variant="outline" data-testid="sup-add-step"
                onClick={() => onChange([...steps, { role: 'dept_head', kind: 'approve' }])}>
                {t('addStep')}
            </Button>
        </div>
    );
}

function PeriodsEditor({ periods, onChange, t }) {
    const setP = (i, k, v) =>
        onChange(periods.map((p, x) => (x === i ? { ...p, [k]: v } : p)));
    const num = (v) => (v === '' ? 1 : Math.max(1, Math.min(31, Number(v) || 1)));
    return (
        <div data-testid="sup-periods-editor">
            {periods.map((p, i) => (
                <div key={i} className="dws-subcard">
                    <div style={{ display: 'flex', gap: 6, marginBottom: 6, alignItems: 'center', flexWrap: 'wrap' }}>
                        <select className="dws-in auto" style={{ width: 70 }} value={p.period}
                            onChange={(e) => setP(i, 'period', e.target.value)}>
                            {Object.entries(PERIOD_NAMES).map(([k, v]) =>
                                <option key={k} value={k}>{v}</option>)}
                        </select>
                        <label style={{ fontSize: 12 }}>{t('genDay')}
                            <input type="number" className="dws-in auto" style={{ width: 56, marginLeft: 4 }}
                                value={p.gen_day} onChange={(e) => setP(i, 'gen_day', num(e.target.value))} /></label>
                        <label style={{ fontSize: 12 }}>{t('dueDay')}
                            <input type="number" className="dws-in auto" style={{ width: 56, marginLeft: 4 }}
                                value={p.due_day} onChange={(e) => setP(i, 'due_day', num(e.target.value))} /></label>
                        <span style={{ flex: 1 }} />
                        <button className="dws-mini"
                            onClick={() => onChange(periods.filter((_, x) => x !== i))}>✕</button>
                    </div>
                    <StepsEditor steps={p.steps || []}
                        onChange={(s) => setP(i, 'steps', s)} t={t} />
                </div>
            ))}
            <Button variant="outline" data-testid="sup-add-period"
                onClick={() => onChange([...periods, {
                    period: 'weekly', gen_day: 1, due_day: 5, steps: [],
                }])}>
                {t('addPeriod')}
            </Button>
        </div>
    );
}

// 分类层级编辑器：0-3 级，每级名字 + 取值方式（自填分类值 / 按责任部门）
function LevelsEditor({ levels, onChange, t }) {
    const setLv = (i, k, v) =>
        onChange(levels.map((lv, x) => (x === i ? { ...lv, [k]: v } : lv)));
    return (
        <div data-testid="sup-levels-editor">
            {levels.map((lv, i) => (
                <div key={i} className="dws-todo" style={{ cursor: 'default' }}>
                    <span className="dws-muted" style={{ fontSize: 12 }}>{i + 1}.</span>
                    <input className="dws-in" value={lv.name || ''} placeholder={t('levelNamePh')}
                        data-testid={`sup-lv-name-${i}`}
                        onChange={(e) => setLv(i, 'name', e.target.value)} />
                    <select className="dws-in auto" style={{ width: 130 }} value={lv.field || ''}
                        data-testid={`sup-lv-field-${i}`}
                        onChange={(e) => setLv(i, 'field', e.target.value || undefined)}>
                        <option value="">{t('levelCustom')}</option>
                        <option value="dept">{t('levelDept')}</option>
                    </select>
                    <button className="dws-mini"
                        onClick={() => onChange(levels.filter((_, x) => x !== i))}>✕</button>
                </div>
            ))}
            {levels.length < 3 && (
                <Button variant="outline" data-testid="sup-add-level"
                    onClick={() => onChange([...levels, { name: '' }])}>
                    {t('addLevel')}
                </Button>)}
        </div>
    );
}

// 自定义字段编辑器：key / 名称 / 类型（单选要给选项）/ 必填
function CustomFieldsEditor({ fields, onChange, t }) {
    const nextKey = () => {
        let n = 1;
        const used = new Set(fields.map((f) => f.key));
        while (used.has(`cf${n}`)) n += 1;
        return `cf${n}`;
    };
    const setF = (i, k, v) =>
        onChange(fields.map((f, x) => (x === i ? { ...f, [k]: v } : f)));
    return (
        <div data-testid="sup-cf-editor">
            {fields.map((f, i) => (
                <div key={i} className="dws-subcard">
                    <div style={{ display: 'flex', gap: 6, marginBottom: 6, alignItems: 'center', flexWrap: 'wrap' }}>
                        <input className="dws-in auto" style={{ width: 100 }} value={f.key} placeholder="key"
                            data-testid={`sup-cf-key-${i}`}
                            onChange={(e) => setF(i, 'key', e.target.value)} />
                        <input className="dws-in" style={{ flex: 1, minWidth: 120 }} value={f.label} placeholder={t('cfLabelPh')}
                            data-testid={`sup-cf-label-${i}`}
                            onChange={(e) => setF(i, 'label', e.target.value)} />
                        <select className="dws-in auto" style={{ width: 90 }} value={f.type}
                            data-testid={`sup-cf-type-${i}`}
                            onChange={(e) => setF(i, 'type', e.target.value)}>
                            {CUSTOM_TYPES.map((ty) => (
                                <option key={ty} value={ty}>{CUSTOM_TYPE_NAMES[ty]}</option>))}
                        </select>
                        <label style={{ fontSize: 12, whiteSpace: 'nowrap' }}>
                            <input type="checkbox" checked={Boolean(f.required)}
                                onChange={(e) => setF(i, 'required', e.target.checked)} />
                            {' '}{t('cfRequired')}
                        </label>
                        <button className="dws-mini"
                            onClick={() => onChange(fields.filter((_, x) => x !== i))}>✕</button>
                    </div>
                    {f.type === 'select' && (
                        <input className="dws-in" placeholder={t('cfOptionsPh')}
                            value={(f.options || []).join('，')}
                            data-testid={`sup-cf-opts-${i}`}
                            onChange={(e) => setF(i, 'options',
                                e.target.value.split(/[,，]/).map((s) => s.trim()).filter(Boolean))} />)}
                </div>
            ))}
            <Button variant="outline" data-testid="sup-add-cf"
                onClick={() => onChange([...fields,
                    { key: nextKey(), label: '', type: 'text' }])}>
                {t('addCustomField')}
            </Button>
        </div>
    );
}

function CatForm({ cat, t, onClose, onSaved }) {
    // cat 为 null → 新建；否则编辑
    const isNew = !cat;
    const [form, setForm] = useState({
        name: cat?.name || '',
        code: cat?.code || '',
        enabled: cat?.enabled ?? true,
        columns: cat?.config?.columns || [...BUILTIN_FIELDS],
        required: cat?.config?.required || [...FLOW_REQUIRED],
        sources: cat?.config?.sources || ['manual'],
        levels: cat?.config?.levels || [],
        customFields: cat?.config?.custom_fields || [],
        periods: cat?.config?.report?.periods || [
            { period: 'weekly', gen_day: 1, due_day: 5, steps: [] },
        ],
        compSteps: cat?.config?.completion?.steps || [],
        score: Boolean(cat?.config?.completion?.score),
        change: cat?.config?.change?.steps || [],
        assess: cat?.config?.assess?.steps || [],
    });
    const [err, setErr] = useState(null);
    const [busy, setBusy] = useState(false);
    const toggle = (list, v) =>
        list.includes(v) ? list.filter((x) => x !== v) : [...list, v];
    const save = async () => {
        setBusy(true); setErr(null);
        const config = {
            columns: form.columns,
            required: form.required.filter((f) => form.columns.includes(f)),
            sources: form.sources,
            classify: cat?.config?.classify || [],
            levels: form.levels
                .filter((lv) => (lv.name || '').trim())
                .map((lv) => (lv.field ? { name: lv.name, field: lv.field } : { name: lv.name })),
            custom_fields: form.customFields
                .filter((f) => f.key.trim() && f.label.trim())
                .map((f) => {
                    const out = { key: f.key, label: f.label, type: f.type };
                    if (f.type === 'select') out.options = f.options || [];
                    if (f.required) out.required = true;
                    return out;
                }),
            report: { periods: form.periods },
            completion: { steps: form.compSteps, score: form.score },
            change: { steps: form.change },
            assess: { steps: form.assess },
        };
        try {
            if (isNew) {
                await api('/categories', {
                    method: 'POST',
                    body: JSON.stringify({
                        name: form.name, code: form.code, config,
                    }),
                });
            } else {
                await api(`/categories/${cat.id}`, {
                    method: 'PATCH',
                    body: JSON.stringify({
                        name: form.name, enabled: form.enabled, config,
                    }),
                });
            }
            onSaved();
        } catch (e) { setErr(e.message); } finally { setBusy(false); }
    };
    return (
        <div data-testid="sup-cat-form">
            <Field label={t('catName')}>
                <input className="dws-in" value={form.name} data-testid="sup-cat-name"
                    onChange={(e) => setForm({ ...form, name: e.target.value })} /></Field>
            {isNew && (
                <Field label={t('catCode')}>
                    <input className="dws-in" value={form.code} data-testid="sup-cat-code"
                        placeholder="如 ZJH" onChange={(e) => setForm({ ...form, code: e.target.value })} /></Field>)}
            {!isNew && (
                <label style={{ fontSize: 13, display: 'block', marginBottom: 8 }}>
                    <input type="checkbox" checked={form.enabled} data-testid="sup-cat-enabled"
                        onChange={(e) => setForm({ ...form, enabled: e.target.checked })} />
                    {' '}{t('catEnabled')}
                </label>)}
            <Field label={t('showFields')}>
                <div data-testid="sup-cat-columns">
                    {BUILTIN_FIELDS.map((f) => (
                        <label key={f} className={`dws-chip ${form.columns.includes(f) ? 'on' : ''}`}>
                            <input type="checkbox" checked={form.columns.includes(f)}
                                disabled={FLOW_REQUIRED.includes(f)}
                                onChange={() => setForm({ ...form, columns: toggle(form.columns, f) })} />
                            {f}
                        </label>))}
                </div></Field>
            <Field label={t('requiredFields')}>
                <div data-testid="sup-cat-required">
                    {form.columns.map((f) => (
                        <label key={f} className={`dws-chip ${form.required.includes(f) ? 'on' : ''}`}>
                            <input type="checkbox" checked={form.required.includes(f)}
                                onChange={() => setForm({ ...form, required: toggle(form.required, f) })} />
                            {f}
                        </label>))}
                </div></Field>
            <Field label={t('sources')}>
                <div data-testid="sup-cat-sources">
                    {Object.entries(SOURCE_NAMES).map(([k, v]) => (
                        <label key={k} className={`dws-chip ${form.sources.includes(k) ? 'on' : ''}`}>
                            <input type="checkbox" checked={form.sources.includes(k)}
                                onChange={() => setForm({ ...form, sources: toggle(form.sources, k) })} />
                            {v}
                        </label>))}
                </div></Field>
            <Field label={t('levelsCfg')}>
                <LevelsEditor levels={form.levels}
                    onChange={(l) => setForm({ ...form, levels: l })} t={t} /></Field>
            <Field label={t('customFields')}>
                <CustomFieldsEditor fields={form.customFields}
                    onChange={(f) => setForm({ ...form, customFields: f })} t={t} /></Field>
            {STAGE_SECTIONS.map(([key, label]) => (
                <Field key={key} label={`${t('stageCfg')}：${label}`}>
                    <StepsEditor steps={form[key === 'completion' ? 'compSteps' : key]}
                        onChange={(s) => setForm({
                            ...form,
                            [key === 'completion' ? 'compSteps' : key]: s,
                        })} t={t} /></Field>))}
            <Field label={t('reportPeriods')}>
                <PeriodsEditor periods={form.periods}
                    onChange={(p) => setForm({ ...form, periods: p })} t={t} /></Field>
            <label style={{ fontSize: 13, display: 'block', marginBottom: 8 }}>
                <input type="checkbox" checked={form.score} data-testid="sup-cat-score"
                    onChange={(e) => setForm({ ...form, score: e.target.checked })} />
                {' '}{t('scoreOn')}
            </label>
            {err && <div className="dws-err">{err}</div>}
            <div style={{ display: 'flex', gap: 8 }}>
                <Button variant="primary" disabled={busy} onClick={save}
                    data-testid="sup-cat-save">{t('save')}</Button>
                <Button variant="outline" onClick={onClose}>{t('cancel')}</Button>
            </div>
        </div>
    );
}

export function CatAdmin({ cats, t, onClose, onSaved }) {
    const [editing, setEditing] = useState(undefined); // undefined 列表 / null 新建
    return (
        <Drawer testid="sup-cat-admin" kind="mid" title={t('catAdmin')}
            onClose={onClose}>
            {editing === undefined ? (
                <>
                    {cats.map((c) => (
                        <div key={c.id} className="dws-todo" style={{ justifyContent: 'space-between' }}
                            data-testid={`sup-cat-row-${c.id}`}>
                            <span>{c.name}{c.enabled ? '' : <Pill tone="muted" style={{ marginLeft: 6 }}>{t('disabled')}</Pill>}</span>
                            <span style={{ display: 'flex', gap: 6 }}>
                                <button className="dws-mini" data-testid={`sup-cat-edit-${c.id}`}
                                    onClick={() => setEditing(c)}>{t('edit')}</button>
                            </span>
                        </div>
                    ))}
                    <Button variant="primary" data-testid="sup-cat-new"
                        style={{ marginTop: 8 }}
                        onClick={() => setEditing(null)}>{t('newCat')}</Button>
                </>
            ) : (
                <CatForm cat={editing} t={t}
                    onClose={() => setEditing(undefined)}
                    onSaved={() => { setEditing(undefined); onSaved(); }} />
            )}
        </Drawer>
    );
}

