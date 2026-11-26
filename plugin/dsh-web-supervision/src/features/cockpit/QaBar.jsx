import React, { useState } from 'react';
import { Button, Input, InlineNotice, Tag } from '@dsh-web/ui';
import { supApi } from '../../app/api.js';

const PRESET_QUESTIONS = [
    '当前超期与配合滞后风险集中在哪些部门？',
    '本月即将到期的重点事项有哪些？',
    '通信中心与技发部承办进展如何？',
];

export function QaBar({ viewMode, roleMode, scope, deptId, filter, onOpenTask }) {
    const [question, setQuestion] = useState('');
    const [busy, setBusy] = useState(false);
    const [err, setErr] = useState(null);
    const [result, setResult] = useState(null);

    const ask = async (qText) => {
        const q = String(qText ?? question).trim();
        if (!q) return;
        setQuestion(q);
        setBusy(true);
        setErr(null);
        try {
            const res = await supApi('/cockpit/qa', {
                method: 'POST',
                body: {
                    question: q,
                    view_mode: viewMode,
                    role_mode: roleMode,
                    scope,
                    dept_id: deptId || undefined,
                    filter,
                },
            });
            setResult(res);
        } catch (e) {
            setErr(e.message || '督办智能问答服务暂时不可用，请重试');
        } finally {
            setBusy(false);
        }
    };

    return (
        <div className="sup-qa-bar" data-testid="sup-ck-qa">
            <form
                onSubmit={(e) => {
                    e.preventDefault();
                    ask(question);
                }}
                style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}
            >
                <span style={{ fontWeight: 600, fontSize: 'var(--q-fs-body-sm)', whiteSpace: 'nowrap' }}>
                    问督办
                </span>
                <Input
                    value={question}
                    onChange={(e) => setQuestion(e.target.value)}
                    placeholder="基于当前筛选口径提问（如：哪些事项存在配合滞后？）…"
                    style={{ flex: 1, minWidth: 220 }}
                    data-testid="sup-ck-qa-input"
                />
                <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                    {PRESET_QUESTIONS.map((pq) => (
                        <Button
                            key={pq}
                            size="sm"
                            variant="ghost"
                            disabled={busy}
                            onClick={() => ask(pq)}
                        >
                            {pq}
                        </Button>
                    ))}
                </div>
                <Button type="submit" variant="primary" icon="send" busy={busy} data-testid="sup-ck-qa-submit">
                    提问
                </Button>
            </form>

            {err ? (
                <InlineNotice
                    tone="danger"
                    title="问答请求未成功"
                    action={<Button size="sm" variant="secondary" busy={busy} onClick={() => ask(question)}>重试</Button>}
                >
                    {err}
                </InlineNotice>
            ) : null}

            {result ? (
                <div style={{ display: 'flex', flexDirection: 'column', gap: 8, paddingTop: 4, borderTop: '1px solid var(--q-line)' }}>
                    <div className="q-prose">{result.answer}</div>
                    {result.truncated ? (
                        <div className="q-subtle">提示：当前台账规模较大，已按问题关键词优先选取前 120 项关联事项生成分析。</div>
                    ) : null}
                    {(result.related_tasks || []).length > 0 ? (
                        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
                            <span className="q-subtle">引用事项：</span>
                            {result.related_tasks.map((t) => (
                                <Button
                                    key={t.code}
                                    size="sm"
                                    variant="secondary"
                                    onClick={() => onOpenTask(t.id)}
                                >
                                    {t.code} · {t.title.slice(0, 16)}
                                </Button>
                            ))}
                            <Button size="sm" variant="ghost" onClick={() => setResult(null)}>收起回答</Button>
                        </div>
                    ) : null}
                </div>
            ) : null}
        </div>
    );
}
