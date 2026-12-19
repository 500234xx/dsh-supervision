import React, { useEffect, useRef, useState } from 'react';
import { Button, EmptyState, InlineNotice, Modal, SearchInput, StatusDot, TableSkeleton, Tag, useToast } from '@dsh-web/ui';
import { useSupData } from '../../app/DataProvider.jsx';
import { supApi } from '../../app/api.js';
import { displayCode, uName } from '../../lib/helpers.js';
import { ProgressBadge } from '../../shared/ProgressBadge.jsx';

export function SimilarSearchModal({
    open,
    taskId,
    deptId,
    selectedCodes = [],
    onSelectCode,
    onClose,
}) {
    const { me } = useSupData();
    const toast = useToast();
    const previewSeqRef = useRef(0);
    const fetchSeqRef = useRef(0);
    const [kw, setKw] = useState('');
    const [items, setItems] = useState([]);
    const [loading, setLoading] = useState(false);
    const [aiBusy, setAiBusy] = useState(false);
    const [aiHits, setAiHits] = useState(null);
    const [bindingCode, setBindingCode] = useState('');
    const [previewMeta, setPreviewMeta] = useState(null);
    const [previewDetail, setPreviewDetail] = useState(null);
    const [previewLoading, setPreviewLoading] = useState(false);

    const openPreview = async (itemObj) => {
        const tid = Number(itemObj?.id || itemObj?.task_id || 0);
        if (!tid) return;
        const seq = ++previewSeqRef.current;
        setPreviewMeta(itemObj);
        setPreviewDetail(null);
        setPreviewLoading(true);
        try {
            const det = await supApi(`/tasks/${tid}`);
            if (seq !== previewSeqRef.current) return;
            setPreviewDetail(det);
        } catch (err) {
            if (seq !== previewSeqRef.current) return;
            toast?.(err.message || '加载任务详情失败', 'danger');
            setPreviewMeta(null);
        } finally {
            if (seq === previewSeqRef.current) setPreviewLoading(false);
        }
    };

    const fetchCandidates = async (q = '') => {
        const seq = ++fetchSeqRef.current;
        setLoading(true);
        try {
            const params = new URLSearchParams();
            if (q) params.set('q', q);
            if (deptId) params.set('dept_id', String(deptId));
            const res = await supApi(`/tasks/${taskId}/link-candidates?${params.toString()}`);
            if (seq !== fetchSeqRef.current) return;
            setItems(res.items || []);
        } catch (err) {
            if (seq !== fetchSeqRef.current) return;
            toast?.(err.message || '加载候选列表失败', 'danger');
        } finally {
            if (seq === fetchSeqRef.current) setLoading(false);
        }
    };

    const handleSelectSafe = async (code, obj) => {
        if (!code || bindingCode) return;
        setBindingCode(code);
        try {
            await onSelectCode?.(code, obj);
        } finally {
            setBindingCode('');
        }
    };

    useEffect(() => {
        if (!open) return undefined;
        const timer = setTimeout(() => {
            fetchCandidates(kw);
        }, kw ? 220 : 0);
        return () => clearTimeout(timer);
    }, [open, taskId, deptId, kw]);

    const handleAiRecommend = async () => {
        setAiBusy(true);
        try {
            const qs = deptId ? `?dept_id=${encodeURIComponent(deptId)}` : '';
            const res = await supApi(`/tasks/${taskId}/similar-recommend${qs}`, { method: 'POST', body: {} });
            setAiHits(res.items || []);
        } catch (err) {
            toast?.(err.message || '智能关联推荐调用失败', 'danger');
        } finally {
            setAiBusy(false);
        }
    };

    const selectedSet = new Set(selectedCodes);
    const previewPicked = Boolean(previewMeta?.code && selectedSet.has(previewMeta.code));

    return (
        <>
        <Modal
            open={open}
            size="l"
            title="关联督办任务"
            onClose={onClose}
            testId="sup-similar-modal"
            footer={<Button variant="secondary" onClick={onClose}>完成</Button>}
        >
            <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
                <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
                    <div style={{ flex: 1, minWidth: 200 }}>
                        <SearchInput
                            value={kw}
                            onChange={setKw}
                            placeholder="搜索任务内容或分类…"
                            className="sup-search sup-search--full"
                        />
                    </div>
                    <Button variant="secondary" busy={aiBusy} onClick={handleAiRecommend}>
                        智能推荐
                    </Button>
                </div>

                {aiHits != null ? (
                    aiHits.length === 0 ? (
                        <InlineNotice title="未发现高度关联的在办任务">
                            可从下方列表手工选择关联。
                        </InlineNotice>
                    ) : (
                        <div className="sup-branch-card">
                            <div className="q-section-title">智能推荐</div>
                            {aiHits.map((h) => (
                                <div key={h.code} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
                                    <div
                                        style={{ minWidth: 0, flex: 1, cursor: 'pointer' }}
                                        role="button"
                                        tabIndex={0}
                                        onClick={() => openPreview(h)}
                                        onKeyDown={(e) => {
                                            if (e.key === 'Enter') openPreview(h);
                                        }}
                                        data-testid={`sup-similar-ai-item-${h.id || h.code}`}
                                    >
                                        <span className="q-mono" style={{ marginRight: 8 }}>{displayCode(h)}</span>
                                        <span className="q-cell-title" style={{ display: 'inline' }}>{h.title}</span>
                                        {h.reason ? <div className="q-subtle">{h.reason}</div> : null}
                                    </div>
                                    <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexShrink: 0 }}>
                                        <Button
                                            size="sm"
                                            variant="ghost"
                                            onClick={() => openPreview(h)}
                                            data-testid={`sup-similar-preview-${h.id || h.code}`}
                                        >
                                            查看详情
                                        </Button>
                                        <Button
                                            size="sm"
                                            variant={selectedSet.has(h.code) ? 'ghost' : 'primary'}
                                            busy={bindingCode === h.code}
                                            disabled={selectedSet.has(h.code) || Boolean(bindingCode)}
                                            onClick={() => handleSelectSafe(h.code, h)}
                                        >
                                            {selectedSet.has(h.code) ? '已关联' : '关联'}
                                        </Button>
                                    </div>
                                </div>
                            ))}
                        </div>
                    )
                ) : null}

                {loading ? (
                    <TableSkeleton rows={3} />
                ) : items.length === 0 ? (
                    <EmptyState icon="inbox" title="暂无可关联任务" desc="仅展示可见范围内的在办督办事项。" />
                ) : (
                    <div className="sup-flat-list" style={{ maxHeight: 320, overflowY: 'auto' }}>
                        {items.map((it, idx) => {
                            const picked = selectedSet.has(it.code);
                            return (
                                <div
                                    key={it.code}
                                    className="sup-todo-row sup-stagger-item"
                                    style={{ '--sup-i': idx }}
                                    role="button"
                                    tabIndex={0}
                                    onClick={() => openPreview(it)}
                                    onKeyDown={(e) => {
                                        if (e.key === 'Enter') openPreview(it);
                                    }}
                                    data-testid={`sup-similar-row-${it.id || it.code}`}
                                >
                                    <div style={{ minWidth: 0, flex: 1 }}>
                                        <div className="q-cell-title">{it.title}</div>
                                        <div className="q-cell-meta">
                                            <span className="sup-meta-seg q-mono">{displayCode(it)}</span>
                                            {it.category_name ? <span className="sup-meta-seg">{it.category_name}</span> : null}
                                            {it.deadline ? <span className="sup-meta-seg">时限 {it.deadline}</span> : null}
                                        </div>
                                    </div>
                                    <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexShrink: 0 }} onClick={(e) => e.stopPropagation()}>
                                        <Button
                                            size="sm"
                                            variant="ghost"
                                            onClick={() => openPreview(it)}
                                            data-testid={`sup-similar-preview-${it.id || it.code}`}
                                        >
                                            查看详情
                                        </Button>
                                        <Button
                                            size="sm"
                                            variant={picked ? 'ghost' : 'secondary'}
                                            busy={bindingCode === it.code}
                                            disabled={picked || Boolean(bindingCode)}
                                            onClick={() => handleSelectSafe(it.code, it)}
                                        >
                                            {picked ? '已关联' : '关联'}
                                        </Button>
                                    </div>
                                </div>
                            );
                        })}
                    </div>
                )}
            </div>
        </Modal>

        <Modal
            open={Boolean(previewMeta)}
            size="l"
            title={previewDetail ? `${displayCode(previewDetail)} · 任务详情预览` : '任务详情预览'}
            onClose={() => {
                setPreviewMeta(null);
                setPreviewDetail(null);
            }}
            testId="sup-similar-preview-modal"
            footer={
                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', width: '100%', gap: 8 }}>
                    <Button
                        variant="ghost"
                        onClick={() => {
                            setPreviewMeta(null);
                            setPreviewDetail(null);
                        }}
                    >
                        返回列表
                    </Button>
                    {previewMeta?.code ? (
                        <Button
                            variant="primary"
                            busy={bindingCode === previewMeta.code}
                            disabled={previewPicked || Boolean(bindingCode)}
                            onClick={async () => {
                                await handleSelectSafe(previewMeta.code, previewDetail || previewMeta);
                                setPreviewMeta(null);
                                setPreviewDetail(null);
                            }}
                            data-testid="sup-similar-preview-bind"
                        >
                            {previewPicked ? '已关联' : '关联此任务'}
                        </Button>
                    ) : null}
                </div>
            }
        >
            {previewLoading || !previewDetail ? (
                <TableSkeleton rows={4} />
            ) : (
                <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
                    <div className="sup-section-card" style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                        <div className="q-cell-meta" style={{ flexWrap: 'wrap' }}>
                            <span className="sup-meta-seg q-mono">{displayCode(previewDetail)}</span>
                            {previewDetail.category_name ? <span className="sup-meta-seg">{previewDetail.category_name}</span> : null}
                            {previewDetail.deadline ? <span className="sup-meta-seg q-mono">{`完成时限 ${previewDetail.deadline}`}</span> : null}
                            {previewDetail.status ? (
                                <span className="sup-meta-seg">
                                    <StatusDot tone={previewDetail.stage === 'archived' ? 'done' : 'active'} label={previewDetail.status} />
                                </span>
                            ) : null}
                        </div>
                        <div style={{ fontSize: 'var(--q-fs-title-sm)', fontWeight: 600, lineHeight: 1.5 }}>
                            {previewDetail.title}
                        </div>
                        {me?.inspector &&
                        previewDetail.category_config?.fields?.l1_l2_l3 !== false &&
                        (previewDetail.l1_name || previewDetail.l2_name || previewDetail.l3_name) ? (
                            <div className="q-subtle">
                                {[previewDetail.l1_name, previewDetail.l2_name, previewDetail.l3_name].filter(Boolean).join(' / ')}
                            </div>
                        ) : null}
                    </div>

                    {(previewDetail.lines || [])
                        .filter((ln) => ln.kind !== 'coop')
                        .map((ln) => (
                            <div key={ln.dept_id} className="sup-branch-card" style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8, flexWrap: 'wrap' }}>
                                    <div className="q-cell-meta" style={{ flexWrap: 'wrap' }}>
                                        <Tag>主办</Tag>
                                        <strong>{ln.dept_name}</strong>
                                        {ln.executor ? <span>{`· 执行人 ${uName(ln.executor)}`}</span> : null}
                                        {ln.deadline ? <span className="q-mono">{`· 时限 ${ln.deadline}`}</span> : null}
                                    </div>
                                    {ln.progress_pct != null ? <ProgressBadge pct={ln.progress_pct} size="md" /> : null}
                                </div>
                                {ln.standard || previewDetail.accept_criteria ? (
                                    <div className="sup-filled-box sup-filled-box--standard">
                                        <div className="sup-filled-box__label">完成标准</div>
                                        <div className="sup-filled-box__body">{ln.standard || previewDetail.accept_criteria}</div>
                                    </div>
                                ) : null}
                                <div className="sup-filled-box">
                                    <div className="sup-filled-box__label">
                                        {`最新填报进展${ln.report_status ? ` · ${ln.report_status}` : ''}`}
                                    </div>
                                    <div className="sup-filled-box__body">
                                        {ln.progress_note || <span className="q-subtle">暂未填报进展</span>}
                                    </div>
                                </div>
                            </div>
                        ))}
                </div>
            )}
        </Modal>
        </>
    );
}
