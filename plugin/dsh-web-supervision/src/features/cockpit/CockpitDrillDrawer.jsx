// 驾驶舱全要素联动快览抽屉：点击任意指标卡、排行横条/色段、未办部门、类别扇区、周趋势柱或日历日期即刻滑出
import React, { useMemo, useState } from 'react';
import {
    Button,
    Drawer,
    EmptyState,
    Field,
    Modal,
    SearchInput,
    Segmented,
    StatusDot,
    Tag,
    Textarea,
    useToast,
} from '@dsh-web/ui';
import { supApi } from '../../app/api.js';
import { displayCode } from '../../lib/helpers.js';
import {
    daysUntil,
    isTaskDueSoon,
    isTaskEffectivelyDone,
    isTaskRespOverdue,
    resolveFlowStage,
    resolveTaskStatusMeta,
    todayIsoCn,
} from '../../lib/status.js';
import { FinishDateRangeFilter, matchesArchiveWindow } from '../../shared/FinishDateRangeFilter.jsx';

function computeRiskRank(task, today) {
    if (isTaskEffectivelyDone(task)) return 5;
    if (isTaskRespOverdue(task)) return 0;
    if (isTaskDueSoon(task, today)) return 2;
    if (task.stage === 'active') return 3;
    return 4;
}

function normalizeIncomingStage(rawTab) {
    if (rawTab === 'done') return 'archived';
    if (rawTab === 'normal') return 'active';
    if (rawTab === 'overdue' || rawTab === 'confirm_change' || rawTab === 'active' || rawTab === 'archived') {
        return rawTab;
    }
    return 'all';
}

