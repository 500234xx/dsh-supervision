// 智慧督办 2.0 通用原子组件：有序多人选择器、附件在线预览弹窗、ECharts 交互容器、零歧义五列主表
import React, { useEffect, useMemo, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import * as echarts from 'echarts/core';
import { BarChart, LineChart, PieChart } from 'echarts/charts';
import { GridComponent, LegendComponent, TooltipComponent } from 'echarts/components';
import { CanvasRenderer } from 'echarts/renderers';
import {
    STAGE_NAMES,
    STAGE_TONES,
    STATUS_TONES,
    STEP_ROLE_NAMES,
    STEP_STATUS_NAMES,
    uName,
    uNames,
} from '../constants.js';

echarts.use([BarChart, LineChart, PieChart, GridComponent, LegendComponent, TooltipComponent, CanvasRenderer]);

export function Button({ variant = 'outline', className = '', type = 'button', children, ...rest }) {
    const cls = variant === 'primary'
        ? 'dws-btn pri'
        : variant === 'danger' ? 'dws-btn danger' : 'dws-btn';
    return (
        <button type={type} className={`${cls}${className ? ` ${className}` : ''}`} {...rest}>
            {children}
        </button>
    );
}

export function Field({ label, children }) {
    return (
        <div className="dws-fld">
            <span className="dws-lab">{label}</span>
            {children}
        </div>
    );
}

export function Pill({ tone, children, testid, style }) {
    return (
        <span className={`dws-pill ${tone || 'muted'}`}
            data-testid={testid} style={style}>{children}</span>
    );
}

export function Section({ children }) {
    return <div className="dws-sec">{children}</div>;
}

export function FailLoudBanner({ error, onRetry, busy, testid }) {
    if (!error) return null;
    return (
        <div className="dws-err" data-testid={testid || 'sup-ai-error'}>
            <span style={{ flex: 1, minWidth: 200 }}>⚠️ {error}</span>
            {onRetry && (
                <button type="button" className="dws-mini danger" disabled={busy}
                    data-testid={testid ? `${testid}-retry` : 'sup-ai-retry'}
                    onClick={onRetry}>
                    {busy ? '重试中…' : '重试'}
                </button>
            )}
        </div>
    );
}

export class SafeBoundary extends React.Component {
    constructor(props) {
        super(props);
        this.state = { error: null };
    }
    static getDerivedStateFromError(error) {
        return { error };
    }
    render() {
        if (this.state.error) {
            return (
                <div className="dws-card" style={{ padding: 20, margin: '12px 0' }}>
                    <div className="dws-err" style={{ margin: '0 0 10px' }}>
                        <span>视图渲染异常：{this.state.error?.message || '请重试'}</span>
                    </div>
                    <Button variant="outline" onClick={() => {
                        this.setState({ error: null });
                        if (this.props.onRetry) this.props.onRetry();
                    }}>重新加载</Button>
                </div>
            );
        }
        return this.props.children;
    }
}

export function Drawer({ title, kind, testid, onClose, children, foot, width }) {
    const content = (
        <>
            <div className="dws-backdrop" onClick={onClose} />
            <div className={`dws-drawer ${kind || ''}`} data-testid={testid}
                style={width ? { width } : undefined}>
                <div className="dws-drawer-head">
                    <h3 style={{ flex: 1, minWidth: 0 }}>{title}</h3>
                    <button type="button" className="dws-mini" onClick={onClose} aria-label="关闭">✕</button>
                </div>
                <div className="dws-drawer-body">
                    <SafeBoundary>{children}</SafeBoundary>
                </div>
                {foot && <div className="dws-drawer-foot">{foot}</div>}
            </div>
        </>
    );
    return typeof document !== 'undefined' && document.body
        ? createPortal(content, document.body)
        : content;
}

export function StepChain({ steps, t, testid }) {
    if (!Array.isArray(steps) || !steps.length) return null;
    return (
        <div style={{ marginTop: 6 }} data-testid={testid}>
            <span className="dws-muted" style={{ fontSize: 11.5 }}>{t ? t('approvalChain') : '审批流转链'}</span>
            <div className="dws-tl">
                {steps.map((s) => {
                    const cls = s.status === 'approved' || s.status === 'read' ? 'done'
                        : s.status === 'rejected' ? 'rej'
                            : s.status === 'active' ? 'act'
                                : s.status === 'merged' ? 'merged' : '';
                    const tone = s.status === 'approved' || s.status === 'read' ? 'ok'
                        : s.status === 'rejected' ? 'danger'
                            : s.status === 'active' ? 'info' : 'muted';
                    return (
                        <div key={s.id} className={`dws-tl-item ${cls}`}>
                            <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
                                <span>{STEP_ROLE_NAMES[s.role] || s.role}（{uName(s.approver)}）</span>
                                <Pill tone={tone}>{STEP_STATUS_NAMES[s.status] || s.status}</Pill>
                                {s.score && <Pill tone={s.score === '未完成' ? 'danger' : 'ok'}>评定：{s.score}</Pill>}
                            </div>
                            {s.comment && <div className="dws-tl-cm">「{s.comment}」</div>}
                        </div>
                    );
                })}
            </div>
        </div>
    );
}

export function CustomInput({ fd, value, onChange, deptNames, orgUsers, filter, testid }) {
    const tid = testid || `sup-f-${fd.key}`;
    if (fd.type === 'select') {
        return (
            <select className="dws-in auto" value={value || ''} data-testid={tid}
                onChange={(e) => onChange(e.target.value)}>
                <option value="">{fd.label}</option>
                {(fd.options || []).map((o) => <option key={o} value={o}>{o}</option>)}
            </select>
        );
    }
    if (fd.type === 'dept') {
        const names = Object.values(deptNames || {}).sort();
        return (
            <select className="dws-in auto" value={value || ''} data-testid={tid}
                onChange={(e) => onChange(e.target.value)}>
                <option value="">{fd.label}</option>
                {names.map((n) => <option key={n} value={n}>{n}</option>)}
            </select>
        );
    }
    if (fd.type === 'user') {
        return (
            <select className="dws-in auto" value={value || ''} data-testid={tid}
                onChange={(e) => onChange(e.target.value)}>
                <option value="">{fd.label}</option>
                {(orgUsers || []).map((u) => <option key={u} value={u}>{uName(u)}（{u}）</option>)}
            </select>
        );
    }
    const type = fd.type === 'number' ? 'number' : fd.type === 'date' ? 'date' : 'text';
    return (
        <input className={`dws-in ${filter ? 'auto' : ''}`} type={type} placeholder={fd.label} value={value || ''}
            data-testid={tid} onChange={(e) => onChange(e.target.value)} />
    );
}

export function ScopedUserSelect({
    value, onChange, users, includeOutOfScope = false, preferDeptName = '', placeholder, compact, testid,
}) {
    const filtered = (users || []).filter(
        (u) => (includeOutOfScope || u.in_scope !== false) || (value && u.username === value),
    );
    const groups = new Map();
    for (const u of filtered) {
        const g = u.dept_path || u.company_name || '本单位在册人员';
        if (!groups.has(g)) groups.set(g, []);
        groups.get(g).push(u);
    }
    const sortedEntries = [...groups.entries()].sort(([ga], [gb]) => {
        if (preferDeptName) {
            const aHit = ga.includes(preferDeptName) ? 0 : 1;
            const bHit = gb.includes(preferDeptName) ? 0 : 1;
            if (aHit !== bHit) return aHit - bHit;
        }
        return ga.localeCompare(gb, 'zh-CN');
    });
    return (
        <select className={`dws-in ${compact ? 'sm' : ''}`}
            style={{ maxWidth: '100%', textOverflow: 'ellipsis' }}
            value={value || ''} data-testid={testid}
            onChange={(e) => onChange(e.target.value)}>
            <option value="">{placeholder || '（未设）'}</option>
            {sortedEntries.map(([grp, list]) => (
                <optgroup key={grp} label={grp}>
                    {list.map((u) => {
                        const rn = u.real_name || u.username;
                        const pos = [...new Set([u.position_name, u.duty].map((x) => (x || '').trim()).filter(Boolean))].join('/');
                        const outTag = u.in_scope === false ? ' [范围外]' : '';
                        return (
                            <option key={u.username} value={u.username} title={`${rn}（${u.username}）`}>
                                {rn}{pos ? ` · ${pos}` : ''}{outTag}
                            </option>
                        );
                    })}
                </optgroup>
            ))}
        </select>
    );
}

// 有序多人串行选择器（用于牵头领导、任务下达领导：严格保留顺序，支持上下移动与删除）
export function MultiUserSelect({ values, onChange, users, includeOutOfScope = false, placeholder = '添加人员（按添加顺序串行审批）…', testid }) {
    const list = Array.isArray(values) ? values.filter(Boolean) : [];
    const [pick, setPick] = useState('');
    const add = (u) => {
        if (!u || list.includes(u)) return;
        onChange([...list, u]);
        setPick('');
    };
    const move = (idx, delta) => {
        const j = idx + delta;
        if (j < 0 || j >= list.length) return;
        const next = [...list];
        [next[idx], next[j]] = [next[j], next[idx]];
        onChange(next);
    };
    return (
        <div data-testid={testid}>
            {list.length > 0 && (
                <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginBottom: 6 }}>
                    {list.map((u, idx) => (
                        <span key={u} className="dws-pill info" style={{ gap: 4 }}>
                            <span>{idx + 1}. {uName(u)}</span>
                            {list.length > 1 && (
                                <>
                                    <button type="button" className="dws-chip-rm" title="上移" onClick={() => move(idx, -1)}>↑</button>
                                    <button type="button" className="dws-chip-rm" title="下移" onClick={() => move(idx, 1)}>↓</button>
                                </>
                            )}
                            <button type="button" className="dws-chip-rm" title="移除"
                                onClick={() => onChange(list.filter((x) => x !== u))}>×</button>
                        </span>
                    ))}
                </div>
            )}
            <div style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
                <div style={{ flex: 1, minWidth: 160 }}>
                    <ScopedUserSelect compact value={pick} onChange={(v) => { setPick(v); if (v) add(v); }}
                        users={users} includeOutOfScope={includeOutOfScope} placeholder={placeholder} />
                </div>
            </div>
        </div>
    );
}

