// 纯月报协同编辑器（宽幅可拖拽调宽/调左右栏比例 + 单一在线协同模式，底座无协同服务时自动降级表单）
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
    Button,
    DocumentSurface,
    Drawer,
    EmptyState,
    InlineNotice,
    StatusDot,
    TableSkeleton,
    Textarea,
    fmtTime,
    useToast,
} from '@dsh-web/ui';
import { buildSupDownloadUrl, supApi, supFetchBytes } from '../../app/api.js';
import { formatOfficialPeriodSubtitle } from '../../shared/ChineseDateInputs.jsx';

const CN_CHAPTER_NUMS = ['一', '二', '三', '四', '五', '六', '七', '八'];
const STORAGE_KEY_DRAWER_W = 'sup_mr_drawer_w_px';
const STORAGE_KEY_AI_W = 'sup_mr_ai_w_px';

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
    companyReadonly = false,
    onClose,
    onSavedList,
    onOpenTask,
}) {
    const toast = useToast();
    const detailSeq = useRef(0);
    const splitRef = useRef(null);
    const dragCleanupRef = useRef(null);

    const [detail, setDetail] = useState(null);
    const [sections, setSections] = useState({});
    const [tables, setTables] = useState([]);
    const [baseVersion, setBaseVersion] = useState(1);
    const [loading, setLoading] = useState(true);
    const [dirty, setDirty] = useState(false);

    const [collabInfo, setCollabInfo] = useState({
        checked: false,
        available: false,
        collabId: '',
        notice: '',
    });
    const [previewBytes, setPreviewBytes] = useState(null);
    const [previewBusy, setPreviewBusy] = useState(false);

    const [saveSyncBusy, setSaveSyncBusy] = useState(false);
    const [saveLibBusy, setSaveLibBusy] = useState(false);
    const [aiBusy, setAiBusy] = useState(false);
    const [aiCards, setAiCards] = useState([]);
    const [unmatchedRows, setUnmatchedRows] = useState([]);

    // 宽幅可拖拽抽屉宽度 + 可拖拽中缝比例 + AI 侧栏折叠开关
    const [drawerWidth, setDrawerWidth] = useState(() => {
        const vw = typeof window !== 'undefined' ? window.innerWidth : 1440;
        const defW = Math.min(Math.round(vw * 0.94), 1480);
        return readStoredPx(STORAGE_KEY_DRAWER_W, defW, 720, Math.max(800, vw - 24));
    });
    const [aiWidth, setAiWidth] = useState(() => readStoredPx(STORAGE_KEY_AI_W, 370, 260, 560));
    const [aiCollapsed, setAiCollapsed] = useState(false);
    const [draggingKind, setDraggingKind] = useState(null); // null | 'drawer' | 'split'

    useEffect(() => () => {
        dragCleanupRef.current?.();
        dragCleanupRef.current = null;
    }, []);

    // 将拖拽后的宽度实时同步至宿主渲染出的 Drawer 容器
    useEffect(() => {
        if (!reportId || typeof document === 'undefined') return undefined;
        const el = document.querySelector('[data-testid="sup-mreport-editor-drawer"]');
        if (el) {
            el.style.setProperty('--sup-mr-drawer-w', `${drawerWidth}px`);
        }
        return undefined;
    }, [reportId, drawerWidth, loading]);

    const beginPointerDrag = (kind, onMove, onFinish) => {
        dragCleanupRef.current?.();
        setDraggingKind(kind);
        function cleanup() {
            window.removeEventListener('pointermove', onMove);
            window.removeEventListener('pointerup', finish);
            window.removeEventListener('pointercancel', finish);
            window.removeEventListener('blur', finish);
            dragCleanupRef.current = null;
            setDraggingKind(null);
        }
        function finish() {
            cleanup();
            onFinish?.();
        }
        dragCleanupRef.current = cleanup;
        window.addEventListener('pointermove', onMove);
        window.addEventListener('pointerup', finish);
        window.addEventListener('pointercancel', finish);
        window.addEventListener('blur', finish);
    };

    const startResizeDrawer = (e) => {
        if (e.button !== 0) return;
        e.preventDefault();
        const startX = e.clientX;
        const startW = drawerWidth;
        const onMove = (ev) => {
            const vw = window.innerWidth || 1440;
            const maxW = Math.max(780, vw - 20);
            const nextW = Math.min(maxW, Math.max(720, Math.round(startW + (startX - ev.clientX))));
            setDrawerWidth(nextW);
            const el = document.querySelector('[data-testid="sup-mreport-editor-drawer"]');
            if (el) el.style.setProperty('--sup-mr-drawer-w', `${nextW}px`);
        };
        beginPointerDrag('drawer', onMove, () => {
            setDrawerWidth((cur) => {
                try {
                    window.localStorage.setItem(STORAGE_KEY_DRAWER_W, String(cur));
                } catch {
                    // ignore
                }
                return cur;
            });
        });
    };

    const startResizeSplit = (e) => {
        if (e.button !== 0) return;
        e.preventDefault();
        const startX = e.clientX;
        const startAi = aiWidth;
        const onMove = (ev) => {
            const boxW = splitRef.current?.clientWidth || 1100;
            const maxAi = Math.min(580, Math.max(300, Math.round(boxW * 0.48)));
            const nextAi = Math.min(maxAi, Math.max(260, Math.round(startAi + (startX - ev.clientX))));
            setAiWidth(nextAi);
        };
        beginPointerDrag('split', onMove, () => {
            setAiWidth((cur) => {
                try {
                    window.localStorage.setItem(STORAGE_KEY_AI_W, String(cur));
                } catch {
                    // ignore
                }
                return cur;
            });
        });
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
        } catch (err) {
            if (seq !== detailSeq.current) return;
            toast?.(err.message || '加载月报详情失败', 'danger');
        } finally {
            if (seq === detailSeq.current) setLoading(false);
        }
    }, [reportId, toast]);

    const ensureCollabOrReadonly = useCallback(async (loadedDetail, seqAtStart) => {
        if (!reportId || !loadedDetail) return;
        const closedNow = Boolean(periodClosed || loadedDetail.closed);
        const editableNow = Boolean(
            !companyReadonly &&
                loadedDetail.can_edit !== false &&
                canUserEditMReport(me, loadedDetail.dept_id, loadedDetail.status, closedNow),
        );
        if (!editableNow) {
            if (seqAtStart !== detailSeq.current) return;
            setCollabInfo({ checked: true, available: false, collabId: '', notice: '' });
            setPreviewBusy(true);
            try {
                const bytes = await supFetchBytes(`/mreports/${reportId}/export`);
                if (seqAtStart === detailSeq.current) setPreviewBytes(bytes);
            } catch {
                if (seqAtStart === detailSeq.current) setPreviewBytes(null);
            } finally {
                if (seqAtStart === detailSeq.current) setPreviewBusy(false);
            }
            return;
        }
        try {
            const res = await supApi(`/mreports/${reportId}/ensure-collab`, { method: 'POST', body: {} });
            if (seqAtStart !== detailSeq.current) return;
            const avail = Boolean(res?.collab_available && res?.collab_id);
            setCollabInfo({
                checked: true,
                available: avail,
                collabId: String(res?.collab_id || ''),
                notice: String(res?.notice || ''),
            });
        } catch (err) {
            if (seqAtStart !== detailSeq.current) return;
            setCollabInfo({
                checked: true,
                available: false,
                collabId: '',
                notice: err?.message
                    ? `无法连接在线协同服务（${err.message}），已自动切换为结构化表单编辑模式。`
                    : '当前底座暂未启用在线协同服务，已自动切换为结构化表单编辑模式。',
            });
        }
    }, [reportId, me, periodClosed, companyReadonly]);

    useEffect(() => {
        setDetail(null);
        setAiCards([]);
        setUnmatchedRows([]);
        setPreviewBytes(null);
        setPreviewBusy(false);
        setCollabInfo({ checked: false, available: false, collabId: '', notice: '' });
        loadDetail();
    }, [loadDetail]);

    useEffect(() => {
        if (detail && Number(detail.id) === Number(reportId) && !collabInfo.checked) {
            ensureCollabOrReadonly(detail, detailSeq.current);
        }
    }, [detail, reportId, collabInfo.checked, ensureCollabOrReadonly]);

    const isClosed = Boolean(periodClosed || detail?.closed);
    const canEdit = Boolean(
        !companyReadonly &&
            detail &&
            detail.can_edit !== false &&
            canUserEditMReport(me, detail.dept_id, detail.status, isClosed),
    );
    const isLiveCollab = Boolean(canEdit && collabInfo.available && collabInfo.collabId);

    const effMonth = detail?.period || detail?.month || '';
    const effMonthLabel = useMemo(() => {
        const m = /^(\d{4})-(\d{2})$/.exec(String(effMonth || '').trim());
        return m ? `${m[1]}年${Number(m[2])}月` : effMonth;
    }, [effMonth]);
    const docSubtitle = detail?.period_subtitle || formatOfficialPeriodSubtitle('monthly', effMonth);
    const docxFileName = detail
        ? `${String(detail.dept_name || '部门').replace(/[<>:"/\\|?*]+/g, '_')}_${effMonth ? `${effMonth}_` : ''}月度工作汇报.docx`
        : '月度工作汇报.docx';

    const sectionKeys = useMemo(() => {
        const keys = Object.keys(sections || {});
        if (keys.length > 0) return keys;
        return ['上月工作开展情况', '本月工作计划', '工作提醒', '存在问题及建议'];
    }, [sections]);

    const linkedTableTasks = useMemo(() => {
        const out = [];
        (tables || []).forEach((tb, tbIdx) => {
            const tbNo = tbIdx + 1;
            let rowSeq = 0;
            for (const row of tb.rows || []) {
                rowSeq += 1;
                if (row?.task_id) {
                    const dispSeq = row.seq || rowSeq;
                    const cleanRefText = (s) =>
                        String(s || '')
                            .replace(/!\[[^\]]*\]\(data:image\/[^)]*\)/gi, '')
                            .replace(/\*\*([^*]*)\*\*/g, '$1')
                            .replace(/\*\*/g, '')
                            .replace(/\s+/g, ' ')
                            .trim();
                    out.push({
                        key: `t${tbNo}-${rowSeq}-${row.task_id}`,
                        badge: `表${tbNo}-${dispSeq}`,
                        seq: dispSeq,
                        task_id: Number(row.task_id),
                        title: cleanRefText(row.col3 || row['任务内容'] || '') || '（未命名事项）',
                        tableName: tb.name || `附表${tbNo}`,
                        progress: cleanRefText(row.col5 || row['工作进展'] || ''),
                    });
                }
            }
        });
        return out;
    }, [tables]);

    const linkedBadgeByTaskId = useMemo(() => {
        const m = new Map();
        for (const tk of linkedTableTasks) {
            if (!m.has(tk.task_id)) m.set(tk.task_id, tk.badge);
        }
        return m;
    }, [linkedTableTasks]);

    const handleSaveAndSync = async () => {
        if (!reportId || isClosed) return;
        setSaveSyncBusy(true);
        setUnmatchedRows([]);
        try {
            let syncSummary = null;
            if (isLiveCollab) {
                syncSummary = await supApi(`/mreports/${reportId}/sync-tasks`, { method: 'POST', body: {} });
            } else {
                const saveRes = await supApi(`/mreports/${reportId}`, {
                    method: 'PUT',
                    body: {
                        sections,
                        tables,
                        base_version: baseVersion,
                        sync_tasks: true,
                    },
                });
                setBaseVersion(Number(saveRes?.version || baseVersion + 1));
                setDirty(false);
                syncSummary = saveRes?.sync_summary || null;
            }
            const syncedCnt = Number(syncSummary?.synced_count ?? 0);
            const badRows = Array.isArray(syncSummary?.unmatched_rows) ? syncSummary.unmatched_rows : [];
            setUnmatchedRows(badRows);
            toast?.(
                syncedCnt > 0
                    ? `月报已保存，并已同步回写 ${syncedCnt} 条主办任务最新进展至督办台账`
                    : '月报已保存（附表进展与督办台账一致，无需额外回写）',
            );
            await loadDetail();
            if (onSavedList) await onSavedList();
        } catch (err) {
            toast?.(err.message || '保存或同步台账失败', 'danger');
        } finally {
            setSaveSyncBusy(false);
        }
    };

    const handleSaveToLibrary = async () => {
        if (!reportId) return;
        setSaveLibBusy(true);
        try {
            const res = await supApi(`/mreports/${reportId}/save-to-library`, {
                method: 'POST',
                body: { filename: docxFileName, folder_path: '月报归档' },
            });
            toast?.(`已另存至个人资料库：${res?.folder_path || '月报归档'}/${res?.filename || docxFileName}`);
        } catch (err) {
            toast?.(err.message || '另存至个人资料库失败，可直接点击「导出 Word」下载保存', 'danger');
        } finally {
            setSaveLibBusy(false);
        }
    };

    const handleGenerateAiRef = async () => {
        if (!reportId) return;
        setAiBusy(true);
        try {
            const res = await supApi(`/mreports/${reportId}/ai-draft`, {
                method: 'POST',
                body: { preview_only: true },
            });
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
            toast?.('已生成 AI 辅助参考内容');
        } catch (err) {
            toast?.(err.message || 'AI 辅助生成失败，请检查模型配置后重试', 'danger');
        } finally {
            setAiBusy(false);
        }
    };

    const handleFillSectionFromAi = async (secKey, textVal) => {
        if (!canEdit) {
            toast?.('当前月报为只读状态，不可填入修改', 'danger');
            return;
        }
        if (isLiveCollab) {
            if (navigator?.clipboard?.writeText) {
                try {
                    await navigator.clipboard.writeText(textVal);
                    toast?.(`已复制「${secKey}」参考内容，可直接粘贴至左侧协同文档`);
                    return;
                } catch {
                    // fall through
                }
            }
            toast?.('请手动选中并复制参考文本后粘贴至左侧协同文档');
            return;
        }
        setSections((prev) => ({ ...prev, [secKey]: textVal }));
        setDirty(true);
        toast?.(`已将 AI 参考内容填入「${secKey}」，点击右上角「保存并同步台账」生效`);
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
    };

    const tools = detail ? (
        <>
            {canEdit ? (
                <Button
                    size="sm"
                    variant="primary"
                    icon="check"
                    busy={saveSyncBusy}
                    onClick={handleSaveAndSync}
                    data-testid="sup-mr-save-sync-btn"
                >
                    保存并同步台账
                </Button>
            ) : null}
            <Button
                size="sm"
                variant="secondary"
                icon="download"
                onClick={() =>
                    window.open(buildSupDownloadUrl(`/mreports/${reportId}/export`), '_blank', 'noopener')
                }
                data-testid="sup-mr-export-btn"
            >
                导出 Word
            </Button>
            {collabInfo.available && collabInfo.collabId ? (
                <Button
                    size="sm"
                    variant="ghost"
                    icon="folder"
                    busy={saveLibBusy}
                    onClick={handleSaveToLibrary}
                    data-testid="sup-mr-save-lib-btn"
                >
                    另存到资料库
                </Button>
            ) : null}
            <Button
                size="sm"
                variant="ghost"
                icon="spark"
                onClick={() => setAiCollapsed((v) => !v)}
                data-testid="sup-mr-toggle-ai-btn"
            >
                {aiCollapsed ? '展开 AI 参考' : '收起 AI 参考'}
            </Button>
        </>
    ) : null;

    const splitGridStyle = aiCollapsed
        ? { gridTemplateColumns: 'minmax(0, 1fr)' }
        : { gridTemplateColumns: `minmax(0, 1fr) 10px ${aiWidth}px` };

    return (
        <Drawer
            open={Boolean(reportId)}
            size="l"
            eyebrow={
                detail
                    ? `${detail.dept_name} · ${effMonthLabel}${detail.last_synced_at ? ` · 台账同步于 ${fmtTime(detail.last_synced_at)}` : ''}`
                    : '加载中…'
            }
            title={detail ? `${detail.dept_name}月度工作汇报` : '部门月报协同'}
            tools={tools}
            dirty={dirty}
            onClose={onClose}
            testId="sup-mreport-editor-drawer"
        >
            <div
                className="sup-mr-drawer-resizer"
                data-dragging={draggingKind === 'drawer' ? 'true' : undefined}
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
                    style={{
                        display: 'flex',
                        flexDirection: 'column',
                        gap: 12,
                        userSelect: draggingKind ? 'none' : undefined,
                    }}
                >
                    {isClosed ? (
                        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                            <StatusDot tone="done" label="本期已关闭收集（只读归档）" />
                        </div>
                    ) : null}

                    {canEdit && collabInfo.checked && !collabInfo.available && collabInfo.notice ? (
                        <InlineNotice tone="info" title="已自动切换为结构化表单直编模式" testId="sup-mr-collab-fallback-notice">
                            {collabInfo.notice}
                        </InlineNotice>
                    ) : null}

                    {unmatchedRows.length > 0 ? (
                        <InlineNotice tone="warn" title={`有 ${unmatchedRows.length} 行附表记录未能自动匹配在库督办任务`}>
                            {unmatchedRows.map((u, idx) => `${idx + 1}. ${u.title || '未命名行'}（${u.reason}）`).join('；')}
                        </InlineNotice>
                    ) : null}

                    <div
                        ref={splitRef}
                        className="sup-mr-split"
                        style={splitGridStyle}
                        data-testid="sup-mr-split-layout"
                    >
                        <div className="sup-mr-left-pane" data-testid="sup-mr-left-pane">
                            {!collabInfo.checked ? (
                                <TableSkeleton rows={8} />
                            ) : isLiveCollab ? (
                                <div className="sup-mr-doc-frame">
                                    {draggingKind ? <div className="sup-mr-iframe-shield" /> : null}
                                    <DocumentSurface
                                        collabId={collabInfo.collabId}
                                        title={docxFileName}
                                        readOnly={!canEdit}
                                        testId="sup-mr-doc-surface"
                                    />
                                </div>
                            ) : !canEdit && previewBusy ? (
                                <TableSkeleton rows={8} />
                            ) : !canEdit && previewBytes ? (
                                <div className="sup-mr-doc-frame">
                                    {draggingKind ? <div className="sup-mr-iframe-shield" /> : null}
                                    <DocumentSurface
                                        bytes={previewBytes}
                                        title={docxFileName}
                                        readOnly
                                        testId="sup-mr-doc-surface"
                                    />
                                </div>
                            ) : (
                                <>
                                    <div className="sup-doc-header">
                                        <h2 className="sup-doc-header__title">月度工作情况汇报</h2>
                                        <div className="sup-doc-header__sub">{docSubtitle}</div>
                                        <div className="sup-doc-header__dept">{detail.dept_name}</div>
                                    </div>

                                    {sectionKeys.map((secKey, idx) => (
                                        <div key={secKey} className="sup-section-card" data-testid={`sup-mr-sec-${idx}`}>
                                            <div className="q-section-title">{formatChapterHeading(secKey, idx)}</div>
                                            <Textarea
                                                rows={4}
                                                disabled={!canEdit}
                                                value={sections[secKey] || ''}
                                                onChange={(e) => {
                                                    setSections((prev) => ({ ...prev, [secKey]: e.target.value }));
                                                    setDirty(true);
                                                }}
                                                placeholder={`请填写「${secKey}」正文要点，或点击右侧 AI 辅助参考一键填入…`}
                                                data-testid={`sup-mr-sec-input-${idx}`}
                                            />
                                        </div>
                                    ))}

                                    {(tables || []).map((tb, tIdx) => {
                                        const rows = Array.isArray(tb.rows) ? tb.rows : [];
                                        return (
                                            <div key={tb.name || tIdx} className="sup-official-sheet" data-testid={`sup-mr-table-${tIdx}`}>
                                                <div className="sup-official-sheet__caption">
                                                    {/^附表/.test(String(tb.name || '').trim())
                                                        ? String(tb.name).trim()
                                                        : `附表 ${tIdx + 1} · ${tb.name || '重点工作开展情况表'}`}
                                                </div>
                                                {rows.length === 0 ? (
                                                    <div className="q-subtle" style={{ textAlign: 'center', padding: '12px 0' }}>
                                                        本附表当期无主办督办事项
                                                    </div>
                                                ) : (
                                                    <div className="sup-official-table-wrap">
                                                        <table className="sup-official-table">
                                                            <thead>
                                                                <tr>
                                                                    <th style={{ width: '8%' }}>序号</th>
                                                                    <th style={{ width: '16%' }}>分类</th>
                                                                    <th style={{ width: '32%' }}>任务内容</th>
                                                                    <th style={{ width: '44%' }}>工作进展</th>
                                                                </tr>
                                                            </thead>
                                                            <tbody>
                                                                {rows.map((row, rIdx) => {
                                                                    const seqDisp = row.seq || rIdx + 1;
                                                                    const catDisp = [row.col1, row.col2].filter(Boolean).join(' / ') || '重点工作';
                                                                    const titleText = String(row.col3 || row['任务内容'] || '').trim();
                                                                    const progVal = String(row.col5 ?? row['工作进展'] ?? '');
                                                                    return (
                                                                        <tr key={`${tIdx}-${rIdx}`}>
                                                                            <td className="sup-official-table__center q-mono">{seqDisp}</td>
                                                                            <td>{catDisp}</td>
                                                                            <td>
                                                                                <div className="sup-official-task-cell">
                                                                                    <span>{titleText}</span>
                                                                                    {row.task_id && onOpenTask ? (
                                                                                        <Button
                                                                                            size="sm"
                                                                                            variant="ghost"
                                                                                            onClick={() => onOpenTask(row.task_id)}
                                                                                            data-testid={`sup-mr-row-task-${row.task_id}`}
                                                                                        >
                                                                                            详情
                                                                                        </Button>
                                                                                    ) : null}
                                                                                </div>
                                                                            </td>
                                                                            <td>
                                                                                <Textarea
                                                                                    rows={2}
                                                                                    disabled={!canEdit}
                                                                                    value={progVal}
                                                                                    onChange={(e) => updateTableCell(tIdx, rIdx, e.target.value)}
                                                                                    placeholder="填写本期工作进展（保存时自动静默回写督办台账）…"
                                                                                    data-testid={`sup-mr-prog-${tIdx}-${rIdx}`}
                                                                                />
                                                                            </td>
                                                                        </tr>
                                                                    );
                                                                })}
                                                            </tbody>
                                                        </table>
                                                    </div>
                                                )}
                                            </div>
                                        );
                                    })}
                                </>
                            )}
                        </div>

                        {!aiCollapsed ? (
                            <>
                                <div
                                    className="sup-mr-splitter"
                                    data-dragging={draggingKind === 'split' ? 'true' : undefined}
                                    title="左右拖动调整文档与 AI 参考栏比例"
                                    onPointerDown={startResizeSplit}
                                    data-testid="sup-mr-splitter"
                                />

                                <aside className="sup-mr-ai-panel" data-testid="sup-mr-ai-panel">
                                    <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
                                        <span style={{ fontWeight: 600 }}>AI 辅助参考栏</span>
                                        <Button
                                            size="sm"
                                            variant="primary"
                                            icon="spark"
                                            busy={aiBusy}
                                            onClick={handleGenerateAiRef}
                                            data-testid="sup-mr-ai-draft-btn"
                                        >
                                            {aiCards.length > 0 ? '刷新 AI 参考' : '生成 AI 参考'}
                                        </Button>
                                    </div>
                                    <div className="q-subtle">
                                        {isLiveCollab
                                            ? '点击「复制参考」可快速粘贴至左侧协同文档；点击任务胶囊可滑出详情核对原文与附件。'
                                            : '点击「填入左侧」可直接填充对应章节；点击任务胶囊可滑出详情核对原文与附件。'}
                                    </div>

                                    {aiCards.length > 0 ? (
                                        <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
                                            {aiCards.map((card, cIdx) => (
                                                <div key={card.target_key || cIdx} className="sup-mr-ai-card" data-testid={`sup-mr-ai-card-${cIdx}`}>
                                                    <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
                                                        <span style={{ fontWeight: 600, fontSize: 'var(--q-fs-body-sm)' }}>
                                                            {card.title || card.target_key}
                                                        </span>
                                                        {canEdit && card.suggested_text ? (
                                                            <Button
                                                                size="sm"
                                                                variant="secondary"
                                                                onClick={() => handleFillSectionFromAi(card.target_key, card.suggested_text)}
                                                                data-testid={`sup-mr-ai-fill-${cIdx}`}
                                                            >
                                                                {isLiveCollab ? '复制参考' : '填入左侧'}
                                                            </Button>
                                                        ) : null}
                                                    </div>
                                                    <div className="q-prose" style={{ fontSize: 'var(--q-fs-body-sm)', whiteSpace: 'pre-wrap' }}>
                                                        {card.suggested_text || <span className="q-subtle">暂无建议内容</span>}
                                                    </div>
                                                    {(card.related_tasks || []).length > 0 ? (
                                                        <div className="sup-mr-task-pills">
                                                            {card.related_tasks.map((rt, rti) => {
                                                                const badge =
                                                                    linkedBadgeByTaskId.get(Number(rt.task_id)) || `#${rti + 1}`;
                                                                return (
                                                                    <button
                                                                        key={`${rt.task_id}-${rti}`}
                                                                        type="button"
                                                                        className="sup-mr-task-pill"
                                                                        onClick={() => onOpenTask?.(rt.task_id)}
                                                                        title={String(rt.title || '')}
                                                                        data-testid={`sup-mr-ai-task-pill-${rt.task_id}`}
                                                                    >
                                                                        <span className="sup-mr-task-pill__seq q-mono">{badge}</span>
                                                                        <span className="sup-mr-task-pill__title">{String(rt.title || '')}</span>
                                                                    </button>
                                                                );
                                                            })}
                                                        </div>
                                                    ) : null}
                                                </div>
                                            ))}
                                        </div>
                                    ) : null}

                                    <div className="sup-mr-ai-card" data-testid="sup-mr-linked-tasks-card">
                                        <div style={{ fontWeight: 600, fontSize: 'var(--q-fs-body-sm)' }}>
                                            {`本期关联督办任务（${linkedTableTasks.length} 项）`}
                                        </div>
                                        {linkedTableTasks.length === 0 ? (
                                            <div className="q-subtle">当前月报暂无关联的主办督办任务。</div>
                                        ) : (
                                            <div className="sup-mr-task-pills">
                                                {linkedTableTasks.map((tk) => (
                                                    <button
                                                        key={tk.key}
                                                        type="button"
                                                        className="sup-mr-task-pill"
                                                        onClick={() => onOpenTask?.(tk.task_id)}
                                                        title={`${tk.tableName} · ${tk.title}`}
                                                        data-testid={`sup-mr-task-pill-${tk.task_id}`}
                                                    >
                                                        <span className="sup-mr-task-pill__seq q-mono">{tk.badge}</span>
                                                        <span className="sup-mr-task-pill__title">{tk.title}</span>
                                                    </button>
                                                ))}
                                            </div>
                                        )}
                                    </div>
                                </aside>
                            </>
                        ) : null}
                    </div>
                </div>
            )}
        </Drawer>
    );
}
