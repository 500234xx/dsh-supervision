// 周月报独立视图：免抢锁直编、AI 四段两表自动汇编、计划转任务与标准公文 Word 导出
import React, { useEffect, useState } from 'react';
import { api } from '../api.js';
import { API, uName } from '../constants.js';
import { Button, Drawer, Field, Pill } from '../components/primitives.jsx';

const MR_STATUS = {
    draft: '未开始', editing: '编辑中', submitted: '已提交',
    rejected: '已退回',
};
const MR_TONES = {
    draft: 'muted', editing: 'info', submitted: 'ok', rejected: 'danger',
};

export function MReportPanel({ me, t, cats, onOpen }) {
    const [items, setItems] = useState(null);
    const [tpls, setTpls] = useState([]);
    const [tplId, setTplId] = useState('');
    const [tplOpen, setTplOpen] = useState(false);
    const [issueBusy, setIssueBusy] = useState(false);
    const [panelErr, setPanelErr] = useState(null);
    const [month, setMonth] = useState(() => {
        const d = new Date();
        return `${d.getFullYear()}-${String(d.getMonth() + 1)
            .padStart(2, '0')}`;
    });
    const canTplAdmin = !!(me?.inspector || me?.sup_admin || me?.platform_admin);
    const load = () => {
        setPanelErr(null);
        api('/mreports')
            .then((b) => setItems(Array.isArray(b?.items) ? b.items : []))
            .catch((e) => {
                setPanelErr(e.message || '加载月报列表失败');
                setItems([]);
            });
        if (canTplAdmin) {
            api('/mreport/templates')
                .then((b) => setTpls(Array.isArray(b?.templates) ? b.templates : []))
                .catch(() => setTpls([]));
        }
    };
    useEffect(load, [canTplAdmin]);
    if (items === null) return <div className="dws-empty">{t('loading')}</div>;
    const safeItems = Array.isArray(items) ? items : [];
    const safeTpls = Array.isArray(tpls) ? tpls : [];
    const mrSubmitted = safeItems.filter((m) => m.status === 'submitted').length;
    const mrEditing = safeItems.filter((m) => m.status === 'editing').length;
    const mrPct = safeItems.length ? Math.round((mrSubmitted * 100) / safeItems.length) : 0;
    const issueMonth = () => {
        setIssueBusy(true); setPanelErr(null);
        api('/mreport/issues', {
            method: 'POST',
            body: JSON.stringify({
                month,
                template_id: tplId ? Number(tplId) : undefined,
            }),
        })
            .then(load)
            .catch((e) => setPanelErr(e.message === 'issue for month exists' ? `${month} 期月报已发起，请直接在下方列表打开` : e.message))
            .finally(() => setIssueBusy(false));
    };
    return (
        <div className="dws-card" data-testid="sup-mreports">
            <div className="dws-card-head static">
                <span className="dws-card-title">部门月度工作汇报</span>
                {safeItems.length > 0 && (
                    <span style={{ display: 'inline-flex', alignItems: 'center', gap: 8, marginLeft: 4 }}>
                        <span className="dws-rate">已提交 {mrSubmitted}/{safeItems.length}（{mrPct}%）</span>
                        {mrEditing > 0 && <span className="dws-count">编写中 {mrEditing}</span>}
                        <span className="dws-pbar" style={{ width: 92 }}><span className="dws-pbar-fill" style={{ width: `${mrPct}%` }} /></span>
                    </span>
                )}
                <span style={{ flex: 1 }} />
                {canTplAdmin && (
                    <span style={{ display: 'flex', gap: 6, flexWrap: 'wrap', alignItems: 'center' }}>
                        {me?.inspector && (
                            <>
                                <input className="dws-in auto" style={{ width: 102 }}
                                    data-testid="sup-mr-month" value={month}
                                    placeholder="YYYY-MM"
                                    onChange={(e) => setMonth(e.target.value)} />
                                <select className="dws-in auto" style={{ width: 150 }}
                                    data-testid="sup-mr-tpl" value={tplId}
                                    onChange={(e) => setTplId(e.target.value)}>
                                    <option value="">{t('mrTplDefault')}</option>
                                    {safeTpls.filter((tp) => tp && tp.enabled).map((tp) => (
                                        <option key={tp.id} value={tp.id}>{tp.name}</option>
                                    ))}
                                </select>
                                <Button variant="primary" disabled={issueBusy} data-testid="sup-mr-issue"
                                    onClick={issueMonth}>{issueBusy ? '发起中…' : t('mrIssue')}</Button>
                            </>
                        )}
                        <Button variant="outline" data-testid="sup-mr-tpl-admin"
                            onClick={() => setTplOpen(true)}>{t('mrTplAdmin')}</Button>
                    </span>
                )}
            </div>
            {panelErr && <div className="dws-err" style={{ margin: '10px 18px 0' }}>{panelErr}</div>}
            {safeItems.length === 0 ? (
                <div className="dws-empty">暂无已发起的月报期次{me?.inspector ? '，可选择月份点击上方「发起本期」按部门一键建档' : ''}</div>
            ) : (
                <table className="dws-table">
                    <thead>
                        <tr>
                            <th style={{ width: 105 }}>期次</th>
                            <th>承办部门 / 中心</th>
                            <th style={{ width: 130 }}>在办事项</th>
                            <th style={{ width: 120 }}>汇报状态</th>
                            <th style={{ width: 180 }}>最近编写 / 提交</th>
                            <th style={{ width: 170, textAlign: 'right' }}>操作</th>
                        </tr>
                    </thead>
                    <tbody>
                        {safeItems.map((m) => (
                            <tr key={m.id} data-testid={`sup-mr-${m.id}`} className="dws-row"
                                onClick={(e) => {
                                    if (e.target.tagName === 'BUTTON') return;
                                    onOpen(m.id);
                                }}>
                                <td><span className="dws-code">{m.month}</span></td>
                                <td style={{ fontWeight: 500, color: '#14201E' }}>{m.dept_name}</td>
                                <td>
                                    <span className="dws-count">
                                        {Number(m.task_count || 0)} 项在办
                                    </span>
                                </td>
                                <td>
                                    <Pill tone={MR_TONES[m.status] || 'muted'}>
                                        {MR_STATUS[m.status] || m.status}
                                    </Pill>
                                </td>
                                <td className="dws-muted" style={{ fontSize: 12 }}>
                                    {m.status === 'submitted' && m.submitted_by ? (
                                        <span>{uName(m.submitted_by)} 已报</span>
                                    ) : m.status === 'editing' ? '编写中' : '待编写'}
                                </td>
                                <td style={{ textAlign: 'right' }}>
                                    <span style={{ display: 'inline-flex', gap: 6, justifyContent: 'flex-end' }}>
                                        {me?.inspector && m.status !== 'submitted' && (
                                            <button className="dws-mini"
                                                data-testid={`sup-mr-urge-${m.id}`}
                                                onClick={() => api(`/mreports/${m.id}/urge`, { method: 'POST' }).then(load).catch(() => {})}>
                                                {t('mrUrge')}
                                            </button>
                                        )}
                                        <button className="dws-mini pri"
                                            data-testid={`sup-mr-open-${m.id}`}
                                            onClick={() => onOpen(m.id)}>
                                            {m.status === 'submitted' ? '查阅' : '编写汇报'}
                                        </button>
                                    </span>
                                </td>
                            </tr>
                        ))}
                    </tbody>
                </table>
            )}
            {tplOpen && (
                <MRTemplateDrawer t={t} cats={cats}
                    onClose={() => { setTplOpen(false); load(); }} />
            )}
        </div>
    );
}

