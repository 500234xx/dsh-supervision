// 部门负责人 / 监管主任 / 部门管理员专属单主场：5 格部门总览条原地切换明细 + 一键打开本部门周月报
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
    Button,
    Combobox,
    DataTable,
    EmptyState,
    MetricStrip,
    SearchInput,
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
    getActiveCoopLagDepts,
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
        reload,
        openTask,
        openMReportEditor,
    } = useSupData();
    const toast = useToast();
    const today = todayIsoCn();
    const curMonth = today.slice(0, 7);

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
    const [tab, setTab] = useState(null); // 'todo' | 'resp' | 'coop' | 'risk'
    const [kw, setKw] = useState('');
    const [execFilter, setExecFilter] = useState('');
    const [ackingId, setAckingId] = useState(null);
    const [deptMReport, setDeptMReport] = useState(null);

    const activeDeptSet = useMemo(() => {
        if (selectedDeptId) return new Set([Number(selectedDeptId)]);
        return new Set(managedDeptIds);
    }, [selectedDeptId, managedDeptIds]);

    const primaryDeptId = selectedDeptId ? Number(selectedDeptId) : managedDeptIds[0] || null;

    // 拉取本部门当月工作汇报状态（供第 5 格展示并一键直达 MReportEditor）
    const loadDeptMReport = useCallback(async () => {
        if (!primaryDeptId) return;
        try {
            const res = await supApi(`/mreports?period_type=monthly&period=${encodeURIComponent(curMonth)}`);
            const hit = (res.items || []).find((it) => Number(it.dept_id) === Number(primaryDeptId)) || res.items?.[0] || null;
            setDeptMReport(hit);
        } catch {
            setDeptMReport(null);
        }
    }, [primaryDeptId, curMonth]);

    useEffect(() => {
        loadDeptMReport();
    }, [loadDeptMReport, refreshTick]);

    const deptTodos = useMemo(() => {
        return (todos || []).filter((td) => {
            if (!selectedDeptId) return true;
            if (!td.dept_id) return true;
            return Number(td.dept_id) === Number(selectedDeptId);
        });
    }, [todos, selectedDeptId]);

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
                const bDone =
                    b.line_status === 'line_completed' ||
                    b.line_status === 'archived' ||
                    (b.progress_pct != null && Number(b.progress_pct) >= 100);
                if (bDone) return false;
                if (b.deadline && b.deadline < today) return true;
                if (b.report_status === '延期' || b.report_status === '滞后' || b.score === '未完成') return true;
                return false;
            });
            if (branchRisk) return true;
            if (myBrs.some((b) => b.kind === 'resp') && isTaskRespOverdue(t, today)) return true;
            const lagNames = new Set(getActiveCoopLagDepts(t));
            if (myBrs.some((b) => b.kind === 'coop' && lagNames.has(deptNames[b.dept_id]))) return true;
            return false;
        });
    }, [tasks, activeDeptSet, today, deptNames]);

    // 默认选中：有待办停在「待我指派/审核」，为 0 自动落到「本部门主办」
    const effectiveTab = tab || (deptTodos.length > 0 ? 'todo' : 'resp');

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
                const hay = `${t.display_code || ''} ${t.code || ''} ${t.title || ''} ${t.category_name || ''} ${t.l1_name || ''} ${t.l2_name || ''}`.toLowerCase();
                if (!hay.includes(q)) return false;
            }
            return true;
        });
    }, [currentSourceTasks, execFilter, kw, activeDeptSet]);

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

    const handleQuickAck = async (directiveId) => {
        setAckingId(directiveId);
        try {
            await supApi(`/directives/${directiveId}/ack`, { method: 'POST', body: {} });
            toast?.('已签收最新要求');
            await reload();
        } catch (err) {
            toast?.(err.message || '操作失败', 'danger');
        } finally {
            setAckingId(null);
        }
    };

    const mrStatusMeta = deptMReport
        ? MREPORT_STATUS_META[deptMReport.status] || { label: deptMReport.status, tone: 'idle' }
        : { label: '草稿待编', tone: 'idle' };

    const [curY, curM] = curMonth.split('-').map(Number);

    const metricItems = useMemo(
        () => [
            {
                key: 'todo',
                label: '待我指派 / 审核',
                value: deptTodos.length,
                tone: deptTodos.length > 0 ? 'warn' : undefined,
                sub: deptTodos.length > 0 ? '点击立即处理' : '当前无积压待办',
                testId: 'sup-dept-kpi-todo',
            },
            {
                key: 'resp',
                label: '本部门主办',
                value: respTasks.length,
                tone: 'brand',
                sub: '牵头承担事项',
                testId: 'sup-dept-kpi-resp',
            },
            {
                key: 'coop',
                label: '配合协同',
                value: coopTasks.length,
                sub: '协办配合事项',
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
        [deptTodos.length, respTasks.length, coopTasks.length, riskTasks.length, mrStatusMeta.label, deptMReport, curY, curM, curMonth, primaryDeptId, openMReportEditor, toast],
    );

    const columns = useMemo(
        () => [
            {
                key: 'title',
                title: '事项',
                render: (row) => {
                    const shown = displayCode(row);
                    return (
                        <div>
                            <div className="q-cell-title">{row.title}</div>
                            <div className="q-cell-meta">
                                <span className="q-mono">{shown}</span>
                                {row.category_name ? <span>· {row.category_name}</span> : null}
                                {!row.included ? <Tag>一般事项</Tag> : null}
                            </div>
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
                                <StatusDot tone={brMeta.tone} label={brMeta.label} />
                                {b.progress_pct != null ? <span>· {Math.round(b.progress_pct)}%</span> : null}
                            </div>
                        </div>
                    );
                },
            },
            {
                key: 'deadline',
                title: '支线时限',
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
                            <div className="q-mono">{dl}</div>
                            {sub ? <div className="q-cell-meta">{sub}</div> : null}
                        </div>
                    );
                },
            },
            {
                key: 'status',
                title: '整单状态与当前环节',
                priority: 3,
                width: '22%',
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
                title: '',
                width: 108,
                isActions: true,
                alwaysShowActions: (row) => Boolean(row.held_info?.is_me),
                render: (row) => (
                    <div onClick={(e) => e.stopPropagation()}>
                        <Button
                            size="sm"
                            variant={row.held_info?.is_me ? 'primary' : 'secondary'}
                            onClick={() => openTask(row.id)}
                        >
                            {row.held_info?.is_me ? '立即处理' : '查看详情'}
                        </Button>
                    </div>
                ),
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
                    {(kw || execFilter) ? (
                        <Button
                            size="sm"
                            variant="ghost"
                            onClick={() => {
                                setKw('');
                                setExecFilter('');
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
                        title="本部门待指派与待审核事项已全部处理完毕"
                        desc="可切换上方「本部门主办」或「配合协同」卡片查阅部门全部督办事项。"
                        action={
                            respTasks.length > 0 ? (
                                <Button size="sm" variant="secondary" onClick={() => setTab('resp')}>
                                    查看本部门主办事项
                                </Button>
                            ) : null
                        }
                    />
                ) : (
                    <div style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
                        <TodoGroup title="待指派具体执行人" items={todoGroups.assign} onItemClick={handleTodoClick} />
                        <TodoGroup title="待我审核与签批" items={todoGroups.approve} onItemClick={handleTodoClick} />
                        <TodoGroup
                            title="其他待办与要求"
                            items={todoGroups.other}
                            onItemClick={handleTodoClick}
                            onQuickAck={handleQuickAck}
                            ackingId={ackingId}
                        />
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