export function AttachmentPreviewModal({ att, onClose }) {
    const [txt, setTxt] = useState(null);
    const url = att ? (att.url?.startsWith('/services/') ? att.url : `/services/supervision${att.url}`) : '';
    const ct = (att?.content_type || '').toLowerCase();
    const fn = (att?.filename || '').toLowerCase();
    const isDangerousExt = /\.(html|htm|svg|xml|xhtml|js|mjs)$/.test(fn);
    const isImg = !isDangerousExt && (ct.startsWith('image/') || /\.(png|jpg|jpeg|gif|webp)$/.test(fn));
    const isPdf = !isDangerousExt && (ct.includes('pdf') || fn.endsWith('.pdf'));
    const isTxt = !isDangerousExt && (ct === 'text/plain' || /\.(txt|md|csv|json|log)$/.test(fn));

    useEffect(() => {
        if (!att || !isTxt) { setTxt(null); return; }
        fetch(`${url}?inline=1`, { credentials: 'same-origin' })
            .then((r) => r.text())
            .then(setTxt)
            .catch(() => setTxt('无法在线读取文本预览，请点击下方下载查阅。'));
    }, [att?.id, isTxt, url]);

    if (!att) return null;
    const modalNode = (
        <div className="dws-modal-mask" onClick={onClose} data-testid="sup-att-modal">
            <div className="dws-modal" onClick={(e) => e.stopPropagation()}>
                <div className="dws-modal-hd">
                    <span>附件在线预览 · {att.filename}</span>
                    <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
                        <a href={`${url}?download=1`} download={att.filename} className="dws-mini pri" style={{ textDecoration: 'none' }}>
                            下载原件
                        </a>
                        <button type="button" className="dws-mini" onClick={onClose} aria-label="关闭">✕</button>
                    </div>
                </div>
                <div className="dws-modal-bd">
                    {isImg && (
                        <div style={{ textAlign: 'center' }}>
                            <img src={`${url}?inline=1`} alt={att.filename} style={{ maxWidth: '100%', maxHeight: '70vh', borderRadius: 6 }} />
                        </div>
                    )}
                    {isPdf && (
                        <iframe title={att.filename} src={`${url}?inline=1`} style={{ width: '100%', height: '68vh', border: 0, borderRadius: 6 }} />
                    )}
                    {isTxt && (
                        <pre style={{ whiteSpace: 'pre-wrap', fontSize: 12.5, background: '#F8FAFA', padding: 14, borderRadius: 8, border: '1px solid #E5EBE9', margin: 0 }}>
                            {txt ?? '加载中…'}
                        </pre>
                    )}
                    {!isImg && !isPdf && !isTxt && (
                        <div className="dws-empty">
                            当前文件格式（{att.filename}）支持原件安全下载查阅，请点击右上角「下载原件」。
                        </div>
                    )}
                </div>
            </div>
        </div>
    );
    return typeof document !== 'undefined' && document.body
        ? createPortal(modalNode, document.body)
        : modalNode;
}

