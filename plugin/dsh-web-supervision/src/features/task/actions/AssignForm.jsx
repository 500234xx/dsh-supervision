// 首次派单指派表单（v2.5.18：单动线极简指派具体执行人与多选部门负责人，负责人代办统一走部门工作台）
import React, { useMemo, useState } from 'react';
import { Button, Combobox, Field, Modal, PersonPicker, Textarea, useToast } from '@dsh-web/ui';
import { supApi } from '../../../app/api.js';
import { SerialLeaderPicker } from '../../../shared/SerialLeaderPicker.jsx';

export function AssignForm({
    taskId,
    action,
    depts = [],
    catFields,
    personList,
    onDone,
    onCloseAfterAction,
}) {
    const toast = useToast();
    const [executor, setExecutor] = useState(action.prefill_executor || '');
    const [deptHeads, setDeptHeads] = useState(() => {
        if (Array.isArray(action.prefill_dept_heads) && action.prefill_dept_heads.length > 0) {
            return action.prefill_dept_heads.filter(Boolean);
        }
        return action.prefill_dept_head ? [action.prefill_dept_head] : [];
    });
    const [busy, setBusy] = useState(false);

    // 错派退回督办专责弹窗
    const [returnOpen, setReturnOpen] = useState(false);
    const [returnReason, setReturnReason] = useState('');
    const [returnBusy, setReturnBusy] = useState(false);

    // 跨部门直接转发弹窗
    const [transferOpen, setTransferOpen] = useState(false);
    const [targetDeptId, setTargetDeptId] = useState('');
    const [transferNote, setTransferNote] = useState('');
    const [transferBusy, setTransferBusy] = useState(false);

    const showDeptHead = catFields?.dept_head !== false;

    const otherDeptOptions = useMemo(
        () =>
            (depts || [])
                .filter((d) => d.enabled !== false && Number(d.id) !== Number(action.dept_id))
                .map((d) => ({ value: String(d.id), label: d.name })),
        [depts, action.dept_id],
    );

    const handleSubmit = async (e) => {
        e.preventDefault();
        if (!executor) {
            toast?.('请选择本支线具体执行人', 'danger');
            return;
        }
        if (showDeptHead && deptHeads.length === 0) {
            toast?.('请至少选择一位部门负责人', 'danger');
            return;
        }
        setBusy(true);
        try {
            await supApi(`/tasks/${taskId}/branches/${action.dept_id}/assign`, {
                method: 'POST',
                body: {
                    executor,
                    dept_head: showDeptHead ? (deptHeads[0] || null) : null,
                    dept_heads: showDeptHead ? deptHeads : [],
                },
            });
            toast?.('已指派具体执行人，待执行人合并提交完成标准与首次进展');
            await onDone();
        } catch (err) {
            toast?.(err.message || '指派失败', 'danger');
        } finally {
            setBusy(false);
        }
    };

    const handleReturnInspector = async () => {
        if (!returnReason.trim()) {
            toast?.('请填写退回督办专责的原因说明', 'danger');
            return;
        }
        setReturnBusy(true);
        try {
            await supApi(`/tasks/${taskId}/branches/${action.dept_id}/return-inspector`, {
                method: 'POST',
                body: { reason: returnReason.trim() },
            });
            setReturnOpen(false);
            setReturnReason('');
            toast?.('已退回督办专责核实重派');
            if (onCloseAfterAction) await onCloseAfterAction();
            else await onDone();
        } catch (err) {
            toast?.(err.message || '退回督办专责失败', 'danger');
        } finally {
            setReturnBusy(false);
        }
    };

    const handleTransferDept = async () => {
        if (!targetDeptId) {
            toast?.('请选择要转发的目标部门', 'danger');
            return;
        }
        setTransferBusy(true);
        try {
            const res = await supApi(`/tasks/${taskId}/branches/${action.dept_id}/transfer-dept`, {
                method: 'POST',
                body: {
                    target_dept_id: Number(targetDeptId),
                    comment: transferNote.trim(),
                },
            });
            setTransferOpen(false);
            setTargetDeptId('');
            setTransferNote('');
            toast?.(`已转发至「${res.target_dept_name || '目标部门'}」并同步通知督办专责`);
            if (onCloseAfterAction) await onCloseAfterAction();
            else await onDone();
        } catch (err) {
            toast?.(err.message || '转发其他部门失败', 'danger');
        } finally {
            setTransferBusy(false);
        }
    };

    return (
        <>
            <form onSubmit={handleSubmit} style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
                <div className="sup-kv-grid">
                    <Field label="具体执行人" required>
                        <PersonPicker
                            users={personList}
                            preferDeptName={action.dept_name}
                            value={executor}
                            onChange={setExecutor}
                            allowClear={false}
                            placeholder="选择具体执行人"
                            testId="sup-assign-executor"
                        />
                    </Field>
                    {showDeptHead ? (
                        <Field label="部门负责人（支持多选 · 或签防卡单）" required>
                            <SerialLeaderPicker
                                users={personList}
                                preferDeptName={action.dept_name}
                                value={deptHeads}
                                onChange={setDeptHeads}
                                placeholder="可多选多位部门负责人，任一通过即流转"
                                testId="sup-assign-depthead"
                            />
                        </Field>
                    ) : null}
                </div>

                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8, flexWrap: 'wrap' }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                        <Button
                            size="sm"
                            variant="secondary"
                            disabled={busy}
                            onClick={() => setReturnOpen(true)}
                            data-testid="sup-assign-return-btn"
                        >
                            退回督办专责
                        </Button>
                        {otherDeptOptions.length > 0 ? (
                            <Button
                                size="sm"
                                variant="secondary"
                                disabled={busy}
                                onClick={() => setTransferOpen(true)}
                                data-testid="sup-assign-transfer-btn"
                            >
                                转发其他部门
                            </Button>
                        ) : null}
                    </div>
                    <Button type="submit" variant="primary" busy={busy} data-testid="sup-assign-submit">
                        确认指派
                    </Button>
                </div>
            </form>

            <Modal
                open={returnOpen}
                size="s"
                title="退回督办专责重派"
                onClose={() => {
                    if (!returnBusy) {
                        setReturnOpen(false);
                        setReturnReason('');
                    }
                }}
                testId="sup-return-inspector-modal"
                footer={
                    <>
                        <Button
                            variant="ghost"
                            disabled={returnBusy}
                            onClick={() => {
                                setReturnOpen(false);
                                setReturnReason('');
                            }}
                        >
                            取消
                        </Button>
                        <Button
                            variant="danger"
                            busy={returnBusy}
                            onClick={handleReturnInspector}
                            data-testid="sup-return-inspector-confirm"
                        >
                            确认退回专责
                        </Button>
                    </>
                }
            >
                <Field
                    label="退回原因说明"
                    required
                    hint="提交后该事项将移出本部门待办，并推送至督办专责核实重派"
                >
                    <Textarea
                        rows={3}
                        value={returnReason}
                        onChange={(e) => setReturnReason(e.target.value)}
                        placeholder="请说明非本部门职责的原因或建议归口方向…"
                        data-testid="sup-return-inspector-reason"
                    />
                </Field>
            </Modal>

            <Modal
                open={transferOpen}
                size="s"
                title="转发至其他部门"
                onClose={() => {
                    if (!transferBusy) {
                        setTransferOpen(false);
                        setTargetDeptId('');
                        setTransferNote('');
                    }
                }}
                testId="sup-transfer-dept-modal"
                footer={
                    <>
                        <Button
                            variant="ghost"
                            disabled={transferBusy}
                            onClick={() => {
                                setTransferOpen(false);
                                setTargetDeptId('');
                                setTransferNote('');
                            }}
                        >
                            取消
                        </Button>
                        <Button
                            variant="primary"
                            busy={transferBusy}
                            onClick={handleTransferDept}
                            data-testid="sup-transfer-dept-confirm"
                        >
                            确认转发
                        </Button>
                    </>
                }
            >
                <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
                    <Field
                        label="目标承办部门"
                        required
                        hint="确认转发后，该支线将直达目标部门负责人待办，并同步留痕通知督办专责"
                    >
                        <Combobox
                            searchable
                            value={targetDeptId}
                            onChange={setTargetDeptId}
                            options={otherDeptOptions}
                            placeholder="选择归口目标部门"
                            testId="sup-transfer-target-dept"
                        />
                    </Field>
                    <Field label="转派说明（可选）">
                        <Textarea
                            rows={2}
                            value={transferNote}
                            onChange={(e) => setTransferNote(e.target.value)}
                            placeholder="可补充职责归口说明…"
                            data-testid="sup-transfer-dept-note"
                        />
                    </Field>
                </div>
            </Modal>
        </>
    );
}
