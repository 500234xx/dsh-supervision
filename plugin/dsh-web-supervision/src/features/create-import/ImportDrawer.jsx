// 纪要智能识文立项与台账导入抽屉：支持 .doc/.docx/.pdf/.ofd（含扫描件 OCR 兜底）、Excel 台账及从个人资料库一键选件导入
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
    Button,
    Combobox,
    Drawer,
    EmptyState,
    Field,
    FileDropzone,
    InlineNotice,
    Input,
    instanceApiUrl,
    Modal,
    Segmented,
    TableSkeleton,
    Textarea,
    useToast,
} from '@dsh-web/ui';
import { useSupData } from '../../app/DataProvider.jsx';
import { supApi } from '../../app/api.js';
import { extractUnresolvedDepts, formatBytes } from '../../lib/helpers.js';
import { SerialLeaderPicker } from '../../shared/SerialLeaderPicker.jsx';
import { CandidateList } from './CandidateList.jsx';

const LIB_IMPORT_EXTS = ['.doc', '.docx', '.pdf', '.ofd', '.txt', '.md', '.xlsx', '.xlsm'];
const LIB_HIDDEN_SEGMENTS = new Set(['.trash', '.Trash', '回收站', '__MACOSX', '.ipynb_checkpoints']);

function isSupportedLibImportFile(name) {
    const low = String(name || '').trim().toLowerCase();
    return Boolean(low) && LIB_IMPORT_EXTS.some((ext) => low.endsWith(ext));
}

function isHiddenLibPath(rawPath, name) {
    if (!name || name.startsWith('.') || name === '回收站') return true;
    return String(rawPath || '')
        .replace(/\\/g, '/')
        .split('/')
        .filter(Boolean)
        .some((seg) => seg.startsWith('.') || LIB_HIDDEN_SEGMENTS.has(seg));
}

function collectLibraryImportFiles(payload) {
    const seen = new Set();
    const out = [];
    const pushItem = (item) => {
        if (!item || typeof item !== 'object') return;
        const rawPath = String(item.path ?? item.relPath ?? item.rel_path ?? item.name ?? '').trim();
        const segs = rawPath.replace(/\\/g, '/').replace(/\/+$/, '').split('/').filter(Boolean);
        const name = String(item.name || segs[segs.length - 1] || '').trim();
        if (!rawPath || isHiddenLibPath(rawPath, name)) return;
        const kind = String(item.type ?? item.kind ?? '').toLowerCase();
        const isDir = Boolean(
            item.is_folder === true ||
                item.isDir === true ||
                item.is_dir === true ||
                item.isDirectory === true ||
                kind === 'dir' ||
                kind === 'directory' ||
                kind === 'folder' ||
                Array.isArray(item.children),
        );
        if (isDir) {
            for (const child of item.children || []) pushItem(child);
            return;
        }
        if (!isSupportedLibImportFile(name) || seen.has(rawPath)) return;
        seen.add(rawPath);
        const parsedUpdatedAt = item.updated_at ? Date.parse(item.updated_at) : 0;
        out.push({
            path: rawPath,
            name,
            size: Number(item.size_bytes ?? item.size ?? item.bytes ?? 0) || 0,
            mtime:
                Number(
                    item.updated_ms ??
                        item.mtime ??
                        (Number.isFinite(parsedUpdatedAt) && parsedUpdatedAt > 0
                            ? parsedUpdatedAt
                            : null) ??
                        item.updatedAt ??
                        0,
                ) || 0,
        });
    };
    if (Array.isArray(payload?.flatFiles) && payload.flatFiles.length > 0) {
        for (const f of payload.flatFiles) pushItem(f);
    } else {
        const roots = Array.isArray(payload)
            ? payload
            : payload?.tree || payload?.items || payload?.entries || payload?.files || [];
        for (const node of Array.isArray(roots) ? roots : [roots]) pushItem(node);
    }
    return out.sort((a, b) => (b.mtime || 0) - (a.mtime || 0) || a.path.localeCompare(b.path, 'zh-CN'));
}

