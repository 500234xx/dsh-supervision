// 部门工作台（v2.5.11：款式 ② 居中骑缝悬浮胶囊桥连体总览条 + 类别筛选与一键代办 + 默认未归档 + 唯一「导出台账」直下）
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
    Button,
    CheckControl,
    Combobox,
    DataTable,
    EmptyState,
    SearchInput,
    Segmented,
    StatusDot,
    TableSkeleton,
    Tag,
    useToast,
} from '@dsh-web/ui';
import { useSupData } from '../../app/DataProvider.jsx';
import { buildSupDownloadUrl, executeBatchTodos, supApi } from '../../app/api.js';
import { countUniqueExpiredTodoTasks, countUniqueTodoTasks, displayCode, formatHoldSummary, stripStandardPrefix, uName } from '../../lib/helpers.js';
import { CycleOverviewStrip } from '../../shared/CycleOverviewStrip.jsx';
import {
    daysUntil,
    isBranchEffectivelyDone,
    isTaskEffectivelyDone,
    isTaskRespOverdue,
    resolveBranchStatusMeta,
    resolveFlowStage,
    resolveTaskStatusMeta,
    todayIsoCn,
} from '../../lib/status.js';
import {
    buildUnifiedExportQueryParams,
    FinishDateRangeFilter,
    matchesArchiveWindow,
} from '../../shared/FinishDateRangeFilter.jsx';
import { Pagination, usePagination } from '../../shared/Pagination.jsx';
import { ProgressBadge } from '../../shared/ProgressBadge.jsx';
import { TodoGroup } from '../todo/TodoGroup.jsx';

