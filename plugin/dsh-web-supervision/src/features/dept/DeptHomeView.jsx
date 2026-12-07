// 部门负责人 / 部门管理员专属单主场：6 格部门总览条（含本周期应办/未办补报） + 代填报直达 + 周月报入口
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
    Button,
    Combobox,
    DataTable,
    EmptyState,
    MetricStrip,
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
    FREQ_LABELS,
    getActiveCoopLagDepts,
    isBranchEffectivelyDone,
    isTaskEffectivelyDone,
    isTaskRespOverdue,
    MREPORT_STATUS_META,
    resolveBranchStatusMeta,
    resolveTaskStatusMeta,
    todayIsoCn,
} from '../../lib/status.js';
import { TodoGroup } from '../todo/TodoGroup.jsx';

export function DeptHomeView() {
    const {
        me,
        tasks,
        todos,
        depts,
        deptNames,
        loading,
        refreshTick,
        ackingDirectiveId,
        ackDirective,
        openTask,
        openMReportEditor,
    } = useSupData();
    const toast = useToast();
    const today = todayIsoCn();
    const curMonth = today.slice(0, 7);

    const isPureDeptAdmin = useMemo(
        () =>
            Boolean((me?.dept_admin_of || []).length > 0) &&
            (me?.dept_head_of || []).length === 0 &&
            (me?.dept_leader_of || []).length === 0 &&
            !me?.principal,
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
    const [tab, setTab] = useState(null); // 'todo' | 'cycle' | 'resp' | 'coop' | 'risk'
    const [cycleSubFilter, setCycleSubFilter] = useState('all'); // 'all' | 'undue' | 'done'
    const [kw, setKw] = useState('');
    const [execFilter, setExecFilter] = useState('');
    const [deptMReport, setDeptMReport] = useState(null);
    const [cycleItems, setCycleItems] = useState([]);

    const activeDeptSet = useMemo(() => {
        if (selectedDeptId) return new Set([Number(selectedDeptId)]);
        return new Set(managedDeptIds);
    }, [selectedDeptId, managedDeptIds]);

    const primaryDeptId = selectedDeptId ? Number(selectedDeptId) : managedDeptIds[0] || null;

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
            setCycleItems(ckRes.value?.due_reps || ckRes.value?.due_this_week || []);
        } else {
            setCycleItems([]);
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

    const scopedCycleItems = useMemo(() => {
        return (cycleItems || []).filter((c) => activeDeptSet.has(Number(c.dept_id)));
    }, [cycleItems, activeDeptSet]);

    const cycleStats = useMemo(() => {
        let done = 0;
        let undue = 0;
        for (const c of scopedCycleItems) {
            if (c.reported || c.submitted) done += 1;
            else undue += 1;
        }
        return { total: scopedCycleItems.length, done, undue };
    }, [scopedCycleItems]);

    const respTasks = useMemo(
        () =>
            (tasks || []).filter((t) =>
                (t.dept_ids || []).some((did) => activeDeptSet.has(Number(did))),
            ),
        [tasks, activeDeptSet],
    );

    const coopTasks = useMemo(
        () =>
            (tasks || []).filter((t) =>
                (t.coop_ids || []).some((did) => activeDeptSet.has(Number(did))),
            ),
        [tasks, activeDeptSet],
    );

    const riskTasks = useMemo(() => {
        return (tasks || []).filter((t) => {
            if (isTaskEffectivelyDone(t)) return false;
            const myBrs = (t.branches_summary || []).filter((b) => activeDeptSet.has(Number(b.dept_id)));
            if (myBrs.length === 0) return false;
            const branchRisk = myBrs.some((b) => {
                if (isBranchEffectivelyDone(b, t)) return false;
                if (b.overdue === true) return true;
                if (b.report_status === '延期' || b.report_status === '滞后' || b.score === '未完成') return true;
                return false;
            });
            if (branchRisk) return true;
            if (myBrs.some((b) => b.kind === 'resp') && isTaskRespOverdue(t)) return true;
            const lagNames = new Set(getActiveCoopLagDepts(t));
            if (myBrs.some((b) => b.kind === 'coop' && lagNames.has(deptNames[b.dept_id]))) return true;
            return false;
        });
    }, [tasks, activeDeptSet, today, deptNames]);

    const effectiveTab = tab || (deptTodos.length > 0 ? 'todo' : cycleStats.undue > 0 ? 'cycle' : 'resp');

    const executorOptions = useMemo(() => {
        const seen = new Set();
        let hasUnassigned = false;
        for (const t of [...respTasks, ...coopTasks]) {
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
    }, [respTasks, coopTasks, activeDeptSet]);

    const currentSourceTasks =
        effectiveTab === 'coop' ? coopTasks : effectiveTab === 'risk' ? riskTasks : respTasks;

    const filteredTaskRows = useMemo(() => {
        const q = kw.trim().toLowerCase();
        return currentSourceTasks.filter((t) => {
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
    }, [currentSourceTasks, execFilter, kw, activeDeptSet]);

    const filteredCycleRows = useMemo(() => {
        const q = kw.trim().toLowerCase();
        return scopedCycleItems.filter((c) => {
            const isDone = Boolean(c.reported || c.submitted);
            if (cycleSubFilter === 'undue' && isDone) return false;
            if (cycleSubFilter === 'done' && !isDone) return false;
            if (execFilter) {
                if ((c.executor || '__unassigned__') !== execFilter) return false;
            }
            if (q) {
                const hay = `${c.display_code || ''} ${c.code || ''} ${c.title || ''} ${c.executor_name || ''}`.toLowerCase();
                if (!hay.includes(q)) return false;
            }
            return true;
        });
    }, [scopedCycleItems, cycleSubFilter, execFilter, kw]);

    const filteredTodos = useMemo(() => {
        const q = kw.trim().toLowerCase();
        if (!q) return deptTodos;
        return deptTodos.filter((td) =>
            `${td.display_code || ''} ${td.code || ''} ${td.title || ''} ${td.dept_name || ''}`.toLowerCase().includes(q),
        );
    }, [deptTodos, kw]);

    const todoGroups = useMemo(() => {
        const assign = [];
        const approve = [];
        const other = [];
        for (const td of filteredTodos) {
            if (td.kind === 'branch_assign') assign.push(td);
            else if (td.kind && td.kind.endsWith('_approve')) approve.push(td);
            else other.push(td);
        }
        return { assign, approve, other };
    }, [filteredTodos]);

    const handleTodoClick = (item) => {
        if (item.kind === 'mr_urge' && item.mreport_id) {
            openMReportEditor(item.mreport_id);
            return;
        }
        if (item.task_id) openTask(item.task_id);
    };

    const mrStatusMeta = deptMReport
        ? MREPORT_STATUS_META[deptMReport.status] || { label: deptMReport.status, tone: 'idle' }
        : { label: '草稿待编', tone: 'idle' };

    const [curY, curM] = curMonth.split('-').map(Number);

    const metricItems = useMemo(
        () => [
            {
                key: 'todo',
                label: isPureDeptAdmin ? '待我指派 / 签收' : '待我指派 / 审核',
                value: deptTodos.length,
                tone: deptTodos.length > 0 ? 'warn' : undefined,
                sub: isPureDeptAdmin ? '指派执行人 · 最新要求' : '指派执行人 · 签批审核',
                testId: 'sup-dept-kpi-todo',
            },
            {
                key: 'cycle',
                label: '本周期应办 / 未办',
                value: `${cycleStats.done}/${cycleStats.total}`,
                tone: cycleStats.undue > 0 ? 'warn' : 'brand',
                sub: cycleStats.undue > 0 ? `未办 ${cycleStats.undue} 项 · 支持代填报` : '本期已全部填报',
                testId: 'sup-dept-kpi-cycle',
            },
            {
                key: 'resp',
                label: '本部门主办',
                value: respTasks.length,
                tone: 'brand',
                sub: '牵头承担事项明细',
                testId: 'sup-dept-kpi-resp',
            },
            {
                key: 'coop',
                label: '配合协同',
                value: coopTasks.length,
                sub: '协办配合事项明细',
                testId: 'sup-dept-kpi-coop',
            },
            {
                key: 'risk',
                label: '超期 / 滞后预警',
                value: riskTasks.length,
                tone: 'danger',
                sub: '在办异常提醒',
                testId: 'sup-dept-kpi-risk',
            },
            {
                key: 'mreport',
                label: '本期周 / 月报',
                value: mrStatusMeta.label,
                tone: deptMReport?.status === 'rejected' ? 'danger' : deptMReport?.status === 'submitted' ? undefined : 'brand',
                sub: `${curY}年${curM}月 · 点击编写`,
                filterable: false,
                onClick: async () => {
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
                },
                testId: 'sup-dept-kpi-mreport',
            },
        ],
        [
            isPureDeptAdmin,
            deptTodos.length,
            cycleStats,
            respTasks.length,
            coopTasks.length,
            riskTasks.length,
            mrStatusMeta.label,
            deptMReport,
            curY,
            curM,
            curMonth,
            primaryDeptId,
            openMReportEditor,
            toast,
        ],
    );

    const columns = useMemo(
        () => [
            {
                key: 'title',
                title: '事项',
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
                isActions: true,
                alwaysShowActions: (row) => Boolean(row.held_info?.is_me || row.stage === 'active'),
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
                                {row.held_info?.is_me ? '立即处理' : canProxyFill ? '查看 / 代填报' : '查看详情'}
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
                onSelect={(k) => setTab(k || (deptTodos.length > 0 ? 'todo' : 'resp'))}
                className="sup-metrics-compact"
                testId="sup-dept-kpis"
            />

            <div className="sup-toolbar">
                <div className="sup-toolbar__filters">
                    <SearchInput
                        value={kw}
                        onChange={setKw}
                        placeholder="搜索编号（DB-YYYY-NNN）或事项内容…"
                        style={{ width: 260 }}
                        data-testid="sup-dept-search"
                    />
                    {effectiveTab === 'cycle' ? (
                        <Segmented
                            items={[
                                { value: 'all', label: `全部应办 (${cycleStats.total})` },
                                { value: 'undue', label: `本期未办 (${cycleStats.undue})` },
                                { value: 'done', label: `本期已办 (${cycleStats.done})` },
                            ]}
                            value={cycleSubFilter}
                            onChange={setCycleSubFilter}
                            testId="sup-dept-cycle-seg"
                        />
                    ) : null}
                    {effectiveTab !== 'todo' ? (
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
                    {(kw || execFilter || (effectiveTab === 'cycle' && cycleSubFilter !== 'all')) ? (
                        <Button
                            size="sm"
                            variant="ghost"
                            onClick={() => {
                                setKw('');
                                setExecFilter('');
                                setCycleSubFilter('all');
                            }}
                        >
                            重置筛选
                        </Button>
                    ) : null}
                </div>
            </div>

            {effectiveTab === 'todo' ? (
                filteredTodos.length === 0 ? (
                    <EmptyState
                        icon="checkCircle"
                        title="本部门待指派与待处理事项已全部清零"
                        desc="可切换上方「本周期应办/未办」跟进执行人填报进度（执行人出差时可直接代填报），或点击右上角「指挥驾驶舱」查看部门总览图表。"
                        action={
                            cycleStats.undue > 0 ? (
                                <Button size="sm" variant="primary" onClick={() => setTab('cycle')}>
                                    {`查看本周期未办（${cycleStats.undue} 项）`}
                                </Button>
                            ) : respTasks.length > 0 ? (
                                <Button size="sm" variant="secondary" onClick={() => setTab('resp')}>
                                    查看本部门主办事项
                                </Button>
                            ) : null
                        }
                    />
                ) : (
                    <div style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
                        <TodoGroup title="待指派具体执行人" items={todoGroups.assign} onItemClick={handleTodoClick} />
                        {!isPureDeptAdmin ? (
                            <TodoGroup title="待我审核与签批" items={todoGroups.approve} onItemClick={handleTodoClick} />
                        ) : null}
                        <TodoGroup
                            title="其他待办与要求"
                            items={todoGroups.other}
                            onItemClick={handleTodoClick}
                            onQuickAck={ackDirective}
                            ackingId={ackingDirectiveId}
                        />
                    </div>
                )
            ) : effectiveTab === 'cycle' ? (
                filteredCycleRows.length === 0 ? (
                    <EmptyState
                        icon="checkCircle"
                        title={cycleSubFilter === 'undue' ? '本部门本周期所有应办事项均已完成填报' : '当前筛选下暂无周期应办记录'}
                        desc="任务生效后按周/月/季自动纳入本周期应办统计；如执行人出差在外，部门管理员与负责人均可直接点击代填报。"
                    />
                ) : (
                    <div className="sup-todo-list" data-testid="sup-dept-cycle-list">
                        {filteredCycleRows.map((c) => {
                            const isDone = Boolean(c.reported || c.submitted);
                            const tone = isDone ? (c.status === 'flow' ? 'active' : 'done') : c.late ? 'danger' : 'warn';
                            const stLabel = isDone
                                ? c.no_progress
                                    ? '已报无进展'
                                    : c.status === 'flow'
                                      ? '已报 · 签批中'
                                      : '本期已审结'
                                : c.late
                                  ? '逾期未办'
                                  : '本期未办';
                            return (
                                <div
                                    key={`${c.task_id}-${c.dept_id}-${c.report_id || 'cur'}`}
                                    className="sup-todo-row"
                                    onClick={() => openTask(c.task_id)}
                                >
                                    <div style={{ minWidth: 0, flex: 1, display: 'flex', flexDirection: 'column', gap: 4 }}>
                                        <div className="q-cell-title">{c.title}</div>
                                        <div className="q-cell-meta" style={{ flexWrap: 'wrap' }}>
                                            <span className="sup-meta-seg q-mono">{c.display_code || c.code}</span>
                                            <span className="sup-meta-seg">
                                                <Tag>{c.branch_kind === 'coop' ? '配合' : '主办'}</Tag>
                                                <span>执行人：{c.executor_name || '待指派'}</span>
                                            </span>
                                            <span className="sup-meta-seg">{FREQ_LABELS[c.period_kind] || '按周'}（至 {c.period_end}）</span>
                                            <span className="sup-meta-seg">
                                                <StatusDot tone={tone} label={stLabel} />
                                            </span>
                                        </div>
                                        {(c.standard || c.progress_note) ? (
                                            <div className="sup-std-vs-prog sup-std-vs-prog--compact">
                                                {c.standard ? (
                                                    <div className="sup-std-vs-prog__col">
                                                        <span className="sup-std-vs-prog__label">标准：</span>
                                                        <span>{c.standard}</span>
                                                    </div>
                                                ) : null}
                                                {c.progress_note ? (
                                                    <div className="sup-std-vs-prog__col sup-std-vs-prog__col--prog">
                                                        <span className="sup-std-vs-prog__label">最新进展：</span>
                                                        <span>{c.progress_note}</span>
                                                    </div>
                                                ) : null}
                                            </div>
                                        ) : null}
                                    </div>
                                    <div onClick={(e) => e.stopPropagation()} style={{ flexShrink: 0 }}>
                                        <Button
                                            size="sm"
                                            variant={isDone ? 'secondary' : 'primary'}
                                            onClick={() => openTask(c.task_id)}
                                            data-testid={`sup-dept-cycle-act-${c.task_id}`}
                                        >
                                            {isDone ? '查看详情' : '代填报 / 督办'}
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
        </div>
    );
}
