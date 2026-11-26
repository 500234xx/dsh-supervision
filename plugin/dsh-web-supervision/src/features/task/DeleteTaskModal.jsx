import React, { useState } from 'react';
import { Button, Field, Input, Modal, useToast } from '@dsh-web/ui';
import { supApi } from '../../app/api.js';

export function DeleteTaskModal({ open, detail, onClose, onDeleted }) {
    const toast = useToast();
    const [confirmTail, setConfirmTail] = useState('');
    const [busy, setBusy] = useState(false);

    if (!detail) return null;
    const expectedTail = String(detail.code || '').slice(-4);
    const matched = confirmTail.trim().toUpperCase() === expectedTail.toUpperCase();

    const handleDelete = async () => {
        if (!matched) return;
        setBusy(true);
        try {
            await supApi(`/tasks/${detail.id}`, { method: 'DELETE' });
            toast?.(`已删除任务 ${detail.code}`);
            onDeleted();
        } catch (err) {
            toast?.(err.message || '删除失败', 'danger');
        } finally {
            setBusy(false);
        }
    };

    return (
        <Modal
            open={open}
            size="s"
            title="删除督办任务"
            onClose={onClose}
            testId="sup-delete-modal"
            footer={
                <>
                    <Button variant="ghost" onClick={onClose}>取消</Button>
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
                    即将永久删除任务 <span className="q-mono">{detail.code}</span>（{detail.title}），含其关联支线、填报及审批记录，操作不可恢复。
                </div>
                <Field label={`请输入任务编号末 4 位「${expectedTail}」以确认删除`} required>
                    <Input
                        value={confirmTail}
                        onChange={(e) => setConfirmTail(e.target.value)}
                        placeholder={expectedTail}
                        data-testid="sup-delete-input"
                    />
                </Field>
            </div>
        </Modal>
    );
}