export function AttachmentList({ items, onPreview }) {
    if (!Array.isArray(items) || !items.length) return null;
    return (
        <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginTop: 6 }}>
            {items.map((a) => {
                const href = a.url?.startsWith('/services/') ? a.url : `/services/supervision${a.url}`;
                return (
                    <span key={a.id} className="dws-pill muted" style={{ gap: 6 }}>
                        <span>📎 {a.filename}</span>
                        {onPreview && (
                            <button type="button" className="dws-chip-rm" style={{ color: 'var(--dws-brand)', opacity: 1 }}
                                onClick={() => onPreview(a)}>预览</button>
                        )}
                        <a href={href} download={a.filename} style={{ color: 'inherit', textDecoration: 'underline', fontSize: 11 }}>
                            下载
                        </a>
                    </span>
                );
            })}
        </div>
    );
}

// 可搜索点击下拉选择器（支持从词库点选或自由输入新词，替代粗糙原生 datalist）
export function ComboSelect({
    value, onChange, options = [], placeholder = '', testid, compact = false, style,
}) {
    const [open, setOpen] = useState(false);
    const wrapRef = useRef(null);

    useEffect(() => {
        if (!open) return undefined;
        const onDoc = (e) => {
            if (wrapRef.current && !wrapRef.current.contains(e.target)) {
                setOpen(false);
            }
        };
        document.addEventListener('mousedown', onDoc);
        return () => document.removeEventListener('mousedown', onDoc);
    }, [open]);

    const valStr = String(value || '');
    const kw = valStr.trim().toLowerCase();
    const filtered = useMemo(() => {
        const uniq = [...new Set((options || []).filter(Boolean))];
        if (!kw) return uniq;
        const hits = uniq.filter((o) => String(o).toLowerCase().includes(kw));
        return hits.length ? hits : uniq;
    }, [options, kw]);

    return (
        <div className="dws-combo" ref={wrapRef} style={style}>
            <input
                className={`dws-in ${compact ? 'sm' : ''}`}
                style={{ paddingRight: 22 }}
                data-testid={testid}
                placeholder={placeholder}
                value={valStr}
                onFocus={() => setOpen(true)}
                onClick={() => setOpen(true)}
                onKeyDown={(e) => {
                    if (e.key === 'Escape' || e.key === 'Enter') setOpen(false);
                }}
                onChange={(e) => {
                    onChange(e.target.value);
                    setOpen(true);
                }} />
            <span className="dws-combo-caret">▾</span>
            {open && filtered.length > 0 && (
                <div className="dws-combo-menu">
                    {filtered.map((opt) => (
                        <button
                            key={opt}
                            type="button"
                            className={`dws-combo-item ${opt === valStr ? 'on' : ''}`}
                            onMouseDown={(e) => {
                                e.preventDefault();
                                onChange(opt);
                                setOpen(false);
                            }}>
                            <span>{opt}</span>
                            {opt === valStr && <span>✓</span>}
                        </button>
                    ))}
                </div>
            )}
        </div>
    );
}

