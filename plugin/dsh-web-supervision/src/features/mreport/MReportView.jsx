// 纯月报工作台（v2.5.0：取消周报、取消审批/催办/签发/总表，仅保留月度模板发起、收集开关、打包导出与部门协同编写）
import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
    Button,
    FileDropzone,
    InlineNotice,
    Modal,
    Tag,
    useConfirm,
    useToast,
} from '@dsh-web/ui';
import { useSupData } from '../../app/DataProvider.jsx';
import { buildSupDownloadUrl, supApi } from '../../app/api.js';
import { todayIsoCn } from '../../lib/status.js';
import { MonthPickerCn } from '../../shared/ChineseDateInputs.jsx';
import { MReportEditor } from './MReportEditor.jsx';
import { MReportList } from './MReportList.jsx';

function formatMonthCaption(ym) {
    const m = /^(\d{4})-(\d{2})$/.exec(String(ym || '').trim());
    if (m) return `${Number(m[1])}年${Number(m[2])}月`;
    return String(ym || '');
}

export function MReportView() {
    const { me, refreshTick, reload, openTask, jumpMReportId, setJumpMReportId, companyViewMode } = useSupData();
    const toast = useToast();
    const confirm = useConfirm();

    const [monthPeriod, setMonthPeriod] = useState(() => todayIsoCn().slice(0, 7));
    const [items, setItems] = useState([]);
    const [periodClosed, setPeriodClosed] = useState(false);
    const [templateFilename, setTemplateFilename] = useState('');
    const [loading, setLoading] = useState(true);
    const [editorId, setEditorId] = useState(null);

    const [initModalOpen, setInitModalOpen] = useState(false);
    const [initFile, setInitFile] = useState(null);
    const [initBusy, setInitBusy] = useState(false);
    const [closeBusy, setCloseBusy] = useState(false);

    const listSeq = useRef(0);
    const isInspector = Boolean(me?.inspector);
    const canManagePeriod = Boolean(isInspector || me?.sup_admin || me?.platform_admin);
    const isCompanyReadonly = Boolean(
        companyViewMode === 'company' && me?.company_readonly_view && !canManagePeriod,
    );
    const periodCaption = formatMonthCaption(monthPeriod);

    const loadList = useCallback(async () => {
        const seq = ++listSeq.current;
        setLoading(true);
        try {
            const params = new URLSearchParams({
                period_type: 'monthly',
                period: monthPeriod,
            });
            if (companyViewMode === 'company') params.set('scope', 'company');
            const res = await supApi(`/mreports?${params.toString()}`);
            if (seq !== listSeq.current) return;
            const rows = Array.isArray(res?.items) ? res.items : [];
            setItems(rows);
            setPeriodClosed(Boolean(res?.closed ?? res?.issue?.closed));
            setTemplateFilename(String(res?.template_filename ?? res?.issue?.template_filename ?? ''));
        } catch (err) {
            if (seq !== listSeq.current) return;
            toast?.(err.message || '加载月报列表失败', 'danger');
        } finally {
            if (seq === listSeq.current) setLoading(false);
        }
    }, [monthPeriod, companyViewMode, toast]);

    useEffect(() => {
        loadList();
    }, [loadList, refreshTick]);

    useEffect(() => {
        if (jumpMReportId) {
            setEditorId(jumpMReportId);
            setJumpMReportId(null);
        }
    }, [jumpMReportId, setJumpMReportId]);

    const handleInitiatePeriod = async () => {
        setInitBusy(true);
        try {
            let res;
            if (initFile) {
                const fd = new FormData();
                fd.append('month', monthPeriod);
                fd.append('file', initFile);
                res = await supApi('/mreport/initiate', { method: 'POST', body: fd });
            } else {
                res = await supApi('/mreport/initiate', {
                    method: 'POST',
                    body: { month: monthPeriod },
                });
            }
            setInitModalOpen(false);
            setInitFile(null);
            toast?.(
                res?.collab_available
                    ? `已发起 ${periodCaption} 月报收集并初始化 ${res.dept_count || 0} 个部门协同文档`
                    : `已发起 ${periodCaption} 月报收集（共 ${res.dept_count || 0} 个部门，当前使用单人版式与双表直编模式）`,
            );
            await Promise.all([loadList(), reload()]);
        } catch (err) {
            toast?.(err.message || '发起本月月报失败', 'danger');
        } finally {
            setInitBusy(false);
        }
    };

    const handleToggleClosePeriod = async () => {
        const nextClosed = !periodClosed;
        if (nextClosed && confirm) {
            const ok = await confirm({
                title: `确认关闭 ${periodCaption} 月报收集？`,
                body: '关闭收集后，全部门月报将锁定为只读归档态，并自动将附表最新进展终次同步回写督办台账。随时可点击「重新开启收集」解除锁定。',
                confirmText: '确认关闭收集',
                cancelText: '取消',
            });
            if (!ok) return;
        }
        setCloseBusy(true);
        try {
            const res = await supApi('/mreport/close-period', {
                method: 'POST',
                body: { month: monthPeriod, closed: nextClosed },
            });
            toast?.(
                nextClosed
                    ? `已关闭 ${periodCaption} 月报收集并终次同步 ${res?.synced_count ?? 0} 条台账进展`
                    : `已重新开启 ${periodCaption} 月报编辑收集`,
            );
            await Promise.all([loadList(), reload()]);
        } catch (err) {
            toast?.(err.message || '切换收集状态失败', 'danger');
        } finally {
            setCloseBusy(false);
        }
    };

    const handleExportAllWordsZip = () => {
        const qs = new URLSearchParams({ period_type: 'monthly', period: monthPeriod });
        window.open(
            buildSupDownloadUrl(`/mreport/export-all-words?${qs.toString()}`),
            '_blank',
            'noopener',
        );
    };

    const refreshAll = useCallback(async () => {
        await Promise.all([loadList(), reload()]);
    }, [loadList, reload]);

    return (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }} data-testid="sup-view-body-mreport">
            <div className="sup-subhead sup-stagger-item" style={{ '--sup-i': 0 }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
                    <MonthPickerCn
                        value={monthPeriod}
                        onChange={(next) => {
                            setLoading(true);
                            setMonthPeriod(next);
                        }}
                        testId="sup-mr-month"
                    />
                    <span className="q-subtle" data-testid="sup-mr-period-caption">
                        {`${periodCaption} 部门月报`}
                    </span>
                    {periodClosed ? (
                        <Tag tone="brand" data-testid="sup-mr-closed-tag">本期已封期归档（只读）</Tag>
                    ) : null}
                    {templateFilename ? (
                        <Tag icon="fileText">{`母版：${templateFilename}`}</Tag>
                    ) : null}
                </div>

                {canManagePeriod ? (
                    <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                        <Button
                            size="sm"
                            variant="primary"
                            icon="upload"
                            onClick={() => {
                                setInitFile(null);
                                setInitModalOpen(true);
                            }}
                            data-testid="sup-mr-initiate-btn"
                        >
                            导入本月模板发起
                        </Button>
                        <Button
                            size="sm"
                            variant="secondary"
                            busy={closeBusy}
                            onClick={handleToggleClosePeriod}
                            data-testid="sup-mr-close-period-btn"
                        >
                            {periodClosed ? '重新开启收集' : '关闭本期收集'}
                        </Button>
                        <Button
                            size="sm"
                            variant="secondary"
                            icon="download"
                            onClick={handleExportAllWordsZip}
                            data-testid="sup-mr-export-zip-btn"
                        >
                            打包导出全部门 Word
                        </Button>
                    </div>
                ) : null}
            </div>

            {periodClosed ? (
                <InlineNotice tone="info" title={`${periodCaption} 月报收集已关闭`} testId="sup-mr-closed-banner">
                    当前期次已锁定为只读归档，全部门月报可正常查阅、导出 Word 或另存至个人资料库。
                </InlineNotice>
            ) : null}

            <div className="sup-stagger-item" style={{ '--sup-i': 1 }}>
                <MReportList
                    items={items}
                    periodKey={monthPeriod}
                    periodClosed={periodClosed}
                    me={me}
                    loading={loading}
                    isInspector={canManagePeriod}
                    companyReadonly={isCompanyReadonly}
                    onOpenEditor={setEditorId}
                />
            </div>

            {editorId ? (
                <MReportEditor
                    reportId={editorId}
                    me={me}
                    periodClosed={periodClosed}
                    onClose={() => setEditorId(null)}
                    onOpenTask={openTask}
                    onSavedList={refreshAll}
                />
            ) : null}

            <Modal
                open={initModalOpen}
                size="m"
                title={`发起 ${periodCaption} 部门月报`}
                onClose={() => !initBusy && setInitModalOpen(false)}
                testId="sup-mr-initiate-modal"
                footer={
                    <>
                        <Button variant="ghost" disabled={initBusy} onClick={() => setInitModalOpen(false)}>
                            取消
                        </Button>
                        <Button
                            variant="primary"
                            busy={initBusy}
                            onClick={handleInitiatePeriod}
                            data-testid="sup-mr-initiate-confirm"
                        >
                            {initFile ? '上传母版并发起' : '使用默认模板发起'}
                        </Button>
                    </>
                }
            >
                <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
                    <div className="q-subtle">
                        可选上传公司当月标准 Word 母版（.docx）；系统将为各承办部门幂等生成月报草稿（自动带入附表 1 年度重点工作与附表 2 本月督办任务）并按需初始化协同编辑文档。
                    </div>
                    <FileDropzone
                        label={initFile ? `已选择母版：${initFile.name}` : '拖拽或点击选择本月 Word 母版（.docx，可选）'}
                        accept=".docx"
                        disabled={initBusy}
                        onFiles={(files) => setInitFile(files?.[0] || null)}
                        testId="sup-mr-initiate-dropzone"
                    />
                </div>
            </Modal>
        </div>
    );
}
