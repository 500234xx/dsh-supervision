import React, { useMemo } from 'react';
import { Button, Drawer, EmptyState, StatusDot, fmtTime } from '@dsh-web/ui';
import { displayCode } from '../../lib/helpers.js';
import { Pagination, usePagination } from '../../shared/Pagination.jsx';

export function AttentionPanel({
    open,
    onClose,
    attention = [],
    pendingImports = [],
    onOpenTask,
    onResumeImport,
    onDiscardImport,
    discardBusyId = null,
}) {
    const groupedAttention = useMemo(() => {
        const map = new Map();
        for (const item of attention) {
            const tid = item.task_id;
            if (!map.has(tid)) {
                map.set(tid, {
                    task_id: tid,
                    code: item.code || '',
                    display_code: item.display_code || '',
                    title: item.title || '',
                    items: [],
                });
            }
            map.get(tid).items.push(item);
        }
        return [...map.values()];
    }, [attention]);

    const attPag = usePagination(groupedAttention, {
        defaultPageSize: 10,
        pageSizeOptions: [10, 20, 50],
    });

    return (
        <Drawer
            open={open}
            size="s"
            title="需关注事项与质量诊断"
            onClose={onClose}
            testId="sup-attention-drawer"
        >
            <div style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
                {pendingImports.length > 0 ? (
                    <section style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
                        <div className="q-section-head">
                            <span className="q-section-title">待核对导入批次 · {pendingImports.length} 批</span>
                        </div>
                        <div className="sup-flat-list">
                            {pendingImports.map((imp, idx) => (
                                <div
                                    key={imp.id}
                                    className="sup-todo-row sup-stagger-item"
                                    style={{ cursor: 'default', '--sup-i': idx }}
                                >
                                    <div style={{ minWidth: 0 }}>
                                        <div className="q-cell-title">{imp.filename}</div>
                                        <div className="q-cell-meta">
                                            <span className="sup-meta-seg">上传于 {fmtTime(imp.created_at)}</span>
                                            <span className="sup-meta-seg">{imp.status === 'candidates' ? '已抽取待发布' : '待提取事项'}</span>
                                        </div>
                                    </div>
                                    <div style={{ display: 'inline-flex', alignItems: 'center', gap: 6, flexShrink: 0 }}>
                                        {onDiscardImport ? (
                                            <Button
                                                size="sm"
                                                variant="ghost"
                                                busy={discardBusyId === imp.id}
                                                onClick={() => onDiscardImport(imp.id)}
                                            >
                                                作废
                                            </Button>
                                        ) : null}
                                        <Button
                                            size="sm"
                                            variant="secondary"
                                            onClick={() => {
                                                onClose();
                                                onResumeImport?.({ importId: imp.id, categoryId: imp.category_id });
                                            }}
                                        >
                                            继续核对
                                        </Button>
                                    </div>
                                </div>
                            ))}
                        </div>
                    </section>
                ) : null}

                <section style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
                    <div className="q-section-head">
                        <span className="q-section-title">错派退转与质量诊断 · {attention.length} 条</span>
                    </div>
                    {groupedAttention.length === 0 ? (
                        <EmptyState
                            icon="checkCircle"
                            title="暂无质量预警"
                            desc="当前各承办部门周期进展填报质量良好。"
                        />
                    ) : (
                        <>
                            {attPag.pageItems.map((grp, idx) => (
                            <div
                                key={grp.task_id}
                                className="sup-branch-card sup-stagger-item"
                                style={{ '--sup-i': idx }}
                            >
                                <div style={{ display: 'flex', alignItems: 'flex-start', justifyContent: 'space-between', gap: 12 }}>
                                    <div style={{ minWidth: 0 }}>
                                        <div className="q-cell-meta">
                                            <span className="q-mono">{displayCode(grp)}</span>
                                        </div>
                                        <div className="q-cell-title">{grp.title}</div>
                                    </div>
                                    <Button
                                        size="sm"
                                        variant="secondary"
                                        onClick={() => {
                                            onClose();
                                            onOpenTask(grp.task_id);
                                        }}
                                    >
                                        打开任务
                                    </Button>
                                </div>
                                {grp.items.map((it) => (
                                    <div
                                        key={it.id}
                                        style={{
                                            paddingTop: 8,
                                            borderTop: '1px solid var(--q-line)',
                                            display: 'flex',
                                            flexDirection: 'column',
                                            gap: 6,
                                        }}
                                    >
                                        <div className="q-cell-meta">
                                            <StatusDot tone="warn" label={it.category || '质量关注'} />
                                            {it.dept_name ? <span>· {it.dept_name}</span> : null}
                                            {it.period_end ? <span>· 周期至 {it.period_end}</span> : null}
                                        </div>
                                        <div className="q-prose">{it.opinion || it.note}</div>
                                        {it.progress_note ? (
                                            <div className="q-subtle">原填报：{it.progress_note}</div>
                                        ) : null}
                                    </div>
                                ))}
                            </div>
                            ))}
                            <Pagination
                                total={attPag.total}
                                page={attPag.page}
                                pageSize={attPag.pageSize}
                                pageSizeOptions={attPag.pageSizeOptions}
                                onPageChange={attPag.setPage}
                                onPageSizeChange={attPag.setPageSize}
                                testId="sup-attention-pagination"
                            />
                        </>
                    )}
                </section>
            </div>
        </Drawer>
    );
}
