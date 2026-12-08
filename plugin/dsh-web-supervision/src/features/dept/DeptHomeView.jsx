// 部门负责人 / 部门管理员专属单主场：统一 4 格总览条（待我处理 | 本周已办/应办(按任务计) | 全部任务(3阶段+主配+完结筛选) | 超期任务）+ 周月报直达
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
    Button,
    Combobox,
    DataTable,
    EmptyState,
    Field,
    HelpTip,
    Input,
    MetricStrip,
    Modal,
    SearchInput,
    Segmented,
    StatusDot,
    TableSkeleton,
    Tag,
    useToast,
} from '@dsh-web/ui';
import { useSupData } from '../../app/DataProvider.jsx';
import { supApi } from '../../app/api.js';
import { displayCode, formatHoldSummary, uName } from '../../lib/helpers.js';
import {
    daysUntil,
    isBranchEffectivelyDone,
    isTaskEffectivelyDone,
    isTaskRespOverdue,
    MREPORT_STATUS_META,
    resolveBranchStatusMeta,
    resolveFlowStage,
    resolveTaskStatusMeta,
    todayIsoCn,
} from '../../lib/status.js';
import { FinishDateRangeFilter, matchesArchiveWindow } from '../../shared/FinishDateRangeFilter.jsx';
import { TodoGroup } from '../todo/TodoGroup.jsx';

