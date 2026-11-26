// 组织与权限视图：ISC 根组织锚点选择、组织树一键同步与督办三权分立角色配置
import React, { useEffect, useMemo, useState } from 'react';
import { aapi, api, warmPlatformSession } from '../api.js';
import { _dirUsersMap, uName } from '../constants.js';
import { Button, Pill, ScopedUserSelect } from '../components/primitives.jsx';

function DeptRow({ dp, dirUsers, includeOut, t, onSaved }) {
    const roles0 = dp.roles || {};
    const [roles, setRoles] = useState({
        admin: roles0.admin || '',
        head: roles0.head || '',
        leader: roles0.leader || '',
    });
    useEffect(() => {
        setRoles({
            admin: (dp.roles || {}).admin || '',
            head: (dp.roles || {}).head || '',
            leader: (dp.roles || {}).leader || '',
        });
    }, [dp.id, dp.roles?.admin, dp.roles?.head, dp.roles?.leader]);
    const [err, setErr] = useState(null);
    const [okMsg, setOkMsg] = useState(false);
    const dirty = roles.admin !== (roles0.admin || '')
        || roles.head !== (roles0.head || '')
        || roles.leader !== (roles0.leader || '');
    const save = () => {
        setErr(null); setOkMsg(false);
        aapi(`/admin/departments/${dp.id}/roles`, {
            method: 'PUT',
            body: JSON.stringify({
                admin: roles.admin || null,
                head: roles.head || null,
                leader: roles.leader || null,
            }),
        }).then(() => {
            setOkMsg(true);
            setTimeout(() => setOkMsg(false), 2000);
            onSaved();
        }).catch((e) => setErr(e.message));
    };
    const toggle = () => {
        if (dp.enabled && !window.confirm(`确认停用承办部门「${dp.name}」？（历史督办记录完整保留）`)) return;
        aapi(`/admin/departments/${dp.id}`, {
            method: 'PATCH', body: JSON.stringify({ enabled: !dp.enabled }),
        }).then(onSaved).catch((e) => setErr(e.message));
    };
    const memberNames = (dp.members || []).map(uName).join('、');
    const missing = dp.enabled && (!roles0.admin || !roles0.head);
    return (
        <tr data-testid={`sup-manage-dept-${dp.id}`} style={!dp.enabled ? { opacity: 0.6 } : undefined}>
            <td>
                <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
                    <span style={{ fontWeight: 600, color: '#14201E' }}>{dp.name}</span>
                    <span className="dws-count" title={memberNames || '暂无成员'}>{(dp.members || []).length} 人</span>
                    {!dp.enabled && <Pill tone="muted">{t('mDisabled')}</Pill>}
                    {missing && <Pill tone="warn">待补角色</Pill>}
                </div>
                {memberNames && (
                    <div className="dws-muted" style={{ fontSize: 11.5, marginTop: 2, maxWidth: 220, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }} title={memberNames}>
                        {memberNames}
                    </div>
                )}
                {err && <div style={{ fontSize: 11.5, color: '#C43228', marginTop: 2 }}>{err}</div>}
            </td>
            <td style={{ minWidth: 165 }}>
                <ScopedUserSelect compact value={roles.admin} onChange={(v) => setRoles({ ...roles, admin: v })}
                    users={dirUsers} includeOutOfScope={includeOut} placeholder={t('mUnset')} />
            </td>
            <td style={{ minWidth: 165 }}>
                <ScopedUserSelect compact value={roles.head} onChange={(v) => setRoles({ ...roles, head: v })}
                    users={dirUsers} includeOutOfScope={includeOut} placeholder={t('mUnset')} />
            </td>
            <td style={{ minWidth: 165 }}>
                <ScopedUserSelect compact value={roles.leader} onChange={(v) => setRoles({ ...roles, leader: v })}
                    users={dirUsers} includeOutOfScope={includeOut} placeholder={t('mUnset')} />
            </td>
            <td style={{ textAlign: 'right', whiteSpace: 'nowrap' }}>
                <span style={{ display: 'inline-flex', gap: 6, alignItems: 'center' }}>
                    {okMsg && <span style={{ fontSize: 11.5, color: '#006B5B' }}>已存</span>}
                    <button type="button" className={`dws-mini ${dirty ? 'pri' : ''}`} onClick={save}>
                        {t('save')}
                    </button>
                    <button type="button" className="dws-mini" onClick={toggle}>
                        {dp.enabled ? t('mDisable') : t('mEnable')}
                    </button>
                </span>
            </td>
        </tr>
    );
}

