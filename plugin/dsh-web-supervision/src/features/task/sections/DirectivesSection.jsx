import React, { useState } from 'react';
import { Button, Field, Modal, StatusDot, Tag, Textarea, fmtTime, useToast } from '@dsh-web/ui';
import { supApi } from '../../../app/api.js';
import { uName, uSerialNames } from '../../../lib/helpers.js';

export function DirectivesSection({
    detail,
    createOpen,
    onCloseCreate,
    onReload,
}) {
    const toast = useToast();
    const [note, setNote] = useState('');
    const [busy, setBusy] = useState(false);

    const directives = detail.directives || [];
    const leaderReports = detail.leader_reports || [];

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
            toast?.('最新要求已按责任链同步推送至牵头领导、部门负责人、具体执行人与督办专责');
            await onReload();
        } catch (err) {
            toast?.(err.message || '下达要求失败', 'danger');
        } finally {
            setBusy(false);
        }
    };

    return (
        <>
            {leaderReports.length > 0 ? (
                <section className="sup-section-card" data-testid="sup-leader-reports-section">
                    <div className="q-section-head">
                        <span className="q-section-title">{`牵头领导阶段汇报 · ${leaderReports.length} 条`}</span>
                    </div>
                    {leaderReports.map((lr, idx) => (
                        <div
                            key={lr.id}
                            className="sup-branch-card sup-stagger-item"
                            style={{ '--sup-i': idx }}
                        >
                            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
                                <div className="q-cell-meta">
                                    <Tag>牵头专报</Tag>
                                    <strong>{lr.author_name || uName(lr.author)}</strong>
                                    <span>{`呈报 ${uSerialNames(lr.target_leaders)}`}</span>
                                    <span>· {fmtTime(lr.created_at)}</span>
                                </div>
                                <StatusDot
                                    tone={lr.status === 'reviewed' ? 'done' : 'warn'}
                                    label={lr.status === 'reviewed' ? '已审阅批复' : '待审阅'}
                                />
                            </div>
                            <div className="q-prose">{lr.summary}</div>
                            {lr.status === 'reviewed' && lr.reply_comment ? (
                                <div
                                    className="q-subtle"
                                    style={{
                                        background: 'var(--q-bg)',
                                        padding: '6px 10px',
                                        borderRadius: 'var(--q-r-sm)',
                                    }}
                                >
                                    {`任务下达领导批复（${lr.replied_by_name || uName(lr.replied_by)}）：${lr.reply_comment}`}
                                </div>
                            ) : null}
                        </div>
                    ))}
                </section>
            ) : null}

            {directives.length > 0 ? (
                <section className="sup-section-card">
                    <div className="q-section-head">
                        <span className="q-section-title">领导最新要求 · {directives.length} 条</span>
                    </div>
                    {directives.map((d, idx) => (
                        <div
                            key={d.id}
                            className="sup-branch-card sup-stagger-item"
                            style={{ '--sup-i': idx }}
                        >
                            <div className="q-prose">{d.text || d.note}</div>
                            <div className="q-cell-meta" style={{ flexWrap: 'wrap' }}>
                                <span className="sup-meta-seg">{uName(d.author)} 下达于 {fmtTime(d.created_at)}</span>
                                {(d.targets || []).map((t) => (
                                    <span key={t.username} className="sup-meta-seg">
                                        <StatusDot
                                            tone={t.acked_at ? 'done' : 'warn'}
                                            label={`${uName(t.username)}${t.acked_at ? '已阅' : '待阅'}`}
                                        />
                                    </span>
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
                onClose={() => {
                    if (!busy) {
                        setNote('');
                        onCloseCreate?.();
                    }
                }}
                testId="sup-directive-modal"
                footer={
                    <>
                        <Button
                            variant="ghost"
                            disabled={busy}
                            onClick={() => {
                                setNote('');
                                onCloseCreate?.();
                            }}
                        >
                            取消
                        </Button>
                        <Button variant="primary" busy={busy} onClick={handleSubmit} data-testid="sup-directive-submit">
                            确认下达
                        </Button>
                    </>
                }
            >
                <Field
                    label="最新要求内容"
                    required
                    hint="提交后将按责任链同步推送至牵头领导、部门负责人、具体执行人与督办专责待办清单"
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
