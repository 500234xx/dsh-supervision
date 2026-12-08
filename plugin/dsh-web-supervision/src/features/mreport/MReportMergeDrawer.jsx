// 跨部门周月报合并预览与总任务表生成抽屉（单部门直出 / 多部门按序聚合、空进展保护、一键导出合并总表与全部门 Word 包）
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
    Button,
    CollapseBox,
    DataTable,
    Drawer,
    EmptyState,
    Field,
    HelpTip,
    IconButton,
    InlineNotice,
    MetricStrip,
    Segmented,
    StatusDot,
    Switch,
    TableSkeleton,
    Tabs,
    Tag,
    Textarea,
    fmtTime,
    useToast,
} from '@dsh-web/ui';
import { buildSupDownloadUrl, supApi } from '../../app/api.js';
import { displayCode, uName } from '../../lib/helpers.js';

function readNestedNumber(obj, paths) {
    if (!obj || typeof obj !== 'object') return null;
    for (const p of paths) {
        const parts = p.split('.');
        let cur = obj;
        for (const seg of parts) {
            cur = cur != null && typeof cur === 'object' ? cur[seg] : undefined;
        }
        if (cur !== undefined && cur !== null && cur !== '') {
            const num = Number(cur);
            if (Number.isFinite(num)) return num;
        }
    }
    return null;
}

function extractRowMergedProgress(row) {
    if (!row || typeof row !== 'object') return '';
    return String(
        row.merged_progress ??
            row.execution_status ??
            row.merged_text ??
            row.progress ??
            row.col5 ??
            row['执行情况'] ??
            row['工作进展'] ??
            '',
    ).trim();
}

const DEFAULT_MASTER_CHAPTERS = [
    '一、本期总体完成情况',
    '二、重点亮点工作成效',
    '三、存在问题与滞后风险',
    '四、下期重点工作安排',
];

