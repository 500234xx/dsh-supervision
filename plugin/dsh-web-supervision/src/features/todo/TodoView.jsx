// 具体执行人（一线经办）专属单主场：顶部 2 格「待我办理（周期推送·填后清零） | 我的工作台账」
import React, { useEffect, useMemo, useState } from 'react';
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
    useToast,
} from '@dsh-web/ui';
import { executeBatchTodos } from '../../app/api.js';
import { useSupData } from '../../app/DataProvider.jsx';
import { displayCode, formatHoldSummary, stripStandardPrefix, uName } from '../../lib/helpers.js';
import {
    FREQ_LABELS,
    resolveBranchStatusMeta,
    resolveFlowStage,
    resolveTaskStatusMeta,
    todayIsoCn,
} from '../../lib/status.js';
import { FinishDateRangeFilter, matchesArchiveWindow } from '../../shared/FinishDateRangeFilter.jsx';
import { Pagination, usePagination } from '../../shared/Pagination.jsx';
import { TodoGroup } from './TodoGroup.jsx';

export function TodoView() {
    const toast = useToast();
    const {
        me,
        cats,
        tasks,
        todos,
        deptNames,
        loading,
        reload,
        ackingDirectiveId,
        ackDirective,
        ackingNoticeId,
        ackNotice,
        openTask,
        openMReportEditor,
    } = useSupData();
    const today = todayIsoCn();

    const [tab, setTab] = useState(null); // 'todo' | 'ledger'
    const [kw, setKw] = useState('');
    const [ledgerStageFilter, setLedgerStageFilter] = useState('all'); // 'all' | 'confirm_change' | 'active' | 'archived'
    const [ledgerCatFilter, setLedgerCatFilter] = useState('');
    const [windowMode, setWindowMode] = useState('recent30');
    const [finishFrom, setFinishFrom] = useState('');
    const [finishTo, setFinishTo] = useState('');
    const [batchBusy, setBatchBusy] = useState(false);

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

    const groups = useMemo(() => {
        const mreport = [];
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
            if (td.kind === 'mreport_fill') {
                mreport.push(td);
            } else if (td.kind && td.kind.endsWith('_approve')) {
                decide.push(td);
            } else if (td.kind === 'directive' || td.kind === 'return_notice') {
                ack.push(td);
            } else if (td.kind === 'report_fill') {
                periodFill.push(td);
            } else {
                planOrOther.push(td);
            }
        }
        return { mreport, decide, periodFill, planOrOther, ack };
    }, [todos, kw]);

    // 合并「我承办推进中 + 配合知晓 + 我已办结归档」为统一的员工个人工作事项台账
    const myLedgerList = useMemo(() => {
        const uname = me?.username;
        if (!uname) return [];
        const map = new Map();
        for (const t of tasks || []) {
            if (!t || map.has(t.id)) continue;
            const myBranches = (t.branches_summary || []).filter((b) => b.executor === uname);
            const isExec = myBranches.length > 0 || t.executor === uname || (t.line_executors || []).includes(uname);
            if (!isExec) continue;
            const primaryBranch = myBranches.find((b) => b.kind === 'resp') || myBranches[0] || null;
            map.set(t.id, { task: t, branch: primaryBranch });
        }
        return [...map.values()];
    }, [me, tasks]);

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
            confirmChange,
            active,
            archived,
        };
    }, [myLedgerList]);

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
        const effWindow =
            ledgerStageFilter === 'archived' && windowMode === 'recent30' && !finishFrom && !finishTo
                ? 'all'
                : windowMode;
        return myLedgerList.filter(({ task: t, branch: b }) => {
            if (!matchesArchiveWindow(t, { windowMode: effWindow, finishFrom, finishTo }, today)) {
                return false;
            }
            const fs = resolveFlowStage(t);
            if (ledgerStageFilter === 'confirm_change' && fs !== 'confirm_change') return false;
            if (ledgerStageFilter === 'active' && fs !== 'active') return false;
            if (ledgerStageFilter === 'archived' && fs !== 'archived') return false;

            if (ledgerCatFilter && String(t.category_id) !== String(ledgerCatFilter)) return false;

            if (q) {
                const hay = `${t.display_code || ''} ${t.code || ''} ${t.title || ''} ${t.category_name || ''} ${b?.standard || ''} ${b?.progress_note || ''}`.toLowerCase();
                if (!hay.includes(q)) return false;
            }
            return true;
        });
    }, [myLedgerList, ledgerStageFilter, ledgerCatFilter, kw, windowMode, finishFrom, finishTo, today]);

    const handleItemClick = (item) => {
        if (item.kind === 'mreport_fill' && item.mreport_id) {
            openMReportEditor?.(item.mreport_id);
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

    const renderLedgerEntryRow = ({ task: t, branch: b }, idx = 0) => {
        const shown = displayCode(t);
        const deptLabel = b ? deptNames?.[b.dept_id] || '' : '';
        const dl = b?.deadline || t.deadline || '';
        const stMeta = b ? resolveBranchStatusMeta(b, t.stage, today) : resolveTaskStatusMeta(t, today);
        const hold = formatHoldSummary(t);
        const isCoopBranch = b?.kind === 'coop';
        const isArch = t.stage === 'archived' || b?.line_status === 'archived';
        const canFillNow = !isCoopBranch && t.stage === 'active' && (!b || b.line_status === 'active');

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
                        <span className="sup-meta-seg">
                            <StatusDot tone={stMeta.tone} label={stMeta.label} />
                            {!isCoopBranch && b?.progress_pct != null ? (
                                <span className="q-mono" style={{ color: 'var(--q-brand-text)', fontWeight: 600 }}>
                                    {Math.round(b.progress_pct)}%
                                </span>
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
        groups.mreport.length + groups.decide.length + groups.periodFill.length + groups.planOrOther.length + groups.ack.length > 0;
    const greetingDisplayName =
        me?.real_name || me?.display_name || (me?.username ? uName(me.username) : '');
    const hasLedgerFilters = Boolean(
        ledgerStageFilter !== 'all' ||
            ledgerCatFilter ||
            finishFrom ||
            finishTo ||
            kw,
    );

    const execLedgerPag = usePagination(filteredLedger, {
        defaultPageSize: 15,
        pageSizeOptions: [15, 30, 50],
        resetKey: `${ledgerStageFilter}|${ledgerCatFilter}|${windowMode}|${finishFrom}|${finishTo}|${kw}`,
    });

    return (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 20 }} data-testid="sup-view-body-todo">
            <div style={{ display: 'flex', alignItems: 'flex-end', justifyContent: 'space-between', gap: 16, flexWrap: 'wrap' }}>
                <div>
                    <div style={{ fontSize: 'var(--q-fs-headline)', fontWeight: 600 }}>
                        {greetingNow()}
                        {greetingDisplayName ? `，${greetingDisplayName}` : ''}
                    </div>
                    <div className="q-subtle" style={{ marginTop: 4 }}>
                        {totalTodos === 0
                            ? myLedgerList.length > 0
                                ? `本周期应报与待办已全部清零，个人工作台账共 ${myLedgerList.length} 项事项可随时查阅或主动更新`
                                : '当前所有督办工作均已按期处理完毕'
                            : `当前共有 ${totalTodos} 项本周期应报或待办事项需处理（提交后自动清零，未完结任务将在下一周期首日再次推送）`}
                    </div>
                </div>
            </div>

            <MetricStrip
                items={metricItems}
                activeKey={effectiveTab}
                onSelect={(k) => setTab(k || 'todo')}
                className="sup-metrics-compact"
                testId="sup-exec-kpis"
            />

            {effectiveTab === 'todo' ? (
                <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
                    {totalTodos > 0 ? (
                        <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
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
                                title="月报填写通知"
                                items={groups.mreport}
                                onItemClick={handleItemClick}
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
                                title="待我审批"
                                items={groups.decide}
                                onItemClick={handleItemClick}
                                onBatchHandle={handleBatchTodos}
                                batchBusy={batchBusy}
                                batchLabel="一键全部通过"
                            />
                            <TodoGroup
                                title="知晓提醒"
                                items={groups.ack}
                                onItemClick={handleItemClick}
                                onQuickAck={ackDirective}
                                ackingId={ackingDirectiveId}
                                onQuickNoticeAck={ackNotice}
                                ackingNoticeId={ackingNoticeId}
                                onBatchHandle={handleBatchTodos}
                                batchBusy={batchBusy}
                                batchLabel="一键全部知晓"
                            />
                        </div>
                    )}
                </div>
            ) : (
                <section style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
                    <div className="sup-toolbar">
                        <div className="sup-toolbar__filters">
                            <Segmented
                                items={[
                                    { value: 'all', label: `全部 (${ledgerCounts.all})` },
                                    { value: 'confirm_change', label: `标准确认/变更 (${ledgerCounts.confirmChange})` },
                                    { value: 'active', label: `常态推进 (${ledgerCounts.active})` },
                                    { value: 'archived', label: `销项归档 (${ledgerCounts.archived})` },
                                ]}
                                value={ledgerStageFilter}
                                onChange={setLedgerStageFilter}
                                testId="sup-exec-ledger-stage"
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
                                        setWindowMode('recent30');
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

                    <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
                        <FinishDateRangeFilter
                            windowMode={ledgerStageFilter === 'archived' && !finishFrom && !finishTo ? 'all' : windowMode}
                            onWindowModeChange={setWindowMode}
                            finishFrom={finishFrom}
                            onFinishFromChange={setFinishFrom}
                            finishTo={finishTo}
                            onFinishToChange={setFinishTo}
                            showWindowToggle={ledgerStageFilter !== 'archived'}
                            testId="sup-exec-finish-filter"
                        />
                    </div>

                    {filteredLedger.length === 0 ? (
                        <EmptyState
                            icon="inbox"
                            title="当前筛选下暂无个人工作事项"
                            desc="可切换上方状态分类、任务类别或清除搜索关键词。"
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
