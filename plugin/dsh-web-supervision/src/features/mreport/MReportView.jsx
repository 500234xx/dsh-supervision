// 周报 + 月报双周期自动就绪工作台（状态筛选、跨部门合并预览总表、全部门 Word 打包导出、快照回滚与失效预警）
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
    Button,
    copyToClipboard,
    Field,
    HelpTip,
    InlineNotice,
    Modal,
    Segmented,
    StatusDot,
    Tag,
    useToast,
} from '@dsh-web/ui';
import { useSupData } from '../../app/DataProvider.jsx';
import { buildSupDownloadUrl, supApi } from '../../app/api.js';
import { todayIsoCn } from '../../lib/status.js';
import {
    currentIsoWeekCn,
    DateInputCn,
    formatIsoWeekCompact,
    MonthPickerCn,
    WeekPickerCn,
} from '../../shared/ChineseDateInputs.jsx';
import { MReportEditor } from './MReportEditor.jsx';
import { MReportList, reportCanUrge, reportItemCount, reportMatchesPeriod } from './MReportList.jsx';
import { MReportMergeDrawer } from './MReportMergeDrawer.jsx';
import { MReportSnapshotDrawer } from './MReportSnapshotDrawer.jsx';

function selectedPeriodCaption(periodType, periodKey) {
    if (periodType === 'weekly') return formatIsoWeekCompact(periodKey);
    const m = /^(\d{4})-(\d{2})$/.exec(String(periodKey || '').trim());
    if (m) return `${Number(m[1])}年${Number(m[2])}月`;
    return String(periodKey || '');
}

