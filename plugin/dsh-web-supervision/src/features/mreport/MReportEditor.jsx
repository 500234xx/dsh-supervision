// 周月报协同编辑器：支持 base_version 乐观锁冲突处理（B13）、preview_only AI 草稿预览（S9）与必填退回原因
import React, { useCallback, useEffect, useState } from 'react';
import {
    Button,
    Drawer,
    EmptyState,
    Field,
    InlineNotice,
    Modal,
    StatusDot,
    TableSkeleton,
    Textarea,
    useToast,
} from '@dsh-web/ui';
import { buildSupDownloadUrl, supApi } from '../../app/api.js';
import { MREPORT_STATUS_META } from '../../lib/status.js';

export function canUserEditMReport(me, deptId, status) {
    if (!me || !deptId || status === 'submitted') return false;
    if (me.inspector || me.sup_admin || me.platform_admin) return true;
    const did = Number(deptId);
    return (
        (me.dept_head_of || []).includes(did) ||
        (me.dept_admin_of || []).includes(did) ||
        (me.member_dept_ids || []).includes(did) ||
        (me.supervisor_dept_ids || []).includes(did)
    );
}

export function MReportEditor({ reportId, me, onClose, onSavedList }) {
    const toast = useToast();
    const [detail, setDetail] = useState(null);
    const [sections, setSections] = useState({});
    const [tables, setTables] = useState([]);
    const [baseVersion, setBaseVersion] = useState(1);

    const [loading, setLoading] = useState(true);
    const [dirty, setDirty] = useState(false);
    const [saveBusy, setSaveBusy] = useState(false);
    const [submitBusy, setSubmitBusy] = useState(false);
    const [aiBusy, setAiBusy] = useState(false);

    // 乐观锁冲突横幅与 AI 预览态
    const [conflictInfo, setConflictInfo] = useState(null);
    const [aiPreviewSections, setAiPreviewSections] = useState(null);
    const [rejectModalOpen, setRejectModalOpen] = useState(false);
    const [rejectReason, setRejectReason] = useState('');
    const [rejectBusy, setRejectBusy] = useState(false);

    const loadDetail = useCallback(async () => {
        if (!reportId) return;
        setLoading(true);
        setConflictInfo(null);
        try {
            const d = await supApi(`/mreports/${reportId}`);
            setDetail(d);
            setSections(d.sections || {});
            setTables(d.tables || []);
            setBaseVersion(Number(d.version || 1));
            setDirty(false);
        } catch (err) {
            toast?.(err.message || '加载月报详情失败', 'danger');
        } finally {
            setLoading(false);
        }
    }, [reportId, toast]);

    useEffect(() => {
        loadDetail();
    }, [loadDetail]);

    const isInspector = Boolean(me?.inspector);
    const isSubmitted = detail?.status === 'submitted';
    const canEdit = Boolean(detail && canUserEditMReport(me, detail.dept_id, detail.status));
    const canSubmit = Boolean(
        detail &&
            !isSubmitted &&
            (isInspector ||
                me?.sup_admin ||
                me?.platform_admin ||
                (me?.dept_head_of || []).includes(detail.dept_id) ||
                (me?.dept_admin_of || []).includes(detail.dept_id)),
    );

    const saveDraft = async (overrideSections = sections, overrideTables = tables) => {
        setSaveBusy(true);
        setConflictInfo(null);
        try {
            const res = await supApi(`/mreports/${reportId}`, {
                method: 'PUT',
                body: {
                    sections: overrideSections,
                    tables: overrideTables,
                    base_version: baseVersion,
                },
            });
            setSections(res.sections || overrideSections);
            setBaseVersion(Number(res.version || baseVersion + 1));
            setDetail((d) =>
                d
                    ? {
                          ...d,
                          status: d.status === 'draft' ? 'editing' : d.status,
                          stats: res.stats || d.stats,
                      }
                    : d,
            );
            setDirty(false);
            toast?.(`草稿已保存（v${res.version || baseVersion + 1}）`);
            if (onSavedList) onSavedList();
            return true;
        } catch (err) {
            if (err.status === 409 && err.payload?.code === 'conflict') {
                setConflictInfo(err.payload);
            } else {
                toast?.(err.message || '保存月报失败', 'danger');
            }
            return false;
        } finally {
            setSaveBusy(false);
        }
    };

    const handleAiDraftPreview = async () => {
        setAiBusy(true);
        try {
            const res = await supApi(`/mreports/${reportId}/ai-draft`, {
                method: 'POST',
                body: { preview_only: true },
            });
            setAiPreviewSections(res.sections || {});
            toast?.('已生成智能汇编预览，核对无误后点击「采纳覆盖草稿」生效');
        } catch (err) {
            toast?.(err.message || '智能汇编调用失败，请重试', 'danger');
        } finally {
            setAiBusy(false);
        }
    };

    const handleAdoptAiPreview = async () => {
        if (!aiPreviewSections) return;
        const merged = { ...sections, ...aiPreviewSections };
        setSections(merged);
        setAiPreviewSections(null);
        setDirty(true);
        await saveDraft(merged, tables);
    };

    const handleSubmitReport = async () => {
        setSubmitBusy(true);
        try {
            if (dirty) {
                const saved = await saveDraft();
                if (!saved) return;
            }
            await supApi(`/mreports/${reportId}/submit`, {
                method: 'POST',
                body: { action: 'submit' },
            });
            toast?.('部门月报已确认提交');
            await loadDetail();
            if (onSavedList) onSavedList();
        } catch (err) {
            toast?.(err.message || '提交月报失败', 'danger');
        } finally {
            setSubmitBusy(false);
        }
    };

    const handleConfirmReject = async () => {
        if (!rejectReason.trim()) {
            toast?.('退回月报必须填写退回原因', 'danger');
            return;
        }
        setRejectBusy(true);
        try {
            await supApi(`/mreports/${reportId}/reject`, {
                method: 'POST',
                body: { reason: rejectReason.trim() },
            });
            setRejectModalOpen(false);
            setRejectReason('');
            toast?.('已退回该部门重新修改');
            await loadDetail();
            if (onSavedList) onSavedList();
        } catch (err) {
            toast?.(err.message || '退回月报失败', 'danger');
        } finally {
            setRejectBusy(false);
        }
    };

    const updateTableCell = (tIdx, rIdx, colName, val) => {
        setDirty(true);
        setTables((prev) =>
            prev.map((tb, ti) => {
                if (ti !== tIdx) return tb;
                return {
                    ...tb,
                    rows: (tb.rows || []).map((row, ri) => (ri === rIdx ? { ...row, [colName]: val } : row)),
                };
            }),
        );
    };

    const copyLocalDraft = () => {
        const text = Object.entries(sections)
            .map(([k, v]) => `【${k}】\n${v}`)
            .join('\n\n');
        if (navigator.clipboard?.writeText) {
            navigator.clipboard
                .writeText(text)
                .then(() => toast?.('已复制本地草稿全文至剪贴板'))
                .catch(() => {});
        }
    };

    const stMeta = detail ? MREPORT_STATUS_META[detail.status] || { label: detail.status, tone: 'idle' } : null;
    const sectionOrder = detail?.section_order || Object.keys(sections);

    return (
        <>
            <Drawer
                open={Boolean(reportId)}
                size="l"
                eyebrow={detail ? `${detail.month} 期 · 版本 v${baseVersion}` : '加载中…'}
                title={detail ? `${detail.dept_name}工作情况汇报` : '部门周月报'}
                holdBar={
                    stMeta ? (
                        <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
                            <StatusDot tone={stMeta.tone} label={stMeta.label} />
                            {detail?.stats ? <span className="q-subtle">{detail.stats}</span> : null}
                        </div>
                    ) : null
                }
                tools={
                    detail ? (
                        <>
                            {canEdit ? (
                                <Button
                                    size="sm"
                                    variant="secondary"
                                    icon="penLine"
                                    busy={aiBusy}
                                    disabled={saveBusy || submitBusy}
                                    onClick={handleAiDraftPreview}
                                    data-testid="sup-mr-ai-btn"
                                >
                                    智能分类汇编
                                </Button>
                            ) : null}
                            <Button
                                size="sm"
                                variant="secondary"
                                icon="download"
                                onClick={() =>
                                    window.open(buildSupDownloadUrl(`/mreports/${reportId}/export`), '_blank', 'noopener')
                                }
                            >
                                导出 Word
                            </Button>
                        </>
                    ) : null
                }
                footer={
                    detail ? (
                        <>
                            {isInspector && detail.status === 'submitted' ? (
                                <Button
                                    variant="danger"
                                    onClick={() => setRejectModalOpen(true)}
                                    data-testid="sup-mr-reject-btn"
                                >
                                    退回重编
                                </Button>
                            ) : null}
                            <div style={{ flex: 1 }} />
                            {canEdit ? (
                                <Button
                                    variant="secondary"
                                    busy={saveBusy}
                                    disabled={submitBusy || aiBusy}
                                    onClick={() => saveDraft()}
                                    data-testid="sup-mr-save-btn"
                                >
                                    保存草稿
                                </Button>
                            ) : null}
                            {canSubmit ? (
                                <Button
                                    variant="primary"
                                    icon="check"
                                    busy={submitBusy}
                                    disabled={saveBusy || aiBusy}
                                    onClick={handleSubmitReport}
                                    data-testid="sup-mr-submit-btn"
                                >
                                    确认提交
                                </Button>
                            ) : null}
                        </>
                    ) : null
                }
                dirty={dirty}
                onClose={onClose}
                testId="sup-mreport-editor"
            >
                {loading && !detail ? (
                    <TableSkeleton rows={5} />
                ) : !detail ? (
                    <EmptyState
                        icon="alert"
                        title="未找到该月报记录"
                        desc="该期部门月报可能已被移除或当前账号不在可见部门范围内。"
                    />
                ) : (
                    <div style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
                        {detail.status === 'rejected' && detail.reject_reason ? (
                            <InlineNotice tone="danger" title="督办专责退回修改意见">
                                {detail.reject_reason}
                            </InlineNotice>
                        ) : null}

                        {conflictInfo ? (
                            <InlineNotice
                                tone="danger"
                                title="检测到多人协同版本冲突"
                                action={
                                    <div style={{ display: 'flex', gap: 8 }}>
                                        <Button size="sm" variant="ghost" icon="copy" onClick={copyLocalDraft}>
                                            复制我的草稿
                                        </Button>
                                        <Button size="sm" variant="primary" onClick={loadDetail}>
                                            加载最新版本（v{conflictInfo.current_version}）
                                        </Button>
                                    </div>
                                }
                            >
                                {conflictInfo.error || '当前月报已被其他协作者更新，请先加载最新版本后再合并修改。'}
                            </InlineNotice>
                        ) : null}

                        {aiPreviewSections ? (
                            <div className="sup-action-card" data-testid="sup-mr-ai-preview">
                                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
                                    <span style={{ fontWeight: 600 }}>智能汇编正文预览（尚未覆盖已存草稿）</span>
                                    <div style={{ display: 'flex', gap: 8 }}>
                                        <Button size="sm" variant="ghost" onClick={() => setAiPreviewSections(null)}>
                                            放弃预览
                                        </Button>
                                        <Button
                                            size="sm"
                                            variant="primary"
                                            icon="check"
                                            onClick={handleAdoptAiPreview}
                                            data-testid="sup-mr-ai-adopt"
                                        >
                                            采纳覆盖草稿
                                        </Button>
                                    </div>
                                </div>
                                {sectionOrder.map((sec) => (
                                    <div key={sec} style={{ background: 'var(--q-bg)', padding: '10px 12px', borderRadius: 'var(--q-r-md)' }}>
                                        <div style={{ fontWeight: 600, marginBottom: 4 }}>{sec}</div>
                                        <div className="q-prose" style={{ whiteSpace: 'pre-wrap' }}>
                                            {aiPreviewSections[sec] || '—'}
                                        </div>
                                    </div>
                                ))}
                            </div>
                        ) : null}

                        <section style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
                            <div className="q-section-title">一、月报正文</div>
                            {sectionOrder.map((secName, idx) => (
                                <Field
                                    key={secName}
                                    label={`${idx + 1}. ${secName}`}
                                    hint={idx === 0 ? '首段主配分账统计句由系统根据实时台账自动核定保护' : undefined}
                                >
                                    <Textarea
                                        mode={canEdit ? 'doc' : 'read'}
                                        readOnly={!canEdit}
                                        rows={idx === 0 ? 6 : 4}
                                        value={sections[secName] || ''}
                                        onChange={(e) => {
                                            if (!canEdit) return;
                                            setSections((p) => ({ ...p, [secName]: e.target.value }));
                                            setDirty(true);
                                        }}
                                    />
                                </Field>
                            ))}
                        </section>

                        <section style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
                            <div className="q-section-title">二、主办与配合分章附表</div>
                            {tables.map((tb, tIdx) => {
                                const cols = tb.columns || [];
                                const rows = tb.rows || [];
                                return (
                                    <div key={tIdx} className="sup-branch-card">
                                        <div style={{ fontWeight: 600 }}>{tb.name}（{rows.length} 项）</div>
                                        {rows.length === 0 ? (
                                            <div className="q-subtle">本期暂无该类事项</div>
                                        ) : (
                                            <div className="q-table-wrap">
                                                <table className="q-table q-table--compact">
                                                    <thead>
                                                        <tr>
                                                            {cols.map((c) => <th key={c}>{c}</th>)}
                                                        </tr>
                                                    </thead>
                                                    <tbody>
                                                        {rows.map((row, rIdx) => (
                                                            <tr key={row._code || rIdx} className="q-row">
                                                                {cols.map((c) => {
                                                                    const isLockedCode = c === '任务编号';
                                                                    const isEditableProg =
                                                                        canEdit && (c === '工作进展' || c === '配合进展');
                                                                    return (
                                                                        <td key={c}>
                                                                            {isEditableProg ? (
                                                                                <Textarea
                                                                                    rows={2}
                                                                                    value={row[c] || ''}
                                                                                    onChange={(e) =>
                                                                                        updateTableCell(tIdx, rIdx, c, e.target.value)
                                                                                    }
                                                                                    style={{ minHeight: 52, minWidth: 200 }}
                                                                                />
                                                                            ) : (
                                                                                <span className={isLockedCode ? 'q-mono' : undefined}>
                                                                                    {row[c] || '—'}
                                                                                </span>
                                                                            )}
                                                                        </td>
                                                                    );
                                                                })}
                                                            </tr>
                                                        ))}
                                                    </tbody>
                                                </table>
                                            </div>
                                        )}
                                    </div>
                                );
                            })}
                        </section>
                    </div>
                )}
            </Drawer>

            <Modal
                open={rejectModalOpen}
                size="s"
                title="退回部门月报重编"
                onClose={() => setRejectModalOpen(false)}
                testId="sup-mr-reject-modal"
                footer={
                    <>
                        <Button variant="ghost" onClick={() => setRejectModalOpen(false)}>取消</Button>
                        <Button
                            variant="danger-solid"
                            busy={rejectBusy}
                            onClick={handleConfirmReject}
                            data-testid="sup-mr-reject-confirm"
                        >
                            确认退回
                        </Button>
                    </>
                }
            >
                <Field label="退回修改原因" required>
                    <Textarea
                        rows={3}
                        value={rejectReason}
                        onChange={(e) => setRejectReason(e.target.value)}
                        placeholder="请写明需要补充或修订的具体内容…"
                        data-testid="sup-mr-reject-reason"
                    />
                </Field>
            </Modal>
        </>
    );
}
