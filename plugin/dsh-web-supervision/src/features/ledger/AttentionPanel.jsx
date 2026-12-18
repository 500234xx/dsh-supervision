import React, { useEffect, useMemo, useState } from 'react';
import { Button, CheckControl, Drawer, EmptyState, StatusDot, fmtTime, useToast } from '@dsh-web/ui';
import { supApi } from '../../app/api.js';
import { displayCode } from '../../lib/helpers.js';
import { Pagination, usePagination } from '../../shared/Pagination.jsx';

function attentionItemKey(item) {
    return String(item?.ack_key || item?.id || '');
}

export function AttentionPanel({
    open,
    onClose,
    attention = [],
    pendingImports = [],
    onOpenTask,
    onResumeImport,
    onDiscardImport,
    onAfterAck,
    discardBusyId = null,
}) {
    const toast = useToast();
    const [selectedKeys, setSelectedKeys] = useState(() => new Set());
    const [ackBusy, setAckBusy] = useState(false);

    useEffect(() => {
        if (!open) setSelectedKeys(new Set());
    }, [open]);

    const allAckKeys = useMemo(
        () => attention.map((it) => attentionItemKey(it)).filter(Boolean),
        [attention],
    );
    const validSelectedKeys = useMemo(() => {
        const allow = new Set(allAckKeys);
        return [...selectedKeys].filter((k) => allow.has(k));
    }, [allAckKeys, selectedKeys]);

    const toggleKey = (key, checked) => {
        if (!key) return;
        setSelectedKeys((prev) => {
            const next = new Set(prev);
            if (checked) next.add(key);
            else next.delete(key);
            return next;
        });
    };

    const handleAcknowledge = async () => {
        if (allAckKeys.length === 0) return;
        setAckBusy(true);
        try {
            const payload = validSelectedKeys.length > 0 ? { item_keys: validSelectedKeys } : {};
            const res = await supApi('/attention/ack', { method: 'POST', body: payload });
            const cnt = Number(res?.acked_count ?? (validSelectedKeys.length || allAckKeys.length));
            toast?.(`已确认知晓 ${cnt} 条错派退回与质量诊断`);
            setSelectedKeys(new Set());
            if (onAfterAck) await onAfterAck();
            if (Number(res?.remaining_count ?? 0) === 0 && pendingImports.length === 0) {
                onClose?.();
            }
        } catch (err) {
            toast?.(err.message || '标记已知晓失败', 'danger');
        } finally {
            setAckBusy(false);
        }
    };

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
            footer={
                allAckKeys.length > 0 ? (
                    <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', width: '100%', gap: 10, flexWrap: 'wrap' }}>
                        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                            {validSelectedKeys.length > 0 ? (
                                <>
                                    <span className="q-subtle">{`已勾选 ${validSelectedKeys.length} 条`}</span>
                                    <Button
                                        size="sm"
                                        variant="ghost"
                                        onClick={() => setSelectedKeys(new Set())}
                                        data-testid="sup-attention-clear-sel"
                                    >
                                        取消勾选
                                    </Button>
                                </>
                            ) : (
                                <span className="q-subtle">未勾选时点击右侧将全部标记已知晓</span>
                            )}
                        </div>
                        <Button
                            variant="primary"
                            busy={ackBusy}
                            onClick={handleAcknowledge}
                            data-testid="sup-attention-ack-btn"
                        >
                            {validSelectedKeys.length > 0
                                ? `我已知晓（已选 ${validSelectedKeys.length}）`
                                : `我已知晓（全部 ${allAckKeys.length}）`}
                        </Button>
                    </div>
                ) : null
            }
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
                                {grp.items.map((it) => {
                                    const k = attentionItemKey(it);
                                    const checked = Boolean(k && selectedKeys.has(k));
                                    return (
                                        <div
                                            key={k || it.id}
                                            style={{
                                                paddingTop: 8,
                                                borderTop: '1px solid var(--q-line)',
                                                display: 'flex',
                                                alignItems: 'flex-start',
                                                gap: 8,
                                            }}
                                        >
                                            <div style={{ paddingTop: 2, flexShrink: 0 }}>
                                                <CheckControl
                                                    checked={checked}
                                                    label={`勾选知晓 ${it.category || '质量关注'}`}
                                                    testId={`sup-attention-check-${k}`}
                                                    onChange={(val) => toggleKey(k, val)}
                                                />
                                            </div>
                                            <div style={{ display: 'flex', flexDirection: 'column', gap: 6, minWidth: 0, flex: 1 }}>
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
                                        </div>
                                    );
                                })}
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
