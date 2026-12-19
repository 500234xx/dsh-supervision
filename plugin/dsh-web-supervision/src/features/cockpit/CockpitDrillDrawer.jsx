// 统一三层树形驾驶舱下钻抽屉（全部任务 / 超期任务 / 排行点击）：【未办 / 已办】→【任务类别】→【部门中心】
import React, { useEffect, useMemo, useState } from 'react';
import {
    Button,
    Drawer,
    Field,
    Modal,
    SearchInput,
    StatusDot,
    Textarea,
    useToast,
} from '@dsh-web/ui';
import { supApi } from '../../app/api.js';
import { displayCode, stripStandardPrefix } from '../../lib/helpers.js';
import {
    daysUntil,
    isBranchEffectivelyDone,
    isTaskEffectivelyDone,
    isTaskRespOverdue,
    resolveTaskStatusMeta,
    todayIsoCn,
} from '../../lib/status.js';
import { FinishDateRangeFilter, matchesArchiveWindow } from '../../shared/FinishDateRangeFilter.jsx';
import { UnifiedTaskTree } from './UnifiedTaskTreeDrawer.jsx';

export function CockpitDrillDrawer({
    open,
    title = '督办事项明细',
    subtitle = '',
    tasks = [],
    cats = [],
    initialStatusTab = 'all',
    defaultArchiveStatus = 'all',
    focusDeptId = null,
    focusExecutor = null,
    me,
    onClose,
    onOpenTask,
    onDirectiveSent,
}) {
    const toast = useToast();
    const today = todayIsoCn();
    const [kw, setKw] = useState('');
    const [archiveStatus, setArchiveStatus] = useState(defaultArchiveStatus);
    const [finishFrom, setFinishFrom] = useState('');
    const [finishTo, setFinishTo] = useState('');
    const [cmdTask, setCmdTask] = useState(null);
    const [cmdText, setCmdText] = useState('');
    const [cmdBusy, setCmdBusy] = useState(false);

    useEffect(() => {
        if (open) {
            setArchiveStatus(defaultArchiveStatus);
            setFinishFrom('');
            setFinishTo('');
            setKw('');
        }
    }, [open, defaultArchiveStatus, title]);

    const catById = useMemo(() => {
        const m = new Map();
        for (const c of cats || []) m.set(Number(c.id), c);
        return m;
    }, [cats]);

    // 严格收窄「下达要求」权限：仅任务下达领导与牵头领导可下达，督办专责严禁下达
    const canDirectTask = (tk) => {
        if (isTaskEffectivelyDone(tk)) return false;
        const u = me?.username;
        if (!u) return false;
        if ((tk.issue_leaders || []).includes(u)) return true;
        if ((tk.resp_branches || []).some((b) => (b.lead_leaders || []).includes(u))) return true;
        if ((tk.lead_leaders || []).includes(u)) return true;
        return false;
    };

    const qLower = kw.trim().toLowerCase();

    const treeSections = useMemo(() => {
        const undone = [];
        const done = [];
        for (const t of tasks || []) {
            const respBrs = t.resp_branches || [];
            const matchedBrs = respBrs.filter((b) => {
                if (focusDeptId != null && Number(b.dept_id) !== Number(focusDeptId)) return false;
                if (focusExecutor != null && (b.executor || '__unassigned__') !== focusExecutor) return false;
                return true;
            });
            const focusBr =
                matchedBrs[0] ||
                (focusDeptId != null
                    ? respBrs.find((b) => Number(b.dept_id) === Number(focusDeptId))
                    : null) ||
                respBrs[0] ||
                null;
            const scopedDone =
                (focusDeptId != null || focusExecutor != null) && matchedBrs.length > 0
                    ? isTaskEffectivelyDone(t) || matchedBrs.every((b) => isBranchEffectivelyDone(b))
                    : isTaskEffectivelyDone(t);
            const scopedOverdue =
                (focusDeptId != null || focusExecutor != null) && matchedBrs.length > 0
                    ? !scopedDone && matchedBrs.some((b) => !isBranchEffectivelyDone(b) && b.overdue)
                    : !scopedDone && isTaskRespOverdue(t);

            if (initialStatusTab === 'overdue' && !scopedOverdue) {
                continue;
            }
            if (initialStatusTab === 'done' && !scopedDone) {
                continue;
            }
            if (initialStatusTab === 'normal' && (scopedDone || scopedOverdue)) {
                continue;
            }
            if (!matchesArchiveWindow(t, { archiveStatus, finishFrom, finishTo })) {
                continue;
            }
            if (qLower) {
                const hay = `${t.display_code || ''} ${t.code || ''} ${t.title || ''} ${t.category_name || ''} ${t.lead_leader_label || ''} ${t.resp_dept_label || ''}`.toLowerCase();
                if (!hay.includes(qLower)) continue;
            }
            const cat = catById.get(Number(t.category_id));
            const deptName =
                focusDeptId != null
                    ? focusBr?.dept_name || t.resp_dept_label || '主办归口'
                    : t.resp_dept_label || focusBr?.dept_name || '主办归口';
            const deptKey =
                focusDeptId != null
                    ? String(focusBr?.dept_id || deptName)
                    : String(
                          (respBrs.length > 1 ? respBrs.map((b) => b.dept_id).join('-') : focusBr?.dept_id) ||
                              deptName,
                      );
            const item = {
                ...t,
                _focusBr: focusBr,
                _scopedDone: scopedDone,
                categoryKey: String(t.category_id || cat?.id || t.category_name || 'other'),
                categoryCode: t.category_code || cat?.code || '',
                categoryName: t.category_name || cat?.name || '综合督办事项',
                deptKey,
                deptName,
            };
            if (scopedDone) done.push(item);
            else undone.push(item);
        }
        return [
            { key: 'undone', label: '未办（推进中）', items: undone },
            { key: 'done', label: '已办（已归档）', items: done },
        ];
    }, [tasks, catById, initialStatusTab, archiveStatus, finishFrom, finishTo, qLower, focusDeptId, focusExecutor]);

    const visibleCount = useMemo(
        () => treeSections.reduce((acc, s) => acc + (s.items?.length || 0), 0),
        [treeSections],
    );

    const submitDirective = async () => {
        if (!cmdTask || !cmdText.trim()) return;
        setCmdBusy(true);
        try {
            await supApi(`/tasks/${cmdTask.id}/directives`, {
                method: 'POST',
                body: { text: cmdText.trim(), note: cmdText.trim() },
            });
            toast?.(`已向「${displayCode(cmdTask)}」责任链同步下达最新要求`);
            setCmdTask(null);
            setCmdText('');
            if (onDirectiveSent) await onDirectiveSent();
        } catch (err) {
            toast?.(err.message || '下达要求失败', 'danger');
        } finally {
            setCmdBusy(false);
        }
    };

    const renderTaskRow = (row) => {
        const shown = displayCode(row);
        const st = resolveTaskStatusMeta(row, today);
        const done = isTaskEffectivelyDone(row);
        const diff = !done && row.deadline ? daysUntil(row.deadline, today) : null;
        const focusBr = row._focusBr;

        return (
            <div
                key={row.id}
                className="sup-todo-row"
                style={{ flexDirection: 'column', alignItems: 'stretch', gap: 8, padding: '10px 12px' }}
                onClick={() => {
                    onClose?.();
                    onOpenTask?.(row.id);
                }}
                data-testid={`sup-ck-drill-card-${row.id}`}
            >
                <div style={{ display: 'flex', alignItems: 'flex-start', justifyContent: 'space-between', gap: 12 }}>
                    <div style={{ minWidth: 0, flex: 1 }}>
                        <div className="q-cell-title">{row.title}</div>
                        <div className="q-cell-meta" style={{ marginTop: 4, flexWrap: 'wrap' }}>
                            <span className="sup-meta-seg q-mono">{shown}</span>
                            {row.lead_leader_label ? <span className="sup-meta-seg">{`牵头：${row.lead_leader_label}`}</span> : null}
                            {row.deadline ? (
                                <span className="sup-meta-seg q-mono">
                                    {`时限 ${row.deadline}${diff != null && diff < 0 ? `（超期${Math.abs(diff)}天）` : ''}`}
                                </span>
                            ) : null}
                        </div>
                    </div>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexShrink: 0 }}>
                        <StatusDot tone={st.tone} label={st.label} />
                        {row.progress_pct != null ? (
                            <span className="q-mono" style={{ fontWeight: 600, color: 'var(--q-brand-text)' }}>
                                {Math.round(row.progress_pct)}%
                            </span>
                        ) : null}
                    </div>
                </div>

                {(focusBr?.standard || focusBr?.progress_note || row.progress) ? (
                    <div className="sup-std-vs-prog sup-std-vs-prog--compact">
                        <div className="sup-std-vs-prog__col">
                            <div className="sup-std-vs-prog__label">完成标准</div>
                            <div className="sup-std-vs-prog__body">
                                {focusBr?.standard ? stripStandardPrefix(focusBr.standard) : <span className="q-subtle">待确认完成标准</span>}
                            </div>
                        </div>
                        <div className="sup-std-vs-prog__col sup-std-vs-prog__col--prog">
                            <div className="sup-std-vs-prog__label">最新填报进展</div>
                            <div className="sup-std-vs-prog__body">
                                {focusBr?.progress_note || row.progress || <span className="q-subtle">暂未填报进展</span>}
                            </div>
                        </div>
                    </div>
                ) : null}

                <div
                    style={{ display: 'flex', justifyContent: 'flex-end', gap: 8 }}
                    onClick={(e) => e.stopPropagation()}
                >
                    {canDirectTask(row) ? (
                        <Button
                            size="sm"
                            variant="secondary"
                            data-testid={`sup-prio-cmd-${row.code}`}
                            onClick={() => {
                                setCmdTask(row);
                                setCmdText('');
                            }}
                        >
                            下达要求
                        </Button>
                    ) : null}
                    <Button
                        size="sm"
                        variant="primary"
                        onClick={() => {
                            onClose?.();
                            onOpenTask?.(row.id);
                        }}
                    >
                        查看详情
                    </Button>
                </div>
            </div>
        );
    };

    return (
        <>
            <Drawer
                open={open}
                size="l"
                eyebrow={
                    visibleCount !== (tasks || []).length
                        ? `当前展示 ${visibleCount} / 共 ${(tasks || []).length} 项${subtitle ? ` · ${subtitle}` : ''}`
                        : subtitle || `共命中 ${(tasks || []).length} 项督办事项`
                }
                title={title}
                onClose={onClose}
                testId="sup-ck-drill-drawer"
                holdBar={
                    <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 10, flexWrap: 'wrap', width: '100%' }}>
                        <SearchInput
                            value={kw}
                            onChange={setKw}
                            placeholder="搜索事项内容或部门…"
                            className="sup-search"
                            data-testid="sup-ck-drill-search"
                        />
                        <FinishDateRangeFilter
                            archiveStatus={archiveStatus}
                            onArchiveStatusChange={setArchiveStatus}
                            finishFrom={finishFrom}
                            onFinishFromChange={setFinishFrom}
                            finishTo={finishTo}
                            onFinishToChange={setFinishTo}
                            showArchiveToggle={initialStatusTab !== 'overdue' && initialStatusTab !== 'done'}
                            testId="sup-ck-drill-finish-filter"
                        />
                    </div>
                }
            >
                <UnifiedTaskTree
                    sections={treeSections}
                    forceExpandAll={Boolean(qLower)}
                    renderRow={renderTaskRow}
                    emptyTitle="当前筛选条件下暂无督办事项"
                    emptyDesc="可清除搜索关键词或调整完结时间窗口查看其他事项。"
                    testId="sup-ck-drill-tree"
                />
            </Drawer>

            <Modal
                open={Boolean(cmdTask)}
                size="s"
                title={cmdTask ? `下达督办要求 · ${displayCode(cmdTask)}` : '下达督办要求'}
                onClose={() => !cmdBusy && setCmdTask(null)}
                footer={
                    <>
                        <Button variant="ghost" disabled={cmdBusy} onClick={() => setCmdTask(null)}>取消</Button>
                        <Button
                            variant="primary"
                            busy={cmdBusy}
                            disabled={!cmdText.trim()}
                            onClick={submitDirective}
                            data-testid="sup-ck-cmd-submit"
                        >
                            确认下达
                        </Button>
                    </>
                }
            >
                <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
                    <div className="q-subtle">{cmdTask?.title}</div>
                    <Field label="最新工作要求" required>
                        <Textarea
                            rows={3}
                            value={cmdText}
                            onChange={(e) => setCmdText(e.target.value)}
                            placeholder="请输入工作指示或整改限期要求，系统将直推相关领导、部门负责人、执行人及督办专责待办…"
                            data-testid="sup-ck-cmd-input"
                        />
                    </Field>
                </div>
            </Modal>
        </>
    );
}