// 现代拖拽上传组件（支持拖拽落入或点击浏览，保留内部 input[type=file] testid 兼容自动化测试）
export function FileDropField({
    accept, multiple = false, disabled = false, label = '拖拽文件至此处，或点击选择上传',
    hint = '', testid, compact = false, onFiles,
}) {
    const [drag, setDrag] = useState(false);

    const emitFiles = (fileList) => {
        const arr = Array.from(fileList || []);
        if (arr.length && onFiles) onFiles(arr);
    };

    return (
        <label
            className={`dws-dropzone ${compact ? 'sm' : ''} ${drag ? 'drag' : ''}`}
            style={disabled ? { opacity: 0.55, pointerEvents: 'none' } : undefined}
            onDragOver={(e) => { e.preventDefault(); if (!disabled) setDrag(true); }}
            onDragLeave={() => setDrag(false)}
            onDrop={(e) => {
                e.preventDefault();
                setDrag(false);
                if (!disabled) emitFiles(e.dataTransfer?.files);
            }}>
            <div className="dws-dropzone-main">
                <span className="dws-dropzone-icon">⬆</span>
                <div style={{ minWidth: 0 }}>
                    <div style={{ fontWeight: 600, fontSize: compact ? 12 : 12.5, color: '#14201E' }}>{label}</div>
                    {hint && <div className="dws-muted" style={{ fontSize: 11.5 }}>{hint}</div>}
                </div>
            </div>
            <span className="dws-mini" style={{ pointerEvents: 'none' }}>浏览文件</span>
            <input
                type="file"
                accept={accept}
                multiple={multiple}
                disabled={disabled}
                data-testid={testid}
                style={{ display: 'none' }}
                onChange={(e) => {
                    emitFiles(e.target.files);
                    e.target.value = '';
                }} />
        </label>
    );
}