export function MReportMergeDrawer({
    open,
    initialTab = 'merge',
    periodType = 'monthly',
    periodKey = '',
    periodCaption = '',
    onClose,
    onMerged,
    onOpenTask,
}) {
    const toast = useToast();
    const [activeTab, setActiveTab] = useState('merge'); // 'merge' | 'fulfillment' | 'master'
    const [loading, setLoading] = useState(true);
    const [err, setErr] = useState('');
    const [preview, setPreview] = useState(null);
    const [activeGroup, setActiveGroup] = useState('annual'); // 'annual' | 'meeting'
    const [syncToLedger, setSyncToLedger] = useState(true);
    const [showAllEmpty, setShowAllEmpty] = useState(false);
    const [mergeBusy, setMergeBusy] = useState(false);

    // Tab 2: 跨期计划兑现核查状态
    const [fulfillLoading, setFulfillLoading] = useState(false);
    const [fulfillErr, setFulfillErr] = useState('');
    const [fulfillData, setFulfillData] = useState(null);

    // Tab 3: 公司级综合总报告统稿状态
    const [masterSections, setMasterSections] = useState({});
    const [masterDirty, setMasterDirty] = useState(false);
    const [masterAiBusy, setMasterAiBusy] = useState(false);
    const [masterSaveBusy, setMasterSaveBusy] = useState(false);

    const loadPreview = useCallback(async () => {
        if (!open || !periodKey) return;
        setLoading(true);
        setErr('');
        try {
            const qs = new URLSearchParams({
                period_type: periodType,
                period: periodKey,
            });
            const res = await supApi(`/mreport/merge-preview?${qs.toString()}`);
            setPreview(res);
            const savedMaster = res?.master_sections || res?.issue?.master_sections;
            if (savedMaster && typeof savedMaster === 'object' && Object.keys(savedMaster).length > 0) {
                setMasterSections((prev) => (Object.keys(prev).length > 0 ? prev : savedMaster));
            }
        } catch (e) {
            setErr(e.message || '加载跨部门合并预览失败');
        } finally {
            setLoading(false);
        }
    }, [open, periodType, periodKey]);

    const loadFulfillment = useCallback(async () => {
        if (!open || !periodKey) return;
        setFulfillLoading(true);
        setFulfillErr('');
        try {
            const qs = new URLSearchParams({
                period_type: periodType,
                period: periodKey,
            });
            const res = await supApi(`/mreport/fulfillment-check?${qs.toString()}`);
            setFulfillData(res);
        } catch (e) {
            setFulfillErr(e.message || '加载跨期计划兑现核查失败');
        } finally {
            setFulfillLoading(false);
        }
    }, [open, periodType, periodKey]);

    useEffect(() => {
        if (open) {
            setActiveTab(initialTab || 'merge');
            setShowAllEmpty(false);
            setFulfillData(null);
            setFulfillErr('');
            setMasterSections({});
            setMasterDirty(false);
            loadPreview();
        }
    }, [open, initialTab, loadPreview]);

    useEffect(() => {
        if (open && activeTab === 'fulfillment' && !fulfillData && !fulfillLoading && !fulfillErr) {
            loadFulfillment();
        }
    }, [open, activeTab, fulfillData, fulfillLoading, fulfillErr, loadFulfillment]);

    const annualRows = useMemo(
        () => preview?.annual_rows || preview?.annual_items || preview?.annual || [],
        [preview],
    );
    const meetingRows = useMemo(
        () => preview?.meeting_rows || preview?.meeting_items || preview?.meeting || [],
        [preview],
    );
    const emptyItems = useMemo(
        () => preview?.empty_items || preview?.unfilled_items || [],
        [preview],
    );

    const summaryStats = useMemo(() => {
        const allRows = [...annualRows, ...meetingRows];
        const fallbackWritable = allRows.filter((r) => extractRowMergedProgress(r).length > 0).length;
        const fallbackEmpty =
            emptyItems.length > 0
                ? emptyItems.length
                : allRows.filter((r) => extractRowMergedProgress(r).length === 0).length;

        const deptRows = preview?.departments || preview?.dept_statuses || preview?.reports || [];
        let fbMerged = 0;
        let fbSubmitted = 0;
        let fbPending = 0;
        let fbRejected = 0;
        for (const d of deptRows) {
            const st = d?.status;
            const tc = Number(d?.task_count ?? ((Number(d?.resp_count) || 0) + (Number(d?.coop_count) || 0)));
            if (st === 'merged') fbMerged += 1;
            else if (st === 'submitted') fbSubmitted += 1;
            else if (st === 'rejected') fbRejected += 1;
            else if (tc > 0 || d?.should_submit) fbPending += 1;
        }

        const mergedDepts =
            readNestedNumber(preview, [
                'merged_dept_count',
                'merged_depts_count',
                'merged_count',
                'stats.merged_dept_count',
                'summary.merged_dept_count',
                'counts.merged',
                'dept_counts.merged',
            ]) ?? fbMerged;
        const submittedDepts =
            readNestedNumber(preview, [
                'submitted_dept_count',
                'submitted_depts_count',
                'submitted_count',
                'stats.submitted_dept_count',
                'summary.submitted_dept_count',
                'counts.submitted',
                'dept_counts.submitted',
            ]) ?? fbSubmitted;
        const pendingDepts =
            readNestedNumber(preview, [
                'pending_dept_count',
                'pending_depts_count',
                'unsubmitted_dept_count',
                'pending_count',
                'stats.pending_dept_count',
                'summary.pending_dept_count',
                'counts.pending',
                'dept_counts.pending',
            ]) ?? fbPending;
        const rejectedDepts =
            readNestedNumber(preview, [
                'rejected_dept_count',
                'rejected_depts_count',
                'rejected_count',
                'stats.rejected_dept_count',
                'summary.rejected_dept_count',
                'counts.rejected',
                'dept_counts.rejected',
            ]) ?? fbRejected;
        const writableTasks =
            readNestedNumber(preview, [
                'writable_task_count',
                'merged_task_count',
                'filled_task_count',
                'non_empty_task_count',
                'writable_count',
                'stats.writable_task_count',
                'stats.merged_task_count',
                'summary.writable_task_count',
            ]) ?? fallbackWritable;
        const unfilledTasks =
            readNestedNumber(preview, [
                'empty_task_count',
                'unfilled_task_count',
                'empty_items_count',
                'empty_count',
                'stats.empty_task_count',
                'summary.empty_task_count',
            ]) ?? fallbackEmpty;

        return {
            mergedDepts,
            submittedDepts,
            pendingDepts,
            rejectedDepts,
            writableTasks,
            unfilledTasks,
        };
    }, [preview, annualRows, meetingRows, emptyItems]);

    const metricItems = useMemo(
        () => [
            {
                key: 'merged_depts',
                label: '已合并部门',
                value: summaryStats.mergedDepts,
                filterable: false,
                testId: 'sup-mr-merge-kpi-merged',
            },
            {
                key: 'submitted_depts',
                label: '已提交待合并',
                value: summaryStats.submittedDepts,
                tone: summaryStats.submittedDepts > 0 ? 'brand' : undefined,
                filterable: false,
                testId: 'sup-mr-merge-kpi-submitted',
            },
            {
                key: 'pending_depts',
                label: '待提交',
                value: summaryStats.pendingDepts,
                tone: summaryStats.pendingDepts > 0 ? 'warn' : undefined,
                filterable: false,
                testId: 'sup-mr-merge-kpi-pending',
            },
            {
                key: 'rejected_depts',
                label: '已退回',
                value: summaryStats.rejectedDepts,
                tone: summaryStats.rejectedDepts > 0 ? 'danger' : undefined,
                filterable: false,
                testId: 'sup-mr-merge-kpi-rejected',
            },
            {
                key: 'writable_tasks',
                label: '将写入总表事项数',
                value: summaryStats.writableTasks,
                tone: 'brand',
                filterable: false,
                testId: 'sup-mr-merge-kpi-writable',
            },
            {
                key: 'unfilled_tasks',
                label: '未填进展事项数',
                value: summaryStats.unfilledTasks,
                tone: summaryStats.unfilledTasks > 0 ? 'warn' : undefined,
                filterable: false,
                testId: 'sup-mr-merge-kpi-empty',
            },
        ],
        [summaryStats],
    );

    const activeRows = activeGroup === 'meeting' ? meetingRows : annualRows;

    const columns = useMemo(
        () => [
            {
                key: 'display_code',
                title: '展示编号',
                width: '13%',
                render: (row) => (
                    <span className="q-mono q-nowrap">{displayCode(row) || row.seq || '—'}</span>
                ),
            },
            {
                key: 'category_seq',
                title: '分类 / 序号',
                width: '18%',
                render: (row, idx) => {
                    const c1 = String(row.l1_name || row.col1 || '').trim();
                    const c2 = String(row.l2_name || row.col2 || '').trim();
                    const parts = [c1, c2 && c2 !== c1 ? c2 : ''].filter(Boolean);
                    return (
                        <span>
                            {parts.length > 0
                                ? parts.join(' / ')
                                : row.seq_no || row.seq || String(idx + 1)}
                        </span>
                    );
                },
            },
            {
                key: 'title',
                title: '任务内容',
                width: '27%',
                render: (row) => {
                    const text = row.title || row.task_title || row.col3 || '—';
                    const tid = row.task_id ? Number(row.task_id) : null;
                    return (
                        <div className="sup-official-task-cell">
                            <span>{text}</span>
                            {tid && onOpenTask ? (
                                <IconButton
                                    icon="external"
                                    size="sm"
                                    label={`查看任务详情 ${displayCode(row)}`}
                                    onClick={(e) => {
                                        e.stopPropagation();
                                        onOpenTask(tid);
                                    }}
                                />
                            ) : null}
                        </div>
                    );
                },
            },
            {
                key: 'resp_dept',
                title: '责任部门',
                width: '15%',
                render: (row) => {
                    const deptTxt =
                        row.resp_dept_label ||
                        (Array.isArray(row.resp_depts) ? row.resp_depts.join('、') : row.resp_depts) ||
                        row.dept_label ||
                        row.dept_name ||
                        row.col4 ||
                        '—';
                    return <span>{deptTxt}</span>;
                },
            },
            {
                key: 'merged_progress',
                title: '合并后执行情况',
                width: '27%',
                render: (row) => {
                    const prog = extractRowMergedProgress(row);
                    if (!prog) {
                        return (
                            <span className="q-subtle">
                                未报新进展（空进展不覆盖原记录）
                            </span>
                        );
                    }
                    return <div style={{ whiteSpace: 'pre-wrap', wordBreak: 'break-word' }}>{prog}</div>;
                },
            },
        ],
        [onOpenTask],
    );

    const downloadQuery = useMemo(() => {
        const qs = new URLSearchParams({
            period_type: periodType,
            period: periodKey,
        });
        return qs.toString();
    }, [periodType, periodKey]);

    const handleDownloadMergedXlsx = () => {
        window.open(
            buildSupDownloadUrl(`/mreport/export-merged-xlsx?${downloadQuery}`),
            '_blank',
            'noopener',
        );
    };

    const handleDownloadAllWordsZip = () => {
        window.open(
            buildSupDownloadUrl(`/mreport/export-all-words?${downloadQuery}`),
            '_blank',
            'noopener',
        );
    };

    const handleExecuteMerge = async () => {
        setMergeBusy(true);
        try {
            const res = await supApi('/mreport/merge', {
                method: 'POST',
                body: {
                    period_type: periodType,
                    period: periodKey,
                    sync_to_ledger: syncToLedger,
                },
            });
            const mergedCnt =
                res?.merged_report_count ??
                res?.merged_dept_count ??
                res?.merged_count ??
                summaryStats.submittedDepts + summaryStats.mergedDepts;
            const mismatchCnt = Array.isArray(res?.status_mismatch_hints)
                ? res.status_mismatch_hints.length
                : 0;
            const mismatchSuffix =
                mismatchCnt > 0
                    ? `（另有 ${mismatchCnt} 项进展提及办结但台账尚未完结，已向责任支线推送提醒）`
                    : '';
            toast?.(
                syncToLedger
                    ? `已完成跨部门报告合并（共纳入 ${mergedCnt} 个部门）并同步回写督办台账${mismatchSuffix}`
                    : `已完成跨部门报告合并（共纳入 ${mergedCnt} 个部门）`,
            );
            await loadPreview();
            if (onMerged) await onMerged();
        } catch (e) {
            toast?.(e.message || '执行跨部门合并失败', 'danger');
        } finally {
            setMergeBusy(false);
        }
    };

    const masterChapterOrder = useMemo(() => {
        const existingKeys = Object.keys(masterSections || {});
        return existingKeys.length > 0 ? existingKeys : DEFAULT_MASTER_CHAPTERS;
    }, [masterSections]);

    const handleMasterAiDraft = async () => {
        setMasterAiBusy(true);
        try {
            const res = await supApi('/mreport/master-ai-draft', {
                method: 'POST',
                body: {
                    period_type: periodType,
                    period: periodKey,
                },
            });
            const nextSecs = res?.master_sections || res?.sections || {};
            setMasterSections(nextSecs);
            setMasterDirty(false);
            toast?.('已智能提炼全公司四章综合总报告草稿');
        } catch (e) {
            toast?.(e.message || 'AI 提炼公司级总报告失败，请重试', 'danger');
        } finally {
            setMasterAiBusy(false);
        }
    };

    const handleSaveMasterSections = async ({ silent = false } = {}) => {
        setMasterSaveBusy(true);
        try {
            await supApi('/mreport/master-sections', {
                method: 'PUT',
                body: {
                    period_type: periodType,
                    period: periodKey,
                    master_sections: masterSections,
                    sections: masterSections,
                },
            });
            setMasterDirty(false);
            if (!silent) {
                toast?.('已保存公司级综合总报告草稿');
            }
            return true;
        } catch (e) {
            toast?.(e.message || '保存公司级总报告草稿失败', 'danger');
            return false;
        } finally {
            setMasterSaveBusy(false);
        }
    };

    const handleExportMasterDocx = async () => {
        if (masterDirty) {
            const ok = await handleSaveMasterSections({ silent: true });
            if (!ok) return;
        }
        window.open(
            buildSupDownloadUrl(`/mreport/export-master-docx?${downloadQuery}`),
            '_blank',
            'noopener',
        );
    };

    const isWeekly = periodType === 'weekly';
    const previewEmptyItems = emptyItems.slice(0, 3);
    const overflowEmptyItems = emptyItems.slice(3);

    return (
        <Drawer
            open={open}
            size="l"
            eyebrow={`${periodCaption || periodKey} · 跨部门汇总核对`}
            title={`合并预览与总任务表（${isWeekly ? '周报' : '月报'}）`}
            holdBar={
                preview?.merged_at ? (
                    <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
                        <Tag>{`最近合并：${fmtTime(preview.merged_at)}`}</Tag>
                        {preview.merged_by ? (
                            <span className="q-subtle">{`操作人：${uName(preview.merged_by)}`}</span>
                        ) : null}
                    </div>
                ) : null
            }
            tools={
                <>
                    <Button
                        size="sm"
                        variant="secondary"
                        icon="refresh"
                        disabled={loading || mergeBusy}
                        onClick={loadPreview}
                        data-testid="sup-mr-merge-refresh-btn"
                    >
                        刷新预览
                    </Button>
                    <Button
                        size="sm"
                        variant="secondary"
                        icon="download"
                        disabled={loading}
                        onClick={handleDownloadAllWordsZip}
                        data-testid="sup-mr-merge-zip-btn"
                    >
                        打包下载全部门 Word (.zip)
                    </Button>
                </>
            }
            footer={
                activeTab === 'merge' ? (
                    <>
                        <Button
                            variant="secondary"
                            icon="download"
                            disabled={loading}
                            onClick={handleDownloadMergedXlsx}
                            data-testid="sup-mr-export-merged-xlsx-btn"
                        >
                            下载合并总任务表 (.xlsx)
                        </Button>
                        <div style={{ flex: 1 }} />
                        <Button variant="ghost" onClick={onClose}>
                            关闭
                        </Button>
                        <Button
                            variant="primary"
                            icon="check"
                            busy={mergeBusy}
                            disabled={loading || Boolean(err)}
                            onClick={handleExecuteMerge}
                            data-testid="sup-mr-merge-confirm-btn"
                        >
                            确认执行合并
                        </Button>
                    </>
                ) : (
                    <>
                        <div style={{ flex: 1 }} />
                        <Button variant="ghost" onClick={onClose}>
                            关闭
                        </Button>
                    </>
                )
            }
            onClose={onClose}
            testId="sup-mreport-merge-drawer"
        >
            <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
                <Tabs
                    items={[
                        { value: 'merge', label: '合并总表', testId: 'sup-mr-tab-merge' },
                        { value: 'fulfillment', label: '跨期计划兑现核查', testId: 'sup-mr-tab-fulfillment' },
                        { value: 'master', label: '公司级总报告统稿', testId: 'sup-mr-tab-master-doc' },
                    ]}
                    value={activeTab}
                    onChange={setActiveTab}
                    testId="sup-mr-merge-tabs"
                />

                {activeTab === 'fulfillment' ? (
                    fulfillLoading && !fulfillData ? (
                        <TableSkeleton rows={4} />
                    ) : fulfillErr ? (
                        <EmptyState
                            icon="alert"
                            title="跨期计划兑现核查加载失败"
                            desc={fulfillErr}
                            action={
                                <Button size="sm" onClick={loadFulfillment}>
                                    重试
                                </Button>
                            }
                        />
                    ) : (
                        <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }} data-testid="sup-mr-fulfillment-panel">
                            <div className="sup-subhead">
                                <div className="sup-title-with-help">
                                    <span className="q-section-title">
                                        {`对比基准期次：${fulfillData?.prev_period_label || fulfillData?.prev_period || '上一期'}`}
                                    </span>
                                    <HelpTip text="自动提取各承办部门上一期已提交报告中的「下期工作计划」要点与在办事项，同本期实际填报的工作进展与台账办结状态逐条比对核查。" />
                                </div>
                                <Button
                                    size="sm"
                                    variant="secondary"
                                    icon="refresh"
                                    disabled={fulfillLoading}
                                    onClick={loadFulfillment}
                                >
                                    重新核查
                                </Button>
                            </div>
                            {!(fulfillData?.items || []).length ? (
                                <EmptyState
                                    icon="history"
                                    title="暂无上一期已提交的工作计划比对记录"
                                    desc="当上一期存在已提交或已合并的部门周月报工作计划时，系统将在此自动展示跨期承诺兑现核查明细。"
                                />
                            ) : (
                                <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
                                    {(fulfillData.items || []).map((deptItem, dIdx) => {
                                        const rawPts = deptItem.prev_plan_points || [];
                                        const pts = rawPts.map((pt) =>
                                            typeof pt === 'string'
                                                ? { text: pt, matched: false, evidence: '' }
                                                : {
                                                      text: pt.text || pt.plan || pt.title || '计划事项',
                                                      matched: Boolean(
                                                          pt.matched ??
                                                              pt.fulfilled ??
                                                              (pt.status === 'fulfilled' || pt.status === 'matched'),
                                                      ),
                                                      evidence: pt.evidence || pt.matched_evidence || pt.actual || '',
                                                  },
                                        );
                                        const totalPts = Number(deptItem.total_points ?? pts.length) || 0;
                                        const fulfilledCnt =
                                            Number(
                                                deptItem.fulfilled_count ?? pts.filter((p) => p.matched).length,
                                            ) || 0;
                                        const pct =
                                            deptItem.fulfillment_pct != null
                                                ? Math.round(Number(deptItem.fulfillment_pct))
                                                : totalPts > 0
                                                  ? Math.round((fulfilledCnt / totalPts) * 100)
                                                  : 100;
                                        return (
                                            <div
                                                key={deptItem.dept_id || deptItem.dept_name || dIdx}
                                                className="sup-fulfill-card sup-panel sup-stagger-item"
                                                style={{ '--sup-i': dIdx }}
                                                data-testid={`sup-mr-fulfill-dept-${deptItem.dept_id || dIdx}`}
                                            >
                                                <div
                                                    style={{
                                                        display: 'flex',
                                                        alignItems: 'center',
                                                        justifyContent: 'space-between',
                                                        gap: 12,
                                                        flexWrap: 'wrap',
                                                    }}
                                                >
                                                    <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                                                        <span className="q-cell-title">{deptItem.dept_name}</span>
                                                        <Tag tone={pct >= 80 ? 'ok' : pct >= 50 ? 'brand' : 'warn'}>
                                                            {`计划兑现 ${fulfilledCnt}/${totalPts}（${pct}%）`}
                                                        </Tag>
                                                    </div>
                                                    <div
                                                        className="sup-mr-mini-track"
                                                        style={{ width: 160 }}
                                                        role="progressbar"
                                                        aria-valuenow={pct}
                                                        aria-valuemin={0}
                                                        aria-valuemax={100}
                                                        aria-label={`${deptItem.dept_name}计划兑现率`}
                                                    >
                                                        <div className="sup-mr-mini-fill" style={{ width: `${pct}%` }} />
                                                    </div>
                                                </div>

                                                {pts.length === 0 ? (
                                                    <span className="q-subtle">上期未填报具体分条工作计划要点。</span>
                                                ) : (
                                                    <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                                                        {pts.map((pt, pIdx) => (
                                                            <div
                                                                key={pIdx}
                                                                style={{
                                                                    display: 'flex',
                                                                    flexDirection: 'column',
                                                                    gap: 2,
                                                                    padding: '6px 10px',
                                                                    borderRadius: 'var(--q-r-sm)',
                                                                    background: 'var(--q-bg)',
                                                                }}
                                                            >
                                                                <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                                                                    <StatusDot
                                                                        tone={pt.matched ? 'done' : 'warn'}
                                                                        label={pt.matched ? '已兑现' : '待核实'}
                                                                    />
                                                                    <span style={{ fontSize: 'var(--q-fs-body-sm)' }}>{pt.text}</span>
                                                                </div>
                                                                {pt.evidence ? (
                                                                    <div className="q-cell-meta">{`本期实绩印证：${pt.evidence}`}</div>
                                                                ) : null}
                                                            </div>
                                                        ))}
                                                    </div>
                                                )}
                                            </div>
                                        );
                                    })}
                                </div>
                            )}
                        </div>
                    )
                ) : activeTab === 'master' ? (
                    <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }} data-testid="sup-mr-master-doc-panel">
                        <div className="sup-subhead">
                            <div className="sup-title-with-help">
                                <span className="q-section-title">
                                    {`《公司级${isWeekly ? '周度' : '月度'}综合总报告》四章统稿`}
                                </span>
                                <HelpTip text="基于全部已提交与已合并部门报告及全公司台账统计，AI 一键提炼四章公司级综合总报告，人工润色保存后可直接导出含竖版四章正文与横版五列合并总附表的标准公文 Word（.docx）。" />
                            </div>
                            <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                                <Button
                                    size="sm"
                                    variant="secondary"
                                    icon="spark"
                                    busy={masterAiBusy}
                                    disabled={masterSaveBusy}
                                    onClick={handleMasterAiDraft}
                                    data-testid="sup-mr-master-ai-btn"
                                >
                                    AI 提炼全公司四章总报告
                                </Button>
                                <Button
                                    size="sm"
                                    variant="secondary"
                                    busy={masterSaveBusy}
                                    disabled={masterAiBusy}
                                    onClick={() => handleSaveMasterSections()}
                                    data-testid="sup-mr-master-save-btn"
                                >
                                    保存总报告草稿
                                </Button>
                                <Button
                                    size="sm"
                                    variant="primary"
                                    icon="download"
                                    disabled={masterAiBusy || masterSaveBusy}
                                    onClick={handleExportMasterDocx}
                                    data-testid="sup-mr-export-master-docx-btn"
                                >
                                    导出《公司级综合总报告》Word
                                </Button>
                            </div>
                        </div>

                        {masterChapterOrder.map((chKey, idx) => (
                            <Field key={chKey} label={chKey}>
                                <Textarea
                                    mode="doc"
                                    rows={idx === 0 ? 5 : 4}
                                    value={masterSections[chKey] || ''}
                                    placeholder={`请填写或点击上方「AI 提炼全公司四章总报告」生成${chKey}…`}
                                    onChange={(e) => {
                                        const val = e.target.value;
                                        setMasterDirty(true);
                                        setMasterSections((prev) => ({ ...prev, [chKey]: val }));
                                    }}
                                    data-testid={`sup-mr-master-sec-${idx}`}
                                />
                            </Field>
                        ))}
                    </div>
                ) : loading && !preview ? (
                <TableSkeleton rows={6} />
            ) : err ? (
                <EmptyState
                    icon="alert"
                    title="合并预览加载失败"
                    desc={err}
                    action={
                        <Button size="sm" onClick={loadPreview}>
                            重试
                        </Button>
                    }
                />
            ) : (
                <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
                    <MetricStrip
                        items={metricItems}
                        className="sup-metrics-compact"
                        testId="sup-mr-merge-kpis"
                    />

                    {preview?.merged_stale ? (
                        <InlineNotice
                            tone="warn"
                            title="当前期次总表待重新合并"
                            testId="sup-mr-merge-drawer-stale"
                        >
                            {preview.merged_stale_reason ||
                                '部分已合并部门报告已被退回重编，请待重交后点击右下角「确认执行合并」更新汇总总表。'}
                        </InlineNotice>
                    ) : null}

                    {emptyItems.length > 0 ? (
                        <InlineNotice
                            tone="warn"
                            title={`共有 ${emptyItems.length} 项归集事项暂未收到非空进展（空进展不会覆盖台账既有记录）`}
                            action={
                                emptyItems.length > 3 ? (
                                    <Button
                                        size="sm"
                                        variant="ghost"
                                        onClick={() => setShowAllEmpty((p) => !p)}
                                        data-testid="sup-mr-merge-empty-toggle"
                                    >
                                        {showAllEmpty ? '收起明细' : `展开全部（${emptyItems.length}）`}
                                    </Button>
                                ) : null
                            }
                            testId="sup-mr-merge-empty-notice"
                        >
                            <div style={{ display: 'flex', flexDirection: 'column', gap: 4, marginTop: 4 }}>
                                {previewEmptyItems.map((it, idx) => (
                                    <div key={`${it.task_id || it.code || idx}-${it.dept_id || idx}`} className="q-cell-meta">
                                        {displayCode(it) ? (
                                            <span className="sup-meta-seg q-mono">{displayCode(it)}</span>
                                        ) : null}
                                        {it.dept_name || it.resp_dept_label ? (
                                            <span className="sup-meta-seg">{it.dept_name || it.resp_dept_label}</span>
                                        ) : null}
                                        <span className="sup-meta-seg">{it.title || it.col3 || '未命名事项'}</span>
                                    </div>
                                ))}
                                {overflowEmptyItems.length > 0 ? (
                                    <CollapseBox open={showAllEmpty} testId="sup-mr-merge-empty-collapse">
                                        <div style={{ display: 'flex', flexDirection: 'column', gap: 4, paddingTop: 2 }}>
                                            {overflowEmptyItems.map((it, idx) => {
                                                const realIdx = idx + 3;
                                                return (
                                                    <div
                                                        key={`${it.task_id || it.code || realIdx}-${it.dept_id || realIdx}`}
                                                        className="q-cell-meta"
                                                    >
                                                        {displayCode(it) ? (
                                                            <span className="sup-meta-seg q-mono">{displayCode(it)}</span>
                                                        ) : null}
                                                        {it.dept_name || it.resp_dept_label ? (
                                                            <span className="sup-meta-seg">
                                                                {it.dept_name || it.resp_dept_label}
                                                            </span>
                                                        ) : null}
                                                        <span className="sup-meta-seg">
                                                            {it.title || it.col3 || '未命名事项'}
                                                        </span>
                                                    </div>
                                                );
                                            })}
                                        </div>
                                    </CollapseBox>
                                ) : null}
                            </div>
                        </InlineNotice>
                    ) : null}

                    <div
                        className="sup-secondary-bar"
                        style={{
                            padding: '10px 14px',
                            borderRadius: 'var(--q-r-md)',
                            background: 'var(--q-surface-1)',
                            border: '1px solid var(--q-line)',
                        }}
                    >
                        <div style={{ display: 'inline-flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                            <div className="sup-switch-label">
                                <Switch
                                    checked={syncToLedger}
                                    onChange={setSyncToLedger}
                                    label="合并时同步将附表最新工作进展回写至督办台账支线"
                                    testId="sup-mr-merge-sync-switch"
                                />
                                <span onClick={() => setSyncToLedger((v) => !v)}>
                                    合并时同步将附表最新工作进展回写至督办台账支线
                                </span>
                            </div>
                            <HelpTip text="单部门任务直接采用所报进展；多部门协同任务按主办优先顺序聚合为「【部门简称】进展」分行格式；未填写的空进展绝不覆盖台账原有进展。" />
                        </div>

                        <Segmented
                            items={[
                                {
                                    value: 'annual',
                                    label: `年度与重点工作 (${annualRows.length})`,
                                    testId: 'sup-mr-merge-tab-annual',
                                },
                                {
                                    value: 'meeting',
                                    label: `例会及临时工作 (${meetingRows.length})`,
                                    testId: 'sup-mr-merge-tab-meeting',
                                },
                            ]}
                            value={activeGroup}
                            onChange={setActiveGroup}
                            testId="sup-mr-merge-group-tabs"
                        />
                    </div>

                    <DataTable
                        columns={columns}
                        rows={activeRows}
                        rowKey={(row, idx) => row.task_id || row.code || row.display_code || `${activeGroup}-${idx}`}
                        loading={loading}
                        emptyTitle={
                            activeGroup === 'meeting'
                                ? '本期已提交/已合并报告中暂无例会及临时工作事项'
                                : '本期已提交/已合并报告中暂无年度与重点工作事项'
                        }
                        emptyDesc="仅汇总各承办部门已正式提交或已合并的周月报附表数据；尚未提交的部门请先催办或提醒提交。"
                        ariaLabel="跨部门周月报合并预览表"
                        testId="sup-mr-merge-table"
                    />
                </div>
            )}
            </div>
        </Drawer>
    );
}
