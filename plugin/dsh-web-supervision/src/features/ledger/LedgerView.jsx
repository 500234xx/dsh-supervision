import React, { useMemo, useState } from 'react';
import { AttentionStrip, Button, Tabs } from '@dsh-web/ui';
import { useSupData } from '../../app/DataProvider.jsx';
import { buildSupDownloadUrl } from '../../app/api.js';
import { isTaskDueSoon, isTaskRespOverdue, todayIsoCn } from '../../lib/status.js';
import { AttentionPanel } from './AttentionPanel.jsx';
import { LedgerToolbar } from './LedgerToolbar.jsx';
import { LedgerTable } from './LedgerTable.jsx';

export function LedgerView() {
    const {
        me,
        cats,
        tasks,
        todos,
        depts,
        deptNames,
        attention,
        pendingImports,
        loading,
        loadError,
        reload,
        openTask,
        openCreate,
        openImport,
    } = useSupData();

    // S1 筛选状态严格本地化在 LedgerView 内，绝不污染我的待办
    const [catFilter, setCatFilter] = useState('all');
    const [kw, setKw] = useState('');
    const [deptId, setDeptId] = useState('');
    const [stage, setStage] = useState('');
    const [quickFilter, setQuickFilter] = useState('');
    const [attentionOpen, setAttentionOpen] = useState(false);

    const isInspector = Boolean(me?.inspector);
    const today = todayIsoCn();

    const todoTaskIds = useMemo(
        () => new Set((todos || []).map((td) => td.task_id).filter(Boolean)),
        [todos],
    );

    const enabledCats = useMemo(() => (cats || []).filter((c) => c.enabled !== false), [cats]);

    const catTabs = useMemo(() => {
        const byCat = {};
        for (const t of tasks || []) {
            byCat[t.category_id] = (byCat[t.category_id] || 0) + 1;
        }
        return [
            { value: 'all', label: '全部', count: (tasks || []).length, testId: 'sup-cat-tab-all' },
            ...enabledCats.map((c) => ({
                value: String(c.id),
                label: c.name,
                count: byCat[c.id] || 0,
                testId: `sup-cat-tab-${c.id}`,
            })),
        ];
    }, [enabledCats, tasks]);

    const catScopedTasks = useMemo(() => {
        if (catFilter === 'all') return tasks || [];
        return (tasks || []).filter((t) => String(t.category_id) === String(catFilter));
    }, [tasks, catFilter]);

    const counts = useMemo(() => {
        let active = 0;
        let overdue = 0;
        let coopLag = 0;
        let dueSoon = 0;
        let mine = 0;
        for (const t of catScopedTasks) {
            if (t.stage !== 'archived') active += 1;
            if (isTaskRespOverdue(t, today)) overdue += 1;
            if (t.stage !== 'archived' && (t.coop_lag_depts || []).length > 0) coopLag += 1;
            if (isTaskDueSoon(t, today)) dueSoon += 1;
            if (todoTaskIds.has(t.id) || t.held_info?.is_me) mine += 1;
        }
        return { active, overdue, coopLag, dueSoon, mine };
    }, [catScopedTasks, today, todoTaskIds]);

    const filteredRows = useMemo(() => {
        const q = kw.trim().toLowerCase();
        return catScopedTasks.filter((t) => {
            if (deptId) {
                const did = Number(deptId);
                const inResp = (t.dept_ids || []).includes(did);
                const inCoop = (t.coop_ids || []).includes(did);
                if (!inResp && !inCoop) return false;
            }
            if (stage && t.stage !== stage) return false;
            if (quickFilter === 'active' && t.stage === 'archived') return false;
            if (quickFilter === 'overdue' && !isTaskRespOverdue(t, today)) return false;
            if (quickFilter === 'coop_lag' && (t.stage === 'archived' || !(t.coop_lag_depts || []).length)) return false;
            if (quickFilter === 'due_soon' && !isTaskDueSoon(t, today)) return false;
            if (quickFilter === 'mine' && !(todoTaskIds.has(t.id) || t.held_info?.is_me)) return false;
            if (q) {
                const hay = `${t.code || ''} ${t.title || ''} ${t.category_name || ''} ${t.l1_name || ''} ${t.l2_name || ''} ${t.l3_name || ''} ${t.remark || ''}`.toLowerCase();
                if (!hay.includes(q)) return false;
            }
            return true;
        });
    }, [catScopedTasks, deptId, stage, quickFilter, kw, today, todoTaskIds]);

    const deptOptions = useMemo(
        () =>
            (depts || [])
                .filter((d) => d.enabled !== false)
                .map((d) => ({ value: String(d.id), label: d.name })),
        [depts],
    );

    const attentionSegments = useMemo(() => {
        const segs = [];
        if (attention.length > 0) {
            segs.push({ key: 'qc', tone: 'warn', label: `${attention.length} 条填报需关注` });
        }
        if (pendingImports.length > 0) {
            segs.push({ key: 'imp', tone: 'active', label: `${pendingImports.length} 批纪要待核对` });
        }
        return segs;
    }, [attention.length, pendingImports.length]);

    const handleExport = () => {
        const params = new URLSearchParams();
        if (catFilter !== 'all') {
            params.set('category_id', String(catFilter));
        }
        if (kw || deptId || stage || quickFilter) {
            params.set('ids', filteredRows.length > 0 ? filteredRows.map((r) => r.id).join(',') : 'none');
        }
        const qs = params.toString();
        window.open(buildSupDownloadUrl(`/export/tasks${qs ? `?${qs}` : ''}`), '_blank', 'noopener');
    };

    const resetFilters = () => {
        setKw('');
        setDeptId('');
        setStage('');
        setQuickFilter('');
    };

    return (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }} data-testid="sup-view-body-ledger">
            <div className="sup-subhead">
                <Tabs
                    size="sm"
                    items={catTabs}
                    value={catFilter}
                    onChange={setCatFilter}
                    testId="sup-ledger-cat-tabs"
                />
                {isInspector ? (
                    <Button
                        variant="primary"
                        icon="plus"
                        data-testid="sup-create"
                        onClick={() => openCreate(catFilter !== 'all' ? Number(catFilter) : null)}
                    >
                        新建任务
                    </Button>
                ) : null}
            </div>

            <LedgerToolbar
                kw={kw}
                onKwChange={setKw}
                deptId={deptId}
                onDeptChange={setDeptId}
                stage={stage}
                onStageChange={setStage}
                quickFilter={quickFilter}
                onQuickFilterChange={setQuickFilter}
                counts={counts}
                deptOptions={deptOptions}
                isInspector={isInspector}
                filteredCount={filteredRows.length}
                onOpenImport={() => openImport({ categoryId: catFilter !== 'all' ? Number(catFilter) : null })}
                onExport={handleExport}
                onReset={resetFilters}
            />

            {isInspector && attentionSegments.length > 0 ? (
                <AttentionStrip
                    segments={attentionSegments}
                    actionText="查看诊断"
                    onClick={() => setAttentionOpen(true)}
                    testId="sup-attention-strip"
                />
            ) : null}

            <LedgerTable
                rows={filteredRows}
                loading={loading}
                error={loadError}
                onRetry={reload}
                deptNames={deptNames}
                todoTaskIds={todoTaskIds}
                onOpenTask={openTask}
                emptyAction={
                    isInspector ? (
                        <Button variant="primary" size="sm" icon="plus" onClick={() => openCreate()}>
                            新建任务
                        </Button>
                    ) : null
                }
            />

            <AttentionPanel
                open={attentionOpen}
                onClose={() => setAttentionOpen(false)}
                attention={attention}
                pendingImports={pendingImports}
                onOpenTask={openTask}
                onResumeImport={openImport}
            />
        </div>
    );
}
