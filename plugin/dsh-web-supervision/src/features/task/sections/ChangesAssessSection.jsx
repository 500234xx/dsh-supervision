import React, { useEffect, useState } from 'react';
import {
    Button,
    Combobox,
    Field,
    FileDropzone,
    InlineNotice,
    Modal,
    Segmented,
    StatusDot,
    Tag,
    Textarea,
    fmtTime,
    useToast,
} from '@dsh-web/ui';
import { buildSupDownloadUrl, supApi } from '../../../app/api.js';
import { FREQ_LABELS, FREQ_OPTIONS } from '../../../lib/status.js';
import { readFilesAsAttachments, uName } from '../../../lib/helpers.js';
import { DatePickerCn } from '../../../shared/ChineseDateInputs.jsx';

export function ChangesAssessSection({
    detail,
    myEditableLines = [],
    changeModalOpen,
    onCloseChangeModal,
    assessModalOpen = false,
    onCloseAssessModal,
    onPreviewAttachment,
    onReload,
}) {
    const toast = useToast();
    const changes = detail.changes || [];
    const assessments = detail.assessments || [];

    const [chDeptId, setChDeptId] = useState(
        myEditableLines[0]?.dept_id ? String(myEditableLines[0].dept_id) : '',
    );

    useEffect(() => {
        if (myEditableLines.length === 0) {
            if (chDeptId !== '') setChDeptId('');
            return;
        }
        const valid = myEditableLines.some((l) => String(l.dept_id) === String(chDeptId));
        if (!valid) {
            setChDeptId(String(myEditableLines[0].dept_id));
        }
    }, [myEditableLines, chDeptId]);

    const [newCriteria, setNewCriteria] = useState('');
    const [newDeadline, setNewDeadline] = useState('');
    const [newFreq, setNewFreq] = useState('');
    const [chReason, setChReason] = useState('');
    const [chFiles, setChFiles] = useState([]);
    const [chBusy, setChBusy] = useState(false);

    const [asType, setAsType] = useState('正向激励');
    const [asNote, setAsNote] = useState('');
    const [asFiles, setAsFiles] = useState([]);
    const [asBusy, setAsBusy] = useState(false);

    const allowStandard = detail.category_config?.fields?.standard !== false;
    const selectedBranch =
        myEditableLines.find((l) => String(l.dept_id) === String(chDeptId)) || myEditableLines[0] || null;
    const pendingChangeForBranch = selectedBranch
        ? changes.find((c) => c.status === 'flow' && Number(c.dept_id) === Number(selectedBranch.dept_id))
        : changes.find((c) => c.status === 'flow');

    const submitChange = async () => {
        if (pendingChangeForBranch) {
            toast?.('当前支线已有签批中的变更申请，请待审批完成后再提交', 'danger');
            return;
        }
        const effCriteria = allowStandard ? newCriteria.trim() : '';
        if (!effCriteria && !newDeadline && !newFreq) {
            toast?.(
                allowStandard
                    ? '请至少填写一项变更内容（完成标准 / 完成时限 / 反馈频率）'
                    : '请至少填写一项变更内容（完成时限 / 反馈频率）',
                'danger',
            );
            return;
        }
        if (!chReason.trim()) {
            toast?.('请填写变更理由', 'danger');
            return;
        }
        setChBusy(true);
        try {
            await supApi(`/tasks/${detail.id}/changes`, {
                method: 'POST',
                body: {
                    dept_id: chDeptId ? Number(chDeptId) : undefined,
                    new_criteria: effCriteria,
                    new_deadline: newDeadline,
                    new_freq: newFreq,
                    reason: chReason.trim(),
                    attachments: chFiles,
                },
            });
            setNewCriteria('');
            setNewDeadline('');
            setNewFreq('');
            setChReason('');
            setChFiles([]);
            onCloseChangeModal();
            toast?.('变更申请已提交逐级审批');
            await onReload();
        } catch (err) {
            toast?.(err.message || '发起变更失败', 'danger');
        } finally {
            setChBusy(false);
        }
    };

    const submitAssess = async () => {
        if (!asNote.trim()) {
            toast?.('请填写考核说明', 'danger');
            return;
        }
        if (asFiles.length === 0) {
            toast?.('发起任务考核必须上传考核佐证文件', 'danger');
            return;
        }
        setAsBusy(true);
        try {
            await supApi(`/tasks/${detail.id}/assess`, {
                method: 'POST',
                body: {
                    note: `【${asType}】${asNote.trim()}`,
                    attachments: asFiles,
                },
            });
            setAsType('正向激励');
            setAsNote('');
            setAsFiles([]);
            onCloseAssessModal?.();
            toast?.('专项考核已发起并推送领导审批');
            await onReload();
        } catch (err) {
            toast?.(err.message || '发起任务考核失败', 'danger');
        } finally {
            setAsBusy(false);
        }
    };

    return (
        <>
            {changes.length > 0 ? (
                <section className="sup-section-card">
                    <div className="q-section-head">
                        <span className="q-section-title">{`变更记录 · ${changes.length} 次`}</span>
                    </div>
                    {changes.map((c, idx) => (
                        <div
                            key={c.id}
                            className="sup-branch-card sup-stagger-item"
                            style={{ '--sup-i': idx }}
                        >
                            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
                                <div className="q-cell-meta">
                                    <span className="sup-meta-seg">{c.dept_name || '承办支线'}</span>
                                    <span className="sup-meta-seg">{uName(c.submitted_by)} 申请于 {fmtTime(c.submitted_at)}</span>
                                </div>
                                <StatusDot
                                    tone={c.status === 'approved' ? 'done' : c.status === 'rejected' ? 'danger' : 'warn'}
                                    label={c.status === 'approved' ? '已批准' : c.status === 'rejected' ? '已退回' : '签批中'}
                                />
                            </div>
                            <div className="q-prose">变更理由：{c.reason}</div>
                            <div className="q-cell-meta" style={{ flexWrap: 'wrap' }}>
                                {c.new_deadline ? <span className="sup-meta-seg q-mono">新时限：{c.new_deadline}</span> : null}
                                {c.new_freq ? <span className="sup-meta-seg">新频率：{FREQ_LABELS[c.new_freq] || c.new_freq}</span> : null}
                                {c.new_criteria ? <span className="sup-meta-seg">新标准：{c.new_criteria}</span> : null}
                            </div>
                            {(c.attachments || []).length > 0 ? (
                                <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginTop: 4 }}>
                                    {c.attachments.map((att) => (
                                        <Button
                                            key={att.id}
                                            size="sm"
                                            variant="secondary"
                                            icon="paperclip"
                                            onClick={() => onPreviewAttachment(att)}
                                        >
                                            {att.file_name}
                                        </Button>
                                    ))}
                                </div>
                            ) : null}
                        </div>
                    ))}
                </section>
            ) : null}

            {assessments.length > 0 ? (
                <section className="sup-section-card">
                    <div className="q-section-head">
                        <span className="q-section-title">{`考核记录 · ${assessments.length} 次`}</span>
                    </div>
                    {assessments.map((a, idx) => (
                        <div
                            key={a.id}
                            className="sup-branch-card sup-stagger-item"
                            style={{ '--sup-i': idx }}
                        >
                            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
                                <div className="q-cell-meta">
                                    <span>{uName(a.created_by)} 发起于 {fmtTime(a.created_at)}</span>
                                </div>
                                <StatusDot
                                    tone={a.status === 'archived' ? 'done' : a.status === 'rejected' ? 'danger' : 'warn'}
                                    label={a.status === 'archived' ? '已归档' : a.status === 'rejected' ? '已退回' : '签批中'}
                                />
                            </div>
                            <div className="q-prose">{a.note}</div>
                            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                                {(a.attachments || []).length > 0 ? (
                                    a.attachments.map((att) => (
                                        <Button
                                            key={att.id}
                                            size="sm"
                                            variant="secondary"
                                            icon="paperclip"
                                            onClick={() => onPreviewAttachment(att)}
                                        >
                                            {att.file_name}
                                        </Button>
                                    ))
                                ) : a.file_name ? (
                                    <Button
                                        size="sm"
                                        variant="secondary"
                                        icon="download"
                                        onClick={() => window.open(buildSupDownloadUrl(`/assessments/${a.id}/file?download=1`), '_blank', 'noopener')}
                                    >
                                        {a.file_name}
                                    </Button>
                                ) : null}
                            </div>
                        </div>
                    ))}
                </section>
            ) : null}

            <Modal
                open={changeModalOpen}
                size="m"
                title="申请任务变更"
                onClose={() => {
                    if (!chBusy) {
                        setNewCriteria('');
                        setNewDeadline('');
                        setNewFreq('');
                        setChReason('');
                        setChFiles([]);
                        onCloseChangeModal?.();
                    }
                }}
                testId="sup-change-modal"
                footer={
                    <>
                        <Button
                            variant="ghost"
                            disabled={chBusy}
                            onClick={() => {
                                setNewCriteria('');
                                setNewDeadline('');
                                setNewFreq('');
                                setChReason('');
                                setChFiles([]);
                                onCloseChangeModal?.();
                            }}
                        >
                            取消
                        </Button>
                        <Button variant="primary" busy={chBusy} onClick={submitChange} data-testid="sup-change-submit">
                            提交变更申请
                        </Button>
                    </>
                }
            >
                <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
                    {pendingChangeForBranch ? (
                        <InlineNotice tone="warn" title="当前支线已有签批中的变更申请">
                            请等待上一笔变更申请签批完成后再发起新的变更。
                        </InlineNotice>
                    ) : null}
                    {myEditableLines.length > 1 ? (
                        <Field label="选择变更支线">
                            <Combobox
                                value={chDeptId}
                                onChange={setChDeptId}
                                options={myEditableLines.map((l) => ({
                                    value: String(l.dept_id),
                                    label: `${l.dept_name}（${l.kind === 'resp' ? '主办' : '配合'}）`,
                                }))}
                            />
                        </Field>
                    ) : null}
                    {selectedBranch ? (
                        <div className="q-subtle">
                            {`当前支线基准：时限 ${selectedBranch.deadline || detail.deadline || '—'} · 频率 ${FREQ_LABELS[selectedBranch.freq] || '按周'}`}
                        </div>
                    ) : null}
                    <div className="sup-kv-grid">
                        <Field label="调整完成时限（可选）">
                            <DatePickerCn value={newDeadline} onChange={setNewDeadline} />
                        </Field>
                        <Field label="调整反馈频率（可选）">
                            <Combobox
                                allowClear
                                value={newFreq}
                                onChange={setNewFreq}
                                options={FREQ_OPTIONS}
                                placeholder="保持不变"
                            />
                        </Field>
                    </div>
                    {allowStandard ? (
                        <Field label="调整完成标准（可选）">
                            <Textarea
                                rows={2}
                                value={newCriteria}
                                onChange={(e) => setNewCriteria(e.target.value)}
                                placeholder="如需调整量化完成标准请在此填写…"
                            />
                        </Field>
                    ) : null}
                    <Field label="变更理由" required>
                        <Textarea
                            rows={3}
                            value={chReason}
                            onChange={(e) => setChReason(e.target.value)}
                            placeholder="请说明客观原因及变更依据…"
                        />
                    </Field>
                    <FileDropzone
                        label="上传变更依据附件（可选）"
                        multiple
                        onFiles={async (fs) => {
                            try {
                                const items = await readFilesAsAttachments(fs);
                                setChFiles((prev) => [...prev, ...items]);
                            } catch (err) {
                                toast?.(err.message || '读取附件失败', 'danger');
                            }
                        }}
                    />
                    {chFiles.length > 0 ? (
                        <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                            {chFiles.map((f, idx) => (
                                <Tag
                                    key={idx}
                                    icon="paperclip"
                                    onRemove={() => setChFiles((p) => p.filter((_, i) => i !== idx))}
                                >
                                    {f.file_name}
                                </Tag>
                            ))}
                        </div>
                    ) : null}
                </div>
            </Modal>

            <Modal
                open={Boolean(assessModalOpen)}
                size="m"
                title="发起专项考核"
                onClose={() => {
                    if (!asBusy) {
                        setAsType('正向激励');
                        setAsNote('');
                        setAsFiles([]);
                        onCloseAssessModal?.();
                    }
                }}
                testId="sup-assess-modal"
                footer={
                    <>
                        <Button
                            variant="ghost"
                            disabled={asBusy}
                            onClick={() => {
                                setAsType('正向激励');
                                setAsNote('');
                                setAsFiles([]);
                                onCloseAssessModal?.();
                            }}
                        >
                            取消
                        </Button>
                        <Button
                            variant="primary"
                            busy={asBusy}
                            onClick={submitAssess}
                            data-testid="sup-assess-submit"
                        >
                            提交考核审批
                        </Button>
                    </>
                }
            >
                <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
                    <InlineNotice tone="info" title="专项考核审批流转">
                        不限是否超期均可发起；提交后自动呈「牵头领导（若有）→ 任务下达领导（若有）」同人合并审批并归档留痕。
                    </InlineNotice>
                    <Field label="考核类型" required>
                        <div style={{ display: 'inline-flex', alignSelf: 'flex-start' }}>
                            <Segmented
                                items={[
                                    { value: '正向激励', label: '正向激励' },
                                    { value: '负向考核', label: '负向考核' },
                                ]}
                                value={asType}
                                onChange={setAsType}
                                testId="sup-assess-type"
                            />
                        </div>
                    </Field>
                    <Field label="考核说明" required>
                        <Textarea
                            rows={3}
                            value={asNote}
                            onChange={(e) => setAsNote(e.target.value)}
                            placeholder="请写明考核事由、涉及部门表现与拟激励/扣分依据…"
                            data-testid="sup-assess-note"
                        />
                    </Field>
                    <Field label="考核佐证文件" required>
                        <FileDropzone
                            label="拖拽或点击上传考核佐证文件（必填）"
                            multiple
                            disabled={asBusy}
                            onFiles={async (fs) => {
                                try {
                                    const items = await readFilesAsAttachments(fs);
                                    setAsFiles((prev) => [...prev, ...items]);
                                } catch (err) {
                                    toast?.(err.message || '读取附件失败', 'danger');
                                }
                            }}
                            testId="sup-assess-files"
                        />
                    </Field>
                    {asFiles.length > 0 ? (
                        <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                            {asFiles.map((f, idx) => (
                                <Tag
                                    key={idx}
                                    icon="paperclip"
                                    onRemove={() => setAsFiles((p) => p.filter((_, i) => i !== idx))}
                                >
                                    {f.file_name}
                                </Tag>
                            ))}
                        </div>
                    ) : null}
                </div>
            </Modal>
        </>
    );
}
