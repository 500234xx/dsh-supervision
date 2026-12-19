// 个人工作台（v2.5.11：款式 ② 居中骑缝悬浮胶囊桥连体总览条［唯一任务闭环］+ 默认未归档）
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
    Button,
    Combobox,
    EmptyState,
    greetingNow,
    SearchInput,
    Segmented,
    StatusDot,
    TableSkeleton,
    Tag,
    useToast,
} from '@dsh-web/ui';
import { executeBatchTodos, supApi } from '../../app/api.js';
import { useSupData } from '../../app/DataProvider.jsx';
import { countUniqueExpiredTodoTasks, countUniqueTodoTasks, displayCode, formatHoldSummary, stripStandardPrefix, uName } from '../../lib/helpers.js';
import { CycleOverviewStrip } from '../../shared/CycleOverviewStrip.jsx';
import {
    FREQ_LABELS,
    isTaskEffectivelyDone,
    isTaskRespOverdue,
    resolveBranchStatusMeta,
    resolveFlowStage,
    resolveTaskStatusMeta,
    todayIsoCn,
} from '../../lib/status.js';
import { FinishDateRangeFilter, matchesArchiveWindow } from '../../shared/FinishDateRangeFilter.jsx';
import { Pagination, usePagination } from '../../shared/Pagination.jsx';
import { ProgressBadge } from '../../shared/ProgressBadge.jsx';
import { TodoGroup } from './TodoGroup.jsx';

