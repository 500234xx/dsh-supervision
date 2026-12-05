// 具体执行人（一线经办）专属单主场：顶部 2 格「待我办理（周期推送·填后清零） | 我的工作台账（合并推进中与已办结归档+多维筛选）」
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
    Button,
    Combobox,
    EmptyState,
    greetingNow,
    MetricStrip,
    SearchInput,
    Segmented,
    StatusDot,
    TableSkeleton,
    Tag,
} from '@dsh-web/ui';
import { useSupData } from '../../app/DataProvider.jsx';
import { supApi } from '../../app/api.js';
import { displayCode, formatHoldSummary } from '../../lib/helpers.js';
import {
    daysUntil,
    FREQ_LABELS,
    isBranchEffectivelyDone,
    isTaskEffectivelyDone,
    isTaskRespOverdue,
    resolveBranchStatusMeta,
    resolveTaskStatusMeta,
    todayIsoCn,
} from '../../lib/status.js';
import { TodoGroup } from './TodoGroup.jsx';

function isBranchRisk(branch, task, today) {
    if (!task || isTaskEffectivelyDone(task)) return false;
    if (branch) {
        if (isBranchEffectivelyDone(branch, task)) return false;
        if (branch.overdue === true) return true;
        const dl = branch.deadline || task.deadline;
        if (dl) {
            const diff = daysUntil(dl, today);
            if (diff != null && diff <= 7) return true;
        }
        if (branch.report_status === '延期' || branch.report_status === '滞后') return true;
        return false;
    }
    if (isTaskRespOverdue(task)) return true;
    if (task.deadline) {
        const diff = daysUntil(task.deadline, today);
        if (diff != null && diff <= 7) return true;
    }
    return task.status === '延期' || task.status === '滞后';
}

