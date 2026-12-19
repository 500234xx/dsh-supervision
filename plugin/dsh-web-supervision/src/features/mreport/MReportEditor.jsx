// 纯月报左右对照无格式纯文本工作台（v2.5.18：左侧按母版忠实还原正文与 7列/5列附表、纯文本防粘贴污染；右侧逐行1:1对齐 AI 参考与历史进展，仅复制不代填；暂存草稿 + 禁空正式提交 + 一键导出标准公文 Word）
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
    Button,
    Drawer,
    EmptyState,
    InlineNotice,
    StatusDot,
    TableSkeleton,
    Tag,
    Textarea,
    fmtTime,
    useToast,
} from '@dsh-web/ui';
import { buildSupDownloadUrl, supApi } from '../../app/api.js';
import { MREPORT_STATUS_META } from '../../lib/status.js';
import { formatOfficialPeriodSubtitle } from '../../shared/ChineseDateInputs.jsx';

const CN_CHAPTER_NUMS = ['一', '二', '三', '四', '五', '六', '七', '八', '九', '十'];
const STORAGE_KEY_DRAWER_W = 'sup_mr_drawer_w_px';

function formatChapterHeading(secName, idx) {
    const clean = String(secName || '').replace(/^[一二三四五六七八九十\d]+[、.．]\s*/, '');
    const prefix = CN_CHAPTER_NUMS[idx] || String(idx + 1);
    return `${prefix}、${clean}`;
}

function readStoredPx(key, fallback, min, max) {
    if (typeof window === 'undefined') return fallback;
    try {
        const raw = Number(window.localStorage.getItem(key));
        if (Number.isFinite(raw) && raw >= min && raw <= max) return raw;
    } catch {
        // ignore storage errors
    }
    return fallback;
}

function sanitizePlainText(raw) {
    return String(raw || '')
        .replace(/\r\n?/g, '\n')
        .replace(/[\u0000-\u0008\u000B\u000C\u000E-\u001F\u007F]/g, '');
}

function handlePlainPaste(e, currentVal, onUpdate) {
    const raw = e.clipboardData?.getData('text/plain');
    if (typeof raw !== 'string') return;
    e.preventDefault();
    const cleaned = sanitizePlainText(raw);
    const el = e.currentTarget;
    const base = String(currentVal || '');
    const start = typeof el?.selectionStart === 'number' ? el.selectionStart : base.length;
    const end = typeof el?.selectionEnd === 'number' ? el.selectionEnd : base.length;
    const next = `${base.slice(0, start)}${cleaned}${base.slice(end)}`;
    onUpdate(next);
    if (typeof window !== 'undefined' && el) {
        const pos = start + cleaned.length;
        window.requestAnimationFrame(() => {
            try {
                el.selectionStart = pos;
                el.selectionEnd = pos;
            } catch {
                // ignore
            }
        });
    }
}

export function canUserEditMReport(me, deptId, _status, isClosed = false) {
    if (!me || !deptId || isClosed) return false;
    const did = Number(deptId);
    if (me.inspector) return true;
    const isExecMember = Boolean(
        me.is_executor || me.has_executor_tasks || (!me.is_leader && !me.platform_admin),
    );
    return (
        (me.dept_head_of || []).includes(did) ||
        (me.dept_admin_of || []).includes(did) ||
        (me.supervisor_dept_ids || []).includes(did) ||
        (isExecMember && (me.member_dept_ids || []).includes(did))
    );
}