export function MReportView() {
    const { me, refreshTick, reload, openTask, jumpMReportId, setJumpMReportId, companyViewMode } = useSupData();
    const toast = useToast();

    const [periodType, setPeriodType] = useState('monthly'); // 'monthly' | 'weekly'
    const [monthPeriod, setMonthPeriod] = useState(() => todayIsoCn().slice(0, 7));
    const [weekPeriod, setWeekPeriod] = useState(() => currentIsoWeekCn());
    const [statusFilter, setStatusFilter] = useState('all'); // 'all' | 'draft' | 'editing' | 'pending_head' | 'rejected' | 'submitted' | 'merged'
    const [items, setItems] = useState([]);
    const [mergedStale, setMergedStale] = useState(false);
    const [mergedStaleReason, setMergedStaleReason] = useState('');
    const [periodMeta, setPeriodMeta] = useState({
        submit_deadline: '',
        stats_from: '',
        stats_to: '',
        countdown_hours: null,
        is_past_deadline: false,
        require_head_signoff: false,
        unsubmitted_urge_text: '',
    });
    const [loading, setLoading] = useState(true);
    const [urgeAllBusy, setUrgeAllBusy] = useState(false);
    const [urgingId, setUrgingId] = useState(null);
    const [editorId, setEditorId] = useState(null);
    const [mergeDrawerOpen, setMergeDrawerOpen] = useState(false);
    const [mergeInitialTab, setMergeInitialTab] = useState('merge');
    const [snapshotDrawerOpen, setSnapshotDrawerOpen] = useState(false);
    const [periodCfgOpen, setPeriodCfgOpen] = useState(false);
    const [cfgStatsFrom, setCfgStatsFrom] = useState('');
    const [cfgStatsTo, setCfgStatsTo] = useState('');
    const [cfgDeadline, setCfgDeadline] = useState('');
    const [periodCfgBusy, setPeriodCfgBusy] = useState(false);
    const listSeq = useRef(0);

    const isInspector = Boolean(me?.inspector);
    const canManagePeriod = Boolean(isInspector || me?.sup_admin || me?.platform_admin);
    const isCompanyReadonly = Boolean(
        companyViewMode === 'company' && me?.company_readonly_view && !canManagePeriod,
    );
    const activePeriod = periodType === 'weekly' ? weekPeriod : monthPeriod;
    const periodCaption = selectedPeriodCaption(periodType, activePeriod);

    const loadList = useCallback(async () => {
        const seq = ++listSeq.current;
        const requestedType = periodType;
        const requestedPeriod = activePeriod;
        setLoading(true);
        try {
            const params = new URLSearchParams();
            params.set('period_type', requestedType);
            if (requestedPeriod) params.set('period', requestedPeriod);
            if (companyViewMode === 'company') params.set('scope', 'company');
            const res = await supApi(`/mreports?${params.toString()}`);
            if (seq !== listSeq.current) return;
            const responseType = res.period_type || requestedType;
            const responsePeriod = String(res.period || res.month || requestedPeriod);
            if (responseType !== requestedType || responsePeriod !== requestedPeriod) {
                setItems([]);
                setMergedStale(false);
                setMergedStaleReason('');
                setPeriodMeta({
                    submit_deadline: '',
                    stats_from: '',
                    stats_to: '',
                    countdown_hours: null,
                    is_past_deadline: false,
                    require_head_signoff: false,
                    unsubmitted_urge_text: '',
                });
                return;
            }
            const rows = (res.items || []).filter((row) =>
                reportMatchesPeriod(row, requestedType, requestedPeriod),
            );
            const rowStale = rows.find((r) => r.merged_stale);
            const isStale = Boolean(
                res.merged_stale ?? res.issue?.merged_stale ?? Boolean(rowStale),
            );
            const staleReason = String(
                res.merged_stale_reason ||
                    res.issue?.merged_stale_reason ||
                    rowStale?.merged_stale_reason ||
                    '',
            );
            const rawCountdown = res.countdown_hours ?? res.issue?.countdown_hours;
            setItems(rows);
            setMergedStale(isStale);
            setMergedStaleReason(staleReason);
            setPeriodMeta({
                submit_deadline: String(res.submit_deadline ?? res.issue?.submit_deadline ?? ''),
                stats_from: String(res.stats_from ?? res.issue?.stats_from ?? ''),
                stats_to: String(res.stats_to ?? res.issue?.stats_to ?? ''),
                countdown_hours:
                    rawCountdown !== undefined && rawCountdown !== null && rawCountdown !== ''
                        ? Number(rawCountdown)
                        : null,
                is_past_deadline: Boolean(res.is_past_deadline ?? res.issue?.is_past_deadline),
                require_head_signoff: Boolean(res.require_head_signoff),
                unsubmitted_urge_text: String(res.unsubmitted_urge_text || ''),
            });
        } catch (err) {
            if (seq !== listSeq.current) return;
            toast?.(err.message || '加载周月报列表失败', 'danger');
        } finally {
            if (seq === listSeq.current) setLoading(false);
        }
    }, [periodType, activePeriod, companyViewMode, toast]);

    useEffect(() => {
        loadList();
    }, [loadList, refreshTick]);

    useEffect(() => {
        if (jumpMReportId) {
            setEditorId(jumpMReportId);
            setJumpMReportId(null);
        }
    }, [jumpMReportId, setJumpMReportId]);

    const visibleItems = useMemo(
        () => items.filter((row) => reportMatchesPeriod(row, periodType, activePeriod)),
        [items, periodType, activePeriod],
    );

    const statusCounts = useMemo(() => {
        const counts = {
            all: visibleItems.length,
            draft: 0,
            editing: 0,
            pending_head: 0,
            rejected: 0,
            submitted: 0,
            merged: 0,
        };
        for (const row of visibleItems) {
            const st = row?.status;
            if (st && st in counts) counts[st] += 1;
        }
        return counts;
    }, [visibleItems]);

    const filteredItems = useMemo(() => {
        if (statusFilter === 'all') return visibleItems;
        return visibleItems.filter((row) => row.status === statusFilter);
    }, [visibleItems, statusFilter]);

    const urgeableItems = useMemo(() => visibleItems.filter((row) => reportCanUrge(row)), [visibleItems]);
    const periodHasItems = visibleItems.some((row) => reportItemCount(row) > 0);

    const effectiveUrgeText = useMemo(() => {
        if (periodMeta.unsubmitted_urge_text) return periodMeta.unsubmitted_urge_text;
        if (!urgeableItems.length) return '';
        const names = urgeableItems.map((r) => r.dept_name).filter(Boolean).join('、');
        const ddlTxt = periodMeta.submit_deadline
            ? `（截稿期限：${periodMeta.submit_deadline.replace('T', ' ')}）`
            : '';
        return `【督办催办通报】${periodCaption}部门工作情况汇报${ddlTxt}尚有 ${urgeableItems.length} 个部门未正式提交：${names}。请抓紧核对附表进展与正文章节并按期提交。`;
    }, [periodMeta.unsubmitted_urge_text, periodMeta.submit_deadline, urgeableItems, periodCaption]);

    const openPeriodCfgModal = () => {
        setCfgStatsFrom(periodMeta.stats_from ? String(periodMeta.stats_from).slice(0, 10) : '');
        setCfgStatsTo(periodMeta.stats_to ? String(periodMeta.stats_to).slice(0, 10) : '');
        setCfgDeadline(periodMeta.submit_deadline ? String(periodMeta.submit_deadline).slice(0, 10) : '');
        setPeriodCfgOpen(true);
    };

    const handleSavePeriodCfg = async () => {
        if (cfgStatsFrom && cfgStatsTo && cfgStatsFrom > cfgStatsTo) {
            toast?.('实绩统计起日不能晚于统计止日', 'danger');
            return;
        }
        setPeriodCfgBusy(true);
        try {
            await supApi('/mreport/period-config', {
                method: 'PUT',
                body: {
                    period_type: periodType,
                    period: activePeriod,
                    stats_from: cfgStatsFrom || '',
                    stats_to: cfgStatsTo || '',
                    submit_deadline: cfgDeadline || '',
                },
            });
            setPeriodCfgOpen(false);
            toast?.('已保存本期例会实绩统计时间窗与截稿设置');
            await loadList();
        } catch (err) {
            toast?.(err.message || '保存期次窗口与截稿设置失败', 'danger');
        } finally {
            setPeriodCfgBusy(false);
        }
    };

    const handleCopyUrgeText = async () => {
        if (!effectiveUrgeText) {
            toast?.('当前期次暂无未交承办部门，无需复制催办通报词');
            return;
        }
        const ok = await copyToClipboard(effectiveUrgeText);
        if (ok) {
            toast?.('已复制未交部门催办通报文案，可直接粘贴至工作群');
        } else {
            toast?.('复制催办通报文案失败，请检查剪贴板权限', 'danger');
        }
    };

    const selectPeriodType = (next) => {
        if (next === periodType) return;
        setLoading(true);
        setMergedStale(false);
        setMergedStaleReason('');
        setPeriodType(next);
    };
    const selectMonth = (next) => {
        setLoading(true);
        setMergedStale(false);
        setMergedStaleReason('');
        setMonthPeriod(next);
    };
    const selectWeek = (next) => {
        setLoading(true);
        setMergedStale(false);
        setMergedStaleReason('');
        setWeekPeriod(next);
    };

    const handleUrgeAll = async () => {
        if (!urgeableItems.length) return;
        setUrgeAllBusy(true);
        try {
            const res = await supApi('/mreport/urge-all', {
                method: 'POST',
                body: {
                    period_type: periodType,
                    period: activePeriod,
                    month: activePeriod,
                },
            });
            const n = Number(res.urged_count || 0);
            toast?.(n > 0 ? `已向 ${n} 个未提交部门发送催办提醒` : '本期没有可催办的承办事项');
            await loadList();
        } catch (err) {
            toast?.(err.message || '批量催办失败', 'danger');
        } finally {
            setUrgeAllBusy(false);
        }
    };

    const handleUrgeSingle = async (id) => {
        setUrgingId(id);
        try {
            await supApi(`/mreports/${id}/urge`, { method: 'POST', body: {} });
            toast?.('已发送催办提醒');
            await loadList();
        } catch (err) {
            toast?.(err.message || '催办失败', 'danger');
        } finally {
            setUrgingId(null);
        }
    };

    const handleExportAllWordsZip = () => {
        const qs = new URLSearchParams({
            period_type: periodType,
            period: activePeriod,
        });
        window.open(
            buildSupDownloadUrl(`/mreport/export-all-words?${qs.toString()}`),
            '_blank',
            'noopener',
        );
    };

    const refreshAll = useCallback(async () => {
        await Promise.all([loadList(), reload()]);
    }, [loadList, reload]);

    return (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }} data-testid="sup-view-body-mreport">
            <div className="sup-subhead sup-stagger-item" style={{ '--sup-i': 0 }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
                    <Segmented
                        items={[
                            { value: 'monthly', label: '月报', testId: 'sup-mr-tab-monthly' },
                            { value: 'weekly', label: '周报', testId: 'sup-mr-tab-weekly' },
                        ]}
                        value={periodType}
                        onChange={selectPeriodType}
                        testId="sup-mr-period-type"
                    />

                    <div
                        key={periodType}
                        className="sup-stagger-item"
                        style={{ '--sup-i': 0, display: 'inline-flex', alignItems: 'center' }}
                    >
                        {periodType === 'monthly' ? (
                            <MonthPickerCn
                                value={monthPeriod}
                                onChange={selectMonth}
                                testId="sup-mr-month"
                            />
                        ) : (
                            <WeekPickerCn
                                value={weekPeriod}
                                onChange={selectWeek}
                                testId="sup-mr-week"
                            />
                        )}
                    </div>

                    <span className="sup-title-with-help">
                        <span className="q-subtle" data-testid="sup-mr-period-caption">
                            {`当前期次 ${periodCaption}`}
                        </span>
                        <HelpTip text="系统已按各部门在办事项自动汇总附表，点击本部门行「编写」即可智能汇编正文、导入线下 Word 回填、在线版式微调并导出公文 Word。" />
                    </span>
                </div>

                {canManagePeriod ? (
                    <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                        <Button
                            size="sm"
                            variant="ghost"
                            icon="sliders"
                            onClick={openPeriodCfgModal}
                            data-testid="sup-mr-period-cfg-btn"
                        >
                            期次窗口与截稿设置
                        </Button>
                        <Button
                            size="sm"
                            variant="secondary"
                            icon="copy"
                            disabled={!effectiveUrgeText}
                            onClick={handleCopyUrgeText}
                            data-testid="sup-mr-copy-urge-btn"
                        >
                            复制催办通报词
                        </Button>
                        <Button
                            variant="secondary"
                            busy={urgeAllBusy}
                            disabled={urgeableItems.length === 0}
                            onClick={handleUrgeAll}
                            data-testid="sup-mr-urge-all"
                        >
                            一键催办未交部门
                        </Button>
                        <Button
                            variant="secondary"
                            icon="history"
                            onClick={() => setSnapshotDrawerOpen(true)}
                            data-testid="sup-mr-snapshots-btn"
                        >
                            快照历史
                        </Button>
                        <Button
                            variant="secondary"
                            icon="download"
                            onClick={handleExportAllWordsZip}
                            data-testid="sup-mr-export-zip-btn"
                        >
                            打包导出 Word
                        </Button>
                        <Button
                            variant="primary"
                            icon="layers"
                            onClick={() => {
                                setMergeInitialTab('merge');
                                setMergeDrawerOpen(true);
                            }}
                            data-testid="sup-mr-merge-open-btn"
                        >
                            合并预览与总表
                        </Button>
                    </div>
                ) : null}
            </div>

            {periodMeta.submit_deadline || periodMeta.stats_from || periodMeta.stats_to ? (
                <div
                    className="sup-deadline-banner sup-stagger-item"
                    style={{
                        '--sup-i': 0,
                        display: 'flex',
                        alignItems: 'center',
                        justifyContent: 'space-between',
                        gap: 12,
                        flexWrap: 'wrap',
                        padding: '8px 14px',
                        borderRadius: 'var(--q-r-md)',
                        background: 'var(--q-surface-1)',
                        border: '1px solid var(--q-line)',
                    }}
                    data-testid="sup-mr-deadline-banner"
                >
                    <div style={{ display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
                        {periodMeta.submit_deadline ? (
                            periodMeta.is_past_deadline ||
                            (periodMeta.countdown_hours != null && periodMeta.countdown_hours < 0) ? (
                                <StatusDot
                                    tone="danger"
                                    label={`已超报送截稿时间（截止 ${periodMeta.submit_deadline.replace('T', ' ')}）`}
                                />
                            ) : periodMeta.countdown_hours != null && periodMeta.countdown_hours <= 24 ? (
                                <StatusDot
                                    tone="warn"
                                    label={`距截稿剩余 ${Math.max(0.1, Math.round(periodMeta.countdown_hours * 10) / 10)} 小时（截止 ${periodMeta.submit_deadline.replace('T', ' ')}）`}
                                />
                            ) : periodMeta.countdown_hours != null ? (
                                <StatusDot
                                    tone="active"
                                    label={`距截稿剩余约 ${Math.floor(periodMeta.countdown_hours / 24)} 天 ${Math.round(periodMeta.countdown_hours % 24)} 小时（截止 ${periodMeta.submit_deadline.replace('T', ' ')}）`}
                                />
                            ) : (
                                <StatusDot
                                    tone="active"
                                    label={`本期报送截稿：${periodMeta.submit_deadline.replace('T', ' ')}`}
                                />
                            )
                        ) : null}
                        {periodMeta.stats_from || periodMeta.stats_to ? (
                            <Tag icon="calendar">
                                {`例会实绩统计窗：${periodMeta.stats_from || '期初'} 至 ${periodMeta.stats_to || '期末'}`}
                            </Tag>
                        ) : null}
                    </div>
                    {urgeableItems.length > 0 ? (
                        <span className="q-subtle">{`尚有 ${urgeableItems.length} 个承办部门待正式提交`}</span>
                    ) : null}
                </div>
            ) : null}

            {mergedStale ? (
                <div className="sup-stagger-item" style={{ '--sup-i': 1 }}>
                    <InlineNotice
                        tone="warn"
                        title="汇总总表待重新合并"
                        action={
                            canManagePeriod ? (
                                <Button
                                    size="sm"
                                    variant="primary"
                                    onClick={() => setMergeDrawerOpen(true)}
                                    data-testid="sup-mr-stale-merge-btn"
                                >
                                    合并预览与总表
                                </Button>
                            ) : null
                        }
                        testId="sup-mr-merged-stale-notice"
                    >
                        {mergedStaleReason ||
                            '部分已合并部门报告已被退回重编，旧汇总总表已失效，请待重交后重新执行合并。'}
                    </InlineNotice>
                </div>
            ) : null}

            <div className="sup-secondary-bar sup-stagger-item" style={{ '--sup-i': 1 }}>
                <Segmented
                    items={[
                        { value: 'all', label: '全部', count: statusCounts.all, testId: 'sup-mr-filter-all' },
                        { value: 'draft', label: '草稿待编', count: statusCounts.draft, testId: 'sup-mr-filter-draft' },
                        { value: 'editing', label: '编写中', count: statusCounts.editing, testId: 'sup-mr-filter-editing' },
                        { value: 'pending_head', label: '待主任签发', count: statusCounts.pending_head, testId: 'sup-mr-filter-pending-head' },
                        { value: 'rejected', label: '已退回', count: statusCounts.rejected, testId: 'sup-mr-filter-rejected' },
                        { value: 'submitted', label: '已提交', count: statusCounts.submitted, testId: 'sup-mr-filter-submitted' },
                        { value: 'merged', label: '已合并', count: statusCounts.merged, testId: 'sup-mr-filter-merged' },
                    ]}
                    value={statusFilter}
                    onChange={setStatusFilter}
                    testId="sup-mr-status-filter"
                />
                {!loading && visibleItems.length > 0 && !periodHasItems ? (
                    <span className="q-subtle" data-testid="sup-mr-nothing-to-urge">
                        本期各部门均无承办事项，无需催办。
                    </span>
                ) : null}
            </div>

            <div className="sup-stagger-item" style={{ '--sup-i': 2 }}>
                <MReportList
                    items={filteredItems}
                    periodType={periodType}
                    periodKey={activePeriod}
                    me={me}
                    loading={loading}
                    isInspector={canManagePeriod}
                    companyReadonly={isCompanyReadonly}
                    onOpenEditor={setEditorId}
                    onUrgeSingle={handleUrgeSingle}
                    urgingId={urgingId}
                    emptyTitle={statusFilter !== 'all' ? '当前筛选状态下暂无部门汇报' : '本期暂无承办事项'}
                    emptyDesc={
                        statusFilter !== 'all'
                            ? '可切换上方状态标签查看其他部门报送情况。'
                            : '当前期次没有可催办的部门汇报。切换期次后只显示该期已就绪的草稿。'
                    }
                />
            </div>

            {editorId ? (
                <MReportEditor
                    reportId={editorId}
                    me={me}
                    onClose={() => setEditorId(null)}
                    onOpenTask={openTask}
                    onSavedList={refreshAll}
                />
            ) : null}

            <MReportMergeDrawer
                open={mergeDrawerOpen}
                initialTab={mergeInitialTab}
                periodType={periodType}
                periodKey={activePeriod}
                periodCaption={periodCaption}
                onClose={() => setMergeDrawerOpen(false)}
                onMerged={refreshAll}
                onOpenTask={openTask}
            />

            <MReportSnapshotDrawer
                open={snapshotDrawerOpen}
                periodType={periodType}
                periodKey={activePeriod}
                periodCaption={periodCaption}
                onClose={() => setSnapshotDrawerOpen(false)}
                onRolledBack={refreshAll}
            />

            <Modal
                open={periodCfgOpen}
                size="s"
                title={`期次统计窗口与截稿设置 · ${periodCaption}`}
                onClose={() => !periodCfgBusy && setPeriodCfgOpen(false)}
                testId="sup-mr-period-cfg-modal"
                footer={
                    <>
                        <Button
                            variant="ghost"
                            disabled={periodCfgBusy}
                            onClick={() => setPeriodCfgOpen(false)}
                        >
                            取消
                        </Button>
                        <Button
                            variant="primary"
                            busy={periodCfgBusy}
                            onClick={handleSavePeriodCfg}
                            data-testid="sup-mr-period-cfg-save"
                        >
                            保存期次设置
                        </Button>
                    </>
                }
            >
                <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
                    <Field
                        label="实绩统计起日"
                        helpTip="对齐提前开例会窗口（如上月 26 日至本月 25 日），设置后本期自动按该时间窗归集新增与在办事项；留空按默认自然周期统计。"
                    >
                        <DateInputCn
                            value={cfgStatsFrom}
                            onChange={setCfgStatsFrom}
                            placeholder="YYYY-MM-DD（可选）"
                            testId="sup-mr-cfg-stats-from"
                        />
                    </Field>
                    <Field label="实绩统计止日">
                        <DateInputCn
                            value={cfgStatsTo}
                            onChange={setCfgStatsTo}
                            placeholder="YYYY-MM-DD（可选）"
                            testId="sup-mr-cfg-stats-to"
                        />
                    </Field>
                    <Field
                        label="本期截稿日期"
                        helpTip="设置后在工作台顶部展示截稿倒计时提醒，并自动带入未交部门催办通报文案。"
                    >
                        <DateInputCn
                            value={cfgDeadline}
                            onChange={setCfgDeadline}
                            placeholder="YYYY-MM-DD（可选）"
                            testId="sup-mr-cfg-deadline"
                        />
                    </Field>
                </div>
            </Modal>
        </div>
    );
}
