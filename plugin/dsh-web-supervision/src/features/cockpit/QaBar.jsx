import React, { useState } from 'react';
import { Button, InlineNotice, Input } from '@dsh-web/ui';
import { supApi } from '../../app/api.js';

const PRESET_QUESTIONS = [
    '哪些部门主办任务存在超期？',
    '各部门配合协同滞后情况如何？',
    '本月即将到期的重点事项有哪些？',
];

export function QaBar({ viewMode, roleMode, scope, deptId, filter, onOpenTask }) {
    const [question, setQuestion] = useState('');
    const [askedText, setAskedText] = useState('');
    const [busy, setBusy] = useState(false);
    const [err, setErr] = useState(null);
    const [result, setResult] = useState(null);

    const ask = async (qText) => {
        const q = String(qText ?? question).trim();
        if (!q) return;
        setQuestion(q);
        setAskedText(q);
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
        <div className="sup-panel sup-qa-win" data-testid="sup-ck-qa">
            <div className="sup-panel__head">
                <span className="sup-panel__title">督办智能问答</span>
                {result || err ? (
                    <Button
                        size="sm"
                        variant="ghost"
                        onClick={() => {
                            setResult(null);
                            setErr(null);
                            setAskedText('');
                        }}
                    >
                        清空回答
                    </Button>
                ) : (
                    <span className="q-subtle">实时台账穿透 · 编号直达</span>
                )}
            </div>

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

            <div className="sup-qa-win__body" data-testid="sup-ck-qa-ans">
                {err ? (
                    <InlineNotice
                        tone="danger"
                        title="问答请求未成功"
                        action={
                            <Button size="sm" variant="secondary" busy={busy} onClick={() => ask(askedText || question)}>
                                重试
                            </Button>
                        }
                    >
                        {err}
                    </InlineNotice>
                ) : busy ? (
                    <div className="q-subtle" style={{ padding: '18px 4px' }}>
                        正在结合当前筛选口径下的实时台账生成分析…
                    </div>
                ) : result ? (
                    <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                        {askedText ? (
                            <div className="q-subtle" style={{ fontWeight: 500 }}>
                                问：{askedText}
                            </div>
                        ) : null}
                        <div className="q-prose" style={{ whiteSpace: 'pre-wrap' }}>
                            {result.answer}
                        </div>
                        {result.truncated ? (
                            <div className="q-subtle">
                                提示：已按关键词优先选取前 120 项关联事项生成分析。
                            </div>
                        ) : null}
                        {(result.related_tasks || []).length > 0 ? (
                            <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', alignItems: 'center', paddingTop: 4 }}>
                                <span className="q-subtle">关联事项：</span>
                                {result.related_tasks.map((t) => (
                                    <Button
                                        key={t.code}
                                        size="sm"
                                        variant="secondary"
                                        data-testid={`sup-ck-qa-cite-${t.code}`}
                                        onClick={() => onOpenTask(t.id)}
                                    >
                                        {t.code} · {(t.title || '').slice(0, 14)}
                                    </Button>
                                ))}
                            </div>
                        ) : null}
                    </div>
                ) : (
                    <div className="q-subtle" style={{ lineHeight: 1.65 }}>
                        点击上方快捷问题或输入管理问题，系统将结合当前权限与图表筛选口径汇总主办/配合进度，并附可点击穿透的唯一任务编号。
                    </div>
                )}
            </div>

            <form
                className="sup-qa-win__form"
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
