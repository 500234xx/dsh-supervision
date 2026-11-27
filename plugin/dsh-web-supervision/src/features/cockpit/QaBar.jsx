import React, { useEffect, useRef, useState } from 'react';
import { Button, Icon, IconButton, InlineNotice, Input } from '@dsh-web/ui';
import { supApi } from '../../app/api.js';

const PRESET_QUESTIONS = [
    '哪些部门主办任务存在超期？',
    '各部门配合协同滞后情况如何？',
    '本月即将到期的重点事项有哪些？',
];

export function QaBar({ qaCtx = null, hasOverlayOpen = false, onOpenTask }) {
    const [open, setOpen] = useState(false);
    const [question, setQuestion] = useState('');
    const [busy, setBusy] = useState(false);
    const [turns, setTurns] = useState([]);
    const bodyRef = useRef(null);

    useEffect(() => {
        if (!open) return undefined;
        const onKeyDown = (e) => {
            if (e.key !== 'Escape') return;
            if (hasOverlayOpen) return;
            if (document.querySelector('.q-scrim, .q-modal-wrap, .q-pop')) return;
            setOpen(false);
        };
        window.addEventListener('keydown', onKeyDown);
        return () => window.removeEventListener('keydown', onKeyDown);
    }, [open, hasOverlayOpen]);

    useEffect(() => {
        if (open && bodyRef.current) {
            bodyRef.current.scrollTop = bodyRef.current.scrollHeight;
        }
    }, [turns, open]);

    const ask = async (qText, retryTurnId = null) => {
        const q = String(qText ?? question).trim();
        if (!q || busy) return;
        const turnId = retryTurnId || `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
        if (!retryTurnId) {
            setQuestion('');
            setTurns((prev) => [
                ...prev,
                { id: turnId, q, answer: '', related_tasks: [], truncated: false, err: null, pending: true },
            ]);
        } else {
            setTurns((prev) =>
                prev.map((t) => (t.id === turnId ? { ...t, err: null, pending: true } : t)),
            );
        }
        setBusy(true);
        try {
            const recentHistory = turns
                .filter((t) => !t.pending && !t.err && t.answer && t.id !== retryTurnId)
                .slice(-4)
                .map((t) => ({ q: t.q, answer: t.answer }));
            const payload = {
                question: q,
                history: recentHistory,
                ...(qaCtx
                    ? {
                          view_mode: qaCtx.viewMode,
                          role_mode: qaCtx.roleMode,
                          scope: qaCtx.scope,
                          dept_id: qaCtx.deptId || undefined,
                          filter: qaCtx.filter,
                      }
                    : {}),
            };
            const res = await supApi('/cockpit/qa', {
                method: 'POST',
                body: payload,
            });
            setTurns((prev) =>
                prev.map((t) =>
                    t.id === turnId
                        ? {
                              ...t,
                              answer: res.answer || '',
                              related_tasks: res.related_tasks || [],
                              truncated: Boolean(res.truncated),
                              err: null,
                              pending: false,
                          }
                        : t,
                ),
            );
        } catch (e) {
            const msg = e.message || '督办智能问答服务暂时不可用，请重试';
            setTurns((prev) =>
                prev.map((t) => (t.id === turnId ? { ...t, err: msg, pending: false } : t)),
            );
        } finally {
            setBusy(false);
        }
    };

    if (!open) {
        return (
            <button
                type="button"
                className="sup-qa-fab"
                onClick={() => setOpen(true)}
                data-testid="sup-qa-fab"
            >
                <Icon name="message" size={16} />
                <span>督办问答</span>
            </button>
        );
    }

    return (
        <div className="sup-qa-pop" role="dialog" aria-label="督办智能问答" data-testid="sup-ck-qa">
            <div className="sup-qa-pop__head">
                <span className="sup-panel__title">督办智能问答</span>
                <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                    {turns.length > 0 ? (
                        <Button
                            size="sm"
                            variant="ghost"
                            disabled={busy}
                            onClick={() => setTurns([])}
                        >
                            清空
                        </Button>
                    ) : null}
                    <IconButton
                        icon="minus"
                        size="sm"
                        label="收起督办问答"
                        onClick={() => setOpen(false)}
                    />
                </div>
            </div>

            <div ref={bodyRef} className="sup-qa-pop__body" data-testid="sup-ck-qa-ans">
                <div className="sup-qa-win__presets">
                    {PRESET_QUESTIONS.map((pq) => (
                        <button
                            key={pq}
                            type="button"
                            className="sup-qa-chip"
                            disabled={busy}
                            onClick={() => ask(pq)}
                        >
                            {pq}
                        </button>
                    ))}
                </div>

                {turns.length === 0 ? (
                    <div className="q-subtle" style={{ lineHeight: 1.65, paddingTop: 4 }}>
                        点击上方快捷问题或输入管理问题，系统将结合您的组织权限与当前筛选口径实时穿透督办台账，并附可点击直达的唯一任务编号。
                    </div>
                ) : (
                    turns.map((turn) => (
                        <div key={turn.id} style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                            <div className="sup-qa-turn__q">{turn.q}</div>
                            <div className="sup-qa-turn">
                                {turn.pending ? (
                                    <div className="q-subtle">正在结合实时台账生成分析…</div>
                                ) : turn.err ? (
                                    <InlineNotice
                                        tone="danger"
                                        title="问答请求未成功"
                                        action={
                                            <Button
                                                size="sm"
                                                variant="secondary"
                                                busy={busy}
                                                onClick={() => ask(turn.q, turn.id)}
                                            >
                                                重试
                                            </Button>
                                        }
                                    >
                                        {turn.err}
                                    </InlineNotice>
                                ) : (
                                    <>
                                        <div className="q-prose" style={{ whiteSpace: 'pre-wrap' }}>
                                            {turn.answer}
                                        </div>
                                        {turn.truncated ? (
                                            <div className="q-subtle">
                                                提示：已按关键词优先选取前 120 项关联事项生成分析。
                                            </div>
                                        ) : null}
                                        {(turn.related_tasks || []).length > 0 ? (
                                            <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', alignItems: 'center', paddingTop: 2 }}>
                                                <span className="q-subtle">关联事项：</span>
                                                {turn.related_tasks.map((t) => (
                                                    <Button
                                                        key={t.code}
                                                        size="sm"
                                                        variant="secondary"
                                                        data-testid={`sup-ck-qa-cite-${t.code}`}
                                                        onClick={() => onOpenTask?.(t.id)}
                                                    >
                                                        {t.code} · {(t.title || '').slice(0, 12)}
                                                    </Button>
                                                ))}
                                            </div>
                                        ) : null}
                                    </>
                                )}
                            </div>
                        </div>
                    ))
                )}
            </div>

            <form
                className="sup-qa-pop__form"
                onSubmit={(e) => {
                    e.preventDefault();
                    ask(question);
                }}
            >
                <Input
                    value={question}
                    onChange={(e) => setQuestion(e.target.value)}
                    placeholder="输入问题，如：技术发展部在办任务进展如何？"
                    style={{ flex: 1, minWidth: 0 }}
                    data-testid="sup-ck-qa-input"
                />
                <Button type="submit" variant="primary" icon="send" busy={busy} data-testid="sup-ck-qa-submit">
                    提问
                </Button>
            </form>
        </div>
    );
}
