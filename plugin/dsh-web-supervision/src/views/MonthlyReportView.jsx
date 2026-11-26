// 智慧督办 2.0 周月报视图：免抢锁直编、主办/配合双表锚定唯一任务编号、Fail-Loud 三级分类 AI 汇编与公文 Word 导出
import React, { useEffect, useState } from 'react';
import { api } from '../api.js';
import { API, uName } from '../constants.js';
import { Button, Drawer, FailLoudBanner, Field, Pill } from '../components/primitives.jsx';

const MR_STATUS = {
    draft: '未开始',
    editing: '编写中',
    submitted: '已提交',
    rejected: '已退回',
};
const MR_TONES = {
    draft: 'muted',
    editing: 'info',
    submitted: 'ok',
    rejected: 'danger',
};

const CORE_LOCKED_COLS = ['任务编号', '任务内容', '工作进展'];
const OPTIONAL_COLS = ['分类', '主办部门', '责任部门', '完成时限', '完成状态', '类别', 'Ⅰ级分类', 'Ⅱ级分类'];

function normalizeTemplateCols(rawCols, kind = 'resp') {
    const arr = (Array.isArray(rawCols)
        ? rawCols
        : String(rawCols || '').split(/[,，]/).map((x) => x.trim()).filter(Boolean)
    ).map((c) => (c === '一二级分类' ? '分类' : c));
    const base = arr.length
        ? arr
        : (kind === 'coop'
            ? ['任务编号', '主办部门', '任务内容', '完成时限', '工作进展', '完成状态']
            : ['任务编号', '分类', '任务内容', '完成时限', '工作进展', '完成状态']);
    const merged = [...base];
    for (const req of CORE_LOCKED_COLS) {
        if (!merged.includes(req)) merged.push(req);
    }
    return merged.slice(0, 6);
}

