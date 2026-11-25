// 督办场景通用原子组件、五列清爽任务表、图表容器与通用筛选器
import React, { useEffect, useMemo, useRef } from 'react';
import { createPortal } from 'react-dom';
import {
    createColumnHelper,
    flexRender,
    getCoreRowModel,
    useReactTable,
} from '@tanstack/react-table';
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
} from '../constants.js';

echarts.use([BarChart, LineChart, PieChart, GridComponent, LegendComponent, TooltipComponent, CanvasRenderer]);

export function Button({ variant = 'outline', className = '', type = 'button', children, ...rest }) {
    const cls = variant === 'primary' ? 'dws-btn pri' : 'dws-btn';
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
                        视图加载遇到异常：{this.state.error?.message || '数据刷新中'}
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
    return (
        <>
            <div className="dws-backdrop" onClick={onClose} />
            <div className={`dws-drawer ${kind || ''}`} data-testid={testid}
                style={width ? { width } : undefined}>
                <div className="dws-drawer-head">
                    <h3 style={{ flex: 1, minWidth: 0 }}>{title}</h3>
                    <button className="dws-mini" onClick={onClose} aria-label="close">✕</button>
                </div>
                <div className="dws-drawer-body">
                    <SafeBoundary>{children}</SafeBoundary>
                </div>
                {foot && <div className="dws-drawer-foot">{foot}</div>}
            </div>
        </>
    );
}

export function StepChain({ steps, t, testid }) {
    if (!steps.length) return null;
    return (
        <div style={{ marginTop: 6 }} data-testid={testid}>
            <span className="dws-muted" style={{ fontSize: 12 }}>{t('approvalChain')}</span>
            <div className="dws-tl">
                {steps.map((s) => (
                    <div key={s.id} className={`dws-tl-item ${
                        s.status === 'approved' || s.status === 'read' ? 'done'
                            : s.status === 'rejected' ? 'rej'
                                : s.status === 'active' ? 'act' : ''}`}>
                        <div>
                            {STEP_ROLE_NAMES[s.role] || s.role}（{uName(s.approver)}）：
                            <Pill tone={
                                s.status === 'approved' || s.status === 'read' ? 'ok'
                                    : s.status === 'rejected' ? 'danger'
                                        : s.status === 'active' ? 'info' : 'muted'}>
                                {STEP_STATUS_NAMES[s.status] || s.status}
                            </Pill>
                        </div>
                        {s.comment && <div className="dws-tl-cm">「{s.comment}」</div>}
                    </div>
                ))}
            </div>
        </div>
    );
}

export function CustomInput({ fd, value, onChange, deptNames, orgUsers, filter, testid }) {
    const tid = testid || `sup-f-${fd.key}`;
    if (fd.type === 'select') {
        return (
            <select className="dws-in auto" value={value} data-testid={tid}
                onChange={(e) => onChange(e.target.value)}>
                <option value="">{fd.label}</option>
                {(fd.options || []).map((o) => <option key={o} value={o}>{o}</option>)}
            </select>
        );
    }
    if (fd.type === 'dept') {
        const names = Object.values(deptNames).sort();
        return (
            <select className="dws-in auto" value={value} data-testid={tid}
                onChange={(e) => onChange(e.target.value)}>
                <option value="">{fd.label}</option>
                {names.map((n) => <option key={n} value={n}>{n}</option>)}
            </select>
        );
    }
    if (fd.type === 'user') {
        return (
            <select className="dws-in auto" value={value} data-testid={tid}
                onChange={(e) => onChange(e.target.value)}>
                <option value="">{fd.label}</option>
                {orgUsers.map((u) => <option key={u} value={u}>{u}</option>)}
            </select>
        );
    }
    const type = fd.type === 'number' ? 'number' : fd.type === 'date' ? 'date' : 'text';
    return (
        <input className={`dws-in ${filter ? 'auto' : ''}`} type={type} placeholder={fd.label} value={value}
            data-testid={tid} onChange={(e) => onChange(e.target.value)} />
    );
}

