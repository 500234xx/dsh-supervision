import React, { useState } from 'react';
import { Button, Field, Modal, StatusDot, Textarea, fmtTime, useToast } from '@dsh-web/ui';
import { supApi } from '../../../app/api.js';
import { uName } from '../../../lib/helpers.js';

export function DirectivesSection({ detail, createOpen, onCloseCreate, onReload }) {
    const toast = useToast();
    const [note, setNote] = useState('');
    const [busy, setBusy] = useState(false);
    const directives = detail.directives || [];

    const handleSubmit = async () => {
        if (!note.trim()) {
            toast?.('请输入最新工作要求内容', 'danger');
            return;
        }
        setBusy(true);
        try {
            await supApi(`/tasks/${detail.id}/directives`, {
                method: 'POST',
                body: { text: note.trim() },
            });
            setNote('');
            onCloseCreate();
            toast?.('最新要求已同步推送至督办专责及承办执行人');
            await onReload();
        } catch (err) {
            toast?.(err.message || '下达要求失败', 'danger');
        } finally {
            setBusy(false);
        }
    };

    return (
        <>
            {directives.length > 0 ? (
                <section style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
                    <div className="q-section-head">
                        <span className="q-section-title">领导最新要求 · {directives.length} 条</span>
                    </div>
                    {directives.map((d) => (
                        <div key={d.id} className="sup-branch-card">
                            <div className="q-prose">{d.text || d.note}</div>
                            <div className="q-cell-meta" style={{ flexWrap: 'wrap' }}>
                                <span>{uName(d.author)} 下达于 {fmtTime(d.created_at)}</span>
                                {(d.targets || []).map((t) => (
                                    <React.Fragment key={t.username}>
                                        <span>·</span>
                                        <StatusDot
                                            tone={t.acked_at ? 'done' : 'warn'}
                                            label={`${uName(t.username)}${t.acked_at ? '已阅' : '待阅'}`}
                                        />
                                    </React.Fragment>
                                ))}
                            </div>
                        </div>
                    ))}
                </section>
            ) : null}

            <Modal
                open={createOpen}
                size="m"
                title="下达最新工作要求"
                onClose={onCloseCreate}
                testId="sup-directive-modal"
                footer={
                    <>
                        <Button variant="ghost" onClick={onCloseCreate}>取消</Button>
                        <Button variant="primary" busy={busy} onClick={handleSubmit} data-testid="sup-directive-submit">
                            确认下达
                        </Button>
                    </>
                }
            >
                <Field
                    label="最新要求内容"
                    required
                    hint="提交后将同时推送至督办专责与各主办、配合部门执行人待办清单"
                >
                    <Textarea
                        rows={4}
                        value={note}
                        onChange={(e) => setNote(e.target.value)}
                        placeholder="请输入针对当前任务的补充指示或节点要求…"
                        data-testid="sup-directive-input"
                    />
                </Field>
            </Modal>
        </>
    );
}