function MRTemplateDrawer({ t, cats, onClose }) {
    const [items, setItems] = useState(null);
    const [edit, setEdit] = useState(null);
    const [err, setErr] = useState(null);
    const load = () => {
        api('/mreport/templates')
            .then((b) => setItems(Array.isArray(b?.templates) ? b.templates : []))
            .catch(() => setItems([]));
    };
    useEffect(load, []);
    const startEdit = (tp) => setEdit(tp ? {
        id: tp.id,
        name: tp.name,
        secs: (tp.config?.sections || []).join('\n'),
        tbls: (tp.config?.tables || []).map((tb) => ({
            name: tb.name || '',
            cols: (tb.columns || []).join(','),
            cats: tb.categories || [],
        })),
    } : {
        name: '',
        secs: '上月工作开展情况\n本月工作计划\n工作提醒\n存在问题及建议',
        tbls: [{
            name: '年度重点工作开展情况表',
            cols: '任务名称,分项指标,任务内容,责任部门,工作进展',
            cats: [],
        }],
    });
    const toCfg = () => ({
        sections: edit.secs.split('\n').map((x) => x.trim())
            .filter(Boolean),
        tables: edit.tbls.map((tb) => ({
            name: tb.name.trim(),
            columns: tb.cols.split(/[,，]/).map((x) => x.trim())
                .filter(Boolean),
            ...(tb.cats.length ? { categories: tb.cats } : {}),
        })),
    });
    const save = () => api(
        edit.id ? `/mreport/templates/${edit.id}` : '/mreport/templates',
        {
            method: edit.id ? 'PUT' : 'POST',
            body: JSON.stringify({ name: edit.name, config: toCfg() }),
        }).then(() => { setEdit(null); load(); })
        .catch((e) => setErr(e.message));
    const del = (id) => api(`/mreport/templates/${id}`, { method: 'DELETE' })
        .then(load).catch((e) => setErr(e.message));
    const toggle = (tp) => api(`/mreport/templates/${tp.id}`, {
        method: 'PUT',
        body: JSON.stringify({ enabled: !tp.enabled }),
    }).then(load).catch(() => {});
    const setTbl = (i, patch) => setEdit({
        ...edit,
        tbls: edit.tbls.map((tb, j) => (j === i ? { ...tb, ...patch } : tb)),
    });
    return (
        <Drawer testid="sup-mr-tpl-drawer" kind="mid" title={t('mrTplAdmin')} onClose={onClose}>
            {!edit && (
                <Button variant="primary" data-testid="sup-mr-tpl-new"
                    onClick={() => startEdit(null)}>{t('mrTplNew')}</Button>
            )}
            {(items || []).map((tp) => (
                <div key={tp.id} data-testid={`sup-mr-tpl-${tp.id}`}
                    className="dws-todo">
                    <span>{tp.name}</span>
                    {!tp.enabled && <Pill tone="muted">{t('mrTplDisabled')}</Pill>}
                    <span style={{ flex: 1 }} />
                    <button className="dws-mini"
                        data-testid={`sup-mr-tpl-edit-${tp.id}`}
                        onClick={() => startEdit(tp)}>{t('edit')}</button>
                    <button className="dws-mini"
                        data-testid={`sup-mr-tpl-toggle-${tp.id}`}
                        onClick={() => toggle(tp)}>
                        {tp.enabled ? t('mrTplDisable') : t('mrTplEnable')}
                    </button>
                    <button className="dws-mini"
                        data-testid={`sup-mr-tpl-del-${tp.id}`}
                        onClick={() => del(tp.id)}>{t('mrTplDel')}</button>
                </div>
            ))}
            {edit && (
                <div data-testid="sup-mr-tpl-form" style={{ marginTop: 10 }}>
                    <Field label={t('mrTplName')}>
                        <input className="dws-in"
                            data-testid="sup-mr-tpl-name" value={edit.name}
                            onChange={(e) => setEdit(
                                { ...edit, name: e.target.value })} />
                    </Field>
                    <Field label={t('mrTplSecs')}>
                        <textarea className="dws-in" style={{ minHeight: 88 }}
                            data-testid="sup-mr-tpl-secs" value={edit.secs}
                            onChange={(e) => setEdit(
                                { ...edit, secs: e.target.value })} />
                    </Field>
                    {edit.tbls.map((tb, i) => (
                        <div key={i} className="dws-subcard">
                            <Field label={t('mrTplTable')}>
                                <input className="dws-in"
                                    data-testid={`sup-mr-tbl-name-${i}`}
                                    value={tb.name}
                                    onChange={(e) => setTbl(i,
                                        { name: e.target.value })} />
                            </Field>
                            <Field label={t('mrTplCols')}>
                                <input className="dws-in"
                                    data-testid={`sup-mr-tbl-cols-${i}`}
                                    value={tb.cols}
                                    onChange={(e) => setTbl(i,
                                        { cols: e.target.value })} />
                            </Field>
                            {(cats || []).length > 0 && (
                                <Field label={t('mrTplCats')}>
                                    <div>
                                        {(cats || []).map((c) => (
                                            <label key={c.id}
                                                className={`dws-chip ${tb.cats.includes(c.id) ? 'on' : ''}`}>
                                                <input type="checkbox"
                                                    data-testid={
                                                        `sup-mr-tbl-cat-${i}-${c.id}`}
                                                    checked={tb.cats.includes(c.id)}
                                                    onChange={(e) => setTbl(i, {
                                                        cats: e.target.checked
                                                            ? [...tb.cats, c.id]
                                                            : tb.cats.filter(
                                                                (x) => x !== c.id),
                                                    })} />{c.name}
                                            </label>
                                        ))}
                                    </div>
                                </Field>
                            )}
                            <button className="dws-mini"
                                data-testid={`sup-mr-tbl-rm-${i}`}
                                onClick={() => setEdit({
                                    ...edit,
                                    tbls: edit.tbls.filter(
                                        (_, j) => j !== i),
                                })}>{t('mrTplRmTable')}</button>
                        </div>
                    ))}
                    <Button variant="outline" data-testid="sup-mr-tbl-add"
                        style={{ marginTop: 6 }}
                        onClick={() => setEdit({
                            ...edit,
                            tbls: [...edit.tbls,
                                { name: '', cols: '', cats: [] }],
                        })}>{t('mrTplAddTable')}</Button>
                    <div style={{ marginTop: 10, display: 'flex', gap: 8 }}>
                        <Button variant="primary"
                            data-testid="sup-mr-tpl-save"
                            onClick={save}>{t('save')}</Button>
                        <Button variant="outline"
                            onClick={() => setEdit(null)}>{t('cancel')}</Button>
                    </div>
                </div>
            )}
            {err && <div className="dws-err">{err}</div>}
        </Drawer>
    );
}