export function MReportEditor({
    reportId,
    me,
    periodClosed = false,
    onClose,
    onSavedList,
    onOpenTask,
}) {
    const toast = useToast();
    const detailSeq = useRef(0);
    const dragCleanupRef = useRef(null);

    const [detail, setDetail] = useState(null);
    const [sections, setSections] = useState({});
    const [tables, setTables] = useState([]);
    const [baseVersion, setBaseVersion] = useState(1);
    const [loading, setLoading] = useState(true);
    const [dirty, setDirty] = useState(false);
    const [conflictErr, setConflictErr] = useState('');

    const [draftBusy, setDraftBusy] = useState(false);
    const [submitBusy, setSubmitBusy] = useState(false);
    const [aiBusy, setAiBusy] = useState(false);
    const [aiCards, setAiCards] = useState([]);
    const [unmatchedRows, setUnmatchedRows] = useState([]);
    const [missingSections, setMissingSections] = useState([]);
    const [missingRowKeys, setMissingRowKeys] = useState([]);
    const [refCollapsed, setRefCollapsed] = useState(false);
    const [draggingDrawer, setDraggingDrawer] = useState(false);

    const [drawerWidth, setDrawerWidth] = useState(() => {
        const vw = typeof window !== 'undefined' ? window.innerWidth : 1440;
        const defW = Math.min(Math.round(vw * 0.94), 1480);
        return readStoredPx(STORAGE_KEY_DRAWER_W, defW, 760, Math.max(820, vw - 20));
    });

    useEffect(() => () => {
        dragCleanupRef.current?.();
        dragCleanupRef.current = null;
    }, []);

    useEffect(() => {
        if (!reportId || typeof document === 'undefined') return undefined;
        const el = document.querySelector('[data-testid="sup-mreport-editor-drawer"]');
        if (el) {
            el.style.setProperty('--sup-mr-drawer-w', `${drawerWidth}px`);
        }
        return undefined;
    }, [reportId, drawerWidth, loading]);

    const startResizeDrawer = (e) => {
        if (e.button !== 0) return;
        e.preventDefault();
        dragCleanupRef.current?.();
        setDraggingDrawer(true);
        const startX = e.clientX;
        const drawerEl =
            typeof document !== 'undefined'
                ? document.querySelector('[data-testid="sup-mreport-editor-drawer"]')
                : null;
        const startW = drawerEl ? Math.round(drawerEl.getBoundingClientRect().width) : drawerWidth;
        const onMove = (ev) => {
            const vw = window.innerWidth || 1440;
            const maxW = Math.max(820, vw - 20);
            const nextW = Math.min(maxW, Math.max(760, Math.round(startW + (startX - ev.clientX))));
            setDrawerWidth(nextW);
            const el = document.querySelector('[data-testid="sup-mreport-editor-drawer"]');
            if (el) el.style.setProperty('--sup-mr-drawer-w', `${nextW}px`);
        };
        const finish = () => {
            window.removeEventListener('pointermove', onMove);
            window.removeEventListener('pointerup', finish);
            window.removeEventListener('pointercancel', finish);
            window.removeEventListener('blur', finish);
            dragCleanupRef.current = null;
            setDraggingDrawer(false);
            setDrawerWidth((cur) => {
                try {
                    window.localStorage.setItem(STORAGE_KEY_DRAWER_W, String(cur));
                } catch {
                    // ignore
                }
                return cur;
            });
        };
        dragCleanupRef.current = () => {
            window.removeEventListener('pointermove', onMove);
            window.removeEventListener('pointerup', finish);
            window.removeEventListener('pointercancel', finish);
            window.removeEventListener('blur', finish);
            setDraggingDrawer(false);
        };
        window.addEventListener('pointermove', onMove);
        window.addEventListener('pointerup', finish);
        window.addEventListener('pointercancel', finish);
        window.addEventListener('blur', finish);
    };

    const loadDetail = useCallback(async () => {
        if (!reportId) return;
        const seq = ++detailSeq.current;
        setLoading(true);
        try {
            const d = await supApi(`/mreports/${reportId}`);
            if (seq !== detailSeq.current) return;
            setDetail(d);
            setSections(d.sections || {});
            setTables(Array.isArray(d.tables) ? d.tables.filter((tb) => (tb?.role_kind || tb?.kind) !== 'coop') : []);
            setBaseVersion(Number(d.version || 1));
            setDirty(false);
            setConflictErr('');
            setMissingSections([]);
            setMissingRowKeys([]);
        } catch (err) {
            if (seq !== detailSeq.current) return;
            toast?.(err.message || '加载月报详情失败', 'danger');
        } finally {
            if (seq === detailSeq.current) setLoading(false);
        }
    }, [reportId, toast]);

    useEffect(() => {
        setDetail(null);
        setAiCards([]);
        setUnmatchedRows([]);
        setMissingSections([]);
        setMissingRowKeys([]);
        loadDetail();
    }, [loadDetail]);

    const isClosed = Boolean(periodClosed || detail?.closed);
    const canEdit = Boolean(
        detail &&
            detail.can_edit !== false &&
            canUserEditMReport(me, detail.dept_id, detail.status, isClosed),
    );

    const effMonth = detail?.period || detail?.month || '';
    const effMonthLabel = useMemo(() => {
        const m = /^(\d{4})-(\d{2})$/.exec(String(effMonth || '').trim());
        return m ? `${m[1]}年${Number(m[2])}月` : effMonth;
    }, [effMonth]);
    const docSubtitle = detail?.period_subtitle || formatOfficialPeriodSubtitle('monthly', effMonth);

    const sectionOrder = useMemo(() => {
        if (Array.isArray(detail?.section_order) && detail.section_order.length > 0) {
            return detail.section_order;
        }
        const keys = Object.keys(sections || {});
        if (keys.length > 0) return keys;
        return ['上月工作开展情况', '本月工作计划', '工作提醒', '存在问题及建议'];
    }, [detail?.section_order, sections]);

    const tplBodies = useMemo(
        () => (detail?.template_section_bodies && typeof detail.template_section_bodies === 'object' ? detail.template_section_bodies : {}),
        [detail?.template_section_bodies],
    );

    // 实时计算当前未提交/已提交态的填写完成度（与列表页及后端口径严格一致）
    const liveProgress = useMemo(() => {
        const isSub = detail?.status === 'submitted' || detail?.status === 'merged';
        const totalSecs = sectionOrder.length;
        let filledSecs = 0;
        for (const sKey of sectionOrder) {
            const val = String(sections[sKey] || '').trim();
            if (!val || val.includes('？？') || val.includes('XXX')) continue;
            const rawTpl = String(tplBodies[sKey] || '').trim();
            if (!isSub && rawTpl && val === rawTpl) continue;
            filledSecs += 1;
        }
        let totalRows = 0;
        let filledRows = 0;
        for (const tb of tables || []) {
            for (const row of tb.rows || []) {
                totalRows += 1;
                if (String(row.col5 ?? row['工作进展'] ?? '').trim()) {
                    filledRows += 1;
                }
            }
        }
        const denom = totalRows + totalSecs;
        const pct = denom > 0 ? Math.min(100, Math.round(((filledRows + filledSecs) / denom) * 100)) : 0;
        return { totalSecs, filledSecs, totalRows, filledRows, pct };
    }, [detail?.status, sectionOrder, sections, tables, tplBodies]);

    const aiCardBySection = useMemo(() => {
        const map = new Map();
        for (const card of aiCards || []) {
            const k = String(card?.target_key || card?.title || '').trim();
            if (k) map.set(k, card);
        }
        return map;
    }, [aiCards]);

    const copyPlainText = useCallback(
        async (rawText, label = '参考内容') => {
            const txt = sanitizePlainText(rawText).trim();
            if (!txt) {
                toast?.('暂无可复制的纯文本参考内容', 'danger');
                return;
            }
            if (typeof navigator !== 'undefined' && navigator.clipboard?.writeText) {
                try {
                    await navigator.clipboard.writeText(txt);
                    toast?.(`已复制「${label}」（纯文本），可按需粘贴至左侧编辑框`);
                    return;
                } catch {
                    // fallback below
                }
            }
            try {
                const ta = document.createElement('textarea');
                ta.value = txt;
                ta.style.position = 'fixed';
                ta.style.opacity = '0';
                document.body.appendChild(ta);
                ta.select();
                document.execCommand('copy');
                document.body.removeChild(ta);
                toast?.(`已复制「${label}」（纯文本），可按需粘贴至左侧编辑框`);
            } catch {
                toast?.('浏览器未授权剪贴板复制，请手动选中文本复制', 'danger');
            }
        },
        [toast],
    );

    const updateSection = (secKey, nextVal) => {
        setSections((prev) => ({ ...prev, [secKey]: nextVal }));
        setDirty(true);
        if (String(nextVal || '').trim()) {
            setMissingSections((prev) => prev.filter((k) => k !== secKey));
        }
    };

    const updateTableCell = (tIdx, rIdx, value) => {
        setTables((prev) =>
            prev.map((tb, i) => {
                if (i !== tIdx) return tb;
                return {
                    ...tb,
                    rows: (tb.rows || []).map((row, j) =>
                        j === rIdx ? { ...row, col5: value, 工作进展: value } : row,
                    ),
                };
            }),
        );
        setDirty(true);
        if (String(value || '').trim()) {
            const key = `${tIdx}-${rIdx}`;
            setMissingRowKeys((prev) => prev.filter((k) => k !== key));
        }
    };

    const handleSaveDraft = async () => {
        if (!reportId || !canEdit) return;
        setDraftBusy(true);
        try {
            const res = await supApi(`/mreports/${reportId}`, {
                method: 'PUT',
                body: {
                    sections,
                    tables,
                    base_version: baseVersion,
                    mode: 'draft',
                    sync_tasks: false,
                },
            });
            setBaseVersion(Number(res?.version || baseVersion + 1));
            setDirty(false);
            setDetail((prev) =>
                prev
                    ? {
                          ...prev,
                          status: res?.status || 'editing',
                          updated_at: res?.updated_at || prev.updated_at,
                          updated_by: res?.updated_by || prev.updated_by,
                          version: Number(res?.version || baseVersion + 1),
                      }
                    : prev,
            );
            toast?.('草稿已暂存，专责列表已同步更新填写进度');
            setConflictErr('');
            if (onSavedList) await onSavedList();
        } catch (err) {
            if (err?.status === 409) {
                setConflictErr(err.message || '该月报已被同事更新，请先重新加载最新版后再保存');
            }
            toast?.(err.message || '暂存草稿失败', 'danger');
        } finally {
            setDraftBusy(false);
        }
    };

    const handleSubmitReport = async () => {
        if (!reportId || !canEdit) return;
        const missSecs = [];
        for (const sKey of sectionOrder) {
            const val = String(sections[sKey] || '').trim();
            if (!val || val.includes('？？') || val.includes('XXX')) {
                missSecs.push(sKey);
            }
        }
        const missRows = [];
        (tables || []).forEach((tb, tIdx) => {
            (tb.rows || []).forEach((row, rIdx) => {
                if (!String(row.col5 ?? row['工作进展'] ?? '').trim()) {
                    missRows.push(`${tIdx}-${rIdx}`);
                }
            });
        });

        if (missSecs.length > 0 || missRows.length > 0) {
            setMissingSections(missSecs);
            setMissingRowKeys(missRows);
            const tips = [];
            if (missSecs.length > 0) tips.push(`正文空白章节 ${missSecs.length} 处`);
            if (missRows.length > 0) tips.push(`附表空白进展 ${missRows.length} 项`);
            toast?.(`提交月报前不能留空：${tips.join('、')}，请补齐标红项（暂未写完可先点「暂存草稿」）`, 'danger');
            if (typeof document !== 'undefined') {
                const firstSel =
                    missSecs.length > 0
                        ? `[data-testid="sup-mr-sec-pair-${sectionOrder.indexOf(missSecs[0])}"]`
                        : `[data-testid="sup-mr-row-pair-${missRows[0]}"]`;
                const el = document.querySelector(firstSel);
                el?.scrollIntoView?.({ behavior: 'smooth', block: 'center' });
            }
            return;
        }

        setSubmitBusy(true);
        setUnmatchedRows([]);
        try {
            const res = await supApi(`/mreports/${reportId}`, {
                method: 'PUT',
                body: {
                    sections,
                    tables,
                    base_version: baseVersion,
                    mode: 'submit',
                    sync_tasks: true,
                },
            });
            setBaseVersion(Number(res?.version || baseVersion + 1));
            setDirty(false);
            setMissingSections([]);
            setMissingRowKeys([]);
            const syncSummary = res?.sync_summary || null;
            const syncedCnt = Number(syncSummary?.synced_count ?? 0);
            const badRows = Array.isArray(syncSummary?.unmatched_rows) ? syncSummary.unmatched_rows : [];
            setUnmatchedRows(badRows);
            toast?.(
                syncedCnt > 0
                    ? `月报已提交，并同步更新 ${syncedCnt} 条主办任务台账进展`
                    : '月报已正式提交（正文与附表填报完整）',
            );
            await loadDetail();
            if (onSavedList) await onSavedList();
        } catch (err) {
            if (err?.status === 409) {
                setConflictErr(err.message || '该月报已被同事更新，请先重新加载最新版后再提交');
            }
            const d = err?.payload || err?.data || {};
            if (Array.isArray(d.missing_sections)) setMissingSections(d.missing_sections);
            if (Array.isArray(d.missing_rows)) {
                setMissingRowKeys(d.missing_rows.map((r) => `${r.table_idx}-${r.row_idx}`));
            }
            toast?.(err.message || '提交月报失败', 'danger');
        } finally {
            setSubmitBusy(false);
        }
    };

    const handleExportWord = () => {
        if (!reportId) return;
        if (dirty && canEdit) {
            toast?.('提示：您有未保存的编辑，导出为最近一次保存版本；如需包含最新内容请先点「暂存草稿」');
        }
        window.open(buildSupDownloadUrl(`/mreports/${reportId}/export`), '_blank', 'noopener');
    };

    const handleGenerateAiRef = async () => {
        if (!reportId) return;
        const seq = detailSeq.current;
        setAiBusy(true);
        try {
            const res = await supApi(`/mreports/${reportId}/ai-draft`, {
                method: 'POST',
                body: { preview_only: true },
            });
            if (seq !== detailSeq.current) return;
            const cards = Array.isArray(res?.aligned_cards) ? res.aligned_cards : [];
            if (cards.length > 0) {
                setAiCards(cards);
            } else if (res?.sections && typeof res.sections === 'object') {
                setAiCards(
                    Object.entries(res.sections).map(([k, v]) => ({
                        kind: 'section',
                        target_key: k,
                        title: k,
                        suggested_text: String(v || ''),
                        related_tasks: [],
                    })),
                );
            }
            if (refCollapsed) setRefCollapsed(false);
            toast?.('已生成右侧 AI 正文参考，请逐章对照按需复制');
        } catch (err) {
            if (seq !== detailSeq.current) return;
            toast?.(err.message || 'AI 参考生成失败，请检查模型配置后重试', 'danger');
        } finally {
            if (seq === detailSeq.current) setAiBusy(false);
        }
    };

    const statusMeta = isClosed
        ? MREPORT_STATUS_META.closed
        : MREPORT_STATUS_META[detail?.status] || { label: '未开始', tone: 'idle' };

    const tools = detail ? (
        <>
            {canEdit ? (
                <>
                    <Button
                        size="sm"
                        variant="secondary"
                        busy={draftBusy}
                        disabled={submitBusy}
                        onClick={handleSaveDraft}
                        data-testid="sup-mr-save-draft-btn"
                    >
                        暂存草稿
                    </Button>
                    <Button
                        size="sm"
                        variant="primary"
                        icon="check"
                        busy={submitBusy}
                        disabled={draftBusy}
                        onClick={handleSubmitReport}
                        data-testid="sup-mr-submit-btn"
                    >
                        {detail.status === 'submitted' ? '重新提交' : '提交月报'}
                    </Button>
                </>
            ) : null}
            <Button
                size="sm"
                variant="secondary"
                icon="download"
                onClick={handleExportWord}
                data-testid="sup-mr-export-btn"
            >
                导出 Word
            </Button>
            <Button
                size="sm"
                variant="ghost"
                onClick={() => setRefCollapsed((v) => !v)}
                data-testid="sup-mr-toggle-ref-btn"
            >
                {refCollapsed ? '展开参考栏' : '收起参考栏'}
            </Button>
        </>
    ) : null;

    const missingSecSet = useMemo(() => new Set(missingSections), [missingSections]);
    const missingRowSet = useMemo(() => new Set(missingRowKeys), [missingRowKeys]);

    return (
        <Drawer
            open={Boolean(reportId)}
            size="l"
            eyebrow={
                detail
                    ? `${detail.dept_name} · ${effMonthLabel}${detail.updated_at ? ` · 最近保存 ${fmtTime(detail.updated_at)}` : ''}`
                    : '加载中…'
            }
            title={detail ? `${detail.dept_name}月度工作汇报` : '部门月报填报'}
            tools={tools}
            dirty={dirty}
            onClose={() => {
                if (!draftBusy && !submitBusy) onClose?.();
            }}
            testId="sup-mreport-editor-drawer"
        >
            <div
                className="sup-mr-drawer-resizer"
                data-dragging={draggingDrawer ? 'true' : undefined}
                title="左右拖动调整月报编辑窗口宽度（双击恢复默认）"
                onPointerDown={startResizeDrawer}
                onDoubleClick={() => {
                    const vw = window.innerWidth || 1440;
                    const defW = Math.min(Math.round(vw * 0.94), 1480);
                    setDrawerWidth(defW);
                    try {
                        window.localStorage.removeItem(STORAGE_KEY_DRAWER_W);
                    } catch {
                        // ignore
                    }
                }}
                data-testid="sup-mr-drawer-resizer"
            />

            {loading && !detail ? (
                <TableSkeleton rows={6} />
            ) : !detail ? (
                <EmptyState icon="alert" title="月报加载失败" desc="请关闭后重试。" />
            ) : (
                <div
                    className="sup-mr-workbench"
                    style={{ userSelect: draggingDrawer ? 'none' : undefined }}
                    data-ref-collapsed={refCollapsed ? 'true' : undefined}
                    data-testid="sup-mr-paired-workbench"
                >
                    <div className="sup-mr-status-bar" data-testid="sup-mr-progress-strip">
                        <div className="sup-mr-status-bar__left">
                            <StatusDot tone={statusMeta.tone} label={statusMeta.label} />
                            <span className="q-subtle">{docSubtitle}</span>
                            {detail.template_filename ? (
                                <Tag icon="fileText">{`母版：${detail.template_filename}`}</Tag>
                            ) : null}
                        </div>
                        <div className="sup-mr-status-bar__right">
                            <span className="q-mono sup-mr-status-bar__stat">
                                {`已填 ${liveProgress.filledRows}/${liveProgress.totalRows} 项进展 · 正文 ${liveProgress.filledSecs}/${liveProgress.totalSecs} 章`}
                            </span>
                            <div
                                className="sup-mr-mini-track sup-mr-mini-track--wide"
                                role="progressbar"
                                aria-valuenow={liveProgress.pct}
                                aria-valuemin={0}
                                aria-valuemax={100}
                                aria-label="当前月报填写进度"
                            >
                                <div className="sup-mr-mini-fill" style={{ width: `${liveProgress.pct}%` }} />
                            </div>
                            <span className="q-mono q-subtle">{`${liveProgress.pct}%`}</span>
                        </div>
                    </div>

                    {conflictErr ? (
                        <InlineNotice
                            tone="danger"
                            title="检测到多人协同版本冲突"
                            action={
                                <Button size="sm" variant="secondary" onClick={loadDetail}>
                                    重新加载最新版
                                </Button>
                            }
                            testId="sup-mr-conflict-banner"
                        >
                            {conflictErr}
                        </InlineNotice>
                    ) : null}

                    {unmatchedRows.length > 0 ? (
                        <InlineNotice tone="warn" title={`有 ${unmatchedRows.length} 行附表记录未能自动匹配在库督办任务`}>
                            {unmatchedRows.map((u, idx) => `${idx + 1}. ${u.title || '未命名行'}（${u.reason}）`).join('；')}
                        </InlineNotice>
                    ) : null}

                    {(missingSections.length > 0 || missingRowKeys.length > 0) ? (
                        <InlineNotice
                            tone="warn"
                            title="提交前请补齐标红空白项"
                            testId="sup-mr-incomplete-banner"
                        >
                            {`尚有 ${missingSections.length} 处正文章节、${missingRowKeys.length} 项附表工作进展未填写。提交月报不允许留空；如暂未写完，请先点右上角「暂存草稿」。`}
                        </InlineNotice>
                    ) : null}

                    {/* 顶部双列语义抬头 */}
                    <div className="sup-mr-pair-row sup-mr-pair-row--head">
                        <div className="sup-mr-pair-colhead">
                            <span className="sup-mr-pair-colhead__title">左侧 · 本期填报区（纯文本录入，导出 Word 自动套用标准公文版式）</span>
                        </div>
                        {!refCollapsed ? (
                            <div className="sup-mr-pair-colhead sup-mr-pair-colhead--ref">
                                <span className="sup-mr-pair-colhead__title">右侧 · 逐项对应参考栏（仅复制不代填）</span>
                                {canEdit ? (
                                    <Button
                                        size="sm"
                                        variant="secondary"
                                        icon="spark"
                                        busy={aiBusy}
                                        onClick={handleGenerateAiRef}
                                        data-testid="sup-mr-ai-draft-btn"
                                    >
                                        {aiCards.length > 0 ? '刷新 AI 参考' : '生成 AI 参考'}
                                    </Button>
                                ) : null}
                            </div>
                        ) : null}
                    </div>

                    {/* 一、正文章节逐章左右对齐区 */}
                    <div className="sup-mr-block-heading">
                        <span className="sup-mr-block-heading__title">正文部分</span>
                        <span className="q-subtle">
                            {`共 ${sectionOrder.length} 章 · 忠实保留母版预设内容，粘贴自动清除富文本格式`}
                        </span>
                    </div>

                    {sectionOrder.map((secKey, idx) => {
                        const isMiss = missingSecSet.has(secKey);
                        const aiCard = aiCardBySection.get(secKey);
                        const aiText = String(aiCard?.suggested_text || '').trim();
                        const showStatsBox = idx === 0 && Boolean(String(detail?.stats || '').trim());
                        const copySource = aiText || (showStatsBox ? String(detail.stats || '').trim() : '');
                        return (
                            <div
                                key={secKey}
                                className={`sup-mr-pair-row${isMiss ? ' sup-mr-pair-row--missing' : ''}`}
                                data-testid={`sup-mr-sec-pair-${idx}`}
                            >
                                <div className="sup-mr-pair-left sup-mr-card">
                                    <div className="sup-mr-card__head">
                                        <span className="sup-mr-card__title">{formatChapterHeading(secKey, idx)}</span>
                                        {isMiss ? <Tag tone="warn">待补充</Tag> : null}
                                    </div>
                                    <Textarea
                                        rows={5}
                                        invalid={isMiss}
                                        disabled={!canEdit}
                                        value={sections[secKey] || ''}
                                        onChange={(e) => updateSection(secKey, e.target.value)}
                                        onPaste={(e) =>
                                            handlePlainPaste(e, sections[secKey] || '', (v) => updateSection(secKey, v))
                                        }
                                        placeholder={`请输入「${secKey}」纯文本内容（粘贴自动清除格式）…`}
                                        data-testid={`sup-mr-sec-input-${idx}`}
                                    />
                                </div>

                                {!refCollapsed ? (
                                    <div className="sup-mr-pair-right sup-mr-ref-card" data-testid={`sup-mr-sec-ref-${idx}`}>
                                        <div className="sup-mr-ref-card__head">
                                            <span className="sup-mr-ref-card__title">{`${secKey} · 参考`}</span>
                                            {copySource ? (
                                                <Button
                                                    size="sm"
                                                    variant="ghost"
                                                    onClick={() => copyPlainText(copySource, secKey)}
                                                    data-testid={`sup-mr-sec-copy-${idx}`}
                                                >
                                                    复制
                                                </Button>
                                            ) : null}
                                        </div>

                                        {showStatsBox && !aiText ? (
                                            <div className="sup-mr-ref-stats">
                                                <div className="sup-mr-ref-sublabel">本期台账统计概览</div>
                                                <div className="sup-mr-ref-text">{detail.stats}</div>
                                            </div>
                                        ) : null}

                                        {aiText ? (
                                            <div className="sup-mr-ref-text">{aiText}</div>
                                        ) : !showStatsBox ? (
                                            <div className="q-subtle sup-mr-ref-empty">
                                                点击上方「生成 AI 参考」获取本章撰写建议，或直接按左侧母版填写。
                                            </div>
                                        ) : (
                                            <div className="q-subtle sup-mr-ref-empty">
                                                点击上方「生成 AI 参考」可结合台账进展生成完整本章参考稿。
                                            </div>
                                        )}

                                        {(aiCard?.related_tasks || []).length > 0 ? (
                                            <div className="sup-mr-task-pills">
                                                {aiCard.related_tasks.map((rt, rti) => (
                                                    <button
                                                        key={`${rt.task_id}-${rti}`}
                                                        type="button"
                                                        className="sup-mr-task-pill"
                                                        onClick={() => onOpenTask?.(rt.task_id)}
                                                        title={String(rt.title || '')}
                                                        data-testid={`sup-mr-ai-task-pill-${rt.task_id}`}
                                                    >
                                                        <span className="sup-mr-task-pill__seq q-mono">{`#${rti + 1}`}</span>
                                                        <span className="sup-mr-task-pill__title">{String(rt.title || '')}</span>
                                                    </button>
                                                ))}
                                            </div>
                                        ) : null}
                                    </div>
                                ) : null}
                            </div>
                        );
                    })}

                    {/* 二、附表 1（年度 7 列）与附表 2（周月会 5 列）逐行左右对齐区 */}
                    {(tables || []).map((tb, tIdx) => {
                        const rows = Array.isArray(tb.rows) ? tb.rows : [];
                        const isAnnual = tb.layout === 'annual_7col' || tb.table_kind === 'annual';
                        const tbCaption = /^附表/.test(String(tb.name || '').trim())
                            ? String(tb.name).trim()
                            : `附表${tIdx + 1} · ${tb.name || '重点工作任务'}`;
                        const colHint = isAnnual
                            ? '7 列对应：序号 · 工作任务 · 分项指标 · 工作要求 · 完成标准 · 牵头部门（中心） · 工作进展'
                            : '5 列对应：序号 · 工作任务 · 完成标准 · 牵头部门（中心） · 工作进展';

                        return (
                            <div
                                key={tb.name || tIdx}
                                className="sup-mr-table-section"
                                data-testid={`sup-mr-table-${tIdx}`}
                            >
                                <div className="sup-mr-block-heading">
                                    <span className="sup-mr-block-heading__title">{`${tbCaption}（${rows.length} 项）`}</span>
                                    <span className="q-subtle">{colHint}</span>
                                </div>

                                {rows.length === 0 ? (
                                    <div className="sup-mr-empty-table q-subtle">本附表当期无主办督办事项</div>
                                ) : (
                                    rows.map((row, rIdx) => {
                                        const rowKey = `${tIdx}-${rIdx}`;
                                        const isRowMiss = missingRowSet.has(rowKey);
                                        const seqDisp = row.seq || rIdx + 1;
                                        const progVal = String(row.col5 ?? row['工作进展'] ?? '');
                                        const stdVal = String(row.standard ?? row['完成标准'] ?? '').trim();
                                        const deptLabel = String(row.col4 || row['牵头部门（中心）'] || detail.dept_name || '').trim();
                                        const refNote = String(row.ref_progress_note || '').trim();
                                        const refStatus = String(row.ref_status_label || '').trim();
                                        const refPct =
                                            row.ref_progress_pct != null && row.ref_progress_pct !== ''
                                                ? `${row.ref_progress_pct}%`
                                                : '';

                                        return (
                                            <div
                                                key={rowKey}
                                                className={`sup-mr-pair-row${isRowMiss ? ' sup-mr-pair-row--missing' : ''}`}
                                                data-testid={`sup-mr-row-pair-${rowKey}`}
                                            >
                                                <div className="sup-mr-pair-left sup-mr-task-card">
                                                    <div className="sup-mr-task-card__meta">
                                                        <span className="sup-mr-seq-pill q-mono">{`#${seqDisp}`}</span>
                                                        {isAnnual ? (
                                                            <div className="sup-mr-task-crumb">
                                                                <span className="sup-mr-field-label">工作任务</span>
                                                                <span className="sup-mr-field-val">
                                                                    {String(row.col1 || row['工作任务'] || '—')}
                                                                </span>
                                                                {String(row.col2 || row['分项指标'] || '').trim() ? (
                                                                    <>
                                                                        <span className="q-subtle">›</span>
                                                                        <span className="sup-mr-field-label">分项指标</span>
                                                                        <span className="sup-mr-field-val">
                                                                            {String(row.col2 || row['分项指标'])}
                                                                        </span>
                                                                    </>
                                                                ) : null}
                                                            </div>
                                                        ) : null}
                                                        <div className="sup-mr-task-card__tags">
                                                            <Tag>{deptLabel}</Tag>
                                                            {row.deadline ? (
                                                                <span className="q-subtle q-mono">{`时限 ${row.deadline}`}</span>
                                                            ) : null}
                                                        </div>
                                                    </div>

                                                    <div className="sup-mr-task-field-row">
                                                        <span className="sup-mr-field-label">
                                                            {isAnnual ? '工作要求' : '工作任务'}
                                                        </span>
                                                        <div className="sup-mr-task-title">
                                                            {String(row.col3 || row['工作要求'] || row['工作任务'] || '—')}
                                                        </div>
                                                    </div>

                                                    <div className="sup-mr-task-std">
                                                        <span className="sup-mr-field-label">完成标准</span>
                                                        <div className="sup-mr-task-std__body">
                                                            {stdVal || <span className="q-subtle">暂未填报完成标准</span>}
                                                        </div>
                                                    </div>

                                                    <div className="sup-mr-task-prog">
                                                        <div className="sup-mr-task-prog__head">
                                                            <span className="sup-mr-field-label">本期工作进展 *</span>
                                                            {isRowMiss ? <Tag tone="warn">不能为空</Tag> : null}
                                                        </div>
                                                        <Textarea
                                                            rows={3}
                                                            invalid={isRowMiss}
                                                            disabled={!canEdit}
                                                            value={progVal}
                                                            onChange={(e) => updateTableCell(tIdx, rIdx, e.target.value)}
                                                            onPaste={(e) =>
                                                                handlePlainPaste(e, progVal, (v) => updateTableCell(tIdx, rIdx, v))
                                                            }
                                                            placeholder="请填写本期最新工作进展（纯文本，默认留空不代填历史）…"
                                                            data-testid={`sup-mr-prog-${tIdx}-${rIdx}`}
                                                        />
                                                    </div>
                                                </div>

                                                {!refCollapsed ? (
                                                    <div
                                                        className="sup-mr-pair-right sup-mr-ref-card"
                                                        data-testid={`sup-mr-row-ref-${rowKey}`}
                                                    >
                                                        <div className="sup-mr-ref-card__head">
                                                            <div className="sup-mr-ref-card__badges">
                                                                <span className="sup-mr-ref-card__title">历史最新进展参考</span>
                                                                {refStatus || refPct ? (
                                                                    <Tag tone={refStatus === '已完成' ? 'brand' : undefined}>
                                                                        {[refStatus, refPct].filter(Boolean).join(' ')}
                                                                    </Tag>
                                                                ) : null}
                                                            </div>
                                                            <div className="sup-mr-ref-card__actions">
                                                                {refNote ? (
                                                                    <Button
                                                                        size="sm"
                                                                        variant="ghost"
                                                                        onClick={() => copyPlainText(refNote, `附表${tIdx + 1}第${seqDisp}项参考`)}
                                                                        data-testid={`sup-mr-row-copy-${rowKey}`}
                                                                    >
                                                                        复制
                                                                    </Button>
                                                                ) : null}
                                                                {row.task_id && onOpenTask ? (
                                                                    <Button
                                                                        size="sm"
                                                                        variant="ghost"
                                                                        onClick={() => onOpenTask(row.task_id)}
                                                                        data-testid={`sup-mr-row-task-${row.task_id}`}
                                                                    >
                                                                        查看详情
                                                                    </Button>
                                                                ) : null}
                                                            </div>
                                                        </div>

                                                        {row.ref_submitted_at ? (
                                                            <div className="q-subtle sup-mr-ref-time">
                                                                {`最近填报于 ${fmtTime(row.ref_submitted_at)}`}
                                                            </div>
                                                        ) : null}

                                                        {refNote ? (
                                                            <div className="sup-mr-ref-text">{refNote}</div>
                                                        ) : (
                                                            <div className="q-subtle sup-mr-ref-empty">
                                                                督办台账暂无历史填报进展，请结合本部门实际填写。
                                                            </div>
                                                        )}
                                                    </div>
                                                ) : null}
                                            </div>
                                        );
                                    })
                                )}
                            </div>
                        );
                    })}
                </div>
            )}
        </Drawer>
    );
}
