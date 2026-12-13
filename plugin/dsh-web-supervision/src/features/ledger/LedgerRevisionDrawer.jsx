// 14 列标准台账离线修订 / 终评打分 Diff 核对与一键回滚抽屉
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
    Button,
    CheckControl,
    Combobox,
    Drawer,
    EmptyState,
    Field,
    FileDropzone,
    InlineNotice,
    Segmented,
    StatusDot,
    TableSkeleton,
    Tag,
    fmtTime,
    useConfirm,
    useToast,
} from '@dsh-web/ui';
import { buildSupDownloadUrl, supApi } from '../../app/api.js';
import { uName } from '../../lib/helpers.js';
import { Pagination, usePagination } from '../../shared/Pagination.jsx';

export function LedgerRevisionDrawer({ open, cats = [], defaultCatId = '', onClose, onApplied }) {
    const toast = useToast();
    const confirm = useConfirm();

    const [tab, setTab] = useState('import'); // 'import' | 'history'
    const [scopeCatId, setScopeCatId] = useState(String(defaultCatId || ''));
    const [previewBusy, setPreviewBusy] = useState(false);
    const [applyBusy, setApplyBusy] = useState(false);
    const [preview, setPreview] = useState(null);
    const [excludedDeleteCodes, setExcludedDeleteCodes] = useState(() => new Set());
    const [previewErr, setPreviewErr] = useState('');

    const [revLoading, setRevLoading] = useState(false);
    const [revisions, setRevisions] = useState([]);
    const [rollbackBusyId, setRollbackBusyId] = useState(null);
    const revPag = usePagination(revisions, {
        defaultPageSize: 10,
        pageSizeOptions: [10, 20, 50],
    });

    const catOptions = useMemo(
        () => (cats || []).filter((c) => c.enabled !== false).map((c) => ({ value: String(c.id), label: c.name })),
        [cats],
    );

    const loadRevisions = useCallback(async () => {
        setRevLoading(true);
        try {
            const res = await supApi('/ledger/revisions');
            setRevisions(Array.isArray(res?.revisions) ? res.revisions : []);
        } catch (err) {
            toast?.(err.message || '加载修订历史失败', 'danger');
        } finally {
            setRevLoading(false);
        }
    }, [toast]);

    useEffect(() => {
        if (open) {
            setScopeCatId(String(defaultCatId || ''));
            setPreview(null);
            setPreviewErr('');
            setExcludedDeleteCodes(new Set());
            loadRevisions();
        }
    }, [open, defaultCatId, loadRevisions]);

    const handleDownloadTemplate = (includeScoring = false) => {
        const qs = new URLSearchParams();
        if (scopeCatId) qs.set('category_id', scopeCatId);
        if (includeScoring) qs.set('include_scoring', '1');
        const q = qs.toString();
        window.open(buildSupDownloadUrl(`/ledger/export-revision${q ? `?${q}` : ''}`), '_blank', 'noopener');
    };

    const handleUploadPreview = async (files) => {
        const f = files?.[0];
        if (!f) return;
        setPreviewBusy(true);
        setPreviewErr('');
        setPreview(null);
        setExcludedDeleteCodes(new Set());
        try {
            const fd = new FormData();
            fd.append('file', f);
            if (scopeCatId) fd.append('category_id', scopeCatId);
            const res = await supApi('/ledger/import-revision/preview', { method: 'POST', body: fd });
            setPreview(res);
            toast?.(
                `Diff 解析完成：新增 ${res.summary?.added || 0}、修改 ${res.summary?.modified || 0}、候选软删 ${res.summary?.deleted || 0}`,
            );
        } catch (err) {
            const msg = err.message || '解析修订台账失败';
            setPreviewErr(msg);
            toast?.(msg, 'danger');
        } finally {
            setPreviewBusy(false);
        }
    };

    const toggleKeepDeleteCode = (code, willDelete) => {
        setExcludedDeleteCodes((prev) => {
            const next = new Set(prev);
            if (willDelete) next.delete(code);
            else next.add(code);
            return next;
        });
    };

    const effectiveDeleteCount = useMemo(() => {
        if (!preview?.deleted) return 0;
        return preview.deleted.filter((d) => !excludedDeleteCodes.has(d.code)).length;
    }, [preview, excludedDeleteCodes]);

    const totalChangesToApply =
        (preview?.added?.length || 0) + (preview?.modified?.length || 0) + effectiveDeleteCount;

    const handleApplyRevision = async () => {
        if (!preview?.preview_payload || totalChangesToApply === 0) return;
        setApplyBusy(true);
        try {
            const res = await supApi('/ledger/import-revision/apply', {
                method: 'POST',
                body: {
                    preview_payload: preview.preview_payload,
                    category_id: scopeCatId || preview.scope_category_id || undefined,
                    apply_deletes: true,
                    exclude_delete_codes: [...excludedDeleteCodes],
                },
            });
            const sm = res?.summary || {};
            toast?.(
                `修订已原子生效（新增 ${sm.added ?? res.added_count ?? 0}、修改 ${sm.modified ?? res.modified_count ?? 0}、软删 ${sm.deleted ?? res.deleted_count ?? 0}），支持随时一键回滚`,
            );
            setPreview(null);
            await Promise.all([loadRevisions(), onApplied?.()]);
            setTab('history');
        } catch (err) {
            toast?.(err.message || '应用修订失败', 'danger');
        } finally {
            setApplyBusy(false);
        }
    };

    const handleRollback = async (rev) => {
        if (!rev?.id) return;
        if (confirm) {
            const ok = await confirm({
                title: `确认一键回滚「${rev.filename || `批次 #${rev.id}`}」？`,
                body: '回滚将无损恢复本次修订修改或软删除的全部任务字段与支线，并将本次新增行标记软删除。',
                confirmText: '确认一键回滚',
                cancelText: '取消',
                tone: 'danger',
            });
            if (!ok) return;
        }
        setRollbackBusyId(rev.id);
        try {
            await supApi(`/ledger/revisions/${rev.id}/rollback`, { method: 'POST', body: {} });
            toast?.('已完成一键无损回滚');
            await Promise.all([loadRevisions(), onApplied?.()]);
        } catch (err) {
            toast?.(err.message || '回滚失败', 'danger');
        } finally {
            setRollbackBusyId(null);
        }
    };

    return (
        <Drawer
            open={open}
            size="l"
            title="标准 14 列台账修订 / 终评回导"
            onClose={onClose}
            testId="sup-ledger-revision-drawer"
            holdBar={
                <Segmented
                    items={[
                        { value: 'import', label: '导出与 Diff 回导', testId: 'sup-rev-tab-import' },
                        { value: 'history', label: `修订历史与回滚 (${revisions.length})`, testId: 'sup-rev-tab-history' },
                    ]}
                    value={tab}
                    onChange={setTab}
                    testId="sup-rev-tabs"
                />
            }
            footer={
                tab === 'import' && preview ? (
                    <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', width: '100%', gap: 10 }}>
                        <span className="q-subtle">
                            {`将应用：新增 ${preview.added?.length || 0} 项 · 修改 ${preview.modified?.length || 0} 项 · 软删 ${effectiveDeleteCount} 项`}
                        </span>
                        <div style={{ display: 'flex', gap: 8 }}>
                            <Button variant="ghost" onClick={() => setPreview(null)} disabled={applyBusy}>
                                重新上传
                            </Button>
                            <Button
                                variant="primary"
                                busy={applyBusy}
                                disabled={totalChangesToApply === 0}
                                onClick={handleApplyRevision}
                                data-testid="sup-rev-apply-btn"
                            >
                                确认应用修订
                            </Button>
                        </div>
                    </div>
                ) : null
            }
        >
            {tab === 'import' ? (
                <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
                    <div className="sup-section-card">
                        <div className="q-section-head">
                            <span className="q-section-title">第一步：按原序导出标准大表（线下修订或年度终评打分）</span>
                        </div>
                        <div style={{ display: 'flex', alignItems: 'flex-end', gap: 10, flexWrap: 'wrap' }}>
                            <div style={{ minWidth: 220, flex: '0 1 260px' }}>
                                <Field label="导出/对比目标类别（可选）">
                                    <Combobox
                                        allowClear
                                        value={scopeCatId}
                                        onChange={(v) => setScopeCatId(v || '')}
                                        options={catOptions}
                                        placeholder="全部任务类别"
                                        testId="sup-rev-cat-select"
                                    />
                                </Field>
                            </div>
                            <Button
                                size="sm"
                                variant="secondary"
                                icon="download"
                                onClick={() => handleDownloadTemplate(false)}
                                data-testid="sup-rev-export-14-btn"
                            >
                                导出 14 列标准修订大表
                            </Button>
                            <Button
                                size="sm"
                                variant="secondary"
                                icon="download"
                                onClick={() => handleDownloadTemplate(true)}
                                data-testid="sup-rev-export-17-btn"
                            >
                                导出含终评打分大表（17 列）
                            </Button>
                        </div>
                    </div>

                    <div className="sup-section-card">
                        <div className="q-section-head">
                            <span className="q-section-title">第二步：上传修订或打分后的 Excel 生成左右对照 Diff</span>
                        </div>
                        <FileDropzone
                            label={previewBusy ? '正在解析并比对台账差异…' : '拖拽或点击上传修订后的标准台账（.xlsx）'}
                            hint="自动按隐藏主键「任务编号」精准匹配，识别新增行、字段修改及候选软删行，应用前保留完整快照支持一键回滚"
                            accept=".xlsx,.xlsm"
                            disabled={previewBusy || applyBusy}
                            onFiles={handleUploadPreview}
                            testId="sup-rev-upload-dropzone"
                        />
                        {previewErr ? (
                            <InlineNotice tone="warn" title="台账解析未完成">
                                {previewErr}
                            </InlineNotice>
                        ) : null}
                    </div>

                    {preview ? (
                        <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }} data-testid="sup-rev-diff-result">
                            <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                                <Tag tone="brand">{`新增 ${preview.summary?.added || 0}`}</Tag>
                                <Tag tone="warn">{`修改 ${preview.summary?.modified || 0}`}</Tag>
                                <Tag>{`候选软删 ${effectiveDeleteCount}/${preview.summary?.deleted || 0}`}</Tag>
                                <Tag>{`无变更 ${preview.summary?.unchanged || 0}`}</Tag>
                            </div>

                            {(preview.warnings || []).length > 0 ? (
                                <InlineNotice tone="warn" title={`检测到 ${preview.warnings.length} 条核对提示`}>
                                    <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
                                        {preview.warnings.slice(0, 8).map((w, i) => (
                                            <div key={i}>{w}</div>
                                        ))}
                                    </div>
                                </InlineNotice>
                            ) : null}

                            {(preview.modified || []).length > 0 ? (
                                <div className="sup-section-card">
                                    <div className="q-section-title">{`字段修改对照（${preview.modified.length} 项）`}</div>
                                    <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
                                        {preview.modified.map((m) => (
                                            <div key={m.code} className="sup-branch-card">
                                                <div style={{ fontWeight: 600 }}>{`序号 ${m.seq} · ${m.title}`}</div>
                                                {(m.changes || []).map((ch, ci) => (
                                                    <div key={`${m.code}-${ch.field}-${ci}`} style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
                                                        <span className="q-subtle">{ch.label}</span>
                                                        <div className="sup-diff-grid">
                                                            <div className="sup-diff-old">{`修订前：${ch.before || '（空）'}`}</div>
                                                            <div className="sup-diff-new">{`修订后：${ch.after || '（空）'}`}</div>
                                                        </div>
                                                    </div>
                                                ))}
                                            </div>
                                        ))}
                                    </div>
                                </div>
                            ) : null}

                            {(preview.added || []).length > 0 ? (
                                <div className="sup-section-card">
                                    <div className="q-section-title">{`新增任务（${preview.added.length} 项）`}</div>
                                    <div className="sup-flat-list">
                                        {preview.added.map((a, idx) => (
                                            <div key={`add-${idx}`} className="sup-todo-row" style={{ cursor: 'default' }}>
                                                <div style={{ minWidth: 0, flex: 1 }}>
                                                    <div className="q-cell-title">{a.title}</div>
                                                    <div className="q-cell-meta">
                                                        {a.l1_name ? <span className="sup-meta-seg">{a.l1_name}</span> : null}
                                                        {(a.resp_dept_names || []).length > 0 ? (
                                                            <span className="sup-meta-seg">{`主办：${a.resp_dept_names.join('、')}`}</span>
                                                        ) : null}
                                                        {a.deadline ? <span className="sup-meta-seg q-mono">{`时限 ${a.deadline}`}</span> : null}
                                                    </div>
                                                </div>
                                                <Tag tone="brand">新增</Tag>
                                            </div>
                                        ))}
                                    </div>
                                </div>
                            ) : null}

                            {(preview.deleted || []).length > 0 ? (
                                <div className="sup-section-card">
                                    <div className="q-section-title">
                                        {`候选软删任务（取消勾选可保留，当前将软删 ${effectiveDeleteCount} 项）`}
                                    </div>
                                    <div className="sup-flat-list">
                                        {preview.deleted.map((d) => {
                                            const willDelete = !excludedDeleteCodes.has(d.code);
                                            return (
                                                <div key={d.code} className="sup-todo-row" style={{ cursor: 'default' }}>
                                                    <CheckControl
                                                        checked={willDelete}
                                                        onChange={(val) => toggleKeepDeleteCode(d.code, val)}
                                                        label={`软删除 ${d.title}`}
                                                    />
                                                    <div style={{ minWidth: 0, flex: 1 }}>
                                                        <div className="q-cell-title">{d.title}</div>
                                                        <div className="q-cell-meta">
                                                            {(d.resp_dept_names || []).length > 0 ? (
                                                                <span className="sup-meta-seg">{d.resp_dept_names.join('、')}</span>
                                                            ) : null}
                                                        </div>
                                                    </div>
                                                    <Tag tone={willDelete ? 'warn' : undefined}>
                                                        {willDelete ? '将软删' : '已保留'}
                                                    </Tag>
                                                </div>
                                            );
                                        })}
                                    </div>
                                </div>
                            ) : null}
                        </div>
                    ) : null}
                </div>
            ) : revLoading ? (
                <TableSkeleton rows={4} />
            ) : revisions.length === 0 ? (
                <EmptyState
                    icon="history"
                    title="暂无台账修订历史"
                    desc="通过「导出与 Diff 回导」成功应用修订后，每次变更都会生成可无损回滚的快照记录。"
                />
            ) : (
                <>
                <div className="sup-mr-snap-list" data-testid="sup-rev-history-list">
                    {revPag.pageItems.map((rev) => (
                        <div key={rev.id} className="sup-mr-snap-card">
                            <div style={{ display: 'flex', flexDirection: 'column', gap: 4, minWidth: 0, flex: 1 }}>
                                <div style={{ fontWeight: 600 }}>{rev.filename || `修订批次 #${rev.id}`}</div>
                                <div className="q-cell-meta" style={{ flexWrap: 'wrap' }}>
                                    <span className="sup-meta-seg">{`${uName(rev.created_by)} 应用于 ${fmtTime(rev.created_at)}`}</span>
                                    <span className="sup-meta-seg">
                                        {`新增 ${rev.summary?.added ?? rev.added_count ?? 0} · 修改 ${rev.summary?.modified ?? rev.modified_count ?? 0} · 软删 ${rev.summary?.deleted ?? rev.deleted_count ?? 0}`}
                                    </span>
                                    <span className="sup-meta-seg">
                                        {rev.rolled_back_at ? (
                                            <StatusDot tone="idle" label={`已回滚于 ${fmtTime(rev.rolled_back_at)}`} />
                                        ) : (
                                            <StatusDot tone="done" label="已生效" />
                                        )}
                                    </span>
                                </div>
                            </div>
                            {!rev.rolled_back_at ? (
                                <Button
                                    size="sm"
                                    variant="secondary"
                                    icon="history"
                                    busy={rollbackBusyId === rev.id}
                                    onClick={() => handleRollback(rev)}
                                    data-testid={`sup-rev-rollback-${rev.id}`}
                                >
                                    一键回滚
                                </Button>
                            ) : null}
                        </div>
                    ))}
                </div>
                <Pagination
                    total={revPag.total}
                    page={revPag.page}
                    pageSize={revPag.pageSize}
                    pageSizeOptions={revPag.pageSizeOptions}
                    onPageChange={revPag.setPage}
                    onPageSizeChange={revPag.setPageSize}
                    testId="sup-rev-history-pagination"
                />
                </>
            )}
        </Drawer>
    );
}