export function DeptHomeView() {
    const {
        me,
        cats,
        tasks,
        todos,
        weekTodos,
        allTodos,
        depts,
        loading,
        reload,
        refreshTick,
        ackingDirectiveId,
        ackDirective,
        ackingNoticeId,
        ackNotice,
        openTask,
    } = useSupData();
    const toast = useToast();
    const today = todayIsoCn();

    const managedDeptIds = useMemo(() => {
        const ids = new Set([
            ...(me?.dept_head_of || []),
            ...(me?.dept_admin_of || []),
            ...(me?.supervisor_dept_ids || []),
            ...(me?.supervisor_head_of || []),
        ]);
        if (ids.size === 0) {
            for (const d of me?.member_dept_ids || []) ids.add(d);
        }
        return [...ids].map(Number);
    }, [me]);

    const [selectedDeptId, setSelectedDeptId] = useState('');
    const [timeScope, setTimeScope] = useState('week'); // 'week' | 'all'
    const [tab, setTab] = useState(null); // 'todo' | 'cycle' | 'risk' | 'all'
    const [cycleSubFilter, setCycleSubFilter] = useState('all'); // 'all' | 'undue' | 'done'
    const [catFilter, setCatFilter] = useState('');
    const [stageFilter, setStageFilter] = useState('all'); // 'all' | 'confirm_change' | 'active' | 'archived'
    const [kindFilter, setKindFilter] = useState('all'); // 'all' | 'resp' | 'coop'
    const [archiveStatus, setArchiveStatus] = useState('unarchived'); // 'unarchived' | 'archived' | 'all'
    const [finishFrom, setFinishFrom] = useState('');
    const [finishTo, setFinishTo] = useState('');
    const [kw, setKw] = useState('');
    const [execFilter, setExecFilter] = useState('');
    const [weekDueTasks, setWeekDueTasks] = useState([]);
    const [allDueTasks, setAllDueTasks] = useState([]);
    const [deptWeekTodos, setDeptWeekTodos] = useState(null);
    const [deptAllTodos, setDeptAllTodos] = useState(null);
    const [weekBounds, setWeekBounds] = useState(null);
    const [deptAuxLoaded, setDeptAuxLoaded] = useState(false);
    const [selectedIds, setSelectedIds] = useState(() => new Set());
    const [batchBusy, setBatchBusy] = useState(false);

    const activeDeptSet = useMemo(() => {
        if (selectedDeptId) return new Set([Number(selectedDeptId)]);
        return new Set(managedDeptIds);
    }, [selectedDeptId, managedDeptIds]);

    const primaryDeptId = selectedDeptId ? Number(selectedDeptId) : managedDeptIds[0] || null;

    const loadDeptAux = useCallback(async () => {
        if (!primaryDeptId) {
            setDeptAuxLoaded(true);
            return;
        }
        try {
            const qs = selectedDeptId
                ? `/cockpit/dataset?scope=dept&dept_id=${encodeURIComponent(selectedDeptId)}`
                : '/cockpit/dataset?scope=dept';
            const ckRes = await supApi(qs);
            setWeekDueTasks(ckRes?.week_due_tasks || ckRes?.weekly_tasks || []);
            setAllDueTasks(ckRes?.all_due_tasks || ckRes?.weekly_tasks || []);
            const fallbackTodos = Array.isArray(ckRes?.todos) ? ckRes.todos : [];
            setDeptWeekTodos(Array.isArray(ckRes?.week_todos) ? ckRes.week_todos : fallbackTodos);
            setDeptAllTodos(Array.isArray(ckRes?.all_todos) ? ckRes.all_todos : fallbackTodos);
            setWeekBounds(ckRes?.bounds || null);
        } catch (err) {
            setWeekDueTasks([]);
            setAllDueTasks([]);
            setDeptWeekTodos(null);
            setDeptAllTodos(null);
            toast?.(err?.message || '加载应办数据失败', 'danger');
        } finally {
            setDeptAuxLoaded(true);
        }
    }, [primaryDeptId, selectedDeptId, toast]);

    useEffect(() => {
        loadDeptAux();
    }, [loadDeptAux, refreshTick]);

    const allDeptTasks = useMemo(
        () =>
            (tasks || []).filter((t) => {
                const inResp = (t.dept_ids || []).some((did) => activeDeptSet.has(Number(did)));
                const inCoop = (t.coop_ids || []).some((did) => activeDeptSet.has(Number(did)));
                return inResp || inCoop;
            }),
        [tasks, activeDeptSet],
    );

    const deptTaskIdLookup = useMemo(() => new Set(allDeptTasks.map((t) => Number(t.id))), [allDeptTasks]);

    const deptTodos = useMemo(() => {
        const src =
            timeScope === 'all'
                ? Array.isArray(deptAllTodos)
                    ? deptAllTodos
                    : allTodos || todos || []
                : Array.isArray(deptWeekTodos)
                  ? deptWeekTodos
                  : weekTodos || todos || [];
        return src.filter((td) => {
            if (td.dept_id) {
                return activeDeptSet.has(Number(td.dept_id));
            }
            if (td.task_id != null) {
                return deptTaskIdLookup.has(Number(td.task_id));
            }
            return true;
        });
    }, [timeScope, deptWeekTodos, deptAllTodos, weekTodos, allTodos, todos, activeDeptSet, deptTaskIdLookup]);

    const deptTodoTaskIds = useMemo(
        () => new Set(deptTodos.map((td) => Number(td.task_id)).filter(Boolean)),
        [deptTodos],
    );

    const scopedWeeklyTasks = useMemo(() => {
        const rawDue = timeScope === 'all' ? allDueTasks : weekDueTasks;
        return (rawDue || [])
            .map((wt) => {
                const deptOrders = (wt.orders || []).filter(
                    (o) => Number(o.dept_id || 0) === 0 || activeDeptSet.has(Number(o.dept_id)),
                );
                const matchesRespDept = (wt.resp_dept_ids || []).some((did) =>
                    activeDeptSet.has(Number(did)),
                );
                const hasDeptTodo = deptTodoTaskIds.has(Number(wt.task_id));
                if (!matchesRespDept && deptOrders.length === 0 && !hasDeptTodo) return null;
                const effOrders = deptOrders.length > 0 ? deptOrders : wt.orders || [];
                const isDone =
                    !hasDeptTodo &&
                    (effOrders.length > 0 ? effOrders.every((o) => o.done) : Boolean(wt.done));
                return {
                    ...wt,
                    scoped_orders: effOrders,
                    scoped_done: isDone,
                };
            })
            .filter(Boolean);
    }, [timeScope, weekDueTasks, allDueTasks, activeDeptSet, deptTodoTaskIds]);

    const cycleStats = useMemo(() => {
        let done = 0;
        let undue = 0;
        for (const wt of scopedWeeklyTasks) {
            if (wt.scoped_done) done += 1;
            else undue += 1;
        }
        return { total: scopedWeeklyTasks.length, done, undue };
    }, [scopedWeeklyTasks]);

    const riskTasks = useMemo(() => {
        return allDeptTasks.filter((t) => {
            if (isTaskEffectivelyDone(t)) return false;
            const myBrs = (t.branches_summary || []).filter(
                (b) => b.kind === 'resp' && activeDeptSet.has(Number(b.dept_id)),
            );
            if (myBrs.length === 0) return false;
            const branchRisk = myBrs.some((b) => {
                if (isBranchEffectivelyDone(b, t)) return false;
                if (b.overdue === true) return true;
                if (b.report_status === '延期' || b.report_status === '滞后' || b.score === '未完成') return true;
                return false;
            });
            if (branchRisk) return true;
            return isTaskRespOverdue(t);
        });
    }, [allDeptTasks, activeDeptSet]);

    useEffect(() => {
        if (!deptAuxLoaded || tab !== null) return;
        const nextTab = deptTodos.length > 0 ? 'todo' : cycleStats.undue > 0 ? 'cycle' : 'all';
        setTab(nextTab);
    }, [deptAuxLoaded, tab, deptTodos.length, cycleStats.undue]);

    const effectiveTab = tab || (deptTodos.length > 0 ? 'todo' : cycleStats.undue > 0 ? 'cycle' : 'all');

    const executorOptions = useMemo(() => {
        const seen = new Set();
        let hasUnassigned = false;
        for (const t of allDeptTasks) {
            for (const b of t.branches_summary || []) {
                if (!activeDeptSet.has(Number(b.dept_id))) continue;
                if (b.executor) seen.add(b.executor);
                else hasUnassigned = true;
            }
        }
        const opts = [...seen]
            .map((u) => ({ value: u, label: uName(u) }))
            .sort((a, b) => a.label.localeCompare(b.label, 'zh-CN'));
        if (hasUnassigned) opts.unshift({ value: '__unassigned__', label: '待指派执行人' });
        return opts;
    }, [allDeptTasks, activeDeptSet]);

    const catOptions = useMemo(
        () =>
            (cats || [])
                .filter((c) => c.enabled !== false)
                .map((c) => ({ value: String(c.id), label: c.name })),
        [cats],
    );

    const allDeptCounts = useMemo(() => {
        let archived = 0;
        for (const t of allDeptTasks) {
            if (isTaskEffectivelyDone(t)) archived += 1;
        }
        return {
            total: allDeptTasks.length,
            unarchived: allDeptTasks.length - archived,
            archived,
        };
    }, [allDeptTasks]);

    const effectiveArchiveStatus =
        effectiveTab === 'risk'
            ? 'unarchived'
            : stageFilter === 'archived'
              ? 'archived'
              : stageFilter === 'confirm_change' || stageFilter === 'active'
                ? 'unarchived'
                : archiveStatus;

    const filteredTaskRows = useMemo(() => {
        const q = kw.trim().toLowerCase();
        const source = effectiveTab === 'risk' ? riskTasks : allDeptTasks;
        return source.filter((t) => {
            if (!matchesArchiveWindow(t, { archiveStatus: effectiveArchiveStatus, finishFrom, finishTo })) {
                return false;
            }
            if (catFilter && String(t.category_id) !== String(catFilter)) {
                return false;
            }
            if (effectiveTab === 'all') {
                const fs = resolveFlowStage(t);
                if (stageFilter === 'confirm_change' && fs !== 'confirm_change') return false;
                if (stageFilter === 'active' && fs !== 'active') return false;
                if (stageFilter === 'archived' && fs !== 'archived') return false;

                if (kindFilter === 'resp' && !(t.dept_ids || []).some((did) => activeDeptSet.has(Number(did)))) {
                    return false;
                }
                if (kindFilter === 'coop' && !(t.coop_ids || []).some((did) => activeDeptSet.has(Number(did)))) {
                    return false;
                }
            }
            if (execFilter) {
                const myBrs = (t.branches_summary || []).filter((b) => activeDeptSet.has(Number(b.dept_id)));
                const hit = myBrs.some((b) => (b.executor || '__unassigned__') === execFilter);
                if (!hit) return false;
            }
            if (q) {
                const hay = `${t.display_code || ''} ${t.code || ''} ${t.title || ''} ${t.category_name || ''}`.toLowerCase();
                if (!hay.includes(q)) return false;
            }
            return true;
        });
    }, [
        effectiveTab,
        allDeptTasks,
        riskTasks,
        catFilter,
        stageFilter,
        kindFilter,
        effectiveArchiveStatus,
        finishFrom,
        finishTo,
        execFilter,
        kw,
        activeDeptSet,
    ]);

    const filteredWeeklyRows = useMemo(() => {
        const q = kw.trim().toLowerCase();
        return scopedWeeklyTasks.filter((wt) => {
            if (cycleSubFilter === 'undue' && wt.scoped_done) return false;
            if (cycleSubFilter === 'done' && !wt.scoped_done) return false;
            if (catFilter && String(wt.category_id) !== String(catFilter)) return false;
            if (q) {
                const hay = `${wt.display_code || ''} ${wt.code || ''} ${wt.title || ''} ${wt.category_name || ''}`.toLowerCase();
                if (!hay.includes(q)) return false;
            }
            return true;
        });
    }, [scopedWeeklyTasks, cycleSubFilter, catFilter, kw]);

    const [onlyExpiredTodos, setOnlyExpiredTodos] = useState(false);

    const deptExpiredTodoCount = useMemo(
        () => countUniqueExpiredTodoTasks(deptTodos),
        [deptTodos],
    );
    const effectiveOnlyExpiredTodos = Boolean(onlyExpiredTodos && deptExpiredTodoCount > 0);

    const filteredTodos = useMemo(() => {
        const q = kw.trim().toLowerCase();
        return deptTodos.filter((td) => {
            if (effectiveOnlyExpiredTodos && !td.is_expired) return false;
            if (!q) return true;
            return `${td.display_code || ''} ${td.code || ''} ${td.title || ''} ${td.dept_name || ''}`.toLowerCase().includes(q);
        });
    }, [deptTodos, kw, effectiveOnlyExpiredTodos]);

    const todoGroups = useMemo(() => {
        const returned = [];
        const assign = [];
        const approve = [];
        const fill = [];
        const other = [];
        for (const td of filteredTodos) {
            if (td.kind === 'return_notice') returned.push(td);
            else if (td.kind === 'branch_assign') assign.push(td);
            else if (td.kind && td.kind.endsWith('_approve')) approve.push(td);
            else if (td.kind === 'directive') other.push(td);
            else fill.push(td);
        }
        return { returned, assign, approve, fill, other };
    }, [filteredTodos]);

    const handleTodoClick = (item) => {
        if (item.task_id) openTask(item.task_id);
    };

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

    const deptTodoKindByTask = useMemo(() => {
        const map = new Map();
        for (const td of deptTodos || []) {
            const tid = Number(td.task_id);
            if (!tid) continue;
            if (!map.has(tid)) map.set(tid, new Set());
            if (td.kind) map.get(tid).add(td.kind);
        }
        return map;
    }, [deptTodos]);
    const deptTaskIdSet = useMemo(() => new Set(allDeptTasks.map((t) => t.id)), [allDeptTasks]);
    const validSelectedIds = useMemo(() => {
        const next = new Set();
        for (const id of selectedIds) {
            if (deptTaskIdSet.has(id)) next.add(id);
        }
        return next;
    }, [deptTaskIdSet, selectedIds]);

    const deptTasksPag = usePagination(filteredTaskRows, {
        defaultPageSize: 20,
        pageSizeOptions: [20, 50, 100],
        resetKey: `${effectiveTab}|${selectedDeptId}|${catFilter}|${stageFilter}|${kindFilter}|${effectiveArchiveStatus}|${finishFrom}|${finishTo}|${execFilter}|${kw}`,
    });
    const deptCyclePag = usePagination(filteredWeeklyRows, {
        defaultPageSize: 15,
        pageSizeOptions: [15, 30, 50],
        resetKey: `${selectedDeptId}|${timeScope}|${catFilter}|${cycleSubFilter}|${kw}`,
    });

    const filteredRowIds = useMemo(
        () => deptTasksPag.pageItems.map((r) => r.id),
        [deptTasksPag.pageItems],
    );
    const allFilteredSelected = Boolean(
        filteredRowIds.length > 0 && filteredRowIds.every((id) => validSelectedIds.has(id)),
    );
    const someFilteredSelected = Boolean(
        filteredRowIds.length > 0 && filteredRowIds.some((id) => validSelectedIds.has(id)),
    );

    const toggleSelectOne = (id, checked) => {
        setSelectedIds((prev) => {
            const next = new Set(prev);
            if (checked) next.add(id);
            else next.delete(id);
            return next;
        });
    };

    const toggleSelectAll = (checked, rowIds) => {
        setSelectedIds((prev) => {
            const next = new Set(prev);
            for (const id of rowIds) {
                if (checked) next.add(id);
                else next.delete(id);
            }
            return next;
        });
    };

    const handleExportUnified = () => {
        const isTableTab = effectiveTab === 'all' || effectiveTab === 'risk';
        const targetRows = isTableTab ? filteredTaskRows : allDeptTasks;
        if (validSelectedIds.size === 0 && targetRows.length === 0) {
            toast?.('当前筛选结果为空，暂无可导出的任务', 'warn');
            return;
        }
        const hasActiveFilter = Boolean(
            isTableTab &&
                (effectiveTab === 'risk' ||
                    kw ||
                    catFilter ||
                    execFilter ||
                    stageFilter !== 'all' ||
                    kindFilter !== 'all' ||
                    finishFrom ||
                    finishTo ||
                    effectiveArchiveStatus !== 'all'),
        );
        const qs = buildUnifiedExportQueryParams({
            scope: 'dept',
            catFilter: catFilter || 'all',
            deptId: selectedDeptId,
            archiveStatus: effectiveArchiveStatus,
            selectedIds: validSelectedIds,
            filteredRows: targetRows,
            hasActiveFilter,
        });
        window.open(buildSupDownloadUrl(`/export/tasks${qs}`), '_blank', 'noopener');
    };

    const scopePrefix = timeScope === 'all' ? '全量' : '本周';
    const deptTodoTaskCount = useMemo(() => countUniqueTodoTasks(deptTodos), [deptTodos]);
    const deptPendingInDue = useMemo(() => {
        const undueIds = new Set(scopedWeeklyTasks.filter((wt) => !wt.scoped_done).map((wt) => Number(wt.task_id)));
        const hit = new Set();
        for (const td of deptTodos || []) {
            if (td.task_id != null && undueIds.has(Number(td.task_id))) {
                hit.add(Number(td.task_id));
            }
        }
        return hit.size;
    }, [scopedWeeklyTasks, deptTodos]);

    const columns = useMemo(
        () => [
            {
                key: 'select',
                className: 'q-col-check',
                width: 40,
                title: (
                    <div
                        className="sup-check-cell"
                        onClick={(e) => e.stopPropagation()}
                        title="全选当前筛选结果用于导出台账"
                    >
                        <CheckControl
                            checked={allFilteredSelected}
                            indeterminate={someFilteredSelected && !allFilteredSelected}
                            onChange={(val) => toggleSelectAll(val, filteredRowIds)}
                            label="全选当前本部门列表任务"
                            testId="sup-dept-select-all"
                        />
                    </div>
                ),
                render: (row) => {
                    const checked = Boolean(validSelectedIds.has(row.id));
                    return (
                        <div className="sup-check-cell" onClick={(e) => e.stopPropagation()}>
                            <CheckControl
                                checked={checked}
                                onChange={(val) => toggleSelectOne(row.id, val)}
                                label={`选择任务 ${displayCode(row)}`}
                                testId={`sup-dept-sel-${row.id}`}
                            />
                        </div>
                    );
                },
            },
            {
                key: 'title',
                title: '事项',
                className: 'q-col-main',
                minWidth: 280,
                render: (row) => {
                    const shown = displayCode(row);
                    const myBrs = (row.branches_summary || []).filter((b) => activeDeptSet.has(Number(b.dept_id)));
                    const b = myBrs[0];
                    return (
                        <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
                            <div className="q-cell-title">{row.title}</div>
                            <div className="q-cell-meta">
                                <span className="sup-meta-seg q-mono">{shown}</span>
                                {row.category_name ? <span className="sup-meta-seg">{row.category_name}</span> : null}
                            </div>
                            {b?.standard ? (
                                <div className="q-subtle" style={{ fontSize: 'var(--q-fs-caption)' }}>
                                    {`完成标准：${stripStandardPrefix(b.standard)}`}
                                </div>
                            ) : null}
                        </div>
                    );
                },
            },
            {
                key: 'branch',
                title: '本部门支线与执行人',
                width: '24%',
                render: (row) => {
                    const myBrs = (row.branches_summary || []).filter((b) => activeDeptSet.has(Number(b.dept_id)));
                    if (myBrs.length === 0) return <span className="q-muted">—</span>;
                    return (
                        <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                            {myBrs.map((b, bIdx) => {
                                const brMeta = resolveBranchStatusMeta(b, row.stage, today);
                                const dName = myBrs.length > 1
                                    ? (depts || []).find((d) => Number(d.id) === Number(b.dept_id))?.name || ''
                                    : '';
                                return (
                                    <div key={`${b.dept_id}-${b.kind}-${bIdx}`} style={{ display: 'flex', flexDirection: 'column', gap: 3 }}>
                                        <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
                                            {dName ? <span style={{ fontWeight: 500 }}>{dName}</span> : null}
                                            <Tag>{b.kind === 'coop' ? '配合' : '主办'}</Tag>
                                            {b.kind === 'coop' ? (
                                                <span className="q-subtle">仅展示</span>
                                            ) : (
                                                <span>{b.executor ? uName(b.executor) : '待指派'}</span>
                                            )}
                                        </div>
                                        {b.kind !== 'coop' ? (
                                            <div className="q-cell-meta">
                                                <span className="sup-meta-seg">
                                                    <StatusDot tone={brMeta.tone} label={brMeta.label} />
                                                </span>
                                                {b.progress_pct != null ? (
                                                    <span className="sup-meta-seg">
                                                        <ProgressBadge pct={b.progress_pct} size="sm" />
                                                    </span>
                                                ) : null}
                                            </div>
                                        ) : null}
                                    </div>
                                );
                            })}
                        </div>
                    );
                },
            },
            {
                key: 'deadline',
                title: '支线时限',
                className: 'sup-col-date',
                priority: 2,
                width: '14%',
                render: (row) => {
                    const myBrs = (row.branches_summary || []).filter((b) => activeDeptSet.has(Number(b.dept_id)));
                    const dl = myBrs[0]?.deadline || row.deadline;
                    if (!dl) return <span className="q-muted">—</span>;
                    const diff = isTaskEffectivelyDone(row) ? null : daysUntil(dl, today);
                    let sub = '';
                    if (diff != null) {
                        if (diff < 0) sub = `超期 ${Math.abs(diff)} 天`;
                        else if (diff === 0) sub = '今日到期';
                        else if (diff <= 7) sub = `剩 ${diff} 天`;
                    }
                    return (
                        <div>
                            <div className="q-mono q-nowrap">{dl}</div>
                            {sub ? <div className="q-cell-meta q-nowrap">{sub}</div> : null}
                        </div>
                    );
                },
            },
            {
                key: 'status',
                title: '整单状态与当前环节',
                className: 'sup-col-status',
                priority: 3,
                width: '20%',
                render: (row) => {
                    const st = resolveTaskStatusMeta(row, today);
                    const hold = formatHoldSummary(row);
                    return (
                        <div style={{ display: 'flex', flexDirection: 'column', gap: 3 }}>
                            <StatusDot tone={st.tone} label={st.label} />
                            {hold ? <div className="q-cell-meta">{hold}</div> : null}
                        </div>
                    );
                },
            },
            {
                key: 'actions',
                title: '操作',
                width: 112,
                isActions: true,
                alwaysShowActions: true,
                render: (row) => {
                    const myBrs = (row.branches_summary || []).filter((b) => activeDeptSet.has(Number(b.dept_id)));
                    const respBrs = myBrs.filter((b) => b.kind === 'resp');
                    const kinds = deptTodoKindByTask.get(Number(row.id));
                    const hasApprove = Boolean(kinds && [...kinds].some((k) => k.endsWith('_approve')));
                    const needAssign = respBrs.some((b) => b.line_status === 'pending_assign');
                    const isMyExecFill =
                        Boolean(me?.username) &&
                        respBrs.some((b) => b.executor === me.username && row.stage === 'active' && b.line_status === 'active');
                    const canProxyFill = respBrs.some((b) => row.stage === 'active' && b.line_status === 'active');
                    const ctaLabel = hasApprove
                        ? '去审批'
                        : needAssign
                          ? '去指派'
                          : isMyExecFill
                            ? '去填报'
                            : canProxyFill
                              ? '代办'
                              : row.held_info?.is_me
                                ? '去处理'
                                : '查看';
                    const isPrimary = Boolean(hasApprove || needAssign || row.held_info?.is_me);
                    return (
                        <div className="q-actions" onClick={(e) => e.stopPropagation()}>
                            <Button
                                size="sm"
                                variant={isPrimary ? 'primary' : 'secondary'}
                                onClick={() => openTask(row.id)}
                                data-testid={`sup-dept-act-${row.id}`}
                            >
                                {ctaLabel}
                            </Button>
                        </div>
                    );
                },
            },
        ],
        [activeDeptSet, depts, deptTodoKindByTask, me?.username, today, openTask, allFilteredSelected, someFilteredSelected, filteredRowIds, validSelectedIds],
    );

    if (loading && (tasks || []).length === 0 && (todos || []).length === 0) {
        return <TableSkeleton rows={5} />;
    }

    const managedDeptOptions = (depts || [])
        .filter((d) => managedDeptIds.includes(Number(d.id)))
        .map((d) => ({ value: String(d.id), label: d.name }));

    return (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }} data-testid="sup-view-body-dept">
            {managedDeptOptions.length > 1 ? (
                <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
                    <span className="q-subtle">所辖部门：</span>
                    <Combobox
                        inline
                        allowClear
                        value={selectedDeptId}
                        onChange={setSelectedDeptId}
                        options={managedDeptOptions}
                        placeholder="全部所辖部门"
                    />
                </div>
            ) : null}

            <CycleOverviewStrip
                timeScope={timeScope}
                onTimeScopeChange={setTimeScope}
                weekStart={weekBounds?.week_start}
                weekEnd={weekBounds?.week_end}
                activeKey={effectiveTab}
                pendingTaskCount={deptTodoTaskCount}
                pendingItemCount={deptTodos.length}
                expiredTaskCount={deptExpiredTodoCount}
                pendingSub="指派执行人 · 处理审批 · 最新要求"
                dueDone={cycleStats.done}
                dueTotal={cycleStats.total}
                duePendingInDue={deptPendingInDue}
                dueLoaded={deptAuxLoaded}
                overdueCount={riskTasks.length}
                overdueSub="主办超期预警事项"
                totalCount={allDeptCounts.total}
                totalSub={`在办 ${allDeptCounts.unarchived} · 已归档 ${allDeptCounts.archived}`}
                onSelectPending={() => setTab('todo')}
                onSelectDue={() => setTab('cycle')}
                onSelectOverdue={() => setTab('risk')}
                onSelectTotal={() => setTab('all')}
                testIds={{
                    strip: 'sup-dept-kpis',
                    scope: 'sup-dept-time-scope',
                    scopeWeek: 'sup-dept-scope-week',
                    scopeAll: 'sup-dept-scope-all',
                    pending: 'sup-dept-kpi-todo',
                    due: 'sup-dept-kpi-cycle',
                    overdue: 'sup-dept-kpi-risk',
                    total: 'sup-dept-kpi-all',
                }}
            />

            <div className="sup-toolbar" style={{ justifyContent: 'space-between', alignItems: 'center' }}>
                <div className="sup-toolbar__filters">
                    <SearchInput
                        value={kw}
                        onChange={setKw}
                        placeholder="搜索事项内容…"
                        className="sup-search"
                        data-testid="sup-dept-search"
                    />
                    {effectiveTab === 'todo' && deptExpiredTodoCount > 0 ? (
                        <Button
                            size="sm"
                            variant={effectiveOnlyExpiredTodos ? 'primary' : 'secondary'}
                            onClick={() => setOnlyExpiredTodos((v) => !v)}
                            data-testid="sup-dept-only-expired-btn"
                        >
                            {`仅看已过期（${deptExpiredTodoCount}）`}
                        </Button>
                    ) : null}
                    {effectiveTab !== 'todo' ? (
                        <Combobox
                            inline
                            allowClear
                            value={catFilter}
                            onChange={(v) => setCatFilter(v || '')}
                            options={catOptions}
                            placeholder="全部任务类别"
                            testId="sup-dept-cat-filter"
                        />
                    ) : null}
                    {effectiveTab === 'cycle' ? (
                        <Segmented
                            items={[
                                { value: 'all', label: `全部应办 (${cycleStats.total})` },
                                { value: 'undue', label: `${scopePrefix}未办 (${cycleStats.undue})` },
                                { value: 'done', label: `${scopePrefix}已办 (${cycleStats.done})` },
                            ]}
                            value={cycleSubFilter}
                            onChange={setCycleSubFilter}
                            testId="sup-dept-cycle-seg"
                        />
                    ) : null}
                    {effectiveTab === 'all' ? (
                        <>
                            <Segmented
                                items={[
                                    { value: 'all', label: '全部阶段' },
                                    { value: 'confirm_change', label: '标准确认/变更' },
                                    { value: 'active', label: '常态推进' },
                                    { value: 'archived', label: '销项归档' },
                                ]}
                                value={stageFilter}
                                onChange={setStageFilter}
                                testId="sup-dept-stage-seg"
                            />
                            <Segmented
                                items={[
                                    { value: 'all', label: '全部角色' },
                                    { value: 'resp', label: '主办' },
                                    { value: 'coop', label: '配合' },
                                ]}
                                value={kindFilter}
                                onChange={setKindFilter}
                                testId="sup-dept-kind-seg"
                            />
                        </>
                    ) : null}
                    {effectiveTab !== 'todo' && effectiveTab !== 'cycle' ? (
                        <Combobox
                            inline
                            allowClear
                            value={execFilter}
                            onChange={setExecFilter}
                            options={executorOptions}
                            placeholder="筛选本部门执行人"
                            testId="sup-dept-exec-filter"
                        />
                    ) : null}
                    {(kw || effectiveOnlyExpiredTodos || catFilter || execFilter || stageFilter !== 'all' || kindFilter !== 'all' || archiveStatus !== 'unarchived' || finishFrom || finishTo || (effectiveTab === 'cycle' && cycleSubFilter !== 'all')) ? (
                        <Button
                            size="sm"
                            variant="ghost"
                            onClick={() => {
                                setKw('');
                                setOnlyExpiredTodos(false);
                                setCatFilter('');
                                setExecFilter('');
                                setStageFilter('all');
                                setKindFilter('all');
                                setArchiveStatus('unarchived');
                                setFinishFrom('');
                                setFinishTo('');
                                setCycleSubFilter('all');
                            }}
                        >
                            重置筛选
                        </Button>
                    ) : null}
                </div>
                {effectiveTab === 'all' || effectiveTab === 'risk' ? (
                    <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                        {validSelectedIds.size > 0 ? (
                            <Button
                                size="sm"
                                variant="ghost"
                                onClick={() => setSelectedIds(new Set())}
                                data-testid="sup-dept-clear-sel"
                            >
                                {`取消已选（${validSelectedIds.size}）`}
                            </Button>
                        ) : null}
                        <Button
                            size="sm"
                            variant={validSelectedIds.size > 0 ? 'primary' : 'secondary'}
                            icon="download"
                            onClick={handleExportUnified}
                            data-testid="sup-dept-export-btn"
                        >
                            {validSelectedIds.size > 0 ? `导出台账（已选 ${validSelectedIds.size}）` : '导出台账'}
                        </Button>
                    </div>
                ) : null}
            </div>

            {effectiveTab === 'all' ? (
                <div className="sup-secondary-bar" style={{ justifyContent: 'flex-end' }}>
                    <FinishDateRangeFilter
                        archiveStatus={effectiveArchiveStatus}
                        onArchiveStatusChange={setArchiveStatus}
                        finishFrom={finishFrom}
                        onFinishFromChange={setFinishFrom}
                        finishTo={finishTo}
                        onFinishToChange={setFinishTo}
                        showArchiveToggle={stageFilter === 'all'}
                        testId="sup-dept-finish-filter"
                    />
                </div>
            ) : null}

            {effectiveTab === 'todo' ? (
                filteredTodos.length === 0 ? (
                    <EmptyState
                        icon="checkCircle"
                        title={kw || effectiveOnlyExpiredTodos ? '未找到匹配的待办事项' : '本部门待指派与待处理事项已全部清零'}
                        desc={`可切换上方「${scopePrefix}已办 / 应办」跟进任务进度或直接代办。`}
                        action={
                            cycleStats.undue > 0 ? (
                                <Button size="sm" variant="primary" onClick={() => setTab('cycle')}>
                                    {`查看${scopePrefix}未办（${cycleStats.undue} 项）`}
                                </Button>
                            ) : allDeptTasks.length > 0 ? (
                                <Button size="sm" variant="secondary" onClick={() => setTab('all')}>
                                    查看全部任务
                                </Button>
                            ) : null
                        }
                    />
                ) : (
                    <div style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
                        <TodoGroup
                            title="退回知晓提醒"
                            items={todoGroups.returned}
                            onItemClick={handleTodoClick}
                            onQuickNoticeAck={ackNotice}
                            ackingNoticeId={ackingNoticeId}
                            onBatchHandle={handleBatchTodos}
                            batchBusy={batchBusy}
                            batchLabel="一键全部知晓"
                        />
                        <TodoGroup title="待指派执行人" items={todoGroups.assign} onItemClick={handleTodoClick} />
                        <TodoGroup
                            title="待我审批"
                            items={todoGroups.approve}
                            onItemClick={handleTodoClick}
                            onBatchHandle={handleBatchTodos}
                            batchBusy={batchBusy}
                            batchLabel="一键全部通过"
                        />
                        <TodoGroup title="本期填报与确认" items={todoGroups.fill} onItemClick={handleTodoClick} />
                        <TodoGroup
                            title="知晓与提醒"
                            items={todoGroups.other}
                            onItemClick={handleTodoClick}
                            onQuickAck={ackDirective}
                            ackingId={ackingDirectiveId}
                            onBatchHandle={handleBatchTodos}
                            batchBusy={batchBusy}
                            batchLabel="一键全部知晓"
                        />
                    </div>
                )
            ) : effectiveTab === 'cycle' ? (
                filteredWeeklyRows.length === 0 ? (
                    <EmptyState
                        icon="checkCircle"
                        title={
                            cycleSubFilter === 'undue'
                                ? `本部门${scopePrefix}所有应办任务均已办结`
                                : `当前筛选下暂无${scopePrefix}应办任务`
                        }
                        desc="按周任务每周计入，按月/按季及年度任务在专责发起填报或月末/季末自动计入应办列表。"
                    />
                ) : (
                    <>
                    <div className="sup-todo-list" data-testid="sup-dept-cycle-list">
                        {deptCyclePag.pageItems.map((wt, idx) => {
                            const isDone = Boolean(wt.scoped_done);
                            const orders = wt.scoped_orders || [];
                            const doneCnt = orders.filter((o) => o.done).length;
                            const totalCnt = orders.length;
                            const isAssignOnly =
                                !isDone &&
                                orders.length > 0 &&
                                orders.every(
                                    (o) =>
                                        o.done ||
                                        o.order_type === '指派执行人' ||
                                        String(o.status_label || '').includes('待指派'),
                                );
                            return (
                                <div
                                    key={`dept-wt-${wt.task_id}`}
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
                                                    tone={isDone ? 'done' : 'warn'}
                                                    label={
                                                        isDone
                                                            ? `${scopePrefix}已办（${doneCnt}/${totalCnt}）`
                                                            : `${scopePrefix}待办（${doneCnt}/${totalCnt}）`
                                                    }
                                                />
                                            </span>
                                        </div>
                                        {orders.length > 0 ? (
                                            <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                                                {orders.map((ord, oIdx) => {
                                                    const execSuffix =
                                                        ord.executor_name &&
                                                        ord.executor_name !== '待指派' &&
                                                        !String(ord.status_label || '').includes(ord.executor_name)
                                                            ? `·${ord.executor_name}`
                                                            : '';
                                                    return (
                                                        <Tag key={`${ord.order_type}-${ord.dept_id}-${oIdx}`} tone={ord.done ? 'ok' : 'warn'}>
                                                            {`${ord.order_type}${execSuffix}：${ord.status_label}`}
                                                        </Tag>
                                                    );
                                                })}
                                            </div>
                                        ) : null}
                                    </div>
                                    <div onClick={(e) => e.stopPropagation()} style={{ flexShrink: 0 }}>
                                        <Button
                                            size="sm"
                                            variant={isDone ? 'secondary' : 'primary'}
                                            onClick={() => openTask(wt.task_id)}
                                            data-testid={`sup-dept-cycle-act-${wt.task_id}`}
                                        >
                                            {isDone ? '查看' : isAssignOnly ? '去指派' : '代办'}
                                        </Button>
                                    </div>
                                </div>
                            );
                        })}
                    </div>
                    <Pagination
                        total={deptCyclePag.total}
                        page={deptCyclePag.page}
                        pageSize={deptCyclePag.pageSize}
                        pageSizeOptions={deptCyclePag.pageSizeOptions}
                        onPageChange={deptCyclePag.setPage}
                        onPageSizeChange={deptCyclePag.setPageSize}
                        testId="sup-dept-cycle-pagination"
                    />
                    </>
                )
            ) : (
                <>
                <DataTable
                    columns={columns}
                    rows={deptTasksPag.pageItems}
                    rowKey="id"
                    onRowClick={(row) => openTask(row.id)}
                    emptyTitle="当前分类下暂无本部门事项"
                    emptyDesc="可切换上方总览卡片或清除执行人/关键词筛选条件。"
                    ariaLabel="部门督办事项列表"
                    testId="sup-dept-table"
                />
                <Pagination
                    total={deptTasksPag.total}
                    page={deptTasksPag.page}
                    pageSize={deptTasksPag.pageSize}
                    pageSizeOptions={deptTasksPag.pageSizeOptions}
                    onPageChange={deptTasksPag.setPage}
                    onPageSizeChange={deptTasksPag.setPageSize}
                    testId="sup-dept-table-pagination"
                />
                </>
            )}
        </div>
    );
}