// 清爽五列主表：不在主页面平铺 10 列长表，点击任意行统一拉出右侧详情抽屉
export function CleanTaskTable({ tasks, deptNames, cats, today, onPickTask, emptyText, showCat = true }) {
    const catMap = useMemo(
        () => Object.fromEntries((cats || []).map((c) => [c.id, c.name])),
        [cats],
    );
    const list = Array.isArray(tasks) ? tasks : [];
    return (
        <div style={{ overflowX: 'auto' }}>
            <table className="dws-table">
                <thead>
                    <tr>
                        <th>督办事项</th>
                        <th style={{ width: 175 }}>责任部门</th>
                        <th style={{ width: 105 }}>牵头领导</th>
                        <th style={{ width: 120 }}>完成时限</th>
                        <th style={{ width: 115 }}>当前状态</th>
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
                        const rNames = rIds.map((id) => deptNames[id] || `#${id}`);
                        const mainDept = rNames[0] || '—';
                        const extraResp = rNames.length > 1 ? ` 等${rNames.length}部门` : '';
                        const assistCnt = (tk.assist_ids || []).length;
                        const isOverdue = Boolean(today && tk.deadline && tk.deadline < today && tk.stage !== 'archived' && tk.status !== '已完成');
                        const catName = catMap[tk.category_id] || '';
                        return (
                            <tr key={tk.id} className="dws-row" data-testid={`sup-task-${tk.id}`}
                                onClick={() => onPickTask && onPickTask(tk)}>
                                <td>
                                    <div className="dws-task-main">
                                        {tk.title}
                                        {tk.included === false && (
                                            <span data-testid={`sup-notinc-${tk.id}`}>
                                                <Pill tone="warn" style={{ marginLeft: 6 }}>未纳入统计</Pill>
                                            </span>
                                        )}
                                    </div>
                                    <div className="dws-task-sub">
                                        <span className="dws-code">{tk.code || `#${tk.id}`}</span>
                                        {showCat && catName && <span>{catName}</span>}
                                        {tk.progress && (
                                            <>
                                                <span>·</span>
                                                <span className="dws-task-prog" title={tk.progress}>{tk.progress}</span>
                                            </>
                                        )}
                                    </div>
                                </td>
                                <td>
                                    <div style={{ fontWeight: 500, color: '#1E2C29' }}>{mainDept}{extraResp}</div>
                                    {assistCnt > 0 && (
                                        <div className="dws-muted" style={{ fontSize: 11.5, marginTop: 2 }}>
                                            +{assistCnt} 个配合部门
                                        </div>
                                    )}
                                </td>
                                <td style={{ whiteSpace: 'nowrap' }}>{tk.lead_leader ? uName(tk.lead_leader) : '—'}</td>
                                <td style={{ whiteSpace: 'nowrap' }}>
                                    <span className={isOverdue ? 'dws-late' : ''}>{tk.deadline || '—'}</span>
                                    {isOverdue && (
                                        <div style={{ marginTop: 2 }}>
                                            <Pill tone="danger">已超期</Pill>
                                        </div>
                                    )}
                                </td>
                                <td style={{ whiteSpace: 'nowrap' }}>
                                    <Pill tone={STATUS_TONES[tk.status] || 'info'}>{tk.status || '推进中'}</Pill>
                                    {tk.stage && tk.stage !== 'active' && (
                                        <div className="dws-muted" style={{ fontSize: 11, marginTop: 2 }}>
                                            {STAGE_NAMES[tk.stage] || tk.stage}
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
    // 边界用服务端 bounds（UTC），避免本地时区把月末/月初算歪
    const bounds = stats?.bounds || {};
    const today = bounds.today || '';
    const ids = stats?.ids || {};
    return tasks.filter((tk) => {
        // 数字口径：未纳入督办的任务一律不进数字明细
        if (statF && tk.included === false) return false;
        if (statF === 'active' && tk.stage === 'archived') return false;
        if (statF === 'due' && !(tk.deadline >= today
                && tk.deadline <= (bounds.month_end || '')
                && tk.stage !== 'archived')) return false;
        if (statF === 'overdue' && !(tk.deadline < today && tk.stage !== 'archived')) return false;
        if (statF === 'duer' && !(ids.due || []).includes(tk.id)) return false;
        if (statF === 'todo' && !(ids.todo || []).includes(tk.id)) return false;
        if (statF === 'read' && !(ids.read || []).includes(tk.id)) return false;
        if (fDept && !(tk.dept_ids || [tk.dept_id]).map(String).includes(fDept)) return false;
        if (fStatus && tk.stage !== fStatus) return false;
        return true;
    });
}

// S14 图表区：默认折叠，展开才取 /charts。ECharts 按需打包；
// 日历自绘月网格（库选型：无额外依赖、主题变量配色深浅通吃）。
echarts.use([BarChart, LineChart, PieChart, GridComponent,
    LegendComponent, TooltipComponent, CanvasRenderer]);

export function EChart({ option, height }) {
    const ref = React.useRef(null);
    useEffect(() => {
        if (!ref.current) return undefined;
        const ch = echarts.init(ref.current);
        ch.setOption(option);
        const onR = () => ch.resize();
        window.addEventListener('resize', onR);
        return () => {
            window.removeEventListener('resize', onR);
            ch.dispose();
        };
    }, [JSON.stringify(option)]);
    return <div ref={ref} style={{ width: '100%', height }} />;
}

export function ScopedUserSelect({ value, onChange, users, includeOutOfScope, placeholder, compact }) {
    const filtered = (users || []).filter((u) => includeOutOfScope || u.in_scope !== false || u.username === value);
    const groups = new Map();
    for (const u of filtered) {
        const g = u.dept_path || u.company_name || '未归属组织';
        if (!groups.has(g)) groups.set(g, []);
        groups.get(g).push(u);
    }
    return (
        <select className={`dws-in ${compact ? 'sm' : ''}`} value={value || ''} onChange={(e) => onChange(e.target.value)}>
            <option value="">{placeholder || '（未设）'}</option>
            {[...groups.entries()].map(([grp, list]) => (
                <optgroup key={grp} label={grp}>
                    {list.map((u) => {
                        const rn = u.real_name || u.username;
                        const pos = [u.position_name, u.duty].filter(Boolean).join('/');
                        const outTag = u.in_scope === false ? ' [范围外]' : '';
                        return (
                            <option key={u.username} value={u.username}>
                                {rn}{pos ? ` · ${pos}` : ''}（{u.username}）{outTag}
                            </option>
                        );
                    })}
                </optgroup>
            ))}
        </select>
    );
}

