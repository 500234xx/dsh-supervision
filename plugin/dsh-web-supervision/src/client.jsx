// 智慧督办 2.0 业务应用浏览器侧主装配（由 build.mjs 经 esbuild 打包为 lib/client.js）
import React, { useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { aapi, api, fetchOrg, warmPlatformSession } from './api.js';
import { CSS, LOCALE_MESSAGES, NS, PANEL_ID, STAGE_NAMES, uName, updateDirUsersMap } from './constants.js';
import { Button, FailLoudBanner, Pill, SafeBoundary } from './components/primitives.jsx';
import { CatAdmin, DictAdminDrawer } from './drawers/CatAdminDrawers.jsx';
import { CreateDrawer, ImportDrawer, TaskListDrawer } from './drawers/CreateImportDrawers.jsx';
import { TaskDetailDrawer } from './drawers/TaskDetailDrawer.jsx';
import { CockpitView } from './views/CockpitView.jsx';
import { LedgerView } from './views/LedgerView.jsx';
import { MReportDrawer, MReportPanel } from './views/MonthlyReportView.jsx';
import { ManageView } from './views/OrgAdminView.jsx';
import { TodoView } from './views/TodoView.jsx';

function Panel({ t }) {
    const [cats, setCats] = useState(null);
    const [tasks, setTasks] = useState(null);
    const [todos, setTodos] = useState(null);
    const [me, setMe] = useState(null);
    const [scopeName, setScopeName] = useState('');
    const [deptNames, setDeptNames] = useState({});
    const [loadErr, setLoadErr] = useState(null);
    const [loadBusy, setLoadBusy] = useState(false);
    const [refreshTick, setRefreshTick] = useState(0);
    const [drawer, setDrawer] = useState(false);
    const [importOpen, setImportOpen] = useState(false);
    const [resumeImportId, setResumeImportId] = useState(null);
    const [pendingImports, setPendingImports] = useState([]);
    const [detailTask, setDetailTask] = useState(null);
    const [listModal, setListModal] = useState(null);
    const [ledgerKw, setLedgerKw] = useState('');
    const [todosExpanded, setTodosExpanded] = useState(false);
    const [catAdmin, setCatAdmin] = useState(false);
    const [dictAdmin, setDictAdmin] = useState(false);
    const [login, setLogin] = useState(null);
    const [stats, setStats] = useState(null);
    const [statF, setStatF] = useState(null);
    const [fCat, setFCat] = useState('');
    const [fDept, setFDept] = useState('');
    const [fStatus, setFStatus] = useState('');
    const [attention, setAttention] = useState(null);
    const [mrOpen, setMrOpen] = useState(null);

    const isAnyAdmin = Boolean(me && (me.platform_admin || me.sup_admin));
    const isLeader = Boolean(me && (me.principal || (me.dept_leader_of || []).length));
    const isDeptHead = Boolean((me?.dept_head_of || []).length);
    const isDeptAdmin = Boolean((me?.dept_admin_of || []).length);
    const isSupervisorHead = Boolean((me?.supervisor_dept_ids || []).length);
    const hasBizRole = Boolean(me && (me.inspector || isLeader || isDeptHead || isDeptAdmin || isSupervisorHead));
    const pureAdmin = isAnyAdmin && !hasBizRole;

    const todoCount = Array.isArray(todos) ? todos.length : 0;
    const todoTabLabel = todoCount > 0 ? `我的待办 (${todoCount})` : '我的待办';

    const defaultView = me
        ? (pureAdmin
            ? 'manage'
            : me.inspector ? 'ledger'
                : isLeader ? 'cockpit'
                    : 'todo')
        : null;

    const myViews = me
        ? (pureAdmin
            ? [['manage', '组织与权限']]
            : me.inspector
                ? [
                    ['ledger', '督办台账'],
                    ['todo', todoTabLabel],
                    ['cockpit', '驾驶舱'],
                    ['mreport', '周月报'],
                    ...(isAnyAdmin ? [['manage', '组织与权限']] : []),
                ]
                : isLeader
                    ? [
                        ['cockpit', '驾驶舱'],
                        ['todo', todoTabLabel],
                        ['ledger', '督办台账'],
                        ...(isDeptHead || isDeptAdmin ? [['mreport', '周月报']] : []),
                        ...(isAnyAdmin ? [['manage', '组织与权限']] : []),
                    ]
                    : (isDeptHead || isDeptAdmin || isSupervisorHead)
                        ? [
                            ['todo', todoTabLabel],
                            ['cockpit', '驾驶舱'],
                            ['mreport', '周月报'],
                            ['ledger', '督办台账'],
                            ...(isAnyAdmin ? [['manage', '组织与权限']] : []),
                        ]
                        : [
                            ['todo', todoTabLabel],
                        ])
        : [['todo', '我的待办']];

    const [view, setView] = useState(null);
    const validViewKeys = new Set(myViews.map(([k]) => k));
    const effectiveView = (view && validViewKeys.has(view)) ? view : (defaultView || myViews[0]?.[0] || 'todo');

    const load = () => {
        setLoadBusy(true);
        setLoadErr(null);
        setRefreshTick((n) => n + 1);
        Promise.allSettled([
            api('/categories'),
            api('/tasks'),
            api('/me'),
            api('/todos'),
            api('/stats'),
            aapi('/directory'),
        ]).then(([rCats, rTasks, rMe, rTodos, rStats, rDir]) => {
            const firstLoginErr = [rCats, rTasks, rMe].find(
                (r) => r.status === 'rejected' && r.reason?.loginUrl,
            );
            if (firstLoginErr) {
                setLogin(firstLoginErr.reason.loginUrl);
                return;
            }
            if (rCats.status === 'fulfilled') setCats(rCats.value.categories);
            if (rTasks.status === 'fulfilled') setTasks(rTasks.value.tasks);
            if (rCats.status === 'rejected' || rTasks.status === 'rejected') {
                const reason = (rCats.status === 'rejected' ? rCats.reason : rTasks.reason);
                setLoadErr(reason?.message || '加载督办业务数据失败，请点击重试');
            }
            if (rMe.status === 'fulfilled') {
                const b = rMe.value;
                setMe(b);
                if (b?.inspector) {
                    api('/attention').then((a) => setAttention(a.items)).catch(() => setAttention([]));
                    api('/imports').then((im) => {
                        const pend = (im?.imports || []).filter((x) => x.status === 'pending' || x.status === 'candidates');
                        setPendingImports(pend);
                    }).catch(() => setPendingImports([]));
                } else {
                    setAttention([]);
                    setPendingImports([]);
                }
            }
            if (rTodos.status === 'fulfilled') setTodos(rTodos.value.todos);
            if (rStats.status === 'fulfilled') setStats(rStats.value);
            if (rDir.status === 'fulfilled') {
                updateDirUsersMap(rDir.value.users);
                if (rDir.value.scope?.scope_org_name) setScopeName(rDir.value.scope.scope_org_name);
            }
        }).finally(() => setLoadBusy(false));
    };

    useEffect(() => {
        warmPlatformSession().then(load);
    }, []);
    useEffect(() => {
        fetchOrg(setDeptNames);
    }, [tasks]);

    if (login) {
        return (
            <div style={{ padding: 16 }} data-testid="sup-panel">
                {t('needLogin')}{' '}
                <a href={`${login}?next=${encodeURIComponent(location.pathname)}`} data-testid="sup-login">
                    {t('loginPlatform')}
                </a>
            </div>
        );
    }
    if ((!cats || !tasks) && loadErr) {
        return (
            <div className="dws-root" style={{ padding: 24 }} data-testid="sup-panel">
                <FailLoudBanner error={loadErr} onRetry={load} busy={loadBusy} testid="sup-init-err" />
            </div>
        );
    }
    if (!cats || !tasks) return <div className="dws-muted" style={{ padding: 16 }}>{t('loading')}</div>;

    const today = stats?.bounds?.today || '';
    const myRole = me
        ? (pureAdmin
            ? (me.sup_admin ? '督办管理员' : '平台管理员')
            : me.principal ? '主要负责人'
                : me.inspector ? t('meRoleInsp')
                    : (me.dept_leader_of || []).length ? '分管领导'
                        : isDeptHead ? t('meRoleHead')
                            : isSupervisorHead ? '任务监管主任'
                                : isDeptAdmin ? t('meRoleDept')
                                    : t('meRoleMember'))
        : '';

    const openTaskFromAny = (tk) => {
        if (tk) setDetailTask(tk);
    };

    const renderFilterBar = (withSearch = false) => (
        <div className="dws-toolbar" data-testid="sup-filters" style={{ margin: 0 }}>
            {withSearch && (
                <input className="dws-in sm auto" style={{ width: 205 }}
                    data-testid="sup-f-kw"
                    placeholder="检索唯一编号 / 事项 / 分类…"
                    value={ledgerKw}
                    onChange={(e) => setLedgerKw(e.target.value)} />
            )}
            <select className="dws-in sm auto" data-testid="sup-f-dept" value={fDept}
                onChange={(e) => setFDept(e.target.value)}>
                <option value="">{t('allDepts')}</option>
                {Object.entries(deptNames).map(([id, n]) => (
                    <option key={id} value={id}>{n}</option>
                ))}
            </select>
            <select className="dws-in sm auto" data-testid="sup-f-status" value={fStatus}
                onChange={(e) => setFStatus(e.target.value)}>
                <option value="">{t('allStatus')}</option>
                {Object.entries(STAGE_NAMES).map(([k, v]) => (
                    <option key={k} value={k}>{v}</option>
                ))}
            </select>
            {(statF || fCat || fDept || fStatus || ledgerKw) && (
                <button type="button" className="dws-mini"
                    onClick={() => { setStatF(null); setFCat(''); setFDept(''); setFStatus(''); setLedgerKw(''); }}>
                    重置筛选
                </button>
            )}
        </div>
    );

    const myDeptLabel = [
        ...new Set([
            ...(me?.dept_head_of || []),
            ...(me?.dept_admin_of || []),
            ...(me?.supervisor_dept_ids || []),
            ...(me?.member_dept_ids || []),
        ]),
    ].map((id) => deptNames[id]).filter(Boolean).join('、');

    const singleViewMode = myViews.length <= 1;

    const todosProps = {
        todosExpanded,
        setTodosExpanded,
        setMrOpen,
        setDetailTask,
        tasks,
        load,
    };

    return (
        <div className="dws-root" style={{ padding: '18px 26px 30px' }} data-testid="sup-panel">
            <div className="dws-shell">
                <div className="dws-pagehead" style={singleViewMode ? { marginBottom: 14, paddingBottom: 10, borderBottom: '1px solid #E6ECEA' } : undefined}>
                    <div className="dws-title">
                        <div style={{ display: 'flex', alignItems: 'baseline', gap: 10, flexWrap: 'wrap' }}>
                            <h2>{t('panel')}</h2>
                            {scopeName && <Pill tone="info">{scopeName}</Pill>}
                            {me && (
                                <span className="dws-sub">
                                    <span>{uName(me.username)}</span>
                                    {myDeptLabel && !me.inspector && !me.principal && (
                                        <><span>·</span><span>{myDeptLabel}</span></>
                                    )}
                                    <span>·</span>
                                    <span>{myRole}</span>
                                </span>
                            )}
                        </div>
                    </div>
                    <div className="dws-actions">
                        {(me?.inspector || isAnyAdmin) && (
                            <>
                                <Button variant="outline" onClick={() => setDictAdmin(true)} data-testid="sup-dict-admin-btn">
                                    {t('dictAdmin')}
                                </Button>
                                <Button variant="outline" onClick={() => setCatAdmin(true)} data-testid="sup-cat-admin-btn">
                                    {t('catAdmin')}
                                </Button>
                            </>
                        )}
                        {me?.inspector && (
                            <>
                                <Button variant="primary" onClick={() => { setResumeImportId(null); setImportOpen(true); }} data-testid="sup-import-open">
                                    导入立项（纪要 / Excel）
                                </Button>
                                <Button variant="outline" onClick={() => setDrawer(true)} data-testid="sup-create">
                                    {t('createTask')}
                                </Button>
                            </>
                        )}
                    </div>
                </div>

                {!singleViewMode && (
                    <div className="dws-views" data-testid="sup-views">
                        {myViews.map(([k, label]) => (
                            <button key={k} type="button"
                                data-testid={`sup-view-${k}`}
                                className={`dws-view ${effectiveView === k ? 'on' : ''}`}
                                onClick={() => setView(k)}>
                                {label}
                            </button>
                        ))}
                    </div>
                )}

                <SafeBoundary onRetry={load}>
                    {effectiveView === 'cockpit' && (
                        <CockpitView
                            me={me}
                            cats={cats}
                            stats={stats}
                            deptNames={deptNames}
                            scopeName={scopeName}
                            refreshTick={refreshTick}
                            setListModal={setListModal}
                            onPickTask={openTaskFromAny}
                            onRefreshGlobal={load} />
                    )}
                    {effectiveView === 'todo' && (
                        <TodoView
                            todos={todos}
                            tasks={tasks}
                            cats={cats}
                            stats={stats}
                            deptNames={deptNames}
                            me={me}
                            today={today}
                            isLeader={isLeader}
                            statF={statF}
                            fDept={fDept}
                            fStatus={fStatus}
                            ledgerKw={ledgerKw}
                            renderFilterBar={renderFilterBar}
                            todosProps={todosProps}
                            onActed={load}
                            onPickTask={openTaskFromAny} />
                    )}
                    {effectiveView === 'ledger' && (
                        <LedgerView
                            t={t}
                            me={me}
                            cats={cats}
                            tasks={tasks}
                            todos={todos}
                            stats={stats}
                            attention={attention}
                            pendingImports={pendingImports}
                            onResumeImport={(id) => { setResumeImportId(id); setImportOpen(true); }}
                            deptNames={deptNames}
                            today={today}
                            statF={statF}
                            setStatF={setStatF}
                            fCat={fCat}
                            setFCat={setFCat}
                            fDept={fDept}
                            fStatus={fStatus}
                            ledgerKw={ledgerKw}
                            renderFilterBar={renderFilterBar}
                            todosProps={todosProps}
                            onPickTask={openTaskFromAny} />
                    )}
                    {effectiveView === 'mreport' && (
                        <div data-testid="sup-view-body-mreport">
                            <MReportPanel me={me} t={t} cats={cats} onOpen={setMrOpen} />
                        </div>
                    )}
                    {effectiveView === 'manage' && (
                        <ManageView t={t} me={me} onChanged={load} />
                    )}
                </SafeBoundary>

                {mrOpen && (
                    <MReportDrawer rid={mrOpen} me={me} t={t}
                        onClose={() => setMrOpen(null)}
                        onSaved={load} />
                )}
                {importOpen && (
                    <ImportDrawer t={t} cats={cats}
                        initialImportId={resumeImportId}
                        onClose={() => { setImportOpen(false); setResumeImportId(null); load(); }}
                        onDone={() => { setImportOpen(false); setResumeImportId(null); load(); }} />
                )}
                {listModal && !detailTask && (
                    <TaskListDrawer
                        modal={listModal}
                        deptNames={deptNames}
                        cats={cats}
                        today={today}
                        onClose={() => setListModal(null)}
                        onPickTask={(tk) => setDetailTask(tk)} />
                )}
                {detailTask && (
                    <TaskDetailDrawer
                        task={detailTask}
                        me={me}
                        t={t}
                        cats={cats}
                        today={today}
                        onBack={listModal ? () => setDetailTask(null) : null}
                        onClose={() => { setDetailTask(null); setListModal(null); }}
                        onChanged={load} />
                )}
                {drawer && (
                    <CreateDrawer
                        t={t}
                        me={me}
                        categories={cats.filter((c) => c.enabled)}
                        onClose={() => setDrawer(false)}
                        onCreated={() => { setDrawer(false); load(); }} />
                )}
                {catAdmin && (
                    <CatAdmin
                        cats={cats}
                        onClose={() => setCatAdmin(false)}
                        onSaved={() => { setCatAdmin(false); load(); }} />
                )}
                {dictAdmin && (
                    <DictAdminDrawer
                        onClose={() => setDictAdmin(false)}
                        onChanged={load} />
                )}
            </div>
        </div>
    );
}

function SideBadge({ anchorRef, compact }) {
    const [n, setN] = useState(0);
    const [rowEl, setRowEl] = useState(null);
    useEffect(() => {
        let alive = true;
        const poll = () =>
            fetch('api/dsh-web-supervision/todos', {
                credentials: 'same-origin',
            })
                .then((r) => (r.ok ? r.json() : null))
                .then((b) => {
                    if (alive && b) setN((b.todos || []).length);
                })
                .catch(() => {});
        poll();
        const iv = setInterval(poll, 20000);
        return () => { alive = false; clearInterval(iv); };
    }, []);
    useEffect(() => {
        if (compact) {
            setRowEl(null);
            return;
        }
        const btn = anchorRef.current && anchorRef.current.closest('button');
        setRowEl(btn || null);
    }, [compact, n]);
    if (!n) return null;
    const text = n > 99 ? '99+' : String(n);
    if (!compact && rowEl) {
        return createPortal(
            <span data-testid="sup-badge" className="dws-nav-badge">{text}</span>,
            rowEl,
        );
    }
    return <span data-testid="sup-badge" className="dws-nav-dot" title={`${n} 项待办`} />;
}

function PanelIcon({ size = 16 }) {
    const ref = useRef(null);
    return (
        <span ref={ref} style={{ position: 'relative', display: 'inline-flex', alignItems: 'center' }}>
            <svg aria-hidden="true" width={size} height={size} viewBox="0 0 16 16" fill="none">
                <rect x="2.5" y="1.5" width="11" height="13" rx="1.8" stroke="currentColor" strokeWidth="1.25" />
                <path d="M5.2 6.2h5.6M5.2 9.4h3.8" stroke="currentColor" strokeWidth="1.25" strokeLinecap="round" />
            </svg>
            <SideBadge anchorRef={ref} compact={size > 16} />
        </span>
    );
}

export const inject = ['slots', 'locale'];

export function apply(ctx) {
    if (typeof document !== 'undefined' && !document.getElementById('dws-style')) {
        const el = document.createElement('style');
        el.id = 'dws-style';
        el.textContent = CSS;
        document.head.appendChild(el);
    }
    ctx.locale.register(NS, LOCALE_MESSAGES);
    const t = ctx.locale.bind(NS);
    ctx.slots.register(
        { name: 'main', key: PANEL_ID, locale: NS, inject: () => ({ t }) },
        Panel,
    );
    ctx.slots.inject('sidebar.panellist', () =>
        ctx.slots.register(
            {
                name: 'sidebar.panellist',
                id: PANEL_ID,
                order: 80,
                locale: NS,
                label: () => t('panel'),
            },
            PanelIcon,
        ),
    );
}