function buildOrgTreeRows(orgs) {
    const byParent = new Map();
    const ids = new Set((orgs || []).map((o) => o.bizorg_id));
    for (const o of orgs || []) {
        const pid = o.parent_bizorg_id && ids.has(o.parent_bizorg_id) ? o.parent_bizorg_id : '';
        if (!byParent.has(pid)) byParent.set(pid, []);
        byParent.get(pid).push(o);
    }
    const rows = [];
    const walk = (pid, depth) => {
        for (const o of byParent.get(pid) || []) {
            const kids = byParent.get(o.bizorg_id) || [];
            rows.push({ org: o, depth, childCount: kids.length });
            walk(o.bizorg_id, depth + 1);
        }
    };
    walk('', 0);
    return rows;
}

export function ManageView({ t, me, onChanged }) {
    const [org, setOrg] = useState(null);
    const [dirData, setDirData] = useState(null);
    const [scopeInfo, setScopeInfo] = useState(null);
    const [pickedScope, setPickedScope] = useState('');
    const [scopeTreeOpen, setScopeTreeOpen] = useState(false);
    const [rosterOpen, setRosterOpen] = useState(false);
    const [includeOut, setIncludeOut] = useState(false);
    const [showDisabled, setShowDisabled] = useState(false);
    const [err, setErr] = useState(null);
    const [msg, setMsg] = useState(null);
    const [busyScope, setBusyScope] = useState(false);
    const [principal, setPrincipal] = useState('');
    const [inspAdd, setInspAdd] = useState('');
    const [supAdminAdd, setSupAdminAdd] = useState('');
    const [newDept, setNewDept] = useState('');
    const [userFilter, setUserFilter] = useState('');
    const [moved, setMoved] = useState({});
    const load = () => {
        aapi('/org').then((b) => {
            setOrg(b);
            setPrincipal(b.principal || '');
        }).catch((e) => setErr(e.message));
        aapi('/admin/directory').then((d) => {
            setDirData(d);
            for (const u of d.users || []) _dirUsersMap[u.username] = u;
        }).catch((e) => setErr(e.message));
        aapi('/admin/org/scope').then((sc) => {
            setScopeInfo(sc);
            setPickedScope((prev) => prev || sc.scope?.scope_org_id || '');
            if (!sc.scope?.scope_org_id) setScopeTreeOpen(true);
        }).catch(() => {});
    };
    useEffect(() => {
        warmPlatformSession().then(load);
    }, []);
    if (!org || !dirData) {
        return <div className="dws-card" data-testid="sup-manage">
            <div className="dws-muted" style={{ padding: 18 }}>{t('loading')}</div>
        </div>;
    }
    const dirUsers = (dirData.users || []).filter((u) => u.authorized);
    const curScope = scopeInfo?.scope || org.scope || {};
    const treeRows = buildOrgTreeRows(scopeInfo?.orgs || dirData.orgs || []);
    const pickedRow = treeRows.find((r) => r.org.bizorg_id === pickedScope);
    const changingWithTasks = Boolean(
        curScope.scope_org_id && pickedScope && curScope.scope_org_id !== pickedScope
        && (scopeInfo?.active_task_count || 0) > 0,
    );
    const doAct = (p, opts) => {
        setErr(null);
        return aapi(p, opts)
            .then((res) => { load(); onChanged(); return res; })
            .catch((e) => setErr(e.message));
    };
    const applyScopeAndSync = () => {
        if (!pickedScope) return setErr('请先在 ISC 组织树中点选接入根节点');
        if (changingWithTasks && !window.confirm(`当前有 ${scopeInfo?.active_task_count || 0} 条在办任务，切换接入范围将停用范围外旧部门，是否确认切换？`)) {
            return undefined;
        }
        setBusyScope(true); setMsg(null); setErr(null);
        aapi('/admin/org/scope', {
            method: 'PUT',
            body: JSON.stringify({
                scope_org_id: pickedScope,
                sync: true,
                disable_outside: true,
            }),
        }).then((res) => {
            const s = res.sync || {};
            setMsg(`已切换接入范围至「${res.scope?.scope_org_name}」：启用 ${s.total_isc_depts || 0} 个部门/中心，同步 ${s.synced_users || 0} 人`);
            setScopeTreeOpen(false);
            load(); onChanged();
        }).catch((e) => setErr(e.message)).finally(() => setBusyScope(false));
    };
    const syncIscOnly = () => {
        setMsg(null); setErr(null);
        aapi('/admin/org/sync-isc', { method: 'POST' })
            .then((res) => {
                setMsg(`已同步 ISC 名录：${res.total_isc_depts} 个部门/中心，${res.synced_users} 名成员`);
                load(); onChanged();
            })
            .catch((e) => setErr(e.message));
    };
    const deptByUser = {};
    for (const dp of org.departments || []) {
        for (const m of dp.members || []) deptByUser[m] = dp;
    }
    const ql = userFilter.trim().toLowerCase();
    const scopedDirUsers = dirUsers.filter((u) => includeOut || u.in_scope !== false);
    const filteredUsers = scopedDirUsers.filter((u) => {
        if (!ql) return true;
        const hay = `${u.username} ${u.real_name} ${u.company_name} ${u.dept_path} ${u.position_name} ${u.duty}`.toLowerCase();
        return hay.includes(ql);
    });
    const visibleDepts = (org.departments || []).filter((d) => showDisabled || d.enabled);
    const disabledCount = (org.departments || []).filter((d) => !d.enabled).length;
    return (
        <div data-testid="sup-manage">
            {err && <div className="dws-err">{err}</div>}
            {msg && <div className="dws-info">{msg}</div>}

            {/* 1. 接入组织范围：默认单行摘要条，按需展开 ISC 组织树 */}
            <div className="dws-card" data-testid="sup-scope-card">
                <div className="dws-card-head static" style={!scopeTreeOpen ? { borderBottom: 0 } : undefined}>
                    <span className="dws-card-title">接入组织</span>
                    {curScope.scope_org_name
                        ? <Pill tone="ok">{curScope.scope_org_path || curScope.scope_org_name}</Pill>
                        : <Pill tone="warn">尚未选定接入范围</Pill>}
                    <span className="dws-muted" style={{ fontSize: 12 }}>
                        {visibleDepts.length} 个部门/中心 · {scopedDirUsers.length} 名在册人员
                    </span>
                    <span style={{ flex: 1 }} />
                    <label style={{ fontSize: 12, color: '#586764', display: 'inline-flex', alignItems: 'center', gap: 5, cursor: 'pointer', marginRight: 4 }}>
                        <input type="checkbox" checked={includeOut} onChange={(e) => setIncludeOut(e.target.checked)} />
                        选人含上级/范围外
                    </label>
                    <button type="button" className="dws-mini" data-testid="sup-sync-isc" onClick={syncIscOnly}>
                        同步名录
                    </button>
                    <button type="button" className="dws-mini" onClick={() => setScopeTreeOpen(!scopeTreeOpen)}>
                        {scopeTreeOpen ? '收起范围树' : '切换范围'}
                    </button>
                </div>
                {scopeTreeOpen && (
                    <div className="dws-card-body" style={{ paddingTop: 12 }}>
                        <div className="dws-tree" data-testid="sup-scope-tree">
                            {treeRows.length === 0 && <div className="dws-empty">暂无 ISC 组织树</div>}
                            {treeRows.map(({ org: o, depth, childCount }) => {
                                const sel = pickedScope === o.bizorg_id;
                                const isUnit = o.bizorg_catlog === '1';
                                return (
                                    <div key={o.bizorg_id}
                                        data-testid={`sup-tree-${o.bizorg_id}`}
                                        className={`dws-tree-row ${sel ? 'on' : ''}`}
                                        style={{ paddingLeft: 10 + depth * 20 }}
                                        onClick={() => setPickedScope(o.bizorg_id)}>
                                        <span style={{ color: 'var(--dws-brand)', fontSize: 11 }}>{childCount > 0 ? '▾' : '•'}</span>
                                        <Pill tone={isUnit ? 'info' : 'muted'}>{o.bizorg_type || (isUnit ? '单位' : '部门')}</Pill>
                                        <span>{o.bizorg_name}</span>
                                        <span style={{ flex: 1 }} />
                                        <span className="dws-muted" style={{ fontSize: 11.5 }}>
                                            {o.subtree_user_count ?? 0} 人{childCount > 0 ? ` · ${childCount} 个下级` : ''}
                                        </span>
                                    </div>
                                );
                            })}
                        </div>
                        {pickedRow && (
                            <div className="dws-info" style={{ marginTop: 8 }}>
                                已选节点：<b>{pickedRow.org.path || pickedRow.org.bizorg_name}</b>
                                （含下属班组共 {pickedRow.org.subtree_user_count ?? 0} 人）
                            </div>
                        )}
                        {changingWithTasks && (
                            <div className="dws-directive" style={{ marginTop: 8 }}>
                                当前有 {scopeInfo.active_task_count} 条在办任务，切换范围将停用范围外旧部门（历史记录完整保留）。
                            </div>
                        )}
                        <div style={{ marginTop: 10, display: 'flex', gap: 8 }}>
                            <Button variant="primary" disabled={busyScope || !pickedScope}
                                data-testid="sup-scope-apply" onClick={applyScopeAndSync}>
                                {busyScope ? '正在同步…' : '应用范围并同步部门'}
                            </Button>
                            <Button variant="outline" onClick={() => setScopeTreeOpen(false)}>取消</Button>
                        </div>
                    </div>
                )}
            </div>

            {/* 2. 全局管理与业务角色（紧凑三行表格式对齐） */}
            <div className="dws-card">
                <div className="dws-card-head static">
                    <span className="dws-card-title">全局角色授权</span>
                    <span className="dws-muted" style={{ fontSize: 12 }}>区分场景配置管理员、公司主要负责人与日常发起立项的督办专责</span>
                </div>
                <div className="dws-role-grid">
                    <div className="dws-role-lbl">
                        督办管理员
                        <span className="dws-role-sub">维护组织与角色</span>
                    </div>
                    <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
                        {(org.sup_admins || []).map((u) => (
                            <span key={u} className="dws-pill ok">
                                {uName(u)}（{u}）
                                {me?.platform_admin && (
                                    <button type="button" className="dws-chip-rm" title={t('mRemove')} onClick={() => {
                                        if (!window.confirm(`确认移除「${uName(u)}（${u}）」的督办管理员权限？`)) return;
                                        doAct('/admin/org/admins', {
                                            method: 'PUT',
                                            body: JSON.stringify({ usernames: (org.sup_admins || []).filter((x) => x !== u) }),
                                        });
                                    }}>×</button>
                                )}
                            </span>
                        ))}
                        {(org.sup_admins || []).length === 0 && <span className="dws-muted" style={{ fontSize: 12 }}>平台管理员直管</span>}
                        {me?.platform_admin && (
                            <span style={{ display: 'inline-flex', gap: 6, alignItems: 'center' }}>
                                <div style={{ width: 220 }}>
                                    <ScopedUserSelect compact value={supAdminAdd} onChange={setSupAdminAdd}
                                        users={dirUsers} includeOutOfScope={includeOut} placeholder="添加督办管理员…" />
                                </div>
                                <button type="button" className="dws-mini" data-testid="sup-admin-add" onClick={() => {
                                    if (!supAdminAdd) return;
                                    doAct('/admin/org/admins', {
                                        method: 'PUT',
                                        body: JSON.stringify({ usernames: [...new Set([...(org.sup_admins || []), supAdminAdd])] }),
                                    });
                                    setSupAdminAdd('');
                                }}>{t('mAdd')}</button>
                            </span>
                        )}
                    </div>

                    <div className="dws-role-lbl">
                        公司主要负责人
                        <span className="dws-role-sub">全局驾驶舱与销项终审</span>
                    </div>
                    <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
                        <div style={{ width: 280, maxWidth: '100%' }}>
                            <ScopedUserSelect compact value={principal} onChange={setPrincipal}
                                users={dirUsers} includeOutOfScope={includeOut} placeholder={t('mUnset')} />
                        </div>
                        <button type="button" className="dws-mini pri" onClick={() => doAct(
                            '/admin/org/principal',
                            { method: 'PUT', body: JSON.stringify({ username: principal }) })}>
                            {t('save')}
                        </button>
                    </div>

                    <div className="dws-role-lbl">
                        督办专责
                        <span className="dws-role-sub">纪要/台账立项与督办</span>
                    </div>
                    <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
                        {(org.inspectors || []).map((u) => (
                            <span key={u} className="dws-pill info">
                                {uName(u)}（{u}）
                                <button type="button" className="dws-chip-rm" title={t('mRemove')} onClick={() => {
                                    if (!window.confirm(`确认移除「${uName(u)}（${u}）」的督办专责权限？`)) return;
                                    doAct('/admin/org/inspectors', {
                                        method: 'PUT',
                                        body: JSON.stringify({ usernames: (org.inspectors || []).filter((x) => x !== u) }),
                                    });
                                }}>×</button>
                            </span>
                        ))}
                        <span style={{ display: 'inline-flex', gap: 6, alignItems: 'center' }}>
                            <div style={{ width: 220 }}>
                                <ScopedUserSelect compact value={inspAdd} onChange={setInspAdd}
                                    users={dirUsers} includeOutOfScope={includeOut} placeholder="添加督办专责…" />
                            </div>
                            <button type="button" className="dws-mini" onClick={() => {
                                if (!inspAdd) return;
                                doAct('/admin/org/inspectors', {
                                    method: 'PUT',
                                    body: JSON.stringify({ usernames: [...new Set([...(org.inspectors || []), inspAdd])] }),
                                });
                                setInspAdd('');
                            }}>{t('mAdd')}</button>
                        </span>
                    </div>
                </div>
            </div>

            {/* 3. 承办部门与三角色（一屏清晰表格替代冗长卡片墙） */}
            <div className="dws-card">
                <div className="dws-card-head static">
                    <span className="dws-card-title">{t('mDepts')}</span>
                    <span className="dws-count">{visibleDepts.length} 个部门/中心</span>
                    <span style={{ flex: 1 }} />
                    {disabledCount > 0 && (
                        <label style={{ fontSize: 12, color: '#586764', cursor: 'pointer', display: 'inline-flex', gap: 5, alignItems: 'center' }}>
                            <input type="checkbox" checked={showDisabled} onChange={(e) => setShowDisabled(e.target.checked)} />
                            显示已停用（{disabledCount}）
                        </label>
                    )}
                    <input className="dws-in sm auto" style={{ width: 165 }}
                        placeholder="新增临时承办部门…" value={newDept}
                        onChange={(e) => setNewDept(e.target.value)} />
                    <button type="button" className="dws-mini" onClick={() => {
                        if (!newDept.trim()) return;
                        doAct('/admin/departments', {
                            method: 'POST',
                            body: JSON.stringify({
                                name: newDept.trim(),
                                company_id: curScope.scope_org_id || '',
                                company_name: curScope.scope_org_name || '',
                            }),
                        });
                        setNewDept('');
                    }}>{t('mNewDept')}</button>
                </div>
                <div style={{ overflowX: 'auto' }}>
                    <table className="dws-table">
                        <thead>
                            <tr>
                                <th style={{ minWidth: 190 }}>承办部门 / 中心</th>
                                <th>{t('mDeptAdmin')}</th>
                                <th>{t('mDeptHead')}</th>
                                <th>{t('mDeptLeader')}</th>
                                <th style={{ width: 130, textAlign: 'right' }}>操作</th>
                            </tr>
                        </thead>
                        <tbody>
                            {visibleDepts.map((dp) => (
                                <DeptRow key={dp.id} dp={dp} dirUsers={dirUsers} includeOut={includeOut}
                                    t={t} onSaved={load} />
                            ))}
                        </tbody>
                    </table>
                </div>
            </div>

            {/* 4. 人员与班组层级名录（默认折叠，按需查阅或微调归属） */}
            <div className="dws-card">
                <div className="dws-card-head" style={!rosterOpen ? { borderBottom: 0 } : undefined}
                    onClick={(e) => {
                        if (e.target.tagName === 'INPUT') return;
                        setRosterOpen(!rosterOpen);
                    }}>
                    <span className="dws-caret">{rosterOpen ? '▾' : '▸'}</span>
                    <span className="dws-card-title">人员与 ISC 班组名录</span>
                    <span className="dws-count">{filteredUsers.length} 人</span>
                    <span className="dws-muted" style={{ fontSize: 12 }}>下属班组人员自动归并至所属部门/中心共享待办</span>
                    <span style={{ flex: 1 }} />
                    {rosterOpen && (
                        <input className="dws-in sm auto" style={{ width: 220 }}
                            placeholder="搜索姓名 / 账号 / 班组 / 岗位"
                            value={userFilter}
                            onClick={(e) => e.stopPropagation()}
                            onChange={(e) => setUserFilter(e.target.value)} />
                    )}
                </div>
                {rosterOpen && (
                    <table className="dws-table">
                        <thead><tr>
                            <th>{t('mMember')}</th>
                            <th>ISC 组织路径</th>
                            <th>岗位 / 职务</th>
                            <th>承办归属</th>
                            <th style={{ width: 220 }}>手工微调</th>
                        </tr></thead>
                        <tbody>
                            {filteredUsers.map((u) => {
                                const curDp = deptByUser[u.username];
                                const curId = curDp ? String(curDp.id) : '';
                                return (
                                    <tr key={u.username}>
                                        <td><b>{u.real_name || u.username}</b> <span className="dws-muted" style={{ fontSize: 12 }}>({u.username})</span></td>
                                        <td style={{ fontSize: 12 }}>{u.dept_path || '—'}</td>
                                        <td className="dws-muted" style={{ fontSize: 12 }}>{[u.position_name, u.duty].filter(Boolean).join(' · ') || '—'}</td>
                                        <td>{curDp ? <Pill tone="info">{curDp.name}</Pill> : <span className="dws-muted">未分配</span>}</td>
                                        <td>
                                            <span style={{ display: 'inline-flex', gap: 6, alignItems: 'center' }}>
                                                <select className="dws-in sm auto" style={{ width: 145 }}
                                                    value={moved[u.username] ?? curId}
                                                    onChange={(e) => setMoved({ ...moved, [u.username]: e.target.value })}>
                                                    <option value="">{t('mUnset')}</option>
                                                    {(org.departments || [])
                                                        .filter((d) => d.enabled)
                                                        .map((d) => <option key={d.id} value={String(d.id)}>{d.name}</option>)}
                                                </select>
                                                <button type="button" className="dws-mini" onClick={() => doAct(
                                                    `/admin/users/${encodeURIComponent(u.username)}/department`,
                                                    {
                                                        method: 'PUT',
                                                        body: JSON.stringify({
                                                            dept_id: Number(moved[u.username] ?? curId) || null,
                                                        }),
                                                    })}>
                                                    {t('mMove')}
                                                </button>
                                            </span>
                                        </td>
                                    </tr>
                                );
                            })}
                        </tbody>
                    </table>
                )}
            </div>
        </div>
    );
}