function inferImportMimeType(fileName) {
    const low = String(fileName || '').toLowerCase();
    if (low.endsWith('.docx')) return 'application/vnd.openxmlformats-officedocument.wordprocessingml.document';
    if (low.endsWith('.doc')) return 'application/msword';
    if (low.endsWith('.xlsx')) return 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet';
    if (low.endsWith('.xlsm')) return 'application/vnd.ms-excel.sheet.macroEnabled.12';
    if (low.endsWith('.pdf')) return 'application/pdf';
    if (low.endsWith('.md') || low.endsWith('.txt')) return 'text/plain';
    return 'application/octet-stream';
}

export function ImportDrawer({
    open,
    initialImportId,
    initialCategoryId,
    initialMinutesText = '',
    initialMinutesTitle = '',
    fromScenarioIntent = false,
    onClose,
}) {
    const { cats, depts, defaultIssueLeaders, dictItems, personList, reload } = useSupData();
    const toast = useToast();

    const enabledCats = useMemo(() => (cats || []).filter((c) => c.enabled !== false), [cats]);
    const defaultCatId = initialCategoryId || enabledCats[0]?.id || '';
    const [categoryId, setCategoryId] = useState(String(defaultCatId));
    const [importId, setImportId] = useState(initialImportId || null);
    const [importMeta, setImportMeta] = useState(null);
    const [candidates, setCandidates] = useState([]);
    const [issueLeaders, setIssueLeaders] = useState(() => defaultIssueLeaders || []);
    const [issueCustom, setIssueCustom] = useState(false);
    const [forceExpandIdx, setForceExpandIdx] = useState(null);

    const [inputMode, setInputMode] = useState(() =>
        initialMinutesText || fromScenarioIntent ? 'text' : 'file',
    );
    const [minutesTitle, setMinutesTitle] = useState(initialMinutesTitle || '会议纪要定稿');
    const [minutesText, setMinutesText] = useState(initialMinutesText || '');
    const autoIntentSubmittedRef = useRef(false);

    const [libPickerOpen, setLibPickerOpen] = useState(false);
    const [libLoading, setLibLoading] = useState(false);
    const [libDownloading, setLibDownloading] = useState(false);
    const [libErr, setLibErr] = useState('');
    const [libQuery, setLibQuery] = useState('');
    const [libFiles, setLibFiles] = useState([]);
    const [selectedLibPath, setSelectedLibPath] = useState('');

    useEffect(() => {
        if (initialMinutesText) {
            setInputMode('text');
            setMinutesText(initialMinutesText);
            if (initialMinutesTitle) {
                setMinutesTitle(initialMinutesTitle);
            }
        }
    }, [initialMinutesText, initialMinutesTitle]);

    const deptsById = useMemo(() => {
        const m = {};
        for (const d of depts || []) {
            if (d.enabled !== false) m[d.id] = d;
        }
        return m;
    }, [depts]);

    useEffect(() => {
        if (!issueCustom && Array.isArray(defaultIssueLeaders) && defaultIssueLeaders.length > 0 && issueLeaders.length === 0) {
            setIssueLeaders([...defaultIssueLeaders]);
        }
    }, [defaultIssueLeaders, issueCustom, issueLeaders.length]);

    const hydrateCandidates = useCallback(
        (rawList, batchIls) =>
            (rawList || []).map((c) => {
                const next = { ...c };
                const bLeaders = { ...(next.branch_leaders || {}) };
                for (const did of [...(next.resp_dept_ids || []), ...(next.coop_dept_ids || [])]) {
                    const key = String(did);
                    if (!Object.prototype.hasOwnProperty.call(bLeaders, key)) {
                        const ldr = deptsById[Number(did)]?.roles?.leader;
                        bLeaders[key] = ldr ? [ldr] : [];
                    }
                }
                next.branch_leaders = bLeaders;
                if (!next.code && !next._issue_custom && (!next.issue_leaders || next.issue_leaders.length === 0)) {
                    next.issue_leaders = [...(batchIls || [])];
                }
                return next;
            }),
        [deptsById],
    );

    const [uploading, setUploading] = useState(false);
    const [extractBusy, setExtractBusy] = useState(false);
    const [extractErr, setExtractErr] = useState(null);
    const [draftBusy, setDraftBusy] = useState(false);
    const [discardBusy, setDiscardBusy] = useState(false);
    const [confirmBusy, setConfirmBusy] = useState(false);
    const [confirmErr, setConfirmErr] = useState(null);
    const [dirty, setDirty] = useState(false);

    useEffect(() => {
        if (!categoryId && defaultCatId && !initialImportId) {
            setCategoryId(String(defaultCatId));
        }
    }, [categoryId, defaultCatId, initialImportId]);

    const runAiExtract = useCallback(
        async (targetId) => {
            const idToUse = targetId || importId;
            if (!idToUse) return;
            setExtractBusy(true);
            setExtractErr(null);
            try {
                const res = await supApi(`/imports/${idToUse}/ai-extract`, { method: 'POST', body: {} });
                const nextCands = hydrateCandidates(
                    res.candidates || [],
                    issueLeaders.length > 0 ? issueLeaders : defaultIssueLeaders || [],
                );
                setCandidates(nextCands);
                setForceExpandIdx(null);
                setDirty(true);
                toast?.(`智能识别完成，共提取 ${res.count ?? nextCands.length} 条候选事项`);
            } catch (err) {
                setExtractErr(err.message || '智能识别调用失败，请检查模型服务或点击重新识别');
            } finally {
                setExtractBusy(false);
            }
        },
        [defaultIssueLeaders, hydrateCandidates, importId, issueLeaders, toast],
    );

    useEffect(() => {
        if (!initialImportId) return;
        supApi(`/imports/${initialImportId}`)
            .then((d) => {
                setImportId(d.id);
                setCategoryId(String(d.category_id));
                setImportMeta(d);
                const cands = hydrateCandidates(
                    d.candidates || [],
                    issueLeaders.length > 0 ? issueLeaders : defaultIssueLeaders || [],
                );
                setCandidates(cands);
                if (cands.length === 0 && d.status === 'pending') {
                    runAiExtract(d.id);
                }
            })
            .catch((err) => {
                toast?.(err.message || '加载导入批次失败', 'danger');
            });
    }, [initialImportId, runAiExtract, toast]);

    const handleUpload = async (files) => {
        const file = files?.[0];
        if (!file) return;
        if (!categoryId) {
            toast?.('请先选择目标任务类别', 'danger');
            return;
        }
        setUploading(true);
        setExtractErr(null);
        setConfirmErr(null);
        let needAutoExtractId = null;
        try {
            const fd = new FormData();
            fd.append('category_id', String(categoryId));
            fd.append('file', file);
            const res = await supApi('/imports', { method: 'POST', body: fd });
            setImportId(res.id);
            setImportMeta(res);
            const initCands = hydrateCandidates(
                res.candidates || [],
                issueLeaders.length > 0 ? issueLeaders : defaultIssueLeaders || [],
            );
            setCandidates(initCands);
            if (initCands.length > 0) {
                toast?.(`已识别 ${initCands.length} 条台账记录，请核对后确认发布`);
            } else {
                needAutoExtractId = res.id;
            }
        } catch (err) {
            const msg = err.message || '文件上传解析失败';
            setExtractErr(msg);
            toast?.(msg, 'danger');
        } finally {
            setUploading(false);
        }

        if (needAutoExtractId) {
            await runAiExtract(needAutoExtractId);
        }
    };

    const handleMinutesTextExtract = useCallback(async () => {
        const cleanBody = String(minutesText || '').trim();
        if (!cleanBody) {
            toast?.('请先粘贴或填入会议纪要定稿正文', 'danger');
            return;
        }
        const effCat = categoryId || String(defaultCatId || '');
        if (!effCat) {
            toast?.('请先选择目标任务类别', 'danger');
            return;
        }
        setUploading(true);
        setExtractErr(null);
        setConfirmErr(null);
        let createdId = null;
        try {
            const res = await supApi('/imports', {
                method: 'POST',
                body: {
                    category_id: Number(effCat),
                    text: cleanBody,
                    filename: `${String(minutesTitle || '会议纪要定稿').trim()}.md`,
                },
            });
            createdId = res.id;
            setImportId(res.id);
            setImportMeta(res);
        } catch (err) {
            const msg = err.message || '提交纪要正文失败';
            setExtractErr(msg);
            toast?.(msg, 'danger');
        } finally {
            setUploading(false);
        }

        if (createdId) {
            await runAiExtract(createdId);
        }
    }, [categoryId, defaultCatId, minutesText, minutesTitle, runAiExtract, toast]);

    // 跨场景 create_from_minutes 意图在带齐定稿内容与默认类别时自动发起智能识文（仅触发一次）
    useEffect(() => {
        if (
            fromScenarioIntent &&
            !autoIntentSubmittedRef.current &&
            !importId &&
            String(minutesText || '').trim() &&
            (categoryId || defaultCatId)
        ) {
            autoIntentSubmittedRef.current = true;
            handleMinutesTextExtract();
        }
    }, [fromScenarioIntent, importId, minutesText, categoryId, defaultCatId, handleMinutesTextExtract]);

    const handleSaveDraft = async () => {
        if (!importId) return;
        setDraftBusy(true);
        try {
            await supApi(`/imports/${importId}`, {
                method: 'POST',
                body: { candidates },
            });
            setDirty(false);
            toast?.('已暂存核对草稿');
            await reload();
        } catch (err) {
            toast?.(err.message || '暂存草稿失败', 'danger');
        } finally {
            setDraftBusy(false);
        }
    };

    const handleDiscard = async () => {
        if (!importId) {
            onClose();
            return;
        }
        setDiscardBusy(true);
        try {
            await supApi(`/imports/${importId}/discard`, { method: 'POST', body: {} });
            setDirty(false);
            toast?.('已放弃本批导入');
            await reload();
            onClose();
        } catch (err) {
            toast?.(err.message || '放弃批次失败', 'danger');
        } finally {
            setDiscardBusy(false);
        }
    };

    const handleConfirm = async () => {
        setConfirmErr(null);
        if (!importId || candidates.length === 0) {
            toast?.('候选清单为空，无法发布', 'danger');
            return;
        }
        for (let i = 0; i < candidates.length; i += 1) {
            const c = candidates[i] || {};
            if (!String(c.title || '').trim()) {
                const msg = `事项 #${i + 1} 的任务内容不能为空`;
                setForceExpandIdx(i);
                setConfirmErr(msg);
                toast?.(msg, 'danger');
                return;
            }
            const { badAll } = extractUnresolvedDepts(c);
            if (badAll.length > 0) {
                const msg = `事项 #${i + 1} 仍含未识别的未知单位（${badAll.join('、')}），请先在行内改选合法归口部门或移除未知单位后再确认发布`;
                setForceExpandIdx(i);
                setConfirmErr(msg);
                toast?.(msg, 'danger');
                return;
            }
            const hasResp =
                (c.resp_dept_ids && c.resp_dept_ids.length > 0) ||
                (c.dept_names && c.dept_names.length > 0);
            if (!c.code && !hasResp) {
                const msg = `事项 #${i + 1} 尚未选择主办归口部门，已为您展开该项，请补齐后再确认发布`;
                setForceExpandIdx(i);
                setConfirmErr(msg);
                toast?.(msg, 'danger');
                return;
            }
        }
        setConfirmBusy(true);
        try {
            const res = await supApi(`/imports/${importId}/confirm`, {
                method: 'POST',
                body: {
                    candidates,
                    issue_leaders: issueLeaders,
                    _issue_leaders_explicit: Boolean(issueCustom || issueLeaders.length > 0),
                },
            });
            setDirty(false);
            const cCnt = (res.created || []).length;
            const uCnt = (res.updated || []).length;
            toast?.(`已完成发布：新建 ${cCnt} 项${uCnt > 0 ? `，原地更新 ${uCnt} 项` : ''}`);
            await reload();
            onClose();
        } catch (err) {
            const msg = err.message || '确认入库失败';
            setConfirmErr(msg);
            toast?.(msg, 'danger');
        } finally {
            setConfirmBusy(false);
        }
    };

    const openLibraryPicker = async () => {
        if (!categoryId) {
            toast?.('请先选择目标任务类别', 'danger');
            return;
        }
        setLibPickerOpen(true);
        setLibLoading(true);
        setLibErr('');
        setLibQuery('');
        setSelectedLibPath('');
        try {
            const res = await fetch(instanceApiUrl('api/dsh-web-library/tree'), {
                credentials: 'same-origin',
            });
            if (!res.ok) {
                throw new Error(`读取个人资料库失败（HTTP ${res.status}）`);
            }
            const data = await res.json();
            const items = collectLibraryImportFiles(data);
            setLibFiles(items);
            if (items.length > 0) {
                setSelectedLibPath(items[0].path);
            }
        } catch (err) {
            setLibErr(err?.message || '个人资料库暂不可用，请改用本地上传');
        } finally {
            setLibLoading(false);
        }
    };

    const handleConfirmLibraryPick = async (overrideItem = null) => {
        const target = overrideItem || libFiles.find((f) => f.path === selectedLibPath);
        if (!target) return;
        setLibDownloading(true);
        setLibErr('');
        try {
            const dlUrl = instanceApiUrl(
                `api/dsh-web-library/download?path=${encodeURIComponent(target.path)}`,
            );
            const res = await fetch(dlUrl, { credentials: 'same-origin' });
            if (!res.ok) {
                throw new Error(`下载资料库文件失败（HTTP ${res.status}）`);
            }
            const buf = await res.arrayBuffer();
            const file = new File([buf], target.name, {
                type: inferImportMimeType(target.name),
            });
            setLibPickerOpen(false);
            await handleUpload([file]);
        } catch (err) {
            setLibErr(err?.message || '读取所选资料库文件失败');
        } finally {
            setLibDownloading(false);
        }
    };

    const filteredLibFiles = useMemo(() => {
        const q = String(libQuery || '').trim().toLowerCase();
        if (!q) return libFiles;
        return libFiles.filter(
            (item) =>
                item.name.toLowerCase().includes(q) || item.path.toLowerCase().includes(q),
        );
    }, [libFiles, libQuery]);

    const activeCat = enabledCats.find((c) => String(c.id) === String(categoryId)) || {};
    const showIssueLeader = activeCat.config?.fields?.issue_leader !== false;
    const showLeadLeader = activeCat.config?.fields?.lead_leader !== false;
    const previewText = importMeta?.text || importMeta?.normalized?.text || minutesText || '';
    const effectiveDictItems = importMeta?.dict_items || dictItems || [];

    const anyFooterBusy = draftBusy || discardBusy || confirmBusy || extractBusy || uploading;

    return (
        <Drawer
            open={open}
            size="l"
            title={fromScenarioIntent || inputMode === 'text' ? '纪要智能识文立项' : '导入会议纪要或督办台账'}
            dirty={dirty}
            onClose={onClose}
            testId="sup-import-drawer"
            footer={
                importId ? (
                    <>
                        <Button
                            variant="danger"
                            busy={discardBusy}
                            disabled={anyFooterBusy && !discardBusy}
                            onClick={handleDiscard}
                        >
                            放弃本批
                        </Button>
                        <div style={{ flex: 1 }} />
                        <Button
                            variant="secondary"
                            busy={draftBusy}
                            disabled={anyFooterBusy && !draftBusy}
                            onClick={handleSaveDraft}
                        >
                            暂存核对
                        </Button>
                        <Button
                            variant="primary"
                            disabled={candidates.length === 0 || (anyFooterBusy && !confirmBusy)}
                            busy={confirmBusy}
                            onClick={handleConfirm}
                            data-testid="sup-import-confirm"
                        >
                            {`确认发布（${candidates.length} 条）`}
                        </Button>
                    </>
                ) : inputMode === 'text' ? (
                    <>
                        <Button variant="ghost" onClick={onClose}>关闭</Button>
                        <Button
                            variant="primary"
                            busy={uploading || extractBusy}
                            disabled={!String(minutesText || '').trim()}
                            onClick={handleMinutesTextExtract}
                            data-testid="sup-import-minutes-submit"
                        >
                            智能提取督办事项
                        </Button>
                    </>
                ) : (
                    <Button variant="ghost" onClick={onClose}>关闭</Button>
                )
            }
        >
            <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
                {fromScenarioIntent ? (
                    <InlineNotice tone="brand" title="已载入会议纪要定稿正文" testId="sup-import-intent-banner">
                        已自动填入会议纪要定稿原文并进入纪要智能识文立项，请核对提取结果并确认主办归口部门后发布。
                    </InlineNotice>
                ) : null}

                <div className="sup-kv-grid">
                    <Field label="导入目标任务类别" required>
                        <Combobox
                            disabled={Boolean(importId)}
                            value={categoryId}
                            onChange={setCategoryId}
                            options={enabledCats.map((c) => ({ value: String(c.id), label: c.name }))}
                            testId="sup-import-cat"
                        />
                    </Field>
                    {showIssueLeader ? (
                        <Field label="批次默认任务下达领导（默认主要负责人，可修改）">
                            <SerialLeaderPicker
                                users={personList}
                                value={issueLeaders}
                                onChange={(v) => {
                                    setIssueCustom(true);
                                    setIssueLeaders(v);
                                    setCandidates((prev) =>
                                        prev.map((c) =>
                                            c._issue_custom ? c : { ...c, issue_leaders: [...v] },
                                        ),
                                    );
                                    setDirty(true);
                                }}
                                placeholder="选择任务下达领导"
                                testId="sup-import-issue-leaders"
                            />
                        </Field>
                    ) : null}
                </div>

                {!importId ? (
                    <>
                        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12, flexWrap: 'wrap' }}>
                            <Segmented
                                items={[
                                    { value: 'file', label: '上传公文 / 台账文件' },
                                    { value: 'text', label: '纪要原文识文立项' },
                                ]}
                                value={inputMode}
                                onChange={setInputMode}
                                testId="sup-import-mode-switch"
                            />
                            <span className="q-subtle">
                                支持电子公文 .doc / .docx / .pdf / .ofd、扫描件 PDF 视觉 OCR 兜底与 Excel 台账
                            </span>
                        </div>

                        {inputMode === 'file' ? (
                            <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
                                <FileDropzone
                                    label={
                                        uploading
                                            ? '正在上传并解析文档（含扫描件/OFD 识别）…'
                                            : '上传会议纪要（.doc / .docx / .pdf / .ofd）或督办台账（.xlsx）'
                                    }
                                    hint="电子公文与扫描件自动调用平台开放文档/视觉 OCR 服务去噪提取原文；Excel 台账自动识别表头"
                                    accept=".doc,.docx,.pdf,.ofd,.txt,.md,.xlsx,.xlsm"
                                    disabled={uploading || extractBusy}
                                    onFiles={handleUpload}
                                    testId="sup-import-dropzone"
                                />
                                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12, flexWrap: 'wrap' }}>
                                    <span className="q-subtle">
                                        也可直接从个人资料库选取已保存的会议纪要（.docx / .md / .pdf）或 Excel 台账
                                    </span>
                                    <Button
                                        size="sm"
                                        variant="secondary"
                                        icon="fileText"
                                        disabled={uploading || extractBusy}
                                        onClick={openLibraryPicker}
                                        data-testid="sup-import-from-library-btn"
                                    >
                                        从个人资料库选择
                                    </Button>
                                </div>
                            </div>
                        ) : (
                            <div className="sup-section-card" data-testid="sup-import-minutes-panel">
                                <Field label="纪要来源标题">
                                    <Input
                                        value={minutesTitle}
                                        onChange={(e) => setMinutesTitle(e.target.value)}
                                        placeholder="如：公司第 12 周周例会纪要定稿"
                                        data-testid="sup-import-minutes-title"
                                    />
                                </Field>
                                <Field
                                    label="会议纪要定稿全文"
                                    required
                                    hint="直接粘贴会议纪要定稿全文，系统将一字不落拆分候选督办事项"
                                >
                                    <Textarea
                                        mode="read"
                                        value={minutesText}
                                        onChange={(e) => setMinutesText(e.target.value)}
                                        placeholder="粘贴会议纪要全文（如：会议强调，一是…二是…）"
                                        data-testid="sup-import-minutes-text"
                                    />
                                </Field>
                            </div>
                        )}
                    </>
                ) : null}

                {extractBusy ? (
                    <div className="sup-branch-card" data-testid="sup-import-extracting">
                        <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                            <span className="q-spin" aria-hidden="true" />
                            <div>
                                <div style={{ fontWeight: 600 }}>正在智能识别督办事项…</div>
                                <div className="q-subtle">系统已剥离非文本噪音，正在对照一二三级标准分类词库与业务归口部门原原本本提取事项，请稍候</div>
                            </div>
                        </div>
                        <TableSkeleton rows={3} />
                    </div>
                ) : null}

                {extractErr ? (
                    <InlineNotice
                        tone="danger"
                        title="智能识别或文档解析未能完成"
                        action={
                            importId ? (
                                <Button
                                    size="sm"
                                    variant="secondary"
                                    busy={extractBusy}
                                    onClick={() => runAiExtract(importId)}
                                    data-testid="sup-import-ai-extract"
                                >
                                    重新识别
                                </Button>
                            ) : null
                        }
                    >
                        {extractErr}
                    </InlineNotice>
                ) : null}

                {importId && !extractBusy && candidates.length === 0 ? (
                    <div className="sup-branch-card">
                        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12 }}>
                            <div>
                                <div style={{ fontWeight: 600 }}>原文内容预览</div>
                                <div className="q-subtle">尚未识别出候选工作事项，可核查原文或点击右侧重新识别</div>
                            </div>
                            <Button
                                variant="primary"
                                busy={extractBusy}
                                onClick={() => runAiExtract(importId)}
                                data-testid="sup-import-ai-extract"
                            >
                                重新识别
                            </Button>
                        </div>
                        {previewText ? (
                            <div
                                className="q-prose"
                                style={{
                                    maxHeight: 200,
                                    overflowY: 'auto',
                                    padding: '10px 12px',
                                    background: 'var(--q-bg)',
                                    borderRadius: 'var(--q-r-md)',
                                }}
                                data-testid="sup-import-preview-text"
                            >
                                {previewText}
                            </div>
                        ) : null}
                    </div>
                ) : null}

                {candidates.length > 0 ? (
                    <>
                        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
                            <span className="q-section-title">{`候选事项核对清单 · ${candidates.length} 条`}</span>
                            <Button
                                size="sm"
                                variant="ghost"
                                busy={extractBusy}
                                onClick={() => runAiExtract(importId)}
                            >
                                重新识别
                            </Button>
                        </div>
                        {confirmErr ? (
                            <InlineNotice tone="danger" title="尚未满足发布条件" testId="sup-import-confirm-error">
                                {confirmErr}
                            </InlineNotice>
                        ) : null}
                        <CandidateList
                            candidates={candidates}
                            depts={depts}
                            dictItems={effectiveDictItems}
                            personList={personList}
                            showLeadLeader={showLeadLeader}
                            showIssueLeader={showIssueLeader}
                            forceExpandIdx={forceExpandIdx}
                            onChange={(next) => {
                                setCandidates(next);
                                setConfirmErr(null);
                                setDirty(true);
                            }}
                        />
                    </>
                ) : null}
            </div>

            <Modal
                open={libPickerOpen}
                size="m"
                title="从个人资料库选择纪要或台账"
                onClose={() => {
                    if (!libDownloading) setLibPickerOpen(false);
                }}
                testId="sup-import-library-modal"
                footer={
                    <>
                        <Button
                            variant="ghost"
                            disabled={libDownloading}
                            onClick={() => setLibPickerOpen(false)}
                        >
                            取消
                        </Button>
                        <Button
                            variant="primary"
                            busy={libDownloading}
                            disabled={libLoading || !selectedLibPath}
                            onClick={() => handleConfirmLibraryPick()}
                            data-testid="sup-import-library-confirm"
                        >
                            导入所选文件
                        </Button>
                    </>
                }
            >
                <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
                    <Input
                        value={libQuery}
                        onChange={(e) => setLibQuery(e.target.value)}
                        placeholder="搜索资料库文件名或目录（支持 .docx / .pdf / .ofd / .md / .xlsx）"
                        data-testid="sup-import-library-search"
                    />
                    {libErr ? (
                        <InlineNotice tone="danger" title="读取资料库异常">
                            {libErr}
                        </InlineNotice>
                    ) : null}
                    {libLoading ? (
                        <TableSkeleton rows={4} />
                    ) : filteredLibFiles.length === 0 ? (
                        <EmptyState
                            icon="folder"
                            title={libFiles.length === 0 ? '个人资料库暂无可导入的纪要或台账文件' : '没有匹配的文件'}
                            desc="支持选取 .doc / .docx / .pdf / .ofd / .txt / .md / .xlsx / .xlsm 文件"
                        />
                    ) : (
                        <div
                            style={{
                                maxHeight: 340,
                                overflowY: 'auto',
                                display: 'flex',
                                flexDirection: 'column',
                                gap: 4,
                                padding: 6,
                                border: '1px solid var(--q-line)',
                                borderRadius: 'var(--q-r-md)',
                                background: 'var(--q-bg)',
                            }}
                            data-testid="sup-import-library-list"
                        >
                            {filteredLibFiles.map((item) => {
                                const active = item.path === selectedLibPath;
                                return (
                                    <button
                                        key={item.path}
                                        type="button"
                                        onClick={() => setSelectedLibPath(item.path)}
                                        onDoubleClick={() => handleConfirmLibraryPick(item)}
                                        style={{
                                            display: 'flex',
                                            alignItems: 'center',
                                            justifyContent: 'space-between',
                                            gap: 12,
                                            width: '100%',
                                            padding: '8px 10px',
                                            textAlign: 'left',
                                            borderRadius: 'var(--q-r-sm)',
                                            border: active
                                                ? '1px solid var(--q-brand)'
                                                : '1px solid transparent',
                                            background: active ? 'var(--q-brand-subtle)' : 'transparent',
                                            color: 'var(--q-text-1)',
                                            font: 'inherit',
                                            cursor: 'pointer',
                                        }}
                                        data-testid="sup-import-library-row"
                                    >
                                        <span
                                            style={{
                                                flex: 1,
                                                minWidth: 0,
                                                overflow: 'hidden',
                                                textOverflow: 'ellipsis',
                                                whiteSpace: 'nowrap',
                                                fontWeight: active ? 600 : 400,
                                            }}
                                            title={item.path}
                                        >
                                            {item.path}
                                        </span>
                                        <span
                                            className="q-subtle q-mono"
                                            style={{
                                                flex: 'none',
                                                whiteSpace: 'nowrap',
                                                fontVariantNumeric: 'tabular-nums',
                                            }}
                                        >
                                            {item.size > 0 ? formatBytes(item.size) : '0 B'}
                                        </span>
                                    </button>
                                );
                            })}
                        </div>
                    )}
                </div>
            </Modal>
        </Drawer>
    );
}
