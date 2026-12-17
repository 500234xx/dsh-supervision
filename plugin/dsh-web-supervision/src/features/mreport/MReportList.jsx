// 纯月报部门列表（v2.5.0：仅显示主办归集事项、填报完成度、同步时间与进入协同编辑入口）
import React, { useMemo } from 'react';
import { Button, DataTable, StatusDot, Tag, fmtTime } from '@dsh-web/ui';
import { buildSupDownloadUrl } from '../../app/api.js';
import { MREPORT_STATUS_META } from '../../lib/status.js';
import { uName } from '../../lib/helpers.js';
import { formatOfficialPeriodSubtitle } from '../../shared/ChineseDateInputs.jsx';
import { Pagination, usePagination } from '../../shared/Pagination.jsx';
import { canUserEditMReport } from './MReportEditor.jsx';

export function MReportList({
    items = [],
    periodKey = '',
    periodClosed = false,
    me,
    loading,
    companyReadonly = false,
    onOpenEditor,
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
                    const pText =
                        row.period_label ||
                        formatOfficialPeriodSubtitle('monthly', row.period || row.month || periodKey).replace(/^（|）$/g, '');
                    const isMyDept = myDeptSet.has(Number(row.dept_id));
                    return (
                        <div>
                            <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                                <span className="q-cell-title">{row.dept_name}</span>
                                {isMyDept ? <Tag tone="brand">本部门</Tag> : null}
                                {row.collab_id ? <Tag>在线协同</Tag> : null}
                            </div>
                            <div className="q-cell-meta">
                                <span className="sup-meta-seg">{pText}</span>
                            </div>
                        </div>
                    );
                },
            },
            {
                key: 'counts',
                title: '归集主办事项与完成度',
                priority: 2,
                width: '28%',
                render: (row) => {
                    const respCnt = Number(row.resp_count ?? row.task_count ?? 0) || 0;
                    if (respCnt === 0) {
                        return (
                            <span className="q-subtle q-nowrap" data-testid={`sup-mr-empty-items-${row.id}`}>
                                本期无主办督办事项
                            </span>
                        );
                    }
                    const totalProg =
                        Number(row.total_resp_count) ||
                        Number(row.total_progress_count) ||
                        respCnt;
                    const filledProg = Number(row.filled_resp_count ?? row.filled_progress_count ?? 0) || 0;
                    const totalSec = Number(row.total_sections_count ?? 4) || 4;
                    const filledSec = Number(row.filled_sections_count ?? 0) || 0;
                    const denom = totalProg + totalSec;
                    const fillPct =
                        denom > 0 ? Math.min(100, Math.round(((filledProg + filledSec) / denom) * 100)) : 0;
                    const isUntouched = row.status === 'draft' && !row.updated_at && !row.last_synced_at;

                    return (
                        <div className="sup-mr-prog-cell">
                            <span className="q-nowrap">
                                主办 <b className="q-mono">{respCnt}</b> 项
                            </span>
                            <div className="q-cell-meta" data-testid={`sup-mr-fill-meta-${row.id}`}>
                                {isUntouched && filledProg > 0
                                    ? `已带入 ${filledProg}/${totalProg} 项台账进展 · 正文 ${filledSec}/${totalSec} 章`
                                    : `已填 ${filledProg}/${totalProg} 项进展 · 正文 ${filledSec}/${totalSec} 章`}
                            </div>
                            <div
                                className="sup-mr-mini-track"
                                role="progressbar"
                                aria-valuenow={fillPct}
                                aria-valuemin={0}
                                aria-valuemax={100}
                                aria-label="填报完成度"
                            >
                                <div className="sup-mr-mini-fill" style={{ width: `${fillPct}%` }} />
                            </div>
                        </div>
                    );
                },
            },
            {
                key: 'status',
                title: '状态与同步',
                width: '22%',
                render: (row) => {
                    const closedHere = Boolean(periodClosed || row.closed);
                    const meta = closedHere
                        ? MREPORT_STATUS_META.closed
                        : MREPORT_STATUS_META[row.status] || { label: '编写中', tone: 'active' };
                    return (
                        <div>
                            <StatusDot tone={meta.tone} label={meta.label} />
                            <div className="q-cell-meta">
                                {row.last_synced_at ? (
                                    <span className="sup-meta-seg">{`台账同步于 ${fmtTime(row.last_synced_at)}`}</span>
                                ) : row.updated_at ? (
                                    <span className="sup-meta-seg">{`${uName(row.updated_by)} 更新于 ${fmtTime(row.updated_at)}`}</span>
                                ) : (
                                    <span className="sup-meta-seg">尚未编辑</span>
                                )}
                            </div>
                        </div>
                    );
                },
            },
            {
                key: 'actions',
                title: '操作',
                isActions: true,
                alwaysShowActions: true,
                render: (row) => {
                    const closedHere = Boolean(periodClosed || row.closed);
                    const editable =
                        !closedHere &&
                        !companyReadonly &&
                        row.can_edit !== false &&
                        canUserEditMReport(me, row.dept_id, row.status, closedHere);
                    return (
                        <div className="q-actions" onClick={(e) => e.stopPropagation()}>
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
                                variant={editable ? 'primary' : 'secondary'}
                                onClick={() => onOpenEditor(row.id)}
                                data-testid={`sup-mr-open-${row.id}`}
                            >
                                {editable ? '协同编写' : '查阅'}
                            </Button>
                        </div>
                    );
                },
            },
        ],
        [companyReadonly, me, myDeptSet, onOpenEditor, periodClosed, periodKey],
    );

    const mreportPag = usePagination(items, {
        defaultPageSize: 15,
        pageSizeOptions: [15, 30, 50],
        resetKey: periodKey,
    });

    return (
        <>
            <DataTable
                columns={columns}
                rows={mreportPag.pageItems}
                rowKey="id"
                loading={Boolean(loading)}
                onRowClick={(row) => onOpenEditor(row.id)}
                emptyTitle={me?.inspector ? '本期暂无部门月报' : '本部门无需填报本期月报'}
                emptyDesc={
                    me?.inspector
                        ? '请切换月份，或点击右上角「调整参与部门 / 母版」勾选参与部门。'
                        : '当前月份未将本部门纳入填报范围，可切换其他月份查看历史月报。'
                }
                ariaLabel="部门月报列表"
                testId="sup-mreport-table"
            />
            <Pagination
                total={mreportPag.total}
                page={mreportPag.page}
                pageSize={mreportPag.pageSize}
                pageSizeOptions={mreportPag.pageSizeOptions}
                onPageChange={mreportPag.setPage}
                onPageSizeChange={mreportPag.setPageSize}
                testId="sup-mreport-pagination"
            />
        </>
    );
}