export function MReportPanel({ me, t, cats, onOpen }) {
    const [items, setItems] = useState(null);
    const [tpls, setTpls] = useState([]);
    const [tplId, setTplId] = useState('');
    const [tplOpen, setTplOpen] = useState(false);
    const [issueBusy, setIssueBusy] = useState(false);
    const [urgeMsg, setUrgeMsg] = useState(null);
    const [panelErr, setPanelErr] = useState(null);
    const [kw, setKw] = useState('');
    const [statusF, setStatusF] = useState('');
    const [month, setMonth] = useState(() => {
        const d = new Date();
        return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`;
    });

    const canTplAdmin = Boolean(me?.inspector || me?.sup_admin || me?.platform_admin);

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
        setIssueBusy(true); setPanelErr(null); setUrgeMsg(null);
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

    const urgeAll = () => {
        setPanelErr(null); setUrgeMsg(null);
        api('/mreport/urge-all', {
            method: 'POST',
            body: JSON.stringify({ month }),
        })
            .then((b) => {
                setUrgeMsg(`已向 ${b.urged_count ?? b.urged ?? 0} 个未提交部门发送催办待办提醒`);
                load();
            })
            .catch((e) => setPanelErr(e.message));
    };

    return (
        <div className="dws-card" data-testid="sup-mreports">
            <div className="dws-card-head static">
                <span className="dws-card-title">部门月度督办工作汇报（免锁直编 · 主协办分表）</span>
                {safeItems.length > 0 && (
                    <span style={{ display: 'inline-flex', alignItems: 'center', gap: 8, marginLeft: 4 }}>
                        <span className="dws-rate">已提交 {mrSubmitted}/{safeItems.length}（{mrPct}%）</span>
                        {mrEditing > 0 && <span className="dws-count">编写中 {mrEditing}</span>}
                        <span className="dws-pbar" style={{ width: 92 }}>
                            <span className="dws-pbar-fill" style={{ width: `${mrPct}%` }} />
                        </span>
                    </span>
                )}
                <span style={{ flex: 1 }} />
                {canTplAdmin && (
                    <span style={{ display: 'flex', gap: 6, flexWrap: 'wrap', alignItems: 'center' }}>
                        {me?.inspector && (
                            <>
                                <input type="month" className="dws-in auto" style={{ width: 146 }}
                                    data-testid="sup-mr-month" value={month}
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
                                    onClick={issueMonth}>
                                    {issueBusy ? '发起中…' : t('mrIssue')}
                                </Button>
                                {safeItems.some((m) => m.month === month && m.status !== 'submitted') && (
                                    <Button variant="outline" data-testid="sup-mr-urge-all" onClick={urgeAll}>
                                        一键催办未交部门
                                    </Button>
                                )}
                            </>
                        )}
                        <Button variant="outline" data-testid="sup-mr-tpl-admin"
                            onClick={() => setTplOpen(true)}>
                            {t('mrTplAdmin')}
                        </Button>
                    </span>
                )}
            </div>

            {urgeMsg && <div className="dws-info" style={{ margin: '10px 18px 0' }}>{urgeMsg}</div>}
            {panelErr && <div className="dws-err" style={{ margin: '10px 18px 0' }}>{panelErr}</div>}

            {safeItems.length > 0 && (
                <div className="dws-toolbar" style={{ padding: '10px 16px 2px', margin: 0 }} data-testid="sup-mr-filters">
                    <input className="dws-in sm auto" style={{ width: 210 }}
                        data-testid="sup-mr-kw"
                        placeholder="搜索部门名称 / 月报期次…"
                        value={kw}
                        onChange={(e) => setKw(e.target.value)} />
                    <select className="dws-in sm auto" data-testid="sup-mr-status-filter" value={statusF}
                        onChange={(e) => setStatusF(e.target.value)}>
                        <option value="">全部汇报状态</option>
                        <option value="pending">待提交（未开始 / 编写中 / 已退回）</option>
                        <option value="submitted">已提交归档</option>
                    </select>
                    {(kw || statusF) && (
                        <button type="button" className="dws-mini" onClick={() => { setKw(''); setStatusF(''); }}>
                            清空筛选
                        </button>
                    )}
                </div>
            )}

            {safeItems.length === 0 ? (
                <div className="dws-empty">
                    暂无已发起的月报期次{me?.inspector ? '，可选择月份点击上方「发起本期月报」按部门一键建档' : ''}
                </div>
            ) : (
                <table className="dws-table">
                    <thead>
                        <tr>
                            <th style={{ width: 105 }}>期次</th>
                            <th>承办部门 / 中心</th>
                            <th style={{ width: 175 }}>主办 / 配合台账统计</th>
                            <th style={{ width: 115 }}>汇报状态</th>
                            <th style={{ width: 150 }}>提交人</th>
                            <th style={{ width: 175, textAlign: 'right' }}>操作</th>
                        </tr>
                    </thead>
                    <tbody>
                        {safeItems
                            .filter((m) => {
                                if (statusF === 'submitted' && m.status !== 'submitted') return false;
                                if (statusF === 'pending' && m.status === 'submitted') return false;
                                const q = kw.trim().toLowerCase();
                                if (q && !`${m.month || ''} ${m.dept_name || ''}`.toLowerCase().includes(q)) return false;
                                return true;
                            })
                            .map((m) => (
                            <tr key={m.id} data-testid={`sup-mr-${m.id}`} className="dws-row"
                                onClick={(e) => {
                                    if (e.target.tagName === 'BUTTON') return;
                                    onOpen(m.id);
                                }}>
                                <td><span className="dws-code">{m.month}</span></td>
                                <td style={{ fontWeight: 600, color: '#14201E' }}>{m.dept_name}</td>
                                <td>
                                    <span className="dws-count">
                                        主办 {Number(m.resp_count ?? m.task_count ?? 0)} · 配合 {Number(m.coop_count ?? 0)}
                                    </span>
                                </td>
                                <td>
                                    <Pill tone={MR_TONES[m.status] || 'muted'}>
                                        {MR_STATUS[m.status] || m.status}
                                    </Pill>
                                </td>
                                <td className="dws-muted" style={{ fontSize: 12 }}>
                                    {m.status === 'submitted' && m.submitted_by
                                        ? `${uName(m.submitted_by)} 已提交`
                                        : m.status === 'editing' ? '编写中' : '待编写'}
                                </td>
                                <td style={{ textAlign: 'right' }}>
                                    <span style={{ display: 'inline-flex', gap: 6, justifyContent: 'flex-end' }}>
                                        {me?.inspector && m.status !== 'submitted' && (
                                            <button type="button" className="dws-mini"
                                                data-testid={`sup-mr-urge-${m.id}`}
                                                onClick={() => {
                                                    setPanelErr(null);
                                                    api(`/mreports/${m.id}/urge`, { method: 'POST' })
                                                        .then(() => { setUrgeMsg(`已向「${m.dept_name}」发送月报催办提醒`); load(); })
                                                        .catch((e2) => setPanelErr(e2.message || '催办失败'));
                                                }}>
                                                {t('mrUrge')}
                                            </button>
                                        )}
                                        <button type="button" className="dws-mini pri"
                                            data-testid={`sup-mr-open-${m.id}`}
                                            onClick={() => onOpen(m.id)}>
                                            {m.status === 'submitted' ? '查阅公文' : '编写汇报'}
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
        tbls: (tp.config?.tables || []).map((tb) => {
            const kd = tb.role_kind || tb.kind || 'resp';
            return {
                name: tb.name || '',
                kind: kd,
                colList: normalizeTemplateCols(tb.columns, kd),
                cats: tb.categories || [],
            };
        }),
    } : {
        name: '',
        secs: '上月工作开展情况\n本月工作计划\n工作提醒\n存在问题及建议',
        tbls: [
            {
                name: '一、本部门主办重点工作开展情况表',
                kind: 'resp',
                colList: ['任务编号', '一二级分类', '任务内容', '完成时限', '工作进展', '完成状态'],
                cats: [],
            },
            {
                name: '二、本部门配合协同工作开展情况表',
                kind: 'coop',
                colList: ['任务编号', '主办部门', '任务内容', '完成时限', '工作进展', '完成状态'],
                cats: [],
            },
        ],
    });

    const toCfg = () => ({
        sections: edit.secs.split('\n').map((x) => x.trim()).filter(Boolean),
        tables: edit.tbls.map((tb) => ({
            name: tb.name.trim(),
            role_kind: tb.kind || 'resp',
            kind: tb.kind || 'resp',
            columns: normalizeTemplateCols(tb.colList, tb.kind || 'resp'),
            ...(tb.cats.length ? { categories: tb.cats } : {}),
        })),
    });

    const save = () => api(
        edit.id ? `/mreport/templates/${edit.id}` : '/mreport/templates',
        {
            method: edit.id ? 'PUT' : 'POST',
            body: JSON.stringify({ name: edit.name, config: toCfg() }),
        },
    ).then(() => { setEdit(null); load(); }).catch((e) => setErr(e.message));

    const del = (tp) => {
        if (!window.confirm(`确认删除或停用月报模板「${tp.name}」？`)) return;
        api(`/mreport/templates/${tp.id}`, { method: 'DELETE' })
            .then(load).catch((e) => setErr(e.message));
    };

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
                <Button variant="primary" data-testid="sup-mr-tpl-new" onClick={() => startEdit(null)}>
                    {t('mrTplNew')}
                </Button>
            )}
            {(items || []).map((tp) => (
                <div key={tp.id} data-testid={`sup-mr-tpl-${tp.id}`} className="dws-todo">
                    <span>{tp.name}</span>
                    {!tp.enabled && <Pill tone="muted">{t('mrTplDisabled')}</Pill>}
                    <span style={{ flex: 1 }} />
                    <button type="button" className="dws-mini" onClick={() => startEdit(tp)}>{t('edit')}</button>
                    <button type="button" className="dws-mini" onClick={() => toggle(tp)}>
                        {tp.enabled ? t('mrTplDisable') : t('mrTplEnable')}
                    </button>
                    <button type="button" className="dws-mini danger" onClick={() => del(tp)}>{t('mrTplDel')}</button>
                </div>
            ))}
            {edit && (
                <div data-testid="sup-mr-tpl-form" style={{ marginTop: 10 }}>
                    <Field label={t('mrTplName')}>
                        <input className="dws-in" data-testid="sup-mr-tpl-name" value={edit.name}
                            onChange={(e) => setEdit({ ...edit, name: e.target.value })} />
                    </Field>
                    <Field label={t('mrTplSecs')}>
                        <textarea className="dws-in" style={{ minHeight: 88 }} data-testid="sup-mr-tpl-secs"
                            value={edit.secs}
                            onChange={(e) => setEdit({ ...edit, secs: e.target.value })} />
                    </Field>
                    {edit.tbls.map((tb, i) => (
                        <div key={i} className="dws-subcard">
                            <div style={{ display: 'grid', gridTemplateColumns: '1.5fr 1fr', gap: 8 }}>
                                <Field label={t('mrTplTable')}>
                                    <input className="dws-in sm" value={tb.name}
                                        onChange={(e) => setTbl(i, { name: e.target.value })} />
                                </Field>
                                <Field label="归集支线口径">
                                    <select className="dws-in sm" value={tb.kind}
                                        onChange={(e) => setTbl(i, { kind: e.target.value })}>
                                        <option value="resp">主办任务表</option>
                                        <option value="coop">配合任务表</option>
                                        <option value="all">主协办合并</option>
                                    </select>
                                </Field>
                            </div>
                            <Field label="附表列勾选（核心索引与进展列锁定必选，公文版式最多选 6 列）">
                                <div>
                                    {CORE_LOCKED_COLS.map((col) => (
                                        <span key={col} className="dws-chip on" style={{ cursor: 'default', opacity: 0.9 }}
                                            title="核心锚点与直编列已锁定，防止拼写错误导致失联">
                                            🔒 {col}
                                        </span>
                                    ))}
                                    {OPTIONAL_COLS.map((col) => {
                                        const curCols = tb.colList || [];
                                        const checked = curCols.includes(col);
                                        return (
                                            <label key={col} className={`dws-chip ${checked ? 'on' : ''}`}>
                                                <input
                                                    type="checkbox"
                                                    checked={checked}
                                                    onChange={(e) => {
                                                        if (e.target.checked) {
                                                            if (curCols.length >= 6) {
                                                                setErr('公文导出每张附表最多支持 6 列，请先取消其他可选列');
                                                                return;
                                                            }
                                                            setErr(null);
                                                            setTbl(i, { colList: [...curCols, col] });
                                                        } else {
                                                            setTbl(i, { colList: curCols.filter((x) => x !== col) });
                                                        }
                                                    }} />
                                                {col}
                                            </label>
                                        );
                                    })}
                                </div>
                            </Field>
                            {(cats || []).length > 0 && (
                                <Field label={t('mrTplCats')}>
                                    <div>
                                        {(cats || []).map((c) => (
                                            <label key={c.id} className={`dws-chip ${tb.cats.includes(c.id) ? 'on' : ''}`}>
                                                <input type="checkbox" checked={tb.cats.includes(c.id)}
                                                    onChange={(e) => setTbl(i, {
                                                        cats: e.target.checked
                                                            ? [...tb.cats, c.id]
                                                            : tb.cats.filter((x) => x !== c.id),
                                                    })} />
                                                {c.name}
                                            </label>
                                        ))}
                                    </div>
                                </Field>
                            )}
                            <button type="button" className="dws-mini"
                                onClick={() => setEdit({ ...edit, tbls: edit.tbls.filter((_, j) => j !== i) })}>
                                {t('mrTplRmTable')}
                            </button>
                        </div>
                    ))}
                    <Button variant="outline" style={{ marginTop: 6 }}
                        onClick={() => setEdit({
                            ...edit,
                            tbls: [...edit.tbls, {
                                name: '工作开展情况附表',
                                kind: 'resp',
                                colList: ['任务编号', '一二级分类', '任务内容', '完成时限', '工作进展', '完成状态'],
                                cats: [],
                            }],
                        })}>
                        {t('mrTplAddTable')}
                    </Button>
                    <div style={{ marginTop: 10, display: 'flex', gap: 8 }}>
                        <Button variant="primary" data-testid="sup-mr-tpl-save" onClick={save}>{t('save')}</Button>
                        <Button variant="outline" onClick={() => setEdit(null)}>{t('cancel')}</Button>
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
    const [aiErr, setAiErr] = useState(null);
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
        || (me?.supervisor_dept_ids || []).includes(d.dept_id)
        || (me?.member_dept_ids || []).includes(d.dept_id),
    );
    const canEdit = mine && d.status !== 'submitted';
    const exportHref = `${API}/mreports/${rid}/export`;

    // 自动刷盘保存辅助：在点击「确认提交」「导出 Word」「AI 自动汇编」前先落库当前页面未存修改，彻底杜绝丢字
    const flushDraftIfEditable = async () => {
        if (!canEdit) return;
        await api(`/mreports/${rid}`, {
            method: 'PUT',
            body: JSON.stringify({ sections, tables }),
        });
    };

    const save = async () => {
        setSaving(true); setErr(null); setSavedMsg(false);
        try {
            await flushDraftIfEditable();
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

    const submit = async (action) => {
        setSaving(true); setErr(null);
        try {
            if (action === 'submit') {
                await flushDraftIfEditable();
            }
            await api(`/mreports/${rid}/submit`, {
                method: 'POST',
                body: JSON.stringify({ action }),
            });
            load();
            if (onSaved) onSaved();
        } catch (e) {
            setErr(e.message);
        } finally {
            setSaving(false);
        }
    };

    const handleExportClick = async (e) => {
        if (!canEdit) return;
        e.preventDefault();
        setSaving(true); setErr(null);
        try {
            await flushDraftIfEditable();
            window.location.assign(exportHref);
        } catch (e2) {
            setErr(e2.message || '保存后导出失败');
        } finally {
            setSaving(false);
        }
    };

    // Fail-Loud 三级分类 + 主协办分述 AI 月报起草（先刷盘保存附表人工进展微调再送大模型汇编）
    const draftByAgent = async () => {
        setDrafting(true); setAiErr(null); setErr(null);
        try {
            await flushDraftIfEditable();
            const b = await api(`/mreports/${rid}/ai-draft`, { method: 'POST', body: '{}' });
            if (b && b.sections) setSections(b.sections);
            await api(`/mreports/${rid}`).then((r) => {
                setD(r);
                if (r?.sections) setSections(r.sections);
                if (Array.isArray(r?.tables)) setTables(r.tables);
            }).catch(() => {});
            if (onSaved) onSaved();
        } catch (e) {
            setAiErr(e.message || 'AI 自动汇编月报失败，请检查模型服务后点击重试');
        } finally {
            setDrafting(false);
        }
    };

    const secKeys = (d.section_order && d.section_order.length) ? d.section_order : Object.keys(sections);

    return (
        <Drawer testid="sup-mr-drawer" kind="wide" width={900}
            title={<span style={{ display: 'inline-flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                <span>{d.month} · {d.dept_name}</span>
                <Pill tone={MR_TONES[d.status] || 'muted'}>{MR_STATUS[d.status] || d.status}</Pill>
                <span className="dws-muted" style={{ fontSize: 12 }}>免抢锁直编</span>
            </span>}
            onClose={onClose}
            foot={<>
                {canEdit && (
                    <Button variant="outline" disabled={saving || drafting} data-testid="sup-mr-save"
                        onClick={save}>
                        {saving ? '保存中…' : '保存草稿'}
                    </Button>
                )}
                {d.status !== 'submitted' && (me?.inspector
                    || (me?.dept_head_of || []).includes(d.dept_id)
                    || (me?.dept_admin_of || []).includes(d.dept_id)) && (
                    <Button variant="primary" data-testid="sup-mr-submit"
                        onClick={() => submit('submit')}>
                        {t('mrSubmit')}
                    </Button>
                )}
                {me?.inspector && d.status === 'submitted' && (
                    <Button variant="outline" data-testid="sup-mr-reject"
                        onClick={() => submit('reject')}>
                        {t('mrReject')}
                    </Button>
                )}
                {savedMsg && <span style={{ color: '#006B5B', fontSize: 12.5, fontWeight: 600 }}>✓ 已保存</span>}
                <span style={{ flex: 1 }} />
                <a data-testid="sup-mr-export" href={exportHref}
                    onClick={handleExportClick}
                    className="dws-mini pri" style={{ textDecoration: 'none' }}>
                    ⬇ {t('exportWord')} (.docx)
                </a>
            </>}>
            {canEdit && (
                <div className="dws-notice-bar" style={{ justifyContent: 'space-between' }}>
                    <span className="dws-muted">
                        支持直接编辑四段正文与主办/配合双附表，或调用大模型按「一、二、三级分类 + 主协办口径」自动汇编公文初稿。
                    </span>
                    <Button variant="primary" disabled={drafting || saving} data-testid="sup-mr-agent"
                        onClick={draftByAgent}>
                        {drafting ? '正在汇编初稿…' : '✦ AI 按分类自动汇编正文'}
                    </Button>
                </div>
            )}

            <FailLoudBanner error={aiErr} onRetry={draftByAgent} busy={drafting} testid="sup-mr-ai-err" />
            {err && <div className="dws-err">{err}</div>}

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
                                锁定统计概览（不可篡改）：{d.stats}
                            </div>
                        )}
                        <textarea className="dws-in" style={{ minHeight: 78 }}
                            data-testid={`sup-mr-sec-${sec}`}
                            value={body}
                            readOnly={!canEdit}
                            placeholder={canEdit ? `请编写「${sec}」，或点击上方「AI 按分类自动汇编正文」…` : '暂无内容'}
                            onChange={(e) => setSections({ ...sections, [sec]: e.target.value })} />
                    </div>
                );
            })}

            {(tables || []).map((tb, ti) => {
                const cols = Array.isArray(tb?.columns) ? tb.columns : [];
                const rows = Array.isArray(tb?.rows) ? tb.rows : [];
                const rKind = tb?.role_kind || tb?.kind || 'resp';
                return (
                    <div key={ti} className="dws-card" style={{ marginTop: 12, marginBottom: 8 }}
                        data-testid={`sup-mr-table-${rKind}`}>
                        <div className="dws-card-head static" style={{ padding: '10px 14px' }}>
                            <Pill tone={rKind === 'coop' ? 'muted' : 'info'}>
                                {rKind === 'coop' ? '配合协同' : '主办履约'}
                            </Pill>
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
                                                本部门本期暂无{rKind === 'coop' ? '配合协同' : '主办'}事项
                                            </td>
                                        </tr>
                                    ) : rows.map((row, ri) => (
                                        <tr key={row['任务编号'] || ri}>
                                            {cols.map((c) => (
                                                <td key={c}>
                                                    {c === '任务编号' ? (
                                                        <span className="dws-code">{row[c]}</span>
                                                    ) : c === '工作进展' && canEdit ? (
                                                        <input className="dws-in sm"
                                                            data-testid={`sup-mr-cell-${ti}-${ri}`}
                                                            value={row[c] || ''}
                                                            placeholder="填写本期工作进展…"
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
        </Drawer>
    );
}
