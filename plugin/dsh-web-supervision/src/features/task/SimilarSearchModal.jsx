import React, { useEffect, useState } from 'react';
import { Button, Combobox, EmptyState, InlineNotice, Modal, SearchInput, TableSkeleton, Tag, useToast } from '@dsh-web/ui';
import { supApi } from '../../app/api.js';
import { displayCode, LINK_RELATION_LABELS, LINK_RELATION_OPTIONS } from '../../lib/helpers.js';

export function SimilarSearchModal({
    open,
    taskId,
    deptId,
    selectedCodes = [],
    onSelectCode,
    onClose,
}) {
    const toast = useToast();
    const [kw, setKw] = useState('');
    const [relation, setRelation] = useState('equal');
    const [items, setItems] = useState([]);
    const [loading, setLoading] = useState(false);
    const [aiBusy, setAiBusy] = useState(false);
    const [aiHits, setAiHits] = useState(null);

    const fetchCandidates = async (q = '') => {
        setLoading(true);
        try {
            const params = new URLSearchParams();
            if (q) params.set('q', q);
            if (deptId) params.set('dept_id', String(deptId));
            const res = await supApi(`/tasks/${taskId}/link-candidates?${params.toString()}`);
            setItems(res.items || []);
        } catch (err) {
            toast?.(err.message || '加载候选列表失败', 'danger');
        } finally {
            setLoading(false);
        }
    };

    useEffect(() => {
        if (open) {
            setRelation('equal');
            fetchCandidates('');
        }
    }, [open, taskId, deptId]);

    const handleAiRecommend = async () => {
        setAiBusy(true);
        try {
            const qs = deptId ? `?dept_id=${encodeURIComponent(deptId)}` : '';
            const res = await supApi(`/tasks/${taskId}/similar-recommend${qs}`, { method: 'POST', body: {} });
            setAiHits(res.items || []);
        } catch (err) {
            toast?.(err.message || '智能相似推荐调用失败', 'danger');
        } finally {
            setAiBusy(false);
        }
    };

    const selectedSet = new Set(selectedCodes);

    return (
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
                    <Combobox
                        inline
                        value={relation}
                        onChange={(v) => setRelation(v || 'equal')}
                        options={LINK_RELATION_OPTIONS}
                        testId="sup-similar-relation"
                    />
                    <div style={{ flex: 1, minWidth: 200 }}>
                        <SearchInput
                            value={kw}
                            onChange={(v) => {
                                setKw(v);
                                fetchCandidates(v);
                            }}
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
                            {aiHits.map((h) => {
                                const recRel = h.relation && LINK_RELATION_LABELS[h.relation] ? h.relation : relation;
                                const recLbl = h.relation_label || LINK_RELATION_LABELS[recRel] || '等于';
                                return (
                                    <div key={h.code} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
                                        <div style={{ minWidth: 0 }}>
                                            <Tag tone={recRel === 'equal' ? 'brand' : undefined}>{recLbl}</Tag>{' '}
                                            <span className="q-mono" style={{ marginRight: 8 }}>{displayCode(h)}</span>
                                            <span>{h.title}</span>
                                            {h.reason ? <div className="q-subtle">{h.reason}</div> : null}
                                        </div>
                                        <Button
                                            size="sm"
                                            variant={selectedSet.has(h.code) ? 'ghost' : 'primary'}
                                            disabled={selectedSet.has(h.code)}
                                            onClick={() => onSelectCode(h.code, h, recRel)}
                                        >
                                            {selectedSet.has(h.code) ? '已关联' : `按「${recLbl}」关联`}
                                        </Button>
                                    </div>
                                );
                            })}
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
                                    style={{ cursor: 'default', '--sup-i': idx }}
                                >
                                    <div style={{ minWidth: 0, flex: 1 }}>
                                        <div className="q-cell-title">{it.title}</div>
                                        <div className="q-cell-meta">
                                            <span className="sup-meta-seg q-mono">{displayCode(it)}</span>
                                            {it.category_name ? <span className="sup-meta-seg">{it.category_name}</span> : null}
                                            {it.deadline ? <span className="sup-meta-seg">时限 {it.deadline}</span> : null}
                                        </div>
                                    </div>
                                    <Button
                                        size="sm"
                                        variant={picked ? 'ghost' : 'secondary'}
                                        disabled={picked}
                                        onClick={() => onSelectCode(it.code, it, relation)}
                                    >
                                        {picked ? '已关联' : `设为「${LINK_RELATION_LABELS[relation] || '等于'}」`}
                                    </Button>
                                </div>
                            );
                        })}
                    </div>
                )}
            </div>
        </Modal>
    );
}