// 零歧义五列任务主表：第1列采用「微眉标 [编号 · 类别 · 分类] + 醒目标题 + 进展摘要」，第5列配 4px 迷你进度条
export function CleanTaskTable({ tasks, deptNames, cats, today, onPickTask, emptyText, showCat = true }) {
    const catMap = useMemo(
        () => Object.fromEntries((cats || []).map((c) => [c.id, c])),
        [cats],
    );
    const list = Array.isArray(tasks) ? tasks : [];
    return (
        <div style={{ overflowX: 'auto' }}>
            <table className="dws-table">
                <thead>
                    <tr>
                        <th>督办事项（唯一编号 · 类别 · 分类）</th>
                        <th style={{ width: 185 }}>主办 / 配合部门</th>
                        <th style={{ width: 125 }}>牵头 / 下达领导</th>
                        <th style={{ width: 135 }}>主办完成时限</th>
                        <th style={{ width: 165 }}>整单状态与双轨进度</th>
                    </tr>
                </thead>
                <tbody>
                    {list.length === 0 && (
                        <tr>
                            <td colSpan={5} className="dws-empty">{emptyText || '当前筛选条件下暂无督办事项'}</td>
                        </tr>
                    )}
                    {list.map((tk) => {
                        const rIds = tk.dept_ids?.length ? tk.dept_ids : (tk.dept_id ? [tk.dept_id] : []);
                        const rNames = rIds.map((id) => deptNames?.[id] || `#${id}`);
                        const mainDept = rNames[0] || '—';
                        const extraResp = rNames.length > 1 ? ` 等${rNames.length}个主办` : '';
                        const assistNames = (tk.assist_ids || []).map((id) => deptNames?.[id] || `#${id}`);
                        const catObj = catMap[tk.category_id];
                        const catName = catObj?.name || tk.category_name || '';
                        const catFields = catObj?.config?.fields || catObj?.fields || {};
                        const showPct = catFields.progress_pct !== false;
                        const allowLead = catFields.lead_leader !== false;
                        const allowIssue = catFields.issue_leader !== false;
                        const respOverdue = Array.isArray(tk.overdue_resp_depts) && tk.overdue_resp_depts.length > 0;
                        const coopLag = Array.isArray(tk.lagging_coop_depts) && tk.lagging_coop_depts.length > 0;
                        const clsTags = [tk.l1_cat, tk.l2_cat, tk.l3_cat].filter(Boolean);
                        const respPct = Math.max(0, Math.min(100, Number(tk.resp_progress_pct ?? (tk.stage === 'archived' ? 100 : 0)) || 0));
                        const heldNames = tk.held_by
                            ? tk.held_by.split('、').filter(Boolean).map(uName).join('、')
                            : '';
                        const stageDisplay = tk.stage === 'pending_accept'
                            ? (tk.held_label || '待承接')
                            : tk.stage === 'archived' ? '已归档' : (tk.status || '推进中');
                        return (
                            <tr key={tk.id} className="dws-row" data-testid={`sup-task-${tk.id}`}
                                onClick={() => onPickTask && onPickTask(tk)}>
                                <td>
                                    <div className="dws-task-eyebrow">
                                        <span className="dws-code" data-testid={`sup-code-${tk.id}`}>{tk.code}</span>
                                        {showCat && catName && (
                                            <>
                                                <span style={{ opacity: 0.45 }}>·</span>
                                                <Pill tone="muted">{catName}</Pill>
                                            </>
                                        )}
                                        {clsTags.length > 0 && (
                                            <>
                                                <span style={{ opacity: 0.45 }}>·</span>
                                                <span style={{ color: '#006B5B', fontWeight: 600 }}>
                                                    {clsTags.join(' / ')}
                                                </span>
                                            </>
                                        )}
                                        {tk.included === false && (
                                            <span data-testid={`sup-notinc-${tk.id}`}>
                                                <Pill tone="warn">未纳入督办</Pill>
                                            </span>
                                        )}
                                    </div>
                                    <div className="dws-task-main">{tk.title}</div>
                                    {tk.progress && (
                                        <div className="dws-task-sub">
                                            <span className="dws-task-prog" title={tk.progress}>进展：{tk.progress}</span>
                                        </div>
                                    )}
                                </td>
                                <td>
                                    <div style={{ fontWeight: 600, color: '#14201E' }}>
                                        <span style={{ color: '#006B5B' }}>[主办]</span> {mainDept}{extraResp}
                                    </div>
                                    {assistNames.length > 0 && (
                                        <div className="dws-muted" style={{ fontSize: 11.5, marginTop: 2 }} title={assistNames.join('、')}>
                                            [配合] {assistNames.slice(0, 2).join('、')}{assistNames.length > 2 ? ` 等${assistNames.length}个` : ''}
                                        </div>
                                    )}
                                </td>
                                <td style={{ fontSize: 12 }}>
                                    <div>
                                        {allowLead
                                            ? (tk.lead_leaders?.length ? uNames(tk.lead_leaders) : (tk.lead_leader ? uName(tk.lead_leader) : '—'))
                                            : '—'}
                                    </div>
                                    {allowIssue && tk.issue_leaders?.length > 0 && (
                                        <div className="dws-muted" style={{ fontSize: 11 }}>
                                            下达：{uNames(tk.issue_leaders)}
                                        </div>
                                    )}
                                </td>
                                <td style={{ whiteSpace: 'nowrap' }}>
                                    <span className={respOverdue ? 'dws-late' : ''}>{tk.deadline || '待定'}</span>
                                    {respOverdue && (
                                        <div style={{ marginTop: 3 }}>
                                            <Pill tone="danger" testid={`sup-overdue-resp-${tk.id}`}>
                                                超期（{tk.overdue_resp_depts.join('、')}）
                                            </Pill>
                                        </div>
                                    )}
                                </td>
                                <td style={{ minWidth: 180 }}>
                                    <div style={{ display: 'flex', alignItems: 'center', gap: 5, flexWrap: 'wrap' }}>
                                        <Pill tone={STAGE_TONES[tk.stage] || STATUS_TONES[tk.status] || 'info'}>
                                            {stageDisplay}
                                        </Pill>
                                        {coopLag && (
                                            <Pill tone="warn" testid={`sup-lag-coop-${tk.id}`}>
                                                配合滞后：{tk.lagging_coop_depts.join('、')}
                                            </Pill>
                                        )}
                                    </div>
                                    {heldNames && tk.stage !== 'archived' && (
                                        <div style={{ fontSize: 11.5, color: '#334B46', marginTop: 4, lineHeight: 1.35 }}
                                            data-testid={`sup-held-${tk.id}`}>
                                            当前：<b>{heldNames}</b>{tk.held_label ? ` · ${tk.held_label}` : ''}
                                        </div>
                                    )}
                                    {showPct && tk.stage !== 'pending_accept' && (
                                        <div style={{ marginTop: 4 }}>
                                            <div className="dws-muted" style={{ fontSize: 11, fontVariantNumeric: 'tabular-nums' }}>
                                                主办 {respPct}%
                                                {tk.coop_progress_pct != null ? ` · 配合 ${Math.round(Number(tk.coop_progress_pct) || 0)}%` : ''}
                                            </div>
                                            <div className="dws-mini-pbar">
                                                <div
                                                    className={`dws-mini-pbar-fill ${respOverdue ? 'bad' : tk.stage === 'archived' ? 'ok' : ''}`}
                                                    style={{ width: `${respPct}%` }} />
                                            </div>
                                        </div>
                                    )}
                                </td>
                            </tr>
                        );
                    })}
                </tbody>
            </table>
        </div>
    );
}

