// 督办专责专属单主场（全景督办台）：顶部 6 格无框状态总览条直驱满宽表格 + 多选批量删除 + AttentionStrip 提醒
import React, { useMemo, useState } from 'react';
import { AttentionStrip, Button, MetricStrip, Modal, useToast } from '@dsh-web/ui';
import { useSupData } from '../../app/DataProvider.jsx';
import { buildSupDownloadUrl, supApi } from '../../app/api.js';
import { displayCode, taskMatchesDept } from '../../lib/helpers.js';
import {
    isTaskCoopLag,
    isTaskEffectivelyDone,
    isTaskRespOverdue,
} from '../../lib/status.js';
import { AttentionPanel } from './AttentionPanel.jsx';
import { LedgerToolbar } from './LedgerToolbar.jsx';
import { LedgerTable } from './LedgerTable.jsx';

function isRiskTask(task) {
    if (isTaskEffectivelyDone(task)) return false;
    if (isTaskRespOverdue(task)) return true;
    if (isTaskCoopLag(task)) return true;
    return task.status === '延期' || task.status === '滞后';
}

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
    const toast = useToast();

    const [statusTab, setStatusTab] = useState('all'); // 'all' | 'pending_accept' | 'active' | 'risk' | 'mine' | 'archived'
    const [catFilter, setCatFilter] = useState('all');
    const [kw, setKw] = useState('');
    const [deptId, setDeptId] = useState('');
    const [attentionOpen, setAttentionOpen] = useState(false);
    const [selectedIds, setSelectedIds] = useState(() => new Set());
    const [batchDeleteOpen, setBatchDeleteOpen] = useState(false);
    const [batchDeleting, setBatchDeleting] = useState(false);

    const isInspector = Boolean(me?.inspector);
    const canBatchDelete = Boolean(me?.inspector || me?.sup_admin || me?.platform_admin);

    const todoTaskIds = useMemo(
        () => new Set((todos || []).map((td) => td.task_id).filter(Boolean)),
        [todos],
    );

    const enabledCats = useMemo(() => (cats || []).filter((c) => c.enabled !== false), [cats]);

    const catOptions = useMemo(
        () => enabledCats.map((c) => ({ value: String(c.id), label: c.name })),
        [enabledCats],
    );

    const deptScopedTasks = useMemo(() => {
        const q = kw.trim().toLowerCase();
        return (tasks || []).filter((t) => {
            if (catFilter !== 'all' && String(t.category_id) !== String(catFilter)) return false;
            if (deptId && !taskMatchesDept(t, deptId)) return false;
            if (q) {
                const hay = `${t.display_code || ''} ${t.code || ''} ${t.title || ''} ${t.category_name || ''} ${t.l1_name || ''} ${t.l2_name || ''} ${t.l3_name || ''}`.toLowerCase();
                if (!hay.includes(q)) return false;
            }
            return true;
        });
    }, [tasks, catFilter, deptId, kw]);

    const statusCounts = useMemo(() => {
        let pendingAccept = 0;
        let active = 0;
        let risk = 0;
        let mine = 0;
        let archived = 0;
        let included = 0;
        let excluded = 0;
        for (const t of deptScopedTasks) {
            if (t.included === false) excluded += 1;
            else included += 1;
            if (isTaskEffectivelyDone(t)) archived += 1;
            else if (t.stage === 'pending_accept') pendingAccept += 1;
            else if (t.stage === 'active') active += 1;
            if (isRiskTask(t)) risk += 1;
            if (todoTaskIds.has(t.id) || t.held_info?.is_me) mine += 1;
        }
        return {
            all: deptScopedTasks.length,
            included,
            excluded,
            pendingAccept,
            active,
            risk,
            mine,
            archived,
        };
    }, [deptScopedTasks, todoTaskIds]);

    const metricItems = useMemo(
        () => [
            {
                key: 'all',
                label: '全部',
                value: statusCounts.all,
                sub: `已计入统计 ${statusCounts.included} · 未纳入督办 ${statusCounts.excluded}`,
                testId: 'sup-ledger-kpi-all',
            },
            { key: 'pending_accept', label: '待承接', value: statusCounts.pendingAccept, testId: 'sup-ledger-kpi-pending' },
            {
                key: 'active',
                label: '推进中',
                value: statusCounts.active,
                tone: 'brand',
                sub: '在办，不含已归档',
                testId: 'sup-ledger-kpi-active',
            },
            { key: 'risk', label: '超期 / 滞后', value: statusCounts.risk, tone: 'danger', testId: 'sup-ledger-kpi-risk' },
            { key: 'mine', label: '待我处理', value: statusCounts.mine, tone: 'warn', testId: 'sup-ledger-kpi-mine' },
            { key: 'archived', label: '已归档', value: statusCounts.archived, testId: 'sup-ledger-kpi-archived' },
        ],
        [statusCounts],
    );

    const filteredRows = useMemo(() => {
        return deptScopedTasks.filter((t) => {
            if (statusTab === 'pending_accept') return t.stage === 'pending_accept';
            if (statusTab === 'active') return t.stage === 'active';
            if (statusTab === 'risk') return isRiskTask(t);
            if (statusTab === 'mine') return todoTaskIds.has(t.id) || Boolean(t.held_info?.is_me);
            if (statusTab === 'archived') return isTaskEffectivelyDone(t);
            return true;
        });
    }, [deptScopedTasks, statusTab, todoTaskIds]);

    const existingIdSet = useMemo(() => new Set((tasks || []).map((t) => t.id)), [tasks]);
    const validSelectedIds = useMemo(() => {
        const next = new Set();
        for (const id of selectedIds) {
            if (existingIdSet.has(id)) next.add(id);
        }
        return next;
    }, [existingIdSet, selectedIds]);

    const selectedSampleCodes = useMemo(() => {
        return (tasks || [])
            .filter((t) => validSelectedIds.has(t.id))
            .slice(0, 6)
            .map((t) => displayCode(t));
    }, [tasks, validSelectedIds]);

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

    const handleConfirmBatchDelete = async () => {
        const ids = [...validSelectedIds];
        if (!ids.length) return;
        setBatchDeleting(true);
        try {
            const res = await supApi('/tasks/batch-delete', {
                method: 'POST',
                body: { task_ids: ids },
            });
            toast?.(`已批量删除 ${res.deleted_count ?? ids.length} 项督办任务`);
            setSelectedIds(new Set());
            setBatchDeleteOpen(false);
            await reload();
        } catch (err) {
            toast?.(err.message || '批量删除失败', 'danger');
        } finally {
            setBatchDeleting(false);
        }
    };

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
            segs.push({ key: 'qc', tone: 'warn', label: `${attention.length} 条错派退转与质量诊断需关注` });
        }
        if (pendingImports.length > 0) {
            segs.push({ key: 'imp', tone: 'active', label: `${pendingImports.length} 批纪要待核对入库` });
        }
        return segs;
    }, [attention.length, pendingImports.length]);

    const handleExport = () => {
        const params = new URLSearchParams();
        if (catFilter !== 'all') {
            params.set('category_id', String(catFilter));
        }
        if (kw || deptId || statusTab !== 'all') {
            params.set('ids', filteredRows.length > 0 ? filteredRows.map((r) => r.id).join(',') : 'none');
        }
        const qs = params.toString();
        window.open(buildSupDownloadUrl(`/export/tasks${qs ? `?${qs}` : ''}`), '_blank', 'noopener');
    };

    const resetFilters = () => {
        setKw('');
        setCatFilter('all');
        setDeptId('');
        setStatusTab('all');
    };

    return (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }} data-testid="sup-view-body-ledger">
            <MetricStrip
                items={metricItems}
                activeKey={statusTab}
                onSelect={(k) => setStatusTab(k || 'all')}
                className="sup-metrics-compact"
                testId="sup-ledger-kpis"
            />
            <div className="q-subtle" data-testid="sup-ledger-caliber">
                点击上方状态数字筛选事项，点击任意行进入派单、填报或签批；右上角可「导入纪要/台账」智能识文立项或「新建任务」。（已计入统计的事项同步汇总至驾驶舱；推进中不含已归档）
            </div>

            {isInspector && attentionSegments.length > 0 ? (
                <AttentionStrip
                    segments={attentionSegments}
                    actionText="查看诊断与待入库批次"
                    onClick={() => setAttentionOpen(true)}
                    testId="sup-attention-strip"
                />
            ) : null}

            <LedgerToolbar
                kw={kw}
                onKwChange={setKw}
                catFilter={catFilter}
                onCatChange={setCatFilter}
                catOptions={catOptions}
                deptId={deptId}
                onDeptChange={setDeptId}
                deptOptions={deptOptions}
                filteredCount={filteredRows.length}
                selectedCount={validSelectedIds.size}
                canBatchDelete={canBatchDelete}
                onClearSelection={() => setSelectedIds(new Set())}
                onBatchDelete={() => setBatchDeleteOpen(true)}
                onExport={handleExport}
                onReset={resetFilters}
            />

            <LedgerTable
                rows={filteredRows}
                loading={loading}
                error={loadError}
                onRetry={reload}
                isInspector={isInspector}
                canBatchSelect={canBatchDelete}
                selectedIds={validSelectedIds}
                onToggleSelect={toggleSelectOne}
                onToggleSelectAll={toggleSelectAll}
                deptNames={deptNames}
                todoTaskIds={todoTaskIds}
                onOpenTask={openTask}
                emptyAction={
                    isInspector ? (
                        <div style={{ display: 'flex', gap: 8 }}>
                            <Button
                                variant="secondary"
                                size="sm"
                                icon="upload"
                                onClick={() => openImport({ categoryId: catFilter !== 'all' ? Number(catFilter) : null })}
                            >
                                导入纪要/台账
                            </Button>
                            <Button
                                variant="primary"
                                size="sm"
                                icon="plus"
                                onClick={() => openCreate(catFilter !== 'all' ? Number(catFilter) : null)}
                            >
                                新建任务
                            </Button>
                        </div>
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

            <Modal
                open={batchDeleteOpen}
                size="s"
                title="批量删除督办任务"
                onClose={() => setBatchDeleteOpen(false)}
                testId="sup-batch-delete-modal"
                footer={
                    <>
                        <Button variant="ghost" onClick={() => setBatchDeleteOpen(false)}>取消</Button>
                        <Button
                            variant="danger-solid"
                            busy={batchDeleting}
                            onClick={handleConfirmBatchDelete}
                            data-testid="sup-batch-delete-confirm"
                        >
                            {`确认永久删除（${validSelectedIds.size} 项）`}
                        </Button>
                    </>
                }
            >
                <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                    <div>
                        即将永久删除已勾选的 <strong>{validSelectedIds.size}</strong> 项督办任务（含关联支线、填报记录、审批历史及附件），删除后不可恢复。
                    </div>
                    {selectedSampleCodes.length > 0 ? (
                        <div className="q-subtle">
                            {`涉及编号：${selectedSampleCodes.join('、')}${validSelectedIds.size > selectedSampleCodes.length ? ' 等' : ''}`}
                        </div>
                    ) : null}
                </div>
            </Modal>
        </div>
    );
}