export function TodoView({ onNavigateMReport }) {
    const {
        me,
        cats,
        tasks,
        todos,
        deptNames,
        loading,
        refreshTick,
        ackingDirectiveId,
        ackDirective,
        openTask,
        openMReportEditor,
        setJumpMReportId,
    } = useSupData();
    const today = todayIsoCn();

    const [tab, setTab] = useState(null); // 'todo' | 'ledger'
    const [kw, setKw] = useState('');
    const [ledgerStageFilter, setLedgerStageFilter] = useState('all'); // 'all' | 'active' | 'risk' | 'pending_accept' | 'archived'
    const [ledgerKindFilter, setLedgerKindFilter] = useState('all'); // 'all' | 'resp' | 'coop'
    const [ledgerCatFilter, setLedgerCatFilter] = useState('');
    const [archivedApiTasks, setArchivedApiTasks] = useState([]);

    const loadArchivedTasks = useCallback(async () => {
        try {
            const res = await supApi('/tasks?stage=archived');
            setArchivedApiTasks(res.tasks || []);
        } catch {
            setArchivedApiTasks([]);
        }
    }, []);

    useEffect(() => {
        loadArchivedTasks();
    }, [loadArchivedTasks, refreshTick]);

    const groups = useMemo(() => {
        const decide = [];
        const periodFill = [];
        const planOrOther = [];
        const ack = [];
        const q = kw.trim().toLowerCase();
        for (const td of todos || []) {
            if (q) {
                const hay = `${td.display_code || ''} ${td.code || ''} ${td.title || ''} ${td.dept_name || ''}`.toLowerCase();
                if (!hay.includes(q)) continue;
            }
            if (td.kind && td.kind.endsWith('_approve')) {
                decide.push(td);
            } else if (td.kind === 'directive') {
                ack.push(td);
            } else if (td.kind === 'report_fill') {
                periodFill.push(td);
            } else {
                planOrOther.push(td);
            }
        }
        return { decide, periodFill, planOrOther, ack };
    }, [todos, kw]);

    // 合并「我承办推进中 + 承接审核中 + 我已办结归档」为统一的员工个人工作事项台账
    const myLedgerList = useMemo(() => {
        const uname = me?.username;
        if (!uname) return [];
        const map = new Map();
        for (const t of [...(tasks || []), ...(archivedApiTasks || [])]) {
            if (!t || map.has(t.id)) continue;
            const myBranches = (t.branches_summary || []).filter((b) => b.executor === uname);
            const isExec = myBranches.length > 0 || t.executor === uname || (t.line_executors || []).includes(uname);
            if (!isExec) continue;
            const primaryBranch = myBranches.find((b) => b.kind === 'resp') || myBranches[0] || null;
            map.set(t.id, { task: t, branch: primaryBranch });
        }
        return [...map.values()];
    }, [me, tasks, archivedApiTasks]);

    const ledgerCounts = useMemo(() => {
        let active = 0;
        let risk = 0;
        let pendingAccept = 0;
        let archived = 0;
        for (const { task: t, branch: b } of myLedgerList) {
            if (t.stage === 'archived' || b?.line_status === 'archived') {
                archived += 1;
            } else if (t.stage === 'pending_accept') {
                pendingAccept += 1;
            } else {
                active += 1;
                if (isBranchRisk(b, t, today)) risk += 1;
            }
        }
        return {
            all: myLedgerList.length,
            active,
            risk,
            pendingAccept,
            archived,
        };
    }, [myLedgerList, today]);

    const totalTodos = (todos || []).length;

    // 首次加载时若「待我办理」有事项优先展示「待我办理」，否则展示「我的工作台账」；清零后保持当前页签不乱跳
    useEffect(() => {
        if (loading || tab !== null) return;
        const nextTab = totalTodos > 0 ? 'todo' : myLedgerList.length > 0 ? 'ledger' : 'todo';
        setTab(nextTab);
    }, [loading, tab, totalTodos, myLedgerList.length]);

    const effectiveTab = tab || (totalTodos > 0 ? 'todo' : myLedgerList.length > 0 ? 'ledger' : 'todo');

    const catOptions = useMemo(
        () =>
            (cats || [])
                .filter((c) => c.enabled !== false)
                .map((c) => ({ value: String(c.id), label: c.name })),
        [cats],
    );

    const filteredLedger = useMemo(() => {
        const q = kw.trim().toLowerCase();
        return myLedgerList.filter(({ task: t, branch: b }) => {
            const isArch = t.stage === 'archived' || b?.line_status === 'archived';
            if (ledgerStageFilter === 'active' && (isArch || t.stage !== 'active')) return false;
            if (ledgerStageFilter === 'risk' && !isBranchRisk(b, t, today)) return false;
            if (ledgerStageFilter === 'pending_accept' && t.stage !== 'pending_accept') return false;
            if (ledgerStageFilter === 'archived' && !isArch) return false;

            if (ledgerKindFilter === 'resp' && b && b.kind !== 'resp') return false;
            if (ledgerKindFilter === 'coop' && (!b || b.kind !== 'coop')) return false;
            if (ledgerCatFilter && String(t.category_id) !== String(ledgerCatFilter)) return false;

            if (q) {
                const hay = `${t.display_code || ''} ${t.code || ''} ${t.title || ''} ${t.category_name || ''} ${b?.standard || ''} ${b?.progress_note || ''}`.toLowerCase();
                if (!hay.includes(q)) return false;
            }
            return true;
        });
    }, [myLedgerList, ledgerStageFilter, ledgerKindFilter, ledgerCatFilter, kw, today]);

    const handleItemClick = (item) => {
        if (item.kind === 'mr_urge' && item.mreport_id) {
            if (openMReportEditor) {
                openMReportEditor(item.mreport_id);
            } else {
                setJumpMReportId(item.mreport_id);
                onNavigateMReport?.();
            }
            return;
        }
        if (item.task_id) {
            openTask(item.task_id);
        }
    };

    const metricItems = useMemo(
        () => [
            {
                key: 'todo',
                label: '待我办理',
                value: totalTodos,
                tone: totalTodos > 0 ? 'warn' : undefined,
                sub: '本周期应报事项 · 确认标准 · 要求（填后清零，下周期再推）',
                testId: 'sup-exec-kpi-todo',
            },
            {
                key: 'ledger',
                label: '我的工作台账',
                value: myLedgerList.length,
                tone: 'brand',
                sub: `推进中 ${ledgerCounts.active} · 已办结归档 ${ledgerCounts.archived}（支持多维筛选与随时补报）`,
                testId: 'sup-exec-kpi-ledger',
            },
        ],
        [totalTodos, myLedgerList.length, ledgerCounts.active, ledgerCounts.archived],
    );

    if (loading && totalTodos === 0 && myLedgerList.length === 0) {
        return <TableSkeleton rows={5} />;
    }

    const renderLedgerEntryRow = ({ task: t, branch: b }) => {
        const shown = displayCode(t);
        const deptLabel = b ? deptNames?.[b.dept_id] || '' : '';
        const dl = b?.deadline || t.deadline || '';
        const stMeta = b ? resolveBranchStatusMeta(b, t.stage, today) : resolveTaskStatusMeta(t, today);
        const hold = formatHoldSummary(t);
        const isArch = t.stage === 'archived' || b?.line_status === 'archived';
        const canFillNow = t.stage === 'active' && (!b || b.line_status === 'active');

        return (
            <div
                key={`ledger-${t.id}`}
                className="sup-todo-row"
                role="button"
                tabIndex={0}
                data-testid={`sup-undertaken-row-${t.id}`}
                onClick={() => openTask(t.id)}
                onKeyDown={(e) => {
                    if (e.key === 'Enter') openTask(t.id);
                }}
            >
                <div style={{ minWidth: 0, flex: 1, display: 'flex', flexDirection: 'column', gap: 6 }}>
                    <div className="q-cell-title">{t.title}</div>
                    <div className="q-cell-meta" style={{ flexWrap: 'wrap' }}>
                        {shown ? <span className="q-mono">{shown}</span> : null}
                        {t.category_name ? (
                            <>
                                <span>·</span>
                                <span>{t.category_name}</span>
                            </>
                        ) : null}
                        {deptLabel ? (
                            <>
                                <span>·</span>
                                <span>{deptLabel}</span>
                            </>
                        ) : null}
                        {b ? (
                            <>
                                <span>·</span>
                                <Tag>{b.kind === 'coop' ? '配合' : '主办'}</Tag>
                            </>
                        ) : null}
                        {b?.freq ? (
                            <>
                                <span>·</span>
                                <span>{FREQ_LABELS[b.freq] || '按周'}反馈</span>
                            </>
                        ) : null}
                        {dl ? (
                            <>
                                <span>·</span>
                                <span className="q-mono">时限 {dl}</span>
                            </>
                        ) : null}
                        <span>·</span>
                        <StatusDot tone={stMeta.tone} label={stMeta.label} />
                        {b?.progress_pct != null ? (
                            <span className="q-mono" style={{ color: 'var(--q-brand-text)', fontWeight: 600 }}>
                                {Math.round(b.progress_pct)}%
                            </span>
                        ) : null}
                        {hold && !isArch ? (
                            <>
                                <span>·</span>
                                <span>{hold}</span>
                            </>
                        ) : null}
                    </div>
                    {(b?.standard || b?.progress_note) ? (
                        <div className="sup-std-vs-prog sup-std-vs-prog--compact">
                            {b?.standard ? (
                                <div className="sup-std-vs-prog__col">
                                    <span className="sup-std-vs-prog__label">完成标准：</span>
                                    <span>{b.standard}</span>
                                </div>
                            ) : null}
                            {b?.progress_note ? (
                                <div className="sup-std-vs-prog__col sup-std-vs-prog__col--prog">
                                    <span className="sup-std-vs-prog__label">最新进展：</span>
                                    <span>{b.progress_note}</span>
                                </div>
                            ) : null}
                        </div>
                    ) : null}
                </div>
                <div onClick={(e) => e.stopPropagation()} style={{ flexShrink: 0 }}>
                    {canFillNow ? (
                        <Button
                            size="sm"
                            variant="primary"
                            onClick={() => openTask(t.id)}
                            data-testid={`sup-undertaken-fill-${t.id}`}
                        >
                            填报进展
                        </Button>
                    ) : (
                        <Button
                            size="sm"
                            variant="secondary"
                            onClick={() => openTask(t.id)}
                            data-testid={`sup-undertaken-view-${t.id}`}
                        >
                            查看详情
                        </Button>
                    )}
                </div>
            </div>
        );
    };

    const hasFilteredTodos =
        groups.decide.length + groups.periodFill.length + groups.planOrOther.length + groups.ack.length > 0;
    const hasLedgerFilters = Boolean(
        ledgerStageFilter !== 'all' || ledgerKindFilter !== 'all' || ledgerCatFilter || kw,
    );

    return (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 20 }} data-testid="sup-view-body-todo">
            <div style={{ display: 'flex', alignItems: 'flex-end', justifyContent: 'space-between', gap: 16, flexWrap: 'wrap' }}>
                <div>
                    <div style={{ fontSize: 'var(--q-fs-headline)', fontWeight: 600 }}>
                        {greetingNow()}
                        {me?.real_name || me?.username ? `，${me?.real_name || me?.username}` : ''}
                    </div>
                    <div className="q-subtle" style={{ marginTop: 4 }}>
                        {totalTodos === 0
                            ? myLedgerList.length > 0
                                ? `本周期应报与待办已全部清零，个人工作台账共 ${myLedgerList.length} 项事项可随时查阅或主动更新`
                                : '当前所有督办工作均已按期处理完毕'
                            : `当前共有 ${totalTodos} 项本周期应报或待办事项需处理（提交后自动清零，未完结任务将在下一周期首日再次推送）`}
                    </div>
                </div>
                <SearchInput
                    value={kw}
                    onChange={setKw}
                    placeholder="搜索编号（DB-YYYY-NNN）或事项…"
                    style={{ width: 260 }}
                    data-testid="sup-todo-search"
                />
            </div>

            <MetricStrip
                items={metricItems}
                activeKey={effectiveTab}
                onSelect={(k) => setTab(k || 'todo')}
                className="sup-metrics-compact"
                testId="sup-exec-kpis"
            />

            {effectiveTab === 'todo' ? (
                !hasFilteredTodos ? (
                    <EmptyState
                        icon="checkCircle"
                        title={kw ? '未找到匹配的待办事项' : '本周期应报与待办事项已全部清零'}
                        desc={
                            myLedgerList.length > 0
                                ? '本周期填报完成后已自动收起；如需主动补报进展、申请结项或查阅已归档历史，请切换至「我的工作台账」。'
                                : '暂无需要办理的事项，新派单或下一填报周期（周一/月初/季初）将自动推送至此。'
                        }
                        action={
                            myLedgerList.length > 0 ? (
                                <Button size="sm" variant="secondary" onClick={() => setTab('ledger')}>
                                    {`查看我的工作台账（${myLedgerList.length}）`}
                                </Button>
                            ) : null
                        }
                    />
                ) : (
                    <div style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
                        <TodoGroup
                            title="本周期应报事项（按周/月/季定时推送，填报或点无进展后自动清零）"
                            items={groups.periodFill}
                            onItemClick={handleItemClick}
                        />
                        <TodoGroup
                            title="待确认完成标准与承接处理"
                            items={groups.planOrOther}
                            onItemClick={handleItemClick}
                        />
                        <TodoGroup
                            title="待我审核与签批"
                            items={groups.decide}
                            onItemClick={handleItemClick}
                        />
                        <TodoGroup
                            title="待签收领导要求"
                            items={groups.ack}
                            onItemClick={handleItemClick}
                            onQuickAck={ackDirective}
                            ackingId={ackingDirectiveId}
                        />
                    </div>
                )
            ) : (
                <section style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
                    <div className="sup-toolbar">
                        <div className="sup-toolbar__filters">
                            <Segmented
                                items={[
                                    { value: 'all', label: `全部 (${ledgerCounts.all})` },
                                    { value: 'active', label: `推进中 (${ledgerCounts.active})` },
                                    { value: 'risk', label: `临期 / 超期 (${ledgerCounts.risk})` },
                                    ...(ledgerCounts.pendingAccept > 0
                                        ? [{ value: 'pending_accept', label: `承接审核中 (${ledgerCounts.pendingAccept})` }]
                                        : []),
                                    { value: 'archived', label: `已办结归档 (${ledgerCounts.archived})` },
                                ]}
                                value={ledgerStageFilter}
                                onChange={setLedgerStageFilter}
                                testId="sup-exec-ledger-stage"
                            />
                            <Segmented
                                items={[
                                    { value: 'all', label: '全部角色' },
                                    { value: 'resp', label: '我主办' },
                                    { value: 'coop', label: '我配合' },
                                ]}
                                value={ledgerKindFilter}
                                onChange={setLedgerKindFilter}
                                testId="sup-exec-ledger-kind"
                            />
                            <Combobox
                                inline
                                allowClear
                                value={ledgerCatFilter}
                                onChange={(v) => setLedgerCatFilter(v || '')}
                                options={catOptions}
                                placeholder="全部任务类别"
                                testId="sup-exec-ledger-cat"
                            />
                            {hasLedgerFilters ? (
                                <Button
                                    size="sm"
                                    variant="ghost"
                                    onClick={() => {
                                        setLedgerStageFilter('all');
                                        setLedgerKindFilter('all');
                                        setLedgerCatFilter('');
                                        setKw('');
                                    }}
                                >
                                    重置筛选
                                </Button>
                            ) : null}
                        </div>
                    </div>

                    {filteredLedger.length === 0 ? (
                        <EmptyState
                            icon="inbox"
                            title="当前筛选下暂无个人工作事项"
                            desc="可切换上方状态分类、主办/配合角色或清除搜索关键词。"
                        />
                    ) : (
                        <div className="sup-todo-list">
                            {filteredLedger.map((entry) => renderLedgerEntryRow(entry))}
                        </div>
                    )}
                </section>
            )}
        </div>
    );
}
