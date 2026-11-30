import React, { useMemo } from 'react';
import { Button, DataTable, StatusDot, Tag, fmtTime } from '@dsh-web/ui';
import { buildSupDownloadUrl } from '../../app/api.js';
import { MREPORT_STATUS_META } from '../../lib/status.js';
import { uName } from '../../lib/helpers.js';
import { formatOfficialPeriodSubtitle } from '../../shared/ChineseDateInputs.jsx';
import { canUserEditMReport } from './MReportEditor.jsx';

export function MReportList({
    items = [],
    periodType = 'monthly',
    periodLabel = '',
    me,
    loading,
    isInspector,
    onOpenEditor,
    onUrgeSingle,
    urgingId,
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

    const columns = useMemo(
        () => [
            {
                key: 'dept_name',
                title: '承办部门',
                render: (row) => {
                    const pKey = row.period || row.month || '';
                    const pText =
                        row.period_label ||
                        periodLabel ||
                        formatOfficialPeriodSubtitle(row.period_type || periodType, pKey).replace(/^（|）$/g, '');
                    const isMyDept = myDeptSet.has(Number(row.dept_id));
                    return (
                        <div>
                            <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                                <span className="q-cell-title">{row.dept_name}</span>
                                {isMyDept ? <Tag>本部门</Tag> : null}
                            </div>
                            <div className="q-cell-meta">
                                <span>{pText}</span>
                                {row.urged_at && row.status !== 'submitted' ? (
                                    <>
                                        <span>·</span>
                                        <StatusDot tone="warn" label="已催办" />
                                    </>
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
                render: (row) => (
                    <span>
                        主办 <b className="q-mono">{row.resp_count || 0}</b> 项 · 配合{' '}
                        <b className="q-mono">{row.coop_count || 0}</b> 项
                    </span>
                ),
            },
            {
                key: 'status',
                title: '状态',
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
                render: (row) => (
                    <div className="q-cell-meta">
                        <span className="q-mono">v{row.version || 1}</span>
                        {row.submitted_at ? (
                            <span>· {uName(row.submitted_by)} 提交于 {fmtTime(row.submitted_at)}</span>
                        ) : row.updated_at ? (
                            <span>· {uName(row.updated_by)} 保存于 {fmtTime(row.updated_at)}</span>
                        ) : null}
                    </div>
                ),
            },
            {
                key: 'actions',
                title: '',
                width: 220,
                isActions: true,
                alwaysShowActions: (row) => row.status !== 'submitted',
                render: (row) => (
                    <div
                        style={{ display: 'flex', gap: 6, justifyContent: 'flex-end' }}
                        onClick={(e) => e.stopPropagation()}
                    >
                        {isInspector && row.status !== 'submitted' ? (
                            <Button
                                size="sm"
                                variant="ghost"
                                busy={urgingId === row.id}
                                onClick={() => onUrgeSingle(row.id)}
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
        [isInspector, me, myDeptSet, onOpenEditor, onUrgeSingle, periodLabel, periodType, urgingId],
    );

    return (
        <DataTable
            columns={columns}
            rows={items}
            rowKey="id"
            loading={loading}
            onRowClick={(row) => onOpenEditor(row.id)}
            emptyTitle="当前可见范围内暂无部门汇报记录"
            emptyDesc="切换上方汇报期次后系统会自动准备启用部门的草稿记录。"
            ariaLabel="部门周月报列表"
            testId="sup-mreport-table"
        />
    );
}