export function MReportDrawer({ rid, me, t, onClose, onSaved }) {
    const [d, setD] = useState(null);
    const [sections, setSections] = useState({});
    const [tables, setTables] = useState([]);
    const [err, setErr] = useState(null);
    const [saving, setSaving] = useState(false);
    const [savedMsg, setSavedMsg] = useState(false);
    const [drafting, setDrafting] = useState(false);
    const load = () => {
        setErr(null);
        api(`/mreports/${rid}`).then((r) => {
            setD(r);
            setSections((r && typeof r.sections === 'object' && r.sections) || {});
            setTables(Array.isArray(r?.tables) ? r.tables : []);
        }).catch((e) => setErr(e.message || '加载月报详情失败'));
    };
    useEffect(load, [rid]);
    if (!d) {
        return (
            <Drawer testid="sup-mr-drawer" kind="wide" title={t('loading')} onClose={onClose}>
                {err ? <div className="dws-err">{err}</div> : <div className="dws-muted">{t('loading')}</div>}
            </Drawer>
        );
    }
    const mine = Boolean(
        me?.inspector
        || me?.sup_admin
        || me?.platform_admin
        || (me?.dept_admin_of || []).includes(d.dept_id)
        || (me?.dept_head_of || []).includes(d.dept_id)
        || (me?.member_dept_ids || []).includes(d.dept_id),
    );
    const canEdit = mine && d.status !== 'submitted';
    const exportHref = `${API}/mreports/${rid}/export`;
    const save = async () => {
        setSaving(true); setErr(null); setSavedMsg(false);
        try {
            await api(`/mreports/${rid}`, {
                method: 'PUT',
                body: JSON.stringify({ sections, tables }),
            });
            setSavedMsg(true);
            setTimeout(() => setSavedMsg(false), 2200);
            load();
            if (onSaved) onSaved();
        } catch (e) {
            setErr(e.message || '保存失败');
        } finally {
            setSaving(false);
        }
    };
    const submit = (action) => api(`/mreports/${rid}/submit`, {
        method: 'POST',
        body: JSON.stringify({ action }),
    }).then(() => { load(); if (onSaved) onSaved(); }).catch((e) => setErr(e.message));
    const draftByAgent = async () => {
        setDrafting(true); setErr(null);
        try {
            const b = await api(`/mreports/${rid}/ai-draft`, { method: 'POST', body: '{}' });
            if (b && b.sections) setSections(b.sections);
            await api(`/mreports/${rid}`).then((r) => {
                setD(r);
                if (r?.sections) setSections(r.sections);
            }).catch(() => {});
            if (onSaved) onSaved();
        } catch (e) {
            setErr(e.message || '自动生成月报正文失败');
        } finally {
            setDrafting(false);
        }
    };
    const planToTasks = () => {
        const plan = (sections['本月工作计划'] || '')
            .split('\n').map((x) => x.trim()).filter(Boolean);
        if (!plan.length) return setErr('请先填写「本月工作计划」条目后再转换');
        api(`/mreports/${rid}/plan-tasks`, {
            method: 'POST',
            body: JSON.stringify({ items: plan }),
        }).then((b) => {
            setErr(null);
            setSavedMsg(true);
            setTimeout(() => setSavedMsg(false), 2200);
            if (onSaved && b?.codes?.length) onSaved();
        }).catch((e) => setErr(e.message));
    };
    const secKeys = (d.section_order && d.section_order.length)
        ? d.section_order
        : Object.keys(sections);
    return (
        <Drawer testid="sup-mr-drawer" kind="wide" width={840}
            title={<span style={{ display: 'inline-flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                <span>{d.month} · {d.dept_name}</span>
                <Pill tone={MR_TONES[d.status] || 'muted'}>{MR_STATUS[d.status] || d.status}</Pill>
            </span>}
            onClose={onClose}
            foot={<>
                {canEdit && (
                    <Button variant="outline" disabled={saving || drafting} data-testid="sup-mr-save"
                        onClick={save}>{saving ? '保存中…' : '保存草稿'}</Button>
                )}
                {d.status !== 'submitted' && (me?.inspector
                    || (me?.dept_head_of || []).includes(d.dept_id)) && (
                    <Button variant="primary" data-testid="sup-mr-submit"
                        onClick={() => submit('submit')}>{t('mrSubmit')}</Button>
                )}
                {me?.inspector && d.status === 'submitted' && (
                    <Button variant="outline" data-testid="sup-mr-reject"
                        onClick={() => submit('reject')}>{t('mrReject')}</Button>
                )}
                {canEdit && (
                    <Button variant="outline" data-testid="sup-mr-plan"
                        onClick={planToTasks}>{t('mrPlan')}</Button>
                )}
                {savedMsg && <span style={{ color: '#006B5B', fontSize: 12.5, fontWeight: 500 }}>✓ 已保存</span>}
                <span style={{ flex: 1 }} />
                <a data-testid="sup-mr-export" href={exportHref}
                    className="dws-mini" style={{ textDecoration: 'none' }}>
                    {t('exportWord')}
                </a>
            </>}>
            {canEdit && (
                <div className="dws-notice-bar" style={{ justifyContent: 'space-between' }}>
                    <span className="dws-muted">
                        可直接编写以下四个章节及附表进展，或基于本部门在办任务一键汇总草稿
                    </span>
                    <Button variant="primary" disabled={drafting || saving} data-testid="sup-mr-agent"
                        onClick={draftByAgent}>
                        {drafting ? '正在生成草稿…' : '✦ AI 自动生成正文'}
                    </Button>
                </div>
            )}
            {secKeys.map((sec, idx) => {
                const v = sections[sec] || '';
                const body = idx === 0 && d.stats && v.startsWith(d.stats)
                    ? v.slice(d.stats.length).replace(/^\n+/, '')
                    : v;
                return (
                    <div key={sec} style={{ marginBottom: 14 }}>
                        <div className="dws-lab" style={{ fontWeight: 600, color: '#14201E', fontSize: 13 }}>
                            {idx + 1}. {sec}
                        </div>
                        {idx === 0 && d.stats && (
                            <div data-testid="sup-mr-stats" className="dws-info"
                                style={{ margin: '4px 0 6px', fontSize: 12 }}>
                                统计概览：{d.stats}
                            </div>
                        )}
                        <textarea className="dws-in" style={{ minHeight: 76 }}
                            data-testid={`sup-mr-sec-${sec}`}
                            value={body}
                            readOnly={!canEdit}
                            placeholder={canEdit ? `请填写「${sec}」，或点击上方「AI 自动生成正文」自动汇总…` : '暂无内容'}
                            onChange={(e) => setSections({ ...sections, [sec]: e.target.value })} />
                    </div>
                );
            })}
            {(tables || []).map((tb, ti) => {
                const cols = Array.isArray(tb?.columns) ? tb.columns : [];
                const rows = Array.isArray(tb?.rows) ? tb.rows : [];
                return (
                    <div key={ti} className="dws-card" style={{ marginTop: 12, marginBottom: 8 }}>
                        <div className="dws-card-head static" style={{ padding: '10px 14px' }}>
                            <span className="dws-card-title" style={{ fontSize: 13 }}>{tb.name}</span>
                            <span className="dws-count">{rows.length} 项</span>
                        </div>
                        <div style={{ overflowX: 'auto' }}>
                            <table className="dws-table" style={{ fontSize: 12 }}>
                                <thead>
                                    <tr>{cols.map((c) => <th key={c}>{c}</th>)}</tr>
                                </thead>
                                <tbody>
                                    {rows.length === 0 ? (
                                        <tr>
                                            <td colSpan={cols.length || 1} className="dws-empty" style={{ padding: '16px' }}>
                                                本部门本期暂无归属该附表的在办事项
                                            </td>
                                        </tr>
                                    ) : rows.map((row, ri) => (
                                        <tr key={ri}>
                                            {cols.map((c) => (
                                                <td key={c}>
                                                    {c === '工作进展' && canEdit ? (
                                                        <input className="dws-in sm"
                                                            data-testid={`sup-mr-cell-${ti}-${ri}`}
                                                            value={row[c] || ''}
                                                            placeholder="填写本期进展…"
                                                            onChange={(e) => {
                                                                const nt = [...tables];
                                                                nt[ti] = {
                                                                    ...nt[ti],
                                                                    rows: rows.map((r, i) => (i === ri ? { ...r, [c]: e.target.value } : r)),
                                                                };
                                                                setTables(nt);
                                                            }} />
                                                    ) : (row[c] || '—')}
                                                </td>
                                            ))}
                                        </tr>
                                    ))}
                                </tbody>
                            </table>
                        </div>
                    </div>
                );
            })}
            {err && <div className="dws-err">{err}</div>}
        </Drawer>
    );
}

// S22 审批收件：待审批待办按类别分组。周频类（周月会部署任务）
// 逐条审；月/季频类（年度/月度目标）收缩框——框头示该类上报率，