export function applyFilters(tasks, statF, stats, fDept, fStatus) {
    const bounds = stats?.bounds || {};
    const today = bounds.today || '';
    const ids = stats?.ids || {};
    return (tasks || []).filter((tk) => {
        if (statF && tk.included === false) return false;
        if (statF === 'active' && tk.stage === 'archived') return false;
        if (statF === 'due' && !(tk.deadline && tk.deadline >= today
                && tk.deadline <= (bounds.month_end || '')
                && tk.stage !== 'archived')) return false;
        if (statF === 'overdue' && !(
            (Array.isArray(tk.overdue_resp_depts) && tk.overdue_resp_depts.length > 0)
            || (tk.deadline && tk.deadline < today && tk.stage !== 'archived')
        )) return false;
        if (statF === 'duer' && !(ids.due || []).includes(tk.id)) return false;
        if (statF === 'todo' && !(ids.todo || []).includes(tk.id)) return false;
        if (statF === 'read' && !(ids.read || []).includes(tk.id)) return false;
        if (fDept) {
            const allDepts = [...(tk.dept_ids || []), ...(tk.assist_ids || []), tk.dept_id]
                .filter(Boolean).map(String);
            if (!allDepts.includes(String(fDept))) return false;
        }
        if (fStatus && tk.stage !== fStatus) return false;
        return true;
    });
}

export function EChart({ option, height, onChartClick }) {
    const ref = useRef(null);
    const instRef = useRef(null);
    const clickRef = useRef(onChartClick);
    clickRef.current = onChartClick;

    useEffect(() => {
        if (!ref.current) return undefined;
        const ch = echarts.init(ref.current);
        instRef.current = ch;
        ch.on('click', (params) => {
            if (clickRef.current) clickRef.current(params);
        });
        const onR = () => ch.resize();
        window.addEventListener('resize', onR);
        const ro = typeof ResizeObserver !== 'undefined'
            ? new ResizeObserver(() => {
                if (instRef.current) instRef.current.resize();
            })
            : null;
        if (ro) ro.observe(ref.current);
        return () => {
            window.removeEventListener('resize', onR);
            if (ro) ro.disconnect();
            ch.dispose();
            instRef.current = null;
        };
    }, []);

    useEffect(() => {
        if (instRef.current && option) {
            instRef.current.setOption(option, { notMerge: true, lazyUpdate: false });
            instRef.current.resize();
        }
    }, [JSON.stringify(option), height]);

    return <div ref={ref} style={{ width: '100%', height }} />;
}
