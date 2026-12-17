// 纯月报工作台（显式发起 + 勾选参与部门/中心 + 封期锁只读 + 宽幅可拖拽单一协同编辑）
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
    Button,
    CheckControl,
    EmptyState,
    Field,
    FileDropzone,
    InlineNotice,
    Modal,
    TableSkeleton,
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
    const { me, refreshTick, reload, openTask, companyViewMode } = useSupData();
    const toast = useToast();
    const confirm = useConfirm();

    const [monthPeriod, setMonthPeriod] = useState(() => todayIsoCn().slice(0, 7));
    const [items, setItems] = useState([]);
    const [initiated, setInitiated] = useState(false);
    const [deptCandidates, setDeptCandidates] = useState([]);
    const [periodClosed, setPeriodClosed] = useState(false);
    const [templateFilename, setTemplateFilename] = useState('');
    const [loading, setLoading] = useState(true);
    const [editorId, setEditorId] = useState(null);

    const [initModalOpen, setInitModalOpen] = useState(false);
    const [initModalMode, setInitModalMode] = useState('initiate'); // 'initiate' | 'participants'
    const [selectedDeptIds, setSelectedDeptIds] = useState(() => new Set());
    const [initFile, setInitFile] = useState(null);
    const [initBusy, setInitBusy] = useState(false);
    const [closeBusy, setCloseBusy] = useState(false);

    const listSeq = useRef(0);
    const isInspector = Boolean(me?.inspector);
    const canManagePeriod = isInspector;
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
            const isInit = Boolean(res?.initiated ?? rows.length > 0);
            setItems(rows);
            setInitiated(isInit);
            setDeptCandidates(Array.isArray(res?.dept_candidates) ? res.dept_candidates : []);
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

    const openLaunchModal = (mode = 'initiate') => {
        setInitModalMode(mode);
        setInitFile(null);
        const candidates = deptCandidates || [];
        if (mode === 'participants' && initiated) {
            const cur = candidates.filter((d) => d.participating).map((d) => Number(d.id));
            setSelectedDeptIds(new Set(cur));
        } else {
            const withTasks = candidates.filter((d) => Number(d.resp_count || 0) > 0).map((d) => Number(d.id));
            const defaults = withTasks.length > 0 ? withTasks : candidates.map((d) => Number(d.id));
            setSelectedDeptIds(new Set(defaults));
        }
        setInitModalOpen(true);
    };

    const toggleDeptPick = (did, checked) => {
        setSelectedDeptIds((prev) => {
            const next = new Set(prev);
            if (checked) next.add(Number(did));
            else next.delete(Number(did));
            return next;
        });
    };

    const handleSelectAllDepts = () => {
        setSelectedDeptIds(new Set((deptCandidates || []).map((d) => Number(d.id))));
    };

    const handleSelectTaskDepts = () => {
        const picked = (deptCandidates || [])
            .filter((d) => Number(d.resp_count || 0) > 0 || (initModalMode === 'participants' && d.has_edits))
            .map((d) => Number(d.id));
        setSelectedDeptIds(new Set(picked));
    };

    const handleClearDepts = () => {
        const locked =
            initModalMode === 'participants'
                ? (deptCandidates || []).filter((d) => d.has_edits).map((d) => Number(d.id))
                : [];
        setSelectedDeptIds(new Set(locked));
    };

    const selectedDeptList = useMemo(() => [...selectedDeptIds], [selectedDeptIds]);

    const handleConfirmLaunchOrAdjust = async () => {
        if (selectedDeptList.length === 0) {
            toast?.('请至少勾选一个需要填写本月月报的部门中心', 'danger');
            return;
        }
        setInitBusy(true);
        try {
            if (initModalMode === 'participants' && !initFile) {
                const res = await supApi('/mreport/participants', {
                    method: 'PUT',
                    body: { month: monthPeriod, dept_ids: selectedDeptList },
                });
                const skipped = Array.isArray(res?.skipped_edited_depts) ? res.skipped_edited_depts : [];
                const skipTip = skipped.length > 0 ? `（${skipped.join('、')} 已有填报内容已保留）` : '';
                toast?.(
                    `已更新 ${periodCaption} 参与部门（当前 ${res?.dept_count || selectedDeptList.length} 个部门，新增 ${res?.added_count || 0}、移除 ${res?.removed_count || 0}）${skipTip}`,
                );
            } else {
                let res;
                if (initFile) {
                    const fd = new FormData();
                    fd.append('month', monthPeriod);
                    fd.append('dept_ids', JSON.stringify(selectedDeptList));
                    fd.append('file', initFile);
                    res = await supApi('/mreport/initiate', { method: 'POST', body: fd });
                } else {
                    res = await supApi('/mreport/initiate', {
                        method: 'POST',
                        body: { month: monthPeriod, dept_ids: selectedDeptList },
                    });
                }
                const preserved = Array.isArray(res?.preserved_edited_depts) ? res.preserved_edited_depts : [];
                const extraTip = preserved.length > 0 ? `（${preserved.join('、')} 已有填报内容已保留）` : '';
                toast?.(
                    res?.collab_available
                        ? `已发起 ${periodCaption} 月报收集，共开启 ${res.dept_count || selectedDeptList.length} 个部门在线协同${extraTip}`
                        : `已发起 ${periodCaption} 月报收集（共 ${res.dept_count || selectedDeptList.length} 个部门）${extraTip}`,
                );
            }
            setInitModalOpen(false);
            setInitFile(null);
            await Promise.all([loadList(), reload()]);
        } catch (err) {
            toast?.(err.message || '操作失败', 'danger');
        } finally {
            setInitBusy(false);
        }
    };

    const handleToggleClosePeriod = async () => {
        const nextClosed = !periodClosed;
        if (nextClosed && confirm) {
            const ok = await confirm({
                title: `确认关闭 ${periodCaption} 月报收集？`,
                body: '关闭收集后，全部参与部门月报将锁定为只读归档态，并自动将附表最新进展终次同步回写督办台账。随时可点击「重新开启收集」解除锁定。',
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
        const qs = new URLSearchParams({ period_type: 'monthly', period: monthPeriod, include_empty: '1' });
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
                        {loading
                            ? `${periodCaption} 月报 · 加载中…`
                            : initiated
                              ? `${periodCaption} 月报 · ${items.length} 个参与部门`
                              : `${periodCaption} 月报 · 尚未发起`}
                    </span>
                    {initiated && periodClosed ? (
                        <Tag tone="brand" data-testid="sup-mr-closed-tag">已封期只读</Tag>
                    ) : null}
                    {initiated && templateFilename ? (
                        <Tag icon="fileText">{`母版：${templateFilename}`}</Tag>
                    ) : null}
                </div>

                {canManagePeriod ? (
                    <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                        {!initiated ? (
                            <Button
                                size="sm"
                                variant="primary"
                                icon="send"
                                disabled={loading}
                                onClick={() => openLaunchModal('initiate')}
                                data-testid="sup-mr-initiate-btn"
                            >
                                发起本月月报
                            </Button>
                        ) : (
                            <>
                                {!periodClosed ? (
                                    <Button
                                        size="sm"
                                        variant="secondary"
                                        icon="sliders"
                                        disabled={loading}
                                        onClick={() => openLaunchModal('participants')}
                                        data-testid="sup-mr-adjust-depts-btn"
                                    >
                                        调整参与部门 / 母版
                                    </Button>
                                ) : null}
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
                                    variant="primary"
                                    icon="download"
                                    onClick={handleExportAllWordsZip}
                                    data-testid="sup-mr-export-zip-btn"
                                >
                                    打包导出 Word
                                </Button>
                            </>
                        )}
                    </div>
                ) : null}
            </div>

            {initiated && periodClosed ? (
                <InlineNotice tone="info" title={`${periodCaption} 月报收集已关闭`} testId="sup-mr-closed-banner">
                    当前期次已锁定为只读归档，全部参与部门月报可正常查阅、导出 Word 或另存至个人资料库。
                </InlineNotice>
            ) : null}

            <div className="sup-stagger-item" style={{ '--sup-i': 1 }}>
                {loading && items.length === 0 ? (
                    <TableSkeleton rows={5} />
                ) : !initiated ? (
                    <div className="sup-panel" data-testid="sup-mr-uninitiated-state">
                        <EmptyState
                            icon="fileText"
                            title={`${periodCaption} 月报尚未发起`}
                            desc={
                                canManagePeriod
                                    ? '点击下方按钮勾选本月需要填报的部门中心（可选上传本月公司 Word 母版），发起后对应部门即可在线协同编写并同步台账进展。'
                                    : '督办专责发起本月月报收集后，您的部门月报将自动出现在此处。'
                            }
                            action={
                                canManagePeriod ? (
                                    <Button
                                        size="sm"
                                        variant="primary"
                                        icon="send"
                                        onClick={() => openLaunchModal('initiate')}
                                        data-testid="sup-mr-empty-initiate-btn"
                                    >
                                        {`发起 ${periodCaption} 月报`}
                                    </Button>
                                ) : null
                            }
                        />
                    </div>
                ) : (
                    <MReportList
                        items={items}
                        periodKey={monthPeriod}
                        periodClosed={periodClosed}
                        me={me}
                        loading={loading}
                        companyReadonly={isCompanyReadonly}
                        onOpenEditor={setEditorId}
                    />
                )}
            </div>

            {editorId ? (
                <MReportEditor
                    reportId={editorId}
                    me={me}
                    periodClosed={periodClosed}
                    companyReadonly={isCompanyReadonly}
                    onClose={() => setEditorId(null)}
                    onOpenTask={openTask}
                    onSavedList={refreshAll}
                />
            ) : null}

            <Modal
                open={initModalOpen}
                size="m"
                title={
                    initModalMode === 'participants'
                        ? `调整 ${periodCaption} 参与部门与母版`
                        : `发起 ${periodCaption} 部门月报`
                }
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
                            disabled={selectedDeptList.length === 0}
                            onClick={handleConfirmLaunchOrAdjust}
                            data-testid="sup-mr-initiate-confirm"
                        >
                            {initModalMode === 'participants'
                                ? initFile
                                    ? `更新母版并保存（${selectedDeptList.length} 个部门）`
                                    : `保存参与部门（${selectedDeptList.length} 个）`
                                : `确认发起（${selectedDeptList.length} 个部门）`}
                        </Button>
                    </>
                }
            >
                <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
                    <Field label={`勾选需要填报 ${periodCaption} 月报的部门 / 中心（已选 ${selectedDeptList.length}/${deptCandidates.length}）`} required>
                        <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap', marginBottom: 8 }}>
                            <Button size="sm" variant="ghost" onClick={handleSelectTaskDepts} data-testid="sup-mr-pick-with-tasks">
                                仅选有主办任务部门
                            </Button>
                            <Button size="sm" variant="ghost" onClick={handleSelectAllDepts} data-testid="sup-mr-pick-all">
                                全选全部部门
                            </Button>
                            <Button size="sm" variant="ghost" onClick={handleClearDepts} data-testid="sup-mr-pick-clear">
                                清空选择
                            </Button>
                        </div>
                        <div className="sup-mr-dept-picker" data-testid="sup-mr-dept-picker">
                            {deptCandidates.map((dept) => {
                                const did = Number(dept.id);
                                const checked = selectedDeptIds.has(did);
                                const lockedEdited = initModalMode === 'participants' && Boolean(dept.has_edits);
                                return (
                                    <div key={did} className="sup-mr-dept-pick-item" data-selected={checked ? 'true' : undefined}>
                                        <CheckControl
                                            checked={checked}
                                            disabled={lockedEdited}
                                            onChange={(val) => toggleDeptPick(did, val)}
                                            testId={`sup-mr-dept-check-${did}`}
                                        >
                                            <span>{dept.name}</span>
                                        </CheckControl>
                                        <div className="sup-mr-dept-pick-meta">
                                            <span className="q-subtle q-mono">
                                                {dept.resp_count > 0 ? `主办 ${dept.resp_count} 项` : '无主办任务'}
                                            </span>
                                            {lockedEdited ? <Tag tone="brand">已填写</Tag> : null}
                                        </div>
                                    </div>
                                );
                            })}
                        </div>
                    </Field>

                    <Field
                        label="本月公司标准 Word 母版（.docx，可选）"
                        hint="不上传则沿用当前默认公文月报模板；各所选部门将自动带入附表 1 年度重点工作与附表 2 例会任务。"
                    >
                        <FileDropzone
                            label={initFile ? `已选择母版：${initFile.name}` : '拖拽或点击上传本月 Word 母版（.docx，可选）'}
                            accept=".docx"
                            disabled={initBusy}
                            onFiles={(files) => setInitFile(files?.[0] || null)}
                            testId="sup-mr-initiate-dropzone"
                        />
                    </Field>
                </div>
            </Modal>
        </div>
    );
}
