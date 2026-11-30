// 具体执行人（一线经办）专属单主场：顶部 3 格「待我办理 / 我承办推进中 / 我已办结归档」原地切换，杜绝空白死胡同
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
    Button,
    EmptyState,
    greetingNow,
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
import { resolveBranchStatusMeta, resolveTaskStatusMeta, todayIsoCn } from '../../lib/status.js';
import { TodoGroup } from './TodoGroup.jsx';

export function TodoView({ onNavigateMReport }) {
    const {
        me,
        tasks,
        todos,
        deptNames,
        loading,
        refreshTick,
        openTask,
        reload,
        openMReportEditor,
        setJumpMReportId,
    } = useSupData();
    const toast = useToast();
    const today = todayIsoCn();

    const [tab, setTab] = useState(null); // 'todo' | 'active' | 'archived'
    const [kw, setKw] = useState('');
    const [ackingId, setAckingId] = useState(null);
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
        const fill = [];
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
            } else {
                fill.push(td);
            }
        }
        return { decide, fill, ack };
    }, [todos, kw]);

    // 我承办推进中的全部在办事项（支持随时点开填报进展或撤回在途填报）
    const myActiveList = useMemo(() => {
        const uname = me?.username;
        if (!uname) return [];
        const out = [];
        for (const t of tasks || []) {
            if (!t || t.stage === 'archived') continue;
            const myBranches = (t.branches_summary || []).filter(
                (b) => b.executor === uname && b.line_status !== 'archived',
            );
            const isExec = myBranches.length > 0 || t.executor === uname || (t.line_executors || []).includes(uname);
            if (!isExec) continue;
            const primaryBranch = myBranches.find((b) => b.kind === 'resp') || myBranches[0] || null;
            out.push({ task: t, branch: primaryBranch });
        }
        return out;
    }, [me, tasks]);

    // 我已办结归档事项（合并 /tasks?stage=archived 与全局 tasks，按 id 去重）
    const myArchivedList = useMemo(() => {
        const uname = me?.username;
        if (!uname) return [];
        const map = new Map();
        for (const t of [...(archivedApiTasks || []), ...(tasks || [])]) {
            if (!t || t.stage !== 'archived') continue;
            const myBranches = (t.branches_summary || []).filter((b) => b.executor === uname);
            const isExec = myBranches.length > 0 || t.executor === uname || (t.line_executors || []).includes(uname);
            if (!isExec) continue;
            if (!map.has(t.id)) {
                const primaryBranch = myBranches.find((b) => b.kind === 'resp') || myBranches[0] || null;
                map.set(t.id, { task: t, branch: primaryBranch });
            }
        }
        return [...map.values()];
    }, [me, archivedApiTasks, tasks]);

    const totalTodos = (todos || []).length;

    // 智能默认落点：若待我办理 == 0 且 我承办推进中 > 0，自动展示在办列表，杜绝空白死胡同
    const effectiveTab =
        tab ||
        (totalTodos > 0 ? 'todo' : myActiveList.length > 0 ? 'active' : myArchivedList.length > 0 ? 'archived' : 'todo');

    const filterTaskEntries = (entries) => {
        const q = kw.trim().toLowerCase();
        if (!q) return entries;
        return entries.filter(({ task: t }) =>
            `${t.display_code || ''} ${t.code || ''} ${t.title || ''} ${t.category_name || ''}`
                .toLowerCase()
                .includes(q),
        );
    };

    const filteredActive = useMemo(() => filterTaskEntries(myActiveList), [myActiveList, kw]);
    const filteredArchived = useMemo(() => filterTaskEntries(myArchivedList), [myArchivedList, kw]);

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

    const metricItems = useMemo(
        () => [
            {
                key: 'todo',
                label: '待我办理',
                value: totalTodos,
                tone: totalTodos > 0 ? 'warn' : undefined,
                sub: '方案 · 待报提醒 · 要求',
                testId: 'sup-exec-kpi-todo',
            },
            {
                key: 'active',
                label: '我承办推进中',
                value: myActiveList.length,
                tone: 'brand',
                sub: '随时填报进展或申请结项',
                testId: 'sup-exec-kpi-active',
            },
            {
                key: 'archived',
                label: '我已办结归档',
                value: myArchivedList.length,
                sub: '查阅历次填报与佐证附件',
                testId: 'sup-exec-kpi-archived',
            },
        ],
        [totalTodos, myActiveList.length, myArchivedList.length],
    );

    if (loading && totalTodos === 0 && myActiveList.length === 0 && myArchivedList.length === 0) {
        return <TableSkeleton rows={5} />;
    }

    const renderTaskEntryRow = ({ task: t, branch: b }, mode) => {
        const shown = displayCode(t);
        const deptLabel = b ? deptNames?.[b.dept_id] || '' : '';
        const dl = b?.deadline || t.deadline || '';
        const stMeta = b ? resolveBranchStatusMeta(b, t.stage, today) : resolveTaskStatusMeta(t, today);
        const hold = formatHoldSummary(t);

        return (
            <div
                key={`${mode}-${t.id}`}
                className="sup-todo-row"
                role="button"
                tabIndex={0}
                data-testid={`sup-undertaken-row-${t.id}`}
                onClick={() => openTask(t.id)}
                onKeyDown={(e) => {
                    if (e.key === 'Enter') openTask(t.id);
                }}
            >
                <div style={{ minWidth: 0, flex: 1 }}>
                    <div className="q-cell-title">{t.title}</div>
                    <div className="q-cell-meta" style={{ marginTop: 4 }}>
                        {shown ? <span className="q-mono">{shown}</span> : null}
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
                        {dl ? (
                            <>
                                <span>·</span>
                                <span className="q-mono">{`时限 ${dl}`}</span>
                            </>
                        ) : null}
                        <span>·</span>
                        <StatusDot tone={stMeta.tone} label={stMeta.label} />
                        {mode === 'active' && hold ? (
                            <>
                                <span>·</span>
                                <span>{hold}</span>
                            </>
                        ) : null}
                        {mode === 'archived' && t.archived_at ? (
                            <>
                                <span>·</span>
                                <span>{`归档于 ${String(t.archived_at).slice(0, 10)}`}</span>
                            </>
                        ) : null}
                    </div>
                </div>
                <div style={{ display: 'flex', alignItems: 'center', gap: 8 }} onClick={(e) => e.stopPropagation()}>
                    {mode === 'active' ? (
                        <Button
                            size="sm"
                            variant={t.stage === 'active' && b?.line_status === 'active' ? 'primary' : 'secondary'}
                            onClick={() => openTask(t.id)}
                            data-testid={`sup-exec-report-btn-${t.id}`}
                        >
                            {t.stage === 'active' && b?.line_status === 'active' ? '填报进展' : '查看详情'}
                        </Button>
                    ) : (
                        <Button
                            size="sm"
                            variant="secondary"
                            onClick={() => openTask(t.id)}
                            data-testid={`sup-exec-archive-btn-${t.id}`}
                        >
                            查阅档案
                        </Button>
                    )}
                </div>
            </div>
        );
    };

    return (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 18, maxWidth: 1080 }} data-testid="sup-view-body-todo">
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12, flexWrap: 'wrap' }}>
                <div>
                    <div style={{ fontSize: 'var(--q-fs-title)', fontWeight: 600 }}>
                        {greetingNow()}，{me?.username ? uName(me.username) : ''}
                    </div>
                    <div className="q-subtle" style={{ marginTop: 2 }}>
                        {totalTodos > 0
                            ? `当前共有 ${totalTodos} 项待您办理的提醒，另有 ${myActiveList.length} 项承办事项常态推进中`
                            : myActiveList.length > 0
                              ? `待办提醒已清零，当前共有 ${myActiveList.length} 项承办事项可随时填报进展或申请结项`
                              : '所有承接、填报与签批事项均已处理完毕'}
                    </div>
                </div>
                <SearchInput
                    value={kw}
                    onChange={setKw}
                    placeholder="搜索编号（DB-YYYY-NNN）或事项…"
                    style={{ width: 256 }}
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
                groups.decide.length === 0 && groups.fill.length === 0 && groups.ack.length === 0 ? (
                    <EmptyState
                        icon="checkCircle"
                        title="当前没有待办理提醒"
                        desc="立项方案拟定、退回重改、周期未填报提醒及领导最新要求会实时汇集在此处。"
                        action={
                            myActiveList.length > 0 ? (
                                <Button size="sm" variant="primary" onClick={() => setTab('active')}>
                                    {`去填报推进中事项（${myActiveList.length}）`}
                                </Button>
                            ) : null
                        }
                    />
                ) : (
                    <div style={{ display: 'flex', flexDirection: 'column', gap: 22 }}>
                        <TodoGroup title="需要我决定" items={groups.decide} onItemClick={handleItemClick} />
                        <TodoGroup title="需要我办理 / 填报" items={groups.fill} onItemClick={handleItemClick} />
                        <TodoGroup
                            title="需要我知晓"
                            items={groups.ack}
                            onItemClick={handleItemClick}
                            onQuickAck={handleQuickAck}
                            ackingId={ackingId}
                        />
                    </div>
                )
            ) : effectiveTab === 'active' ? (
                filteredActive.length === 0 ? (
                    <EmptyState
                        icon="inbox"
                        title="暂无在办承办事项"
                        desc="当部门负责人将督办事项指派给您后，生效即可在此随时填报阶段进展或提报已完成。"
                    />
                ) : (
                    <div className="sup-todo-list" data-testid="sup-todo-undertaken-list">
                        {filteredActive.map((entry) => renderTaskEntryRow(entry, 'active'))}
                    </div>
                )
            ) : filteredArchived.length === 0 ? (
                <EmptyState
                    icon="inbox"
                    title="暂无已办结归档事项"
                    desc="您承办并经四档销项评定归档的历史事项及佐证附件将永久留存在此处供随时回查。"
                />
            ) : (
                <div className="sup-todo-list" data-testid="sup-todo-archived-list">
                    {filteredArchived.map((entry) => renderTaskEntryRow(entry, 'archived'))}
                </div>
            )}
        </div>
    );
}