export function TodoView() {
    const toast = useToast();
    const {
        me,
        cats,
        tasks,
        todos,
        weekTodos,
        allTodos,
        deptNames,
        loading,
        refreshTick,
        reload,
        ackingDirectiveId,
        ackDirective,
        ackingNoticeId,
        ackNotice,
        openTask,
    } = useSupData();
    const today = todayIsoCn();

    const [timeScope, setTimeScope] = useState('week'); // 'week' | 'all'
    const [tab, setTab] = useState(null); // 'todo' | 'cycle' | 'risk' | 'ledger'
    const [cycleSubFilter, setCycleSubFilter] = useState('all'); // 'all' | 'undue' | 'done'
    const [kw, setKw] = useState('');
    const [onlyExpiredTodos, setOnlyExpiredTodos] = useState(false);
    const [ledgerStageFilter, setLedgerStageFilter] = useState('all'); // 'all' | 'confirm_change' | 'active' | 'archived'
    const [ledgerCatFilter, setLedgerCatFilter] = useState('');
    const [archiveStatus, setArchiveStatus] = useState('unarchived'); // 'unarchived' | 'archived' | 'all'
    const [finishFrom, setFinishFrom] = useState('');
    const [finishTo, setFinishTo] = useState('');
    const [weekDueTasks, setWeekDueTasks] = useState([]);
    const [allDueTasks, setAllDueTasks] = useState([]);
    const [personalWeekTodos, setPersonalWeekTodos] = useState(null);
    const [personalAllTodos, setPersonalAllTodos] = useState(null);
    const [weekBounds, setWeekBounds] = useState(null);
    const [personalTaskIds, setPersonalTaskIds] = useState(() => new Set());
    const [auxLoaded, setAuxLoaded] = useState(false);
    const [batchBusy, setBatchBusy] = useState(false);

    const loadPersonalAux = useCallback(async () => {
        try {
            const res = await supApi('/cockpit/dataset?scope=personal');
            setWeekDueTasks(res?.week_due_tasks || res?.weekly_tasks || []);
            setAllDueTasks(res?.all_due_tasks || res?.weekly_tasks || []);
            const fbTodos = Array.isArray(res?.todos) ? res.todos : null;
            setPersonalWeekTodos(Array.isArray(res?.week_todos) ? res.week_todos : fbTodos);
            setPersonalAllTodos(Array.isArray(res?.all_todos) ? res.all_todos : fbTodos);
            setWeekBounds(res?.bounds || null);
            setPersonalTaskIds(new Set((res?.tasks || []).map((t) => Number(t.id))));
        } catch (err) {
            setWeekDueTasks([]);
            setAllDueTasks([]);
            setPersonalWeekTodos(null);
            setPersonalAllTodos(null);
            setPersonalTaskIds(new Set());
            toast?.(err?.message || '加载个人应办数据失败', 'danger');
        } finally {
            setAuxLoaded(true);
        }
    }, [toast]);

    useEffect(() => {
        loadPersonalAux();
    }, [loadPersonalAux, refreshTick]);

    const handleBatchTodos = async (specs, scopeLabel) => {
        if (!specs?.length) return;
        setBatchBusy(true);
        try {
            const res = await executeBatchTodos(specs);
            toast?.(`已一键处理「${scopeLabel}」${res?.handled_count ?? specs.length} 项`);
            await reload();
        } catch (err) {
            toast?.(err.message || '批量处理失败', 'danger');
        } finally {
            setBatchBusy(false);
        }
    };

    const scopedTodos = useMemo(() => {
        if (timeScope === 'all') {
            if (Array.isArray(personalAllTodos)) return personalAllTodos;
            return allTodos || todos || [];
        }
        if (Array.isArray(personalWeekTodos)) return personalWeekTodos;
        return weekTodos || todos || [];
    }, [timeScope, personalAllTodos, personalWeekTodos, allTodos, weekTodos, todos]);

    const totalTodoTasks = useMemo(() => countUniqueTodoTasks(scopedTodos), [scopedTodos]);
    const expiredTodoTasks = useMemo(() => countUniqueExpiredTodoTasks(scopedTodos), [scopedTodos]);
    const totalTodos = (scopedTodos || []).length;
    const effectiveOnlyExpired = Boolean(onlyExpiredTodos && expiredTodoTasks > 0);

    const groups = useMemo(() => {
        const returned = [];
        const assign = [];
        const decide = [];
        const periodFill = [];
        const planOrOther = [];
        const ack = [];
        const q = kw.trim().toLowerCase();
        for (const td of scopedTodos || []) {
            if (effectiveOnlyExpired && !td.is_expired) continue;
            if (q) {
                const hay = `${td.display_code || ''} ${td.code || ''} ${td.title || ''} ${td.dept_name || ''}`.toLowerCase();
                if (!hay.includes(q)) continue;
            }
            if (td.kind === 'return_notice') {
                returned.push(td);
            } else if (td.kind === 'branch_assign' || td.kind === 'branch_returned') {
                assign.push(td);
            } else if (td.kind && td.kind.endsWith('_approve')) {
                decide.push(td);
            } else if (td.kind === 'directive') {
                ack.push(td);
            } else if (td.kind === 'report_fill') {
                periodFill.push(td);
            } else {
                planOrOther.push(td);
            }
        }
        return { returned, assign, decide, periodFill, planOrOther, ack };
    }, [scopedTodos, kw, effectiveOnlyExpired]);

    // 个人承办与本人待审/参与事项全量台账（与 /cockpit/dataset?scope=personal 及 todos 严格对齐，避免 dept_head 出现应办 > 全部任务）
    const todoTaskIds = useMemo(
        () => new Set((allTodos || todos || []).map((td) => Number(td.task_id)).filter(Boolean)),
        [allTodos, todos],
    );

    const myLedgerList = useMemo(() => {
        const uname = me?.username;
        if (!uname) return [];
        const map = new Map();
        for (const t of tasks || []) {
            if (!t || map.has(t.id)) continue;
            const myBranches = (t.branches_summary || []).filter((b) => b.executor === uname);
            const isExec = myBranches.length > 0 || t.executor === uname || (t.line_executors || []).includes(uname);
            const inPersonal = personalTaskIds.has(Number(t.id)) || todoTaskIds.has(Number(t.id));
            if (!isExec && !inPersonal) continue;
            const primaryBranch =
                myBranches.find((b) => b.kind === 'resp') ||
                myBranches[0] ||
                (t.branches_summary || []).find((b) => b.kind === 'resp') ||
                null;
            map.set(t.id, { task: t, branch: primaryBranch });
        }
        return [...map.values()];
    }, [me, tasks, personalTaskIds, todoTaskIds]);

    const myOverdueList = useMemo(() => {
        return myLedgerList.filter(({ task: t, branch: b }) => {
            if (isTaskEffectivelyDone(t)) return false;
            if (b) {
                if (b.kind === 'coop') return false;
                return Boolean(b.overdue);
            }
            return isTaskRespOverdue(t);
        });
    }, [myLedgerList]);

    const activeDueTasks = useMemo(
        () => (timeScope === 'all' ? allDueTasks : weekDueTasks) || [],
        [timeScope, allDueTasks, weekDueTasks],
    );

    const personalDueStats = useMemo(() => {
        let done = 0;
        let undue = 0;
        for (const wt of activeDueTasks) {
            if (wt.done) done += 1;
            else undue += 1;
        }
        return { total: activeDueTasks.length, done, undue };
    }, [activeDueTasks]);

    const ledgerCounts = useMemo(() => {
        let confirmChange = 0;
        let active = 0;
        let archived = 0;
        for (const { task: t } of myLedgerList) {
            const fs = resolveFlowStage(t);
            if (fs === 'archived') archived += 1;
            else if (fs === 'confirm_change') confirmChange += 1;
            else active += 1;
        }
        return {
            all: myLedgerList.length,
            unarchived: myLedgerList.length - archived,
            confirmChange,
            active,
            archived,
        };
    }, [myLedgerList]);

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

    const effectiveArchiveStatus =
        effectiveTab === 'risk'
            ? 'unarchived'
            : ledgerStageFilter === 'archived'
              ? 'archived'
              : ledgerStageFilter === 'confirm_change' || ledgerStageFilter === 'active'
                ? 'unarchived'
                : archiveStatus;

    const filteredLedger = useMemo(() => {
        const q = kw.trim().toLowerCase();
        const source = effectiveTab === 'risk' ? myOverdueList : myLedgerList;
        return source.filter(({ task: t, branch: b }) => {
            if (!matchesArchiveWindow(t, { archiveStatus: effectiveArchiveStatus, finishFrom, finishTo })) {
                return false;
            }
            if (effectiveTab === 'ledger') {
                const fs = resolveFlowStage(t);
                if (ledgerStageFilter === 'confirm_change' && fs !== 'confirm_change') return false;
                if (ledgerStageFilter === 'active' && fs !== 'active') return false;
                if (ledgerStageFilter === 'archived' && fs !== 'archived') return false;
            }
            if (ledgerCatFilter && String(t.category_id) !== String(ledgerCatFilter)) return false;

            if (q) {
                const hay = `${t.display_code || ''} ${t.code || ''} ${t.title || ''} ${t.category_name || ''} ${b?.standard || ''} ${b?.progress_note || ''}`.toLowerCase();
                if (!hay.includes(q)) return false;
            }
            return true;
        });
    }, [
        effectiveTab,
        myLedgerList,
        myOverdueList,
        ledgerStageFilter,
        ledgerCatFilter,
        kw,
        effectiveArchiveStatus,
        finishFrom,
        finishTo,
    ]);

    const filteredDueTasks = useMemo(() => {
        const q = kw.trim().toLowerCase();
        return activeDueTasks.filter((wt) => {
            if (cycleSubFilter === 'undue' && wt.done) return false;
            if (cycleSubFilter === 'done' && !wt.done) return false;
            if (ledgerCatFilter && String(wt.category_id) !== String(ledgerCatFilter)) return false;
            if (q) {
                const hay = `${wt.display_code || ''} ${wt.code || ''} ${wt.title || ''} ${wt.category_name || ''}`.toLowerCase();
                if (!hay.includes(q)) return false;
            }
            return true;
        });
    }, [activeDueTasks, cycleSubFilter, ledgerCatFilter, kw]);

    const handleItemClick = (item) => {
        if (item.task_id) {
            openTask(item.task_id);
        }
    };

    const scopePrefix = timeScope === 'all' ? '全量' : '本周';
    const execPendingInDue = useMemo(() => {
        const undueIds = new Set(activeDueTasks.filter((wt) => !wt.done).map((wt) => Number(wt.task_id)));
        const hit = new Set();
        for (const td of scopedTodos || []) {
            if (td.task_id != null && undueIds.has(Number(td.task_id))) {
                hit.add(Number(td.task_id));
            }
        }
        return hit.size;
    }, [activeDueTasks, scopedTodos]);

    const execLedgerPag = usePagination(filteredLedger, {
        defaultPageSize: 15,
        pageSizeOptions: [15, 30, 50],
        resetKey: `${effectiveTab}|${ledgerStageFilter}|${ledgerCatFilter}|${effectiveArchiveStatus}|${finishFrom}|${finishTo}|${kw}`,
    });
    const execCyclePag = usePagination(filteredDueTasks, {
        defaultPageSize: 15,
        pageSizeOptions: [15, 30, 50],
        resetKey: `${timeScope}|${cycleSubFilter}|${ledgerCatFilter}|${kw}`,
    });

    if (loading && totalTodos === 0 && myLedgerList.length === 0) {
        return <TableSkeleton rows={5} />;
    }

    const renderLedgerEntryRow = ({ task: t, branch: b }, idx = 0) => {
        const shown = displayCode(t);
        const deptLabel = b ? deptNames?.[b.dept_id] || '' : '';
        const dl = b?.deadline || t.deadline || '';
        const stMeta = b ? resolveBranchStatusMeta(b, t.stage, today) : resolveTaskStatusMeta(t, today);
        const hold = formatHoldSummary(t);
        const isCoopBranch = b?.kind === 'coop';
        const isArch = t.stage === 'archived' || b?.line_status === 'archived';
        const isMyExec = Boolean(
            me?.username && (b?.executor === me.username || (!b && t.executor === me.username)),
        );
        const canFillNow = isMyExec && !isCoopBranch && t.stage === 'active' && (!b || b.line_status === 'active');

        return (
            <div
                key={`ledger-${t.id}`}
                className="sup-todo-row sup-stagger-item"
                style={{ '--sup-i': idx }}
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
                        {shown ? <span className="sup-meta-seg q-mono">{shown}</span> : null}
                        {t.category_name ? <span className="sup-meta-seg">{t.category_name}</span> : null}
                        {deptLabel ? <span className="sup-meta-seg">{deptLabel}</span> : null}
                        {b ? (
                            <span className="sup-meta-seg">
                                <Tag>{isCoopBranch ? '配合 · 只读' : '主办'}</Tag>
                            </span>
                        ) : null}
                        {!isCoopBranch && b?.freq ? <span className="sup-meta-seg">{FREQ_LABELS[b.freq] || '按周'}反馈</span> : null}
                        {!isCoopBranch && dl ? <span className="sup-meta-seg q-mono">时限 {dl}</span> : null}
                        <span className="sup-meta-seg" style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                            <StatusDot tone={stMeta.tone} label={stMeta.label} />
                            {!isCoopBranch && b?.progress_pct != null ? (
                                <ProgressBadge pct={b.progress_pct} size="sm" />
                            ) : null}
                        </span>
                        {hold && !isArch && !isCoopBranch ? <span className="sup-meta-seg">{hold}</span> : null}
                    </div>
                    {!isCoopBranch && (b?.standard || b?.progress_note) ? (
                        <div className="sup-std-vs-prog sup-std-vs-prog--compact">
                            {b?.standard ? (
                                <div className="sup-std-vs-prog__col">
                                    <span className="sup-std-vs-prog__label">完成标准：</span>
                                    <span>{stripStandardPrefix(b.standard)}</span>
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
        groups.returned.length +
            groups.assign.length +
            groups.decide.length +
            groups.periodFill.length +
            groups.planOrOther.length +
            groups.ack.length >
        0;
    const greetingDisplayName =
        me?.real_name || me?.display_name || (me?.username ? uName(me.username) : '');
    const hasLedgerFilters = Boolean(
        ledgerStageFilter !== 'all' ||
            ledgerCatFilter ||
            archiveStatus !== 'unarchived' ||
            finishFrom ||
            finishTo ||
            kw,
    );

    return (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }} data-testid="sup-view-body-todo">
            <div>
                <div style={{ fontSize: 'var(--q-fs-headline)', fontWeight: 600 }}>
                    {greetingNow()}
                    {greetingDisplayName ? `，${greetingDisplayName}` : ''}
                </div>
                <div className="q-subtle" style={{ marginTop: 4 }}>
                    {totalTodoTasks === 0
                        ? myLedgerList.length > 0
                            ? `当前待办已全部清零，个人承办事项共 ${myLedgerList.length} 项可随时查阅或主动更新`
                            : '当前所有督办工作均已按期处理完毕'
                        : totalTodos > totalTodoTasks
                          ? `当前共有 ${totalTodoTasks} 个待处理任务（含 ${totalTodos} 条支线待办），办完后「已办 / 应办」即时同步更新`
                          : `当前共有 ${totalTodoTasks} 个待处理任务，办完后「已办 / 应办」即时同步更新`}
                </div>
            </div>

            <CycleOverviewStrip
                timeScope={timeScope}
                onTimeScopeChange={setTimeScope}
                weekStart={weekBounds?.week_start}
                weekEnd={weekBounds?.week_end}
                activeKey={effectiveTab}
                pendingTaskCount={totalTodoTasks}
                pendingItemCount={totalTodos}
                expiredTaskCount={expiredTodoTasks}
                pendingSub={totalTodoTasks > 0 ? '本周期应报 · 确认标准 · 审批与要求' : '当前待办已全部清零'}
                dueDone={personalDueStats.done}
                dueTotal={personalDueStats.total}
                duePendingInDue={execPendingInDue}
                dueLoaded={auxLoaded}
                overdueCount={myOverdueList.length}
                overdueSub="个人主办超期未完结"
                totalCount={myLedgerList.length}
                totalSub={`在办 ${ledgerCounts.unarchived} · 已归档 ${ledgerCounts.archived}`}
                onSelectPending={() => setTab('todo')}
                onSelectDue={() => setTab('cycle')}
                onSelectOverdue={() => setTab('risk')}
                onSelectTotal={() => setTab('ledger')}
                testIds={{
                    strip: 'sup-exec-kpis',
                    scope: 'sup-exec-time-scope',
                    scopeWeek: 'sup-exec-scope-week',
                    scopeAll: 'sup-exec-scope-all',
                    pending: 'sup-exec-kpi-todo',
                    due: 'sup-exec-kpi-cycle',
                    overdue: 'sup-exec-kpi-risk',
                    total: 'sup-exec-kpi-ledger',
                }}
            />

            {effectiveTab === 'todo' ? (
                <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
                    {totalTodos > 0 ? (
                        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
                            <div>
                                {expiredTodoTasks > 0 ? (
                                    <Button
                                        size="sm"
                                        variant={effectiveOnlyExpired ? 'primary' : 'secondary'}
                                        onClick={() => setOnlyExpiredTodos((v) => !v)}
                                        data-testid="sup-todo-only-expired-btn"
                                    >
                                        {`仅看已过期（${expiredTodoTasks}）`}
                                    </Button>
                                ) : null}
                            </div>
                            <SearchInput
                                value={kw}
                                onChange={setKw}
                                placeholder="搜索待办事项…"
                                className="sup-search"
                                data-testid="sup-todo-search"
                            />
                        </div>
                    ) : null}
                    {!hasFilteredTodos ? (
                        <EmptyState
                            icon="checkCircle"
                            title={kw || effectiveOnlyExpired ? '未找到匹配的待办事项' : '当前待我处理事项已全部清零'}
                            desc={
                                myLedgerList.length > 0
                                    ? '如需主动更新进展、申请结项或查阅已归档历史，请切换至「全部任务」。'
                                    : '暂无需要办理的事项，新派单、周期填报或专责发起填报时将自动推送至此。'
                            }
                            action={
                                myLedgerList.length > 0 ? (
                                    <Button size="sm" variant="secondary" onClick={() => setTab('ledger')}>
                                        {`查看全部任务（${myLedgerList.length}）`}
                                    </Button>
                                ) : null
                            }
                        />
                    ) : (
                        <div style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
                            <TodoGroup
                                title="退回知晓提醒"
                                items={groups.returned}
                                onItemClick={handleItemClick}
                                onQuickNoticeAck={ackNotice}
                                ackingNoticeId={ackingNoticeId}
                                onBatchHandle={handleBatchTodos}
                                batchBusy={batchBusy}
                                batchLabel="一键全部知晓"
                            />
                            <TodoGroup
                                title="本期填报"
                                items={groups.periodFill}
                                onItemClick={handleItemClick}
                            />
                            <TodoGroup
                                title="标准确认"
                                items={groups.planOrOther}
                                onItemClick={handleItemClick}
                            />
                            <TodoGroup
                                title="待指派与退回重派"
                                items={groups.assign}
                                onItemClick={handleItemClick}
                            />
                            <TodoGroup
                                title="待我审批"
                                items={groups.decide}
                                onItemClick={handleItemClick}
                                onBatchHandle={handleBatchTodos}
                                batchBusy={batchBusy}
                                batchLabel="一键全部通过"
                            />
                            <TodoGroup
                                title="最新要求提醒"
                                items={groups.ack}
                                onItemClick={handleItemClick}
                                onQuickAck={ackDirective}
                                ackingId={ackingDirectiveId}
                                onBatchHandle={handleBatchTodos}
                                batchBusy={batchBusy}
                                batchLabel="一键全部知晓"
                            />
                        </div>
                    )}
                </div>
            ) : effectiveTab === 'cycle' ? (
                <section style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
                    <div className="sup-toolbar">
                        <div className="sup-toolbar__filters">
                            <Segmented
                                items={[
                                    { value: 'all', label: `全部应办 (${personalDueStats.total})` },
                                    { value: 'undue', label: `${scopePrefix}未办 (${personalDueStats.undue})` },
                                    { value: 'done', label: `${scopePrefix}已办 (${personalDueStats.done})` },
                                ]}
                                value={cycleSubFilter}
                                onChange={setCycleSubFilter}
                                testId="sup-exec-cycle-seg"
                            />
                            <Combobox
                                inline
                                allowClear
                                value={ledgerCatFilter}
                                onChange={(v) => setLedgerCatFilter(v || '')}
                                options={catOptions}
                                placeholder="全部任务类别"
                                testId="sup-exec-cycle-cat"
                            />
                            <SearchInput
                                value={kw}
                                onChange={setKw}
                                placeholder="搜索应办事项…"
                                className="sup-search"
                                data-testid="sup-exec-cycle-search"
                            />
                        </div>
                    </div>

                    {filteredDueTasks.length === 0 ? (
                        <EmptyState
                            icon="checkCircle"
                            title={
                                cycleSubFilter === 'undue'
                                    ? `${scopePrefix}应办事项均已完成`
                                    : `当前筛选下暂无${scopePrefix}应办事项`
                            }
                            desc="按周任务每周计入，按月/按季及年度任务在专责发起填报或到期周期自动计入。"
                        />
                    ) : (
                        <>
                            <div className="sup-todo-list" data-testid="sup-exec-cycle-list">
                                {execCyclePag.pageItems.map((wt, idx) => (
                                    <div
                                        key={`exec-wt-${wt.task_id}`}
                                        className="sup-todo-row sup-stagger-item"
                                        style={{ '--sup-i': idx }}
                                        onClick={() => openTask(wt.task_id)}
                                    >
                                        <div style={{ minWidth: 0, flex: 1, display: 'flex', flexDirection: 'column', gap: 6 }}>
                                            <div className="q-cell-title">{wt.title}</div>
                                            <div className="q-cell-meta" style={{ flexWrap: 'wrap' }}>
                                                <span className="sup-meta-seg q-mono">{wt.display_code || wt.code}</span>
                                                {wt.category_name ? <span className="sup-meta-seg">{wt.category_name}</span> : null}
                                                <span className="sup-meta-seg">
                                                    <StatusDot
                                                        tone={wt.done ? 'done' : 'warn'}
                                                        label={
                                                            wt.done
                                                                ? `${scopePrefix}已办（${wt.done_orders}/${wt.total_orders}）`
                                                                : `${scopePrefix}未办（${wt.done_orders}/${wt.total_orders}）`
                                                        }
                                                    />
                                                </span>
                                            </div>
                                            {(wt.orders || []).length > 0 ? (
                                                <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                                                    {wt.orders.map((ord, oIdx) => (
                                                        <Tag key={`${ord.order_type}-${ord.dept_id}-${oIdx}`} tone={ord.done ? 'ok' : 'warn'}>
                                                            {`${ord.order_type}${ord.dept_name ? `·${ord.dept_name}` : ''}：${ord.status_label}`}
                                                        </Tag>
                                                    ))}
                                                </div>
                                            ) : null}
                                        </div>
                                        <div onClick={(e) => e.stopPropagation()} style={{ flexShrink: 0 }}>
                                            <Button
                                                size="sm"
                                                variant={wt.done ? 'secondary' : 'primary'}
                                                onClick={() => openTask(wt.task_id)}
                                            >
                                                {wt.done ? '查看' : '去处理'}
                                            </Button>
                                        </div>
                                    </div>
                                ))}
                            </div>
                            <Pagination
                                total={execCyclePag.total}
                                page={execCyclePag.page}
                                pageSize={execCyclePag.pageSize}
                                pageSizeOptions={execCyclePag.pageSizeOptions}
                                onPageChange={execCyclePag.setPage}
                                onPageSizeChange={execCyclePag.setPageSize}
                                testId="sup-exec-cycle-pagination"
                            />
                        </>
                    )}
                </section>
            ) : (
                <section style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
                    <div className="sup-toolbar">
                        <div className="sup-toolbar__filters">
                            {effectiveTab === 'ledger' ? (
                                <Segmented
                                    items={[
                                        {
                                            value: 'all',
                                            label: `全部 (${archiveStatus === 'unarchived' ? ledgerCounts.unarchived : archiveStatus === 'archived' ? ledgerCounts.archived : ledgerCounts.all})`,
                                        },
                                        { value: 'confirm_change', label: `标准确认/变更 (${ledgerCounts.confirmChange})` },
                                        { value: 'active', label: `常态推进 (${ledgerCounts.active})` },
                                        { value: 'archived', label: `销项归档 (${ledgerCounts.archived})` },
                                    ]}
                                    value={ledgerStageFilter}
                                    onChange={setLedgerStageFilter}
                                    testId="sup-exec-ledger-stage"
                                />
                            ) : null}
                            <Combobox
                                inline
                                allowClear
                                value={ledgerCatFilter}
                                onChange={(v) => setLedgerCatFilter(v || '')}
                                options={catOptions}
                                placeholder="全部任务类别"
                                testId="sup-exec-ledger-cat"
                            />
                            {myLedgerList.length > 0 ? (
                                <SearchInput
                                    value={kw}
                                    onChange={setKw}
                                    placeholder="搜索事项内容…"
                                    className="sup-search"
                                    data-testid="sup-todo-search"
                                />
                            ) : null}
                            {hasLedgerFilters ? (
                                <Button
                                    size="sm"
                                    variant="ghost"
                                    onClick={() => {
                                        setLedgerStageFilter('all');
                                        setLedgerCatFilter('');
                                        setArchiveStatus('unarchived');
                                        setFinishFrom('');
                                        setFinishTo('');
                                        setKw('');
                                    }}
                                >
                                    重置筛选
                                </Button>
                            ) : null}
                        </div>
                    </div>

                    {effectiveTab === 'ledger' ? (
                        <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
                            <FinishDateRangeFilter
                                archiveStatus={effectiveArchiveStatus}
                                onArchiveStatusChange={setArchiveStatus}
                                finishFrom={finishFrom}
                                onFinishFromChange={setFinishFrom}
                                finishTo={finishTo}
                                onFinishToChange={setFinishTo}
                                showArchiveToggle={ledgerStageFilter === 'all'}
                                testId="sup-exec-finish-filter"
                            />
                        </div>
                    ) : null}

                    {filteredLedger.length === 0 ? (
                        <EmptyState
                            icon="inbox"
                            title={effectiveTab === 'risk' ? '当前暂无超期事项' : '当前筛选下暂无个人工作事项'}
                            desc="可切换上方归档状态、任务类别或清除搜索关键词。"
                        />
                    ) : (
                        <>
                            <div className="sup-todo-list">
                                {execLedgerPag.pageItems.map((entry, idx) => renderLedgerEntryRow(entry, idx))}
                            </div>
                            <Pagination
                                total={execLedgerPag.total}
                                page={execLedgerPag.page}
                                pageSize={execLedgerPag.pageSize}
                                pageSizeOptions={execLedgerPag.pageSizeOptions}
                                onPageChange={execLedgerPag.setPage}
                                onPageSizeChange={execLedgerPag.setPageSize}
                                testId="sup-exec-ledger-pagination"
                            />
                        </>
                    )}
                </section>
            )}
        </div>
    );
}
