import React, { useEffect, useMemo, useState } from 'react';
import {
    Button,
    Combobox,
    Drawer,
    Field,
    FileDropzone,
    InlineNotice,
    PersonPicker,
    useToast,
} from '@dsh-web/ui';
import { useSupData } from '../../app/DataProvider.jsx';
import { supApi } from '../../app/api.js';
import { CandidateList } from './CandidateList.jsx';

export function ImportDrawer({ open, initialImportId, initialCategoryId, onClose }) {
    const { cats, depts, dictItems, personList, reload } = useSupData();
    const toast = useToast();

    const enabledCats = useMemo(() => (cats || []).filter((c) => c.enabled !== false), [cats]);
    const defaultCatId = initialCategoryId || enabledCats[0]?.id || '';
    const [categoryId, setCategoryId] = useState(String(defaultCatId));
    const [importId, setImportId] = useState(initialImportId || null);
    const [importMeta, setImportMeta] = useState(null);
    const [candidates, setCandidates] = useState([]);
    const [issueLeaders, setIssueLeaders] = useState([]);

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

    useEffect(() => {
        if (!initialImportId) return;
        supApi(`/imports/${initialImportId}`)
            .then((d) => {
                setImportId(d.id);
                setCategoryId(String(d.category_id));
                setImportMeta(d);
                setCandidates(d.candidates || []);
            })
            .catch((err) => {
                toast?.(err.message || '加载导入批次失败', 'danger');
            });
    }, [initialImportId]);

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
        try {
            const fd = new FormData();
            fd.append('category_id', String(categoryId));
            fd.append('file', file);
            const res = await supApi('/imports', { method: 'POST', body: fd });
            setImportId(res.id);
            setImportMeta(res);
            setCandidates(res.candidates || []);
            if ((res.candidates || []).length > 0) {
                toast?.(`已识别 ${res.candidates.length} 条台账记录，请核对后确认入库`);
            } else {
                toast?.('文档已上传，请点击「智能抽取事项」解析候选清单');
            }
        } catch (err) {
            toast?.(err.message || '文件上传失败', 'danger');
        } finally {
            setUploading(false);
        }
    };

    const handleAiExtract = async () => {
        if (!importId) return;
        setExtractBusy(true);
        setExtractErr(null);
        try {
            const res = await supApi(`/imports/${importId}/ai-extract`, { method: 'POST', body: {} });
            setCandidates(res.candidates || []);
            setDirty(true);
            toast?.(`智能抽取完成，共识别 ${res.count} 条候选事项`);
        } catch (err) {
            setExtractErr(err.message || '智能抽取调用失败，请检查模型服务或点击重试');
        } finally {
            setExtractBusy(false);
        }
    };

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
            toast?.('已放弃该导入批次');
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
                setConfirmErr(msg);
                toast?.(msg, 'danger');
                return;
            }
            const badResp = (c.unresolved_resp_depts || []).filter(Boolean);
            const badCoop = (c.unresolved_coop_depts || []).filter(Boolean);
            const badAll = [...badResp, ...badCoop.filter((u) => !badResp.includes(u))];
            if (badAll.length > 0) {
                const msg = `事项 #${i + 1} 仍含未识别的未知单位（${badAll.join('、')}），请先在行内改选合法部门或移除未知单位后再确认发布`;
                setConfirmErr(msg);
                toast?.(msg, 'danger');
                return;
            }
            const hasResp =
                (c.resp_dept_ids && c.resp_dept_ids.length > 0) ||
                (c.dept_names && c.dept_names.length > 0);
            if (!c.code && !hasResp) {
                const msg = `事项 #${i + 1} 尚未选择主办部门，请核对补齐后再确认发布`;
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

    const activeCat = enabledCats.find((c) => String(c.id) === String(categoryId)) || {};
    const showIssueLeader = activeCat.config?.fields?.issue_leader !== false;
    const previewText = importMeta?.text || importMeta?.normalized?.text || '';
    const effectiveDictItems = importMeta?.dict_items || dictItems || [];

    const anyFooterBusy = draftBusy || discardBusy || confirmBusy || extractBusy;

    return (
        <Drawer
            open={open}
            size="l"
            title="导入会议纪要或督办台账"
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
                            确认发布（{candidates.length} 条）
                        </Button>
                    </>
                ) : (
                    <Button variant="ghost" onClick={onClose}>关闭</Button>
                )
            }
        >
            <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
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
                        <Field label="批次默认任务下达领导（可选）">
                            <PersonPicker
                                multiple
                                users={personList}
                                value={issueLeaders}
                                onChange={setIssueLeaders}
                                placeholder="可选统一指定任务下达领导"
                            />
                        </Field>
                    ) : null}
                </div>

                {!importId ? (
                    <FileDropzone
                        label="上传会议纪要（.docx / .pdf）或督办台账（.xlsx）"
                        hint="标准台账含任务编号列可按原单号无损更新；纪要文档支持智能拆解工作事项"
                        accept=".docx,.pdf,.xlsx,.xlsm"
                        disabled={uploading}
                        onFiles={handleUpload}
                        testId="sup-import-dropzone"
                    />
                ) : null}

                {extractErr ? (
                    <InlineNotice
                        tone="danger"
                        title="智能抽取未能完成"
                        action={
                            <Button size="sm" variant="secondary" busy={extractBusy} onClick={handleAiExtract}>
                                重试
                            </Button>
                        }
                    >
                        {extractErr}
                    </InlineNotice>
                ) : null}

                {importId && candidates.length === 0 ? (
                    <div className="sup-branch-card">
                        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12 }}>
                            <div>
                                <div style={{ fontWeight: 600 }}>已解析原文件内容</div>
                                <div className="q-subtle">点击右侧按钮调用大模型按标准分类词库与部门名录拆解事项</div>
                            </div>
                            <Button
                                variant="primary"
                                busy={extractBusy}
                                onClick={handleAiExtract}
                                data-testid="sup-import-ai-extract"
                            >
                                智能抽取事项
                            </Button>
                        </div>
                        {previewText ? (
                            <div
                                className="q-prose"
                                style={{
                                    maxHeight: 220,
                                    overflowY: 'auto',
                                    padding: '10px 12px',
                                    background: 'var(--q-bg)',
                                    borderRadius: 'var(--q-r-md)',
                                }}
                            >
                                {previewText}
                            </div>
                        ) : null}
                    </div>
                ) : null}

                {candidates.length > 0 ? (
                    <>
                        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
                            <span className="q-section-title">候选事项核对清单 · {candidates.length} 条</span>
                            <Button
                                size="sm"
                                variant="ghost"
                                busy={extractBusy}
                                onClick={handleAiExtract}
                            >
                                重新智能抽取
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
                            onChange={(next) => {
                                setCandidates(next);
                                setConfirmErr(null);
                                setDirty(true);
                            }}
                        />
                    </>
                ) : null}
            </div>
        </Drawer>
    );
}
