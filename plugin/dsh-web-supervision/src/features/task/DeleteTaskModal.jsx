// 删除任务二次确认弹窗：优先展示易读编号 DB-YYYY-NNN，同时接受输入 display_code 或底层 code 校验通过
import React, { useState } from 'react';
import { Button, Field, Input, Modal, useToast } from '@dsh-web/ui';
import { supApi } from '../../app/api.js';
import { displayCode } from '../../lib/helpers.js';

export function DeleteTaskModal({ open, detail, onClose, onDeleted }) {
    const toast = useToast();
    const [confirmInput, setConfirmInput] = useState('');
    const [busy, setBusy] = useState(false);

    if (!detail) return null;
    const shownCode = displayCode(detail);
    const rawCode = String(detail.code || '').trim();
    const typed = confirmInput.trim().toUpperCase();
    const matched = Boolean(
        typed &&
            ((shownCode && typed === shownCode.toUpperCase()) ||
                (rawCode && typed === rawCode.toUpperCase())),
    );

    const handleDelete = async () => {
        if (!matched) return;
        setBusy(true);
        try {
            await supApi(`/tasks/${detail.id}`, { method: 'DELETE' });
            toast?.(`已删除任务 ${shownCode}`);
            onDeleted();
        } catch (err) {
            toast?.(err.message || '删除失败', 'danger');
        } finally {
            setBusy(false);
        }
    };

    const handleCloseSafe = () => {
        if (busy) return;
        setConfirmInput('');
        onClose?.();
    };

    return (
        <Modal
            open={open}
            size="s"
            title="删除督办任务"
            onClose={handleCloseSafe}
            testId="sup-delete-modal"
            footer={
                <>
                    <Button variant="ghost" disabled={busy} onClick={handleCloseSafe}>取消</Button>
                    <Button
                        variant="danger-solid"
                        disabled={!matched}
                        busy={busy}
                        onClick={handleDelete}
                        data-testid="sup-delete-confirm"
                    >
                        确认永久删除
                    </Button>
                </>
            }
        >
            <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
                <div>
                    即将永久删除任务 <span className="q-mono">{shownCode}</span>（{detail.title}），含其关联支线、填报及审批记录，操作不可恢复。
                </div>
                <Field label={`请输入任务编号「${shownCode}」以确认删除`} required>
                    <Input
                        value={confirmInput}
                        onChange={(e) => setConfirmInput(e.target.value)}
                        placeholder={shownCode}
                        data-testid="sup-delete-input"
                    />
                </Field>
            </div>
        </Modal>
    );
}