export function DeptHomeView() {
    const {
        me,
        tasks,
        todos,
        depts,
        personList,
        loading,
        refreshTick,
        reload,
        ackingDirectiveId,
        ackDirective,
        ackingCoopKey,
        ackCoopBranch,
        ackingNoticeId,
        ackNotice,
        openTask,
        openMReportEditor,
        openMReportInput,
    } = useSupData();
    const toast = useToast();
    const today = todayIsoCn();
    const curMonth = today.slice(0, 7);

    const isPureDeptAdmin = useMemo(
        () =>
            Boolean((me?.dept_admin_of || []).length > 0) &&
            (me?.dept_head_of || []).length === 0 &&
            (me?.dept_leader_of || []).length === 0,
        [me],
    );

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
    const [tab, setTab] = useState(null); // 'todo' | 'cycle' | 'all' | 'risk'
    const [cycleSubFilter, setCycleSubFilter] = useState('all'); // 'all' | 'undue' | 'done'
    const [stageFilter, setStageFilter] = useState('all'); // 'all' | 'confirm_change' | 'active' | 'archived'
    const [kindFilter, setKindFilter] = useState('all'); // 'all' | 'resp' | 'coop'
    const [windowMode, setWindowMode] = useState('recent30');
    const [finishFrom, setFinishFrom] = useState('');
    const [finishTo, setFinishTo] = useState('');
    const [kw, setKw] = useState('');
    const [execFilter, setExecFilter] = useState('');
    const [deptMReport, setDeptMReport] = useState(null);
    const [weeklyTasks, setWeeklyTasks] = useState([]);

    const [reassignOpen, setReassignOpen] = useState(false);
    const [fromUser, setFromUser] = useState('');
    const [toUser, setToUser] = useState('');
    const [reassignReason, setReassignReason] = useState('');
    const [reassignBusy, setReassignBusy] = useState(false);

    const activeDeptSet = useMemo(() => {
        if (selectedDeptId) return new Set([Number(selectedDeptId)]);
        return new Set(managedDeptIds);
    }, [selectedDeptId, managedDeptIds]);

    const primaryDeptId = selectedDeptId ? Number(selectedDeptId) : managedDeptIds[0] || null;
    const primaryDeptName = useMemo(
        () => (depts || []).find((d) => Number(d.id) === Number(primaryDeptId))?.name || '',
        [depts, primaryDeptId],
    );
    const canBatchReassign = useMemo(() => {
        if (!primaryDeptId || !me) return false;
        if (me.inspector || me.sup_admin || me.platform_admin) return true;
        const headIds = (me.dept_head_of || []).map(Number);
        const adminIds = (me.dept_admin_of || []).map(Number);
        return headIds.includes(Number(primaryDeptId)) || adminIds.includes(Number(primaryDeptId));
    }, [me, primaryDeptId]);

    const loadDeptAux = useCallback(async () => {
        if (!primaryDeptId) return;
        const [mrRes, ckRes] = await Promise.allSettled([
            supApi(`/mreports?period_type=monthly&period=${encodeURIComponent(curMonth)}`),
            supApi('/cockpit/dataset'),
        ]);
        if (mrRes.status === 'fulfilled') {
            const items = mrRes.value?.items || [];
            const hit = items.find((it) => Number(it.dept_id) === Number(primaryDeptId)) || items[0] || null;
            setDeptMReport(hit);
        } else {
            setDeptMReport(null);
        }
        if (ckRes.status === 'fulfilled') {
            setWeeklyTasks(ckRes.value?.weekly_tasks || []);
        } else {
            setWeeklyTasks([]);
        }
    }, [primaryDeptId, curMonth]);

    useEffect(() => {
        loadDeptAux();
    }, [loadDeptAux, refreshTick]);

    const deptTodos = useMemo(() => {
        return (todos || []).filter((td) => {
            if (!selectedDeptId) return true;
            if (!td.dept_id) return true;
            return Number(td.dept_id) === Number(selectedDeptId);
        });
    }, [todos, selectedDeptId]);

    const scopedWeeklyTasks = useMemo(() => {
        return (weeklyTasks || [])
            .map((wt) => {
                const deptOrders = (wt.orders || []).filter(
                    (o) => Number(o.dept_id || 0) === 0 || activeDeptSet.has(Number(o.dept_id)),
                );
                const matchesRespDept = (wt.resp_dept_ids || []).some((did) =>
                    activeDeptSet.has(Number(did)),
                );
                if (!matchesRespDept && deptOrders.length === 0) return null;
                const effOrders = deptOrders.length > 0 ? deptOrders : wt.orders || [];
                const isDone = effOrders.length > 0 ? effOrders.every((o) => o.done) : Boolean(wt.done);
                return {
                    ...wt,
                    scoped_orders: effOrders,
                    scoped_done: isDone,
                };
            })
            .filter(Boolean);
    }, [weeklyTasks, activeDeptSet]);

    const cycleStats = useMemo(() => {
        let done = 0;
        let undue = 0;
        for (const wt of scopedWeeklyTasks) {
            if (wt.scoped_done) done += 1;
            else undue += 1;
        }
        return { total: scopedWeeklyTasks.length, done, undue };
    }, [scopedWeeklyTasks]);

    const allDeptTasks = useMemo(
        () =>
            (tasks || []).filter((t) => {
                const inResp = (t.dept_ids || []).some((did) => activeDeptSet.has(Number(did)));
                const inCoop = (t.coop_ids || []).some((did) => activeDeptSet.has(Number(did)));
                return inResp || inCoop;
            }),
        [tasks, activeDeptSet],
    );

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

    const fromExecOptions = useMemo(() => {
        if (!primaryDeptId) return [];
        const counts = new Map();
        for (const t of allDeptTasks) {
            if (t.stage === 'archived') continue;
            for (const b of t.branches_summary || []) {
                if (Number(b.dept_id) !== Number(primaryDeptId)) continue;
                if (b.line_status === 'archived') continue;
                if (b.executor) {
                    counts.set(b.executor, (counts.get(b.executor) || 0) + 1);
                }
            }
        }
        return [...counts.entries()]
            .map(([u, cnt]) => ({
                value: u,
                label: `${uName(u)}（在办 ${cnt} 项）`,
                count: cnt,
            }))
            .sort((a, b) => b.count - a.count || a.label.localeCompare(b.label, 'zh-CN'));
    }, [allDeptTasks, primaryDeptId]);

    const toExecOptions = useMemo(() => {
        const raw = (personList || []).filter((p) => {
            const val = p.value || p.username;
            return val && val !== fromUser;
        });
        const sorted = [...raw].sort((a, b) => {
            const aDept = a.dept_tag || a.deptName || a.department || '';
            const bDept = b.dept_tag || b.deptName || b.department || '';
            const aMatch = primaryDeptName && aDept === primaryDeptName ? 0 : 1;
            const bMatch = primaryDeptName && bDept === primaryDeptName ? 0 : 1;
            if (aMatch !== bMatch) return aMatch - bMatch;
            return String(a.label || a.display_name || a.username || '').localeCompare(
                String(b.label || b.display_name || b.username || ''),
                'zh-CN',
            );
        });
        return sorted.map((p) => {
            const val = p.value || p.username;
            const name = p.label || p.display_name || uName(val);
            const deptLabel = p.dept_tag || p.deptName || p.department || '';
            return {
                value: val,
                label: deptLabel && !String(name).includes(deptLabel) ? `${name} · ${deptLabel}` : name,
            };
        });
    }, [personList, fromUser, primaryDeptName]);

    const openBatchReassignModal = () => {
        setFromUser(fromExecOptions[0]?.value || '');
        setToUser('');
        setReassignReason('');
        setReassignOpen(true);
    };

    const handleBatchReassignSubmit = async () => {
        if (!primaryDeptId) return;
        if (!fromUser) {
            toast?.('请选择待移交的原执行人', 'danger');
            return;
        }
        if (!toUser) {
            toast?.('请选择接收执行人', 'danger');
            return;
        }
        if (fromUser === toUser) {
            toast?.('接收执行人不能与原执行人相同', 'danger');
            return;
        }
        setReassignBusy(true);
        try {
            const res = await supApi(`/depts/${primaryDeptId}/batch-reassign`, {
                method: 'POST',
                body: {
                    from_user: fromUser,
                    to_user: toUser,
                    reason: reassignReason.trim(),
                },
            });
            toast?.(`已批量移交 ${res.reassigned_count ?? 0} 项在办任务`);
            setReassignOpen(false);
            if (reload) await reload();
        } catch (err) {
            toast?.(err.message || '批量移交执行人失败', 'danger');
        } finally {
            setReassignBusy(false);
        }
    };

    const filteredTaskRows = useMemo(() => {
        const q = kw.trim().toLowerCase();
        const source = effectiveTab === 'risk' ? riskTasks : allDeptTasks;
        const effWindow =
            effectiveTab === 'all' &&
            stageFilter === 'archived' &&
            windowMode === 'recent30' &&
            !finishFrom &&
            !finishTo
                ? 'all'
                : effectiveTab === 'risk'
                  ? 'all'
                  : windowMode;
        return source.filter((t) => {
            if (!matchesArchiveWindow(t, { windowMode: effWindow, finishFrom, finishTo }, today)) {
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
        stageFilter,
        kindFilter,
        windowMode,
        finishFrom,
        finishTo,
        execFilter,
        kw,
        activeDeptSet,
        today,
    ]);

    const filteredWeeklyRows = useMemo(() => {
        const q = kw.trim().toLowerCase();
        return scopedWeeklyTasks.filter((wt) => {
            if (cycleSubFilter === 'undue' && wt.scoped_done) return false;
            if (cycleSubFilter === 'done' && !wt.scoped_done) return false;
            if (q) {
                const hay = `${wt.display_code || ''} ${wt.code || ''} ${wt.title || ''} ${wt.category_name || ''}`.toLowerCase();
                if (!hay.includes(q)) return false;
            }
            return true;
        });
    }, [scopedWeeklyTasks, cycleSubFilter, kw]);

    const filteredTodos = useMemo(() => {
        const q = kw.trim().toLowerCase();
        if (!q) return deptTodos;
        return deptTodos.filter((td) =>
            `${td.display_code || ''} ${td.code || ''} ${td.title || ''} ${td.dept_name || ''}`.toLowerCase().includes(q),
        );
    }, [deptTodos, kw]);

    const todoGroups = useMemo(() => {
        const returned = [];
        const assign = [];
        const approve = [];
        const other = [];
        for (const td of filteredTodos) {
            if (td.kind === 'return_notice') returned.push(td);
            else if (td.kind === 'branch_assign') assign.push(td);
            else if (td.kind && td.kind.endsWith('_approve')) approve.push(td);
            else other.push(td);
        }
        return { returned, assign, approve, other };
    }, [filteredTodos]);

    const handleTodoClick = (item) => {
        if (item.kind === 'mreport_input' && item.mreport_id) {
            openMReportInput?.(item);
            return;
        }
        if ((item.kind === 'mr_urge' || item.kind === 'mreport_signoff') && item.mreport_id) {
            openMReportEditor(item.mreport_id);
            return;
        }
        if (item.task_id) openTask(item.task_id);
    };

    const mrStatusMeta = deptMReport
        ? MREPORT_STATUS_META[deptMReport.status] || { label: deptMReport.status, tone: 'idle' }
        : { label: '草稿待编', tone: 'idle' };

    const [curY, curM] = curMonth.split('-').map(Number);

    const openDeptMReport = async () => {
        if (deptMReport?.id) {
            openMReportEditor(deptMReport.id);
            return;
        }
        try {
            const res = await supApi(`/mreports?period_type=monthly&period=${encodeURIComponent(curMonth)}`);
            const hit = (res.items || []).find((it) => Number(it.dept_id) === Number(primaryDeptId)) || res.items?.[0];
            if (hit?.id) openMReportEditor(hit.id);
            else toast?.('暂未找到本部门汇报记录', 'danger');
        } catch (err) {
            toast?.(err.message || '打开部门汇报失败', 'danger');
        }
    };

    // 与指挥驾驶舱严格统一的 4 项核心指标
    const metricItems = useMemo(
        () => [
            {
                key: 'todo',
                label: '待我处理',
                value: deptTodos.length,
                tone: deptTodos.length > 0 ? 'warn' : undefined,
                sub: isPureDeptAdmin ? '指派执行人 · 最新要求' : '指派执行人 · 处理审批',
                testId: 'sup-dept-kpi-todo',
            },
            {
                key: 'cycle',
                label: '本周已办 / 应办',
                value: `${cycleStats.done}/${cycleStats.total}`,
                tone: cycleStats.undue > 0 ? 'warn' : 'brand',
                sub: cycleStats.undue > 0 ? `未办 ${cycleStats.undue} 项 · 按任务计` : '本周任务全部已办',
                testId: 'sup-dept-kpi-cycle',
            },
            {
                key: 'all',
                label: '全部任务',
                value: allDeptTasks.length,
                tone: 'brand',
                sub: '本部门主办与配合全量总数（默认在办+近30天完结）',
                testId: 'sup-dept-kpi-all',
            },
            {
                key: 'risk',
                label: '超期任务',
                value: riskTasks.length,
                tone: 'danger',
                sub: '主办超期预警事项',
                testId: 'sup-dept-kpi-risk',
            },
        ],
        [isPureDeptAdmin, deptTodos.length, cycleStats, allDeptTasks.length, riskTasks.length],
    );

    const columns = useMemo(
        () => [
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
                                    {`完成标准：${b.standard}`}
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
                    const b = myBrs[0];
                    if (!b) return <span className="q-muted">—</span>;
                    const brMeta = resolveBranchStatusMeta(b, row.stage, today);
                    return (
                        <div style={{ display: 'flex', flexDirection: 'column', gap: 3 }}>
                            <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
                                <Tag>{b.kind === 'coop' ? '配合' : '主办'}</Tag>
                                <span>{b.executor ? uName(b.executor) : '待指派'}</span>
                            </div>
                            <div className="q-cell-meta">
                                <span className="sup-meta-seg">
                                    <StatusDot tone={brMeta.tone} label={brMeta.label} />
                                </span>
                                {b.progress_pct != null ? (
                                    <span className="sup-meta-seg q-mono">{Math.round(b.progress_pct)}%</span>
                                ) : null}
                            </div>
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
                    const b = myBrs[0];
                    const canProxyFill = row.stage === 'active' && b?.line_status === 'active';
                    return (
                        <div className="q-actions" onClick={(e) => e.stopPropagation()}>
                            <Button
                                size="sm"
                                variant={row.held_info?.is_me ? 'primary' : 'secondary'}
                                onClick={() => openTask(row.id)}
                                data-testid={`sup-dept-act-${row.id}`}
                            >
                                {row.held_info?.is_me ? '去处理' : canProxyFill ? '代办' : '查看'}
                            </Button>
                        </div>
                    );
                },
            },
        ],
        [activeDeptSet, today, openTask],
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
                <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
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

            <MetricStrip
                items={metricItems}
                activeKey={effectiveTab}
                onSelect={(k) => setTab(k || (deptTodos.length > 0 ? 'todo' : 'all'))}
                className="sup-metrics-compact"
                testId="sup-dept-kpis"
            />

            <div className="sup-toolbar" style={{ justifyContent: 'space-between' }}>
                <div className="sup-toolbar__filters">
                    <SearchInput
                        value={kw}
                        onChange={setKw}
                        placeholder="搜索事项内容…"
                        className="sup-search"
                        data-testid="sup-dept-search"
                    />
                    {effectiveTab === 'cycle' ? (
                        <Segmented
                            items={[
                                { value: 'all', label: `全部应办 (${cycleStats.total})` },
                                { value: 'undue', label: `本周未办 (${cycleStats.undue})` },
                                { value: 'done', label: `本周已办 (${cycleStats.done})` },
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
                    {(kw || execFilter || stageFilter !== 'all' || kindFilter !== 'all' || finishFrom || finishTo || (effectiveTab === 'cycle' && cycleSubFilter !== 'all')) ? (
                        <Button
                            size="sm"
                            variant="ghost"
                            onClick={() => {
                                setKw('');
                                setExecFilter('');
                                setStageFilter('all');
                                setKindFilter('all');
                                setWindowMode('recent30');
                                setFinishFrom('');
                                setFinishTo('');
                                setCycleSubFilter('all');
                            }}
                        >
                            重置筛选
                        </Button>
                    ) : null}
                </div>
                <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                    {canBatchReassign ? (
                        <Button
                            size="sm"
                            variant="secondary"
                            icon="users"
                            onClick={openBatchReassignModal}
                            data-testid="sup-dept-batch-reassign-btn"
                        >
                            批量移交执行人
                        </Button>
                    ) : null}
                    <Button
                        size="sm"
                        variant="secondary"
                        icon="fileText"
                        onClick={openDeptMReport}
                        data-testid="sup-dept-kpi-mreport"
                    >
                        {`${curY}年${curM}月周/月报 · ${mrStatusMeta.label}`}
                    </Button>
                </div>
            </div>

            {effectiveTab === 'all' ? (
                <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
                    <FinishDateRangeFilter
                        windowMode={stageFilter === 'archived' && !finishFrom && !finishTo ? 'all' : windowMode}
                        onWindowModeChange={setWindowMode}
                        finishFrom={finishFrom}
                        onFinishFromChange={setFinishFrom}
                        finishTo={finishTo}
                        onFinishToChange={setFinishTo}
                        showWindowToggle={stageFilter !== 'archived'}
                        testId="sup-dept-finish-filter"
                    />
                </div>
            ) : null}

            {effectiveTab === 'todo' ? (
                filteredTodos.length === 0 ? (
                    <EmptyState
                        icon="checkCircle"
                        title="本部门待指派与待处理事项已全部清零"
                        desc="可切换上方「本周已办 / 应办」跟进任务进度或直接代办。"
                        action={
                            cycleStats.undue > 0 ? (
                                <Button size="sm" variant="primary" onClick={() => setTab('cycle')}>
                                    {`查看本周未办（${cycleStats.undue} 项）`}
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
                        />
                        <TodoGroup title="待指派执行人" items={todoGroups.assign} onItemClick={handleTodoClick} />
                        {!isPureDeptAdmin ? (
                            <TodoGroup title="待我审批" items={todoGroups.approve} onItemClick={handleTodoClick} />
                        ) : null}
                        <TodoGroup
                            title="知晓与提醒"
                            items={todoGroups.other}
                            onItemClick={handleTodoClick}
                            onQuickAck={ackDirective}
                            ackingId={ackingDirectiveId}
                            onQuickCoopAck={ackCoopBranch}
                            ackingCoopKey={ackingCoopKey}
                        />
                    </div>
                )
            ) : effectiveTab === 'cycle' ? (
                filteredWeeklyRows.length === 0 ? (
                    <EmptyState
                        icon="checkCircle"
                        title={cycleSubFilter === 'undue' ? '本部门本周所有应办任务均已办结' : '当前筛选下暂无本周应办任务'}
                        desc="按周任务每周计入，按月/按季任务在月末/季末自动计入，执行人主动填报时同步计入本周应办。"
                    />
                ) : (
                    <div className="sup-todo-list" data-testid="sup-dept-cycle-list">
                        {filteredWeeklyRows.map((wt, idx) => {
                            const isDone = Boolean(wt.scoped_done);
                            const doneCnt = (wt.scoped_orders || []).filter((o) => o.done).length;
                            const totalCnt = (wt.scoped_orders || []).length;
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
                                                    label={isDone ? `本周已办（${doneCnt}/${totalCnt}）` : `本周待办（${doneCnt}/${totalCnt}）`}
                                                />
                                            </span>
                                        </div>
                                        {(wt.scoped_orders || []).length > 0 ? (
                                            <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                                                {wt.scoped_orders.map((ord, oIdx) => (
                                                    <Tag key={`${ord.order_type}-${ord.dept_id}-${oIdx}`} tone={ord.done ? 'done' : 'warn'}>
                                                        {`${ord.order_type}${ord.executor_name ? `·${ord.executor_name}` : ''}：${ord.status_label}`}
                                                    </Tag>
                                                ))}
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
                                            {isDone ? '查看' : '代办'}
                                        </Button>
                                    </div>
                                </div>
                            );
                        })}
                    </div>
                )
            ) : (
                <DataTable
                    columns={columns}
                    rows={filteredTaskRows}
                    rowKey="id"
                    onRowClick={(row) => openTask(row.id)}
                    emptyTitle="当前分类下暂无本部门事项"
                    emptyDesc="可切换上方总览卡片或清除执行人/关键词筛选条件。"
                    ariaLabel="部门督办事项列表"
                    testId="sup-dept-table"
                />
            )}

            <Modal
                open={reassignOpen}
                size="s"
                title="批量移交本部门承办任务"
                onClose={() => {
                    if (!reassignBusy) setReassignOpen(false);
                }}
                testId="sup-dept-batch-reassign-modal"
                footer={
                    <>
                        <Button
                            variant="ghost"
                            disabled={reassignBusy}
                            onClick={() => setReassignOpen(false)}
                        >
                            取消
                        </Button>
                        <Button
                            variant="primary"
                            busy={reassignBusy}
                            disabled={!fromUser || !toUser || fromUser === toUser}
                            onClick={handleBatchReassignSubmit}
                            data-testid="sup-dept-reassign-confirm"
                        >
                            确认批量移交
                        </Button>
                    </>
                }
            >
                <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                        <span className="q-subtle">
                            {primaryDeptName ? `目标部门：${primaryDeptName}` : '按原执行人名下在办支线无缝移交'}
                        </span>
                        <HelpTip
                            label="批量移交说明"
                            text="一键将该人员在本部门名下未归档的主办与配合支线无缝移交至接收人（保留已生效完成标准及在途填报单，不触发重新立项）。"
                        />
                    </div>
                    <Field label="原执行人" required>
                        <Combobox
                            searchable
                            value={fromUser}
                            onChange={setFromUser}
                            options={fromExecOptions}
                            placeholder={fromExecOptions.length > 0 ? '选择待移交的原执行人' : '本部门暂无在办执行人可移交'}
                            testId="sup-dept-reassign-from"
                        />
                    </Field>
                    <Field label="接收执行人（AB 角）" required>
                        <Combobox
                            searchable
                            value={toUser}
                            onChange={setToUser}
                            options={toExecOptions}
                            placeholder="选择接收执行人"
                            testId="sup-dept-reassign-to"
                        />
                    </Field>
                    <Field label="移交说明（可选）">
                        <Input
                            value={reassignReason}
                            onChange={(e) => setReassignReason(e.target.value)}
                            placeholder="如：岗位轮换、休假或出差期间 AB 角移交"
                            data-testid="sup-dept-reassign-reason"
                        />
                    </Field>
                </div>
            </Modal>
        </div>
    );
}