export function CockpitDrillDrawer({
    open,
    title = '督办事项明细',
    subtitle = '',
    tasks = [],
    initialStatusTab = 'all', // 'all' | 'confirm_change' | 'active' | 'archived' | 'overdue'
    defaultWindowMode = 'all', // 'recent30' | 'all'
    focusDeptId = null,
    me,
    onClose,
    onOpenTask,
    onDirectiveSent,
}) {
    const toast = useToast();
    const today = todayIsoCn();
    const [kw, setKw] = useState('');
    const [statusTab, setStatusTab] = useState(() => normalizeIncomingStage(initialStatusTab));
    const [windowMode, setWindowMode] = useState(defaultWindowMode);
    const [finishFrom, setFinishFrom] = useState('');
    const [finishTo, setFinishTo] = useState('');
    const [cmdTask, setCmdTask] = useState(null);
    const [cmdText, setCmdText] = useState('');
    const [cmdBusy, setCmdBusy] = useState(false);

    React.useEffect(() => {
        if (open) {
            setStatusTab(normalizeIncomingStage(initialStatusTab));
            setWindowMode(defaultWindowMode);
            setFinishFrom('');
            setFinishTo('');
            setKw('');
        }
    }, [open, initialStatusTab, defaultWindowMode, title]);

    const canDirectTask = (tk) => {
        if (isTaskEffectivelyDone(tk)) return false;
        const u = me?.username;
        if (!u) return false;
        if (me?.inspector) return true;
        if ((tk.issue_leaders || []).includes(u)) return true;
        if ((tk.resp_branches || []).some((b) => (b.lead_leaders || []).includes(u))) return true;
        if ((tk.coop_branches || []).some((b) => (b.lead_leaders || []).includes(u))) return true;
        return false;
    };

    const counts = useMemo(() => {
        let confirmChange = 0;
        let active = 0;
        let archived = 0;
        let overdue = 0;
        for (const t of tasks || []) {
            const fs = resolveFlowStage(t);
            if (fs === 'archived') archived += 1;
            else if (fs === 'confirm_change') confirmChange += 1;
            else active += 1;
            if (!isTaskEffectivelyDone(t) && isTaskRespOverdue(t)) overdue += 1;
        }
        return { all: (tasks || []).length, confirmChange, active, archived, overdue };
    }, [tasks]);

    const filteredRows = useMemo(() => {
        const q = kw.trim().toLowerCase();
        const effWindow =
            statusTab === 'archived' && windowMode === 'recent30' && !finishFrom && !finishTo
                ? 'all'
                : windowMode;
        const out = (tasks || []).filter((t) => {
            if (!matchesArchiveWindow(t, { windowMode: effWindow, finishFrom, finishTo }, today)) {
                return false;
            }
            const fs = resolveFlowStage(t);
            if (statusTab === 'confirm_change' && fs !== 'confirm_change') return false;
            if (statusTab === 'active' && fs !== 'active') return false;
            if (statusTab === 'archived' && fs !== 'archived') return false;
            if (statusTab === 'overdue' && (isTaskEffectivelyDone(t) || !isTaskRespOverdue(t))) return false;

            if (q) {
                const hay = `${t.display_code || ''} ${t.code || ''} ${t.title || ''} ${t.category_name || ''} ${t.lead_leader_label || ''} ${t.resp_dept_label || ''} ${t.coop_dept_label || ''}`.toLowerCase();
                if (!hay.includes(q)) return false;
            }
            return true;
        });
        return out.sort((a, b) => {
            const ra = computeRiskRank(a, today);
            const rb = computeRiskRank(b, today);
            if (ra !== rb) return ra - rb;
            return String(a.deadline || '9999').localeCompare(String(b.deadline || '9999'));
        });
    }, [tasks, statusTab, kw, windowMode, finishFrom, finishTo, today]);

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

    return (
        <>
            <Drawer
                open={open}
                size="l"
                eyebrow={subtitle || `共命中 ${counts.all} 项督办事项`}
                title={title}
                onClose={onClose}
                testId="sup-ck-drill-drawer"
            >
                <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
                    <div className="sup-toolbar">
                        <Segmented
                            items={[
                                { value: 'all', label: `全部 (${counts.all})` },
                                { value: 'confirm_change', label: `标准确认/变更 (${counts.confirmChange})` },
                                { value: 'active', label: `常态推进 (${counts.active})` },
                                { value: 'archived', label: `销项归档 (${counts.archived})` },
                                { value: 'overdue', label: `超期任务 (${counts.overdue})` },
                            ]}
                            value={statusTab}
                            onChange={setStatusTab}
                            testId="sup-ck-drill-status"
                        />
                        <SearchInput
                            value={kw}
                            onChange={setKw}
                            placeholder="搜索事项内容…"
                            className="sup-search"
                            data-testid="sup-ck-drill-search"
                        />
                    </div>
                    <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
                        <FinishDateRangeFilter
                            windowMode={statusTab === 'archived' && !finishFrom && !finishTo ? 'all' : windowMode}
                            onWindowModeChange={setWindowMode}
                            finishFrom={finishFrom}
                            onFinishFromChange={setFinishFrom}
                            finishTo={finishTo}
                            onFinishToChange={setFinishTo}
                            showWindowToggle={statusTab !== 'archived'}
                            testId="sup-ck-drill-finish-filter"
                        />
                    </div>

                    {filteredRows.length === 0 ? (
                        <EmptyState
                            icon="inbox"
                            title="当前筛选条件下暂无督办事项"
                            desc="可切换上方状态分类或清除关键词查看其他事项。"
                        />
                    ) : (
                        <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
                            {filteredRows.map((row, idx) => {
                                const shown = displayCode(row);
                                const st = resolveTaskStatusMeta(row, today);
                                const done = isTaskEffectivelyDone(row);
                                const diff = !done && row.deadline ? daysUntil(row.deadline, today) : null;
                                const allBrs = [...(row.resp_branches || []), ...(row.coop_branches || [])];
                                const focusBr =
                                    (focusDeptId != null
                                        ? allBrs.find((b) => Number(b.dept_id) === Number(focusDeptId))
                                        : null) ||
                                    row.resp_branches?.[0] ||
                                    allBrs[0] ||
                                    null;

                                return (
                                    <div
                                        key={row.id}
                                        className="sup-branch-card sup-card-interactive sup-stagger-item"
                                        style={{
                                            '--sup-i': idx,
                                            border: '1px solid var(--q-line-strong)',
                                            cursor: 'pointer',
                                        }}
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
                                                    <span className="q-mono">{shown}</span>
                                                    {row.category_name ? <span>· {row.category_name}</span> : null}
                                                    {row.resp_dept_label ? <span>· 主办：{row.resp_dept_label}</span> : null}
                                                    {row.lead_leader_label ? <span>· 分管：{row.lead_leader_label}</span> : null}
                                                    {row.deadline ? (
                                                        <span className="q-mono">
                                                            {`· 时限 ${row.deadline}${diff != null && diff < 0 ? `（超期${Math.abs(diff)}天）` : ''}`}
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
                                                    <div className="sup-std-vs-prog__label">
                                                        {`完成标准${focusBr?.dept_name ? `（${focusBr.dept_name}）` : ''}`}
                                                    </div>
                                                    <div className="sup-std-vs-prog__body">
                                                        {focusBr?.standard || <span className="q-subtle">待确认完成标准</span>}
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
                                                查看详情 / 办理
                                            </Button>
                                        </div>
                                    </div>
                                );
                            })}
                        </div>
                    )}
                </div>
            </Drawer>

            <Modal
                open={Boolean(cmdTask)}
                size="s"
                title={cmdTask ? `下达督办要求 · ${displayCode(cmdTask)}` : '下达督办要求'}
                onClose={() => setCmdTask(null)}
                footer={
                    <>
                        <Button variant="ghost" onClick={() => setCmdTask(null)}>取消</Button>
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
                            placeholder="请输入工作指示或整改限期要求，系统将直推相关领导、部门负责人、管理员、执行人及督办专责待办…"
                            data-testid="sup-ck-cmd-input"
                        />
                    </Field>
                </div>
            </Modal>
        </>
    );
}
