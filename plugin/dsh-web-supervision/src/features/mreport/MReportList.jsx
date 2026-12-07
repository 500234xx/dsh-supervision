import React, { useMemo } from 'react';
import { Button, DataTable, StatusDot, Tag, fmtTime } from '@dsh-web/ui';
import { buildSupDownloadUrl } from '../../app/api.js';
import { MREPORT_STATUS_META } from '../../lib/status.js';
import { uName } from '../../lib/helpers.js';
import { formatOfficialPeriodSubtitle } from '../../shared/ChineseDateInputs.jsx';
import { canUserEditMReport } from './MReportEditor.jsx';

export function reportPeriodType(row) {
    if (row?.period_type === 'weekly' || row?.period_type === 'monthly') return row.period_type;
    return String(row?.period || row?.month || '').toUpperCase().includes('-W') ? 'weekly' : 'monthly';
}

export function reportPeriodKey(row) {
    return String(row?.period || row?.month || '');
}

export function reportMatchesPeriod(row, periodType, periodKey) {
    if (reportPeriodType(row) !== periodType) return false;
    if (!periodKey) return true;
    return reportPeriodKey(row) === String(periodKey);
}

export function reportItemCount(row) {
    if (row?.task_count != null && row.task_count !== '') return Number(row.task_count) || 0;
    return (Number(row?.resp_count) || 0) + (Number(row?.coop_count) || 0);
}

export function reportCanUrge(row) {
    return row?.status !== 'submitted' && reportItemCount(row) > 0;
}

export function MReportList({
    items = [],
    periodType = 'monthly',
    periodKey = '',
    me,
    loading,
    isInspector,
    onOpenEditor,
    onUrgeSingle,
    urgingId,
    emptyTitle = '本期暂无承办事项',
    emptyDesc = '当前期次没有可催办的部门汇报。',
}) {
    const myDeptSet = useMemo(
        () =>
            new Set(
                [
                    ...(me?.dept_head_of || []),
                    ...(me?.dept_admin_of || []),
                    ...(me?.member_dept_ids || []),
                    ...(me?.supervisor_dept_ids || []),
                ].map(Number),
            ),
        [me],
    );

    const visibleItems = useMemo(
        () => (items || []).filter((row) => reportMatchesPeriod(row, periodType, periodKey)),
        [items, periodType, periodKey],
    );
    const staleBlocking = (items || []).length > 0 && visibleItems.length === 0;
    const tableLoading = Boolean(loading || staleBlocking);

    const columns = useMemo(
        () => [
            {
                key: 'dept_name',
                title: '承办部门',
                render: (row) => {
                    const pText =
                        row.period_label ||
                        formatOfficialPeriodSubtitle(reportPeriodType(row), reportPeriodKey(row)).replace(/^（|）$/g, '');
                    const isMyDept = myDeptSet.has(Number(row.dept_id));
                    return (
                        <div>
                            <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                                <span className="q-cell-title">{row.dept_name}</span>
                                {isMyDept ? <Tag>本部门</Tag> : null}
                            </div>
                            <div className="q-cell-meta">
                                <span className="sup-meta-seg">{pText}</span>
                                {row.urged_at && row.status !== 'submitted' ? (
                                    <span className="sup-meta-seg">
                                        <StatusDot tone="warn" label="已催办" />
                                    </span>
                                ) : null}
                            </div>
                        </div>
                    );
                },
            },
            {
                key: 'counts',
                title: '归集事项（主办 / 配合）',
                priority: 2,
                width: '20%',
                render: (row) =>
                    reportItemCount(row) === 0 ? (
                        <span className="q-subtle q-nowrap" data-testid={`sup-mr-empty-items-${row.id}`}>本期无督办事项</span>
                    ) : (
                        <span className="q-nowrap">
                            主办 <b className="q-mono">{row.resp_count || 0}</b> 项 · 配合{' '}
                            <b className="q-mono">{row.coop_count || 0}</b> 项
                        </span>
                    ),
            },
            {
                key: 'status',
                title: '状态',
                width: '14%',
                render: (row) => {
                    const meta = MREPORT_STATUS_META[row.status] || { label: row.status, tone: 'idle' };
                    return (
                        <div>
                            <StatusDot tone={meta.tone} label={meta.label} />
                            {row.reject_reason && row.status === 'rejected' ? (
                                <div className="q-cell-meta">退回：{row.reject_reason}</div>
                            ) : null}
                        </div>
                    );
                },
            },
            {
                key: 'version',
                title: '版本与提交信息',
                priority: 3,
                width: '24%',
                render: (row) => (
                    <div className="q-cell-meta">
                        <span className="sup-meta-seg q-mono">v{row.version || 1}</span>
                        {row.submitted_at ? (
                            <span className="sup-meta-seg">{uName(row.submitted_by)} 提交于 {fmtTime(row.submitted_at)}</span>
                        ) : row.updated_at ? (
                            <span className="sup-meta-seg">{uName(row.updated_by)} 保存于 {fmtTime(row.updated_at)}</span>
                        ) : null}
                    </div>
                ),
            },
            {
                key: 'actions',
                title: '操作',
                isActions: true,
                alwaysShowActions: (row) => row.status !== 'submitted',
                render: (row) => (
                    <div
                        className="q-actions"
                        onClick={(e) => e.stopPropagation()}
                    >
                        {isInspector && reportCanUrge(row) ? (
                            <Button
                                size="sm"
                                variant="ghost"
                                busy={urgingId === row.id}
                                onClick={() => onUrgeSingle(row.id)}
                                data-testid={`sup-mr-urge-${row.id}`}
                            >
                                催办
                            </Button>
                        ) : null}
                        <Button
                            size="sm"
                            variant="ghost"
                            icon="download"
                            onClick={() =>
                                window.open(buildSupDownloadUrl(`/mreports/${row.id}/export`), '_blank', 'noopener')
                            }
                        >
                            导出 Word
                        </Button>
                        <Button
                            size="sm"
                            variant="secondary"
                            onClick={() => onOpenEditor(row.id)}
                            data-testid={`sup-mr-open-${row.id}`}
                        >
                            {canUserEditMReport(me, row.dept_id, row.status) ? '编写' : '查阅'}
                        </Button>
                    </div>
                ),
            },
        ],
        [isInspector, me, myDeptSet, onOpenEditor, onUrgeSingle, urgingId],
    );

    return (
        <DataTable
            columns={columns}
            rows={visibleItems}
            rowKey="id"
            loading={tableLoading}
            onRowClick={(row) => onOpenEditor(row.id)}
            emptyTitle={emptyTitle}
            emptyDesc={emptyDesc}
            ariaLabel="部门周月报列表"
            testId="sup-mreport-table"
        />
    );
}
