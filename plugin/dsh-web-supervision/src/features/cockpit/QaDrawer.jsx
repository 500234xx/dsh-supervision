// 顶栏滑出独立「智能问数」右侧抽屉（彻底取代原右下角遮挡按钮的悬浮气泡，支持 DB-YYYY-NNN 点击直穿详情）
import React, { useEffect, useMemo, useRef, useState } from 'react';
import { Button, Drawer, InlineNotice, Input } from '@dsh-web/ui';
import { supApi } from '../../app/api.js';
import { useSupData } from '../../app/DataProvider.jsx';
import { displayCode } from '../../lib/helpers.js';

const PRESET_QUESTIONS = [
    '哪些部门主办任务存在超期？',
    '各部门配合协同滞后情况如何？',
    '本月即将到期的重点事项有哪些？',
    '按分类汇总当前重点督办事项推进情况',
];

function renderCodeAndCites(text, keyPrefix, codeMap, onOpenTask) {
    const clean = String(text || '').replace(/\*\*/g, '');
    if (!clean) return null;
    const parts = [];
    // 匹配反引号包裹编号、[编号] 或裸露的 DB-YYYY-NNN
    const re = /(`([^`]+?)`|\[([A-Z0-9_-]{6,24})\]|\b(DB-\d{4}-\d{3,})\b)/gi;
    let last = 0;
    let m;
    let idx = 0;
    while ((m = re.exec(clean)) !== null) {
        if (m.index > last) {
            parts.push(clean.slice(last, m.index));
        }
        const rawTok = m[2] ?? m[3] ?? m[4] ?? m[0];
        const normKey = String(rawTok).trim().replace(/^\[|\]$/g, '').toUpperCase();
        const hitTaskId = codeMap.get(normKey);
        if (hitTaskId && onOpenTask) {
            parts.push(
                <button
                    key={`${keyPrefix}-c-${idx}`}
                    type="button"
                    className="sup-qa-code-link q-mono"
                    onClick={() => onOpenTask(hitTaskId)}
                    title="点击查看任务详情"
                >
                    {rawTok}
                </button>,
            );
        } else {
            parts.push(
                <code
                    key={`${keyPrefix}-c-${idx}`}
                    className="q-mono"
                    style={{ padding: '1px 5px', borderRadius: 4, background: 'var(--q-bg)' }}
                >
                    {rawTok}
                </code>,
            );
        }
        idx += 1;
        last = m.index + m[0].length;
    }
    if (last < clean.length) {
        parts.push(clean.slice(last));
    }
    return parts;
}

function renderInlineMarkdown(line, keyPrefix, codeMap, onOpenTask) {
    const src = String(line || '');
    const out = [];
    const boldRe = /(\*\*(.+?)\*\*|__(.+?)__)/g;
    let last = 0;
    let m;
    let idx = 0;
    while ((m = boldRe.exec(src)) !== null) {
        if (m.index > last) {
            out.push(renderCodeAndCites(src.slice(last, m.index), `${keyPrefix}-t-${idx}`, codeMap, onOpenTask));
        }
        const inner = m[2] != null ? m[2] : m[3];
        out.push(
            <strong key={`${keyPrefix}-b-${idx}`}>
                {renderCodeAndCites(inner, `${keyPrefix}-bi-${idx}`, codeMap, onOpenTask)}
            </strong>,
        );
        idx += 1;
        last = m.index + m[0].length;
    }
    if (last < src.length) {
        out.push(renderCodeAndCites(src.slice(last), `${keyPrefix}-tail`, codeMap, onOpenTask));
    }
    return out;
}

export function renderQaMarkdown(answer, codeMap = new Map(), onOpenTask = null) {
    const lines = String(answer || '').replace(/\r\n/g, '\n').split('\n');
    const blocks = [];
    let listType = null;
    let listItems = [];

    const flushList = (keySuffix) => {
        if (!listItems.length) return;
        const TagName = listType === 'ol' ? 'ol' : 'ul';
        blocks.push(
            <TagName
                key={`lst-${keySuffix}`}
                style={{
                    margin: '2px 0',
                    paddingLeft: listType === 'ol' ? 20 : 18,
                    display: 'flex',
                    flexDirection: 'column',
                    gap: 4,
                }}
            >
                {listItems.map((it, i) => (
                    <li key={i}>{renderInlineMarkdown(it, `li-${keySuffix}-${i}`, codeMap, onOpenTask)}</li>
                ))}
            </TagName>,
        );
        listType = null;
        listItems = [];
    };

    lines.forEach((rawLine, idx) => {
        const trimmed = rawLine.trim();
        if (!trimmed) {
            flushList(idx);
            return;
        }
        const headingMatch = trimmed.match(/^#{1,6}\s+(.+)$/);
        if (headingMatch) {
            flushList(idx);
            blocks.push(
                <div key={`h-${idx}`} style={{ fontWeight: 600, marginTop: blocks.length ? 4 : 0 }}>
                    {renderInlineMarkdown(headingMatch[1], `h-${idx}`, codeMap, onOpenTask)}
                </div>,
            );
            return;
        }
        const ulMatch = trimmed.match(/^[-*]\s+(.+)$/);
        if (ulMatch) {
            if (listType && listType !== 'ul') flushList(idx);
            listType = 'ul';
            listItems.push(ulMatch[1]);
            return;
        }
        const olMatch = trimmed.match(/^\d+[.)、]\s*(.+)$/);
        if (olMatch) {
            if (listType && listType !== 'ol') flushList(idx);
            listType = 'ol';
            listItems.push(olMatch[1]);
            return;
        }
        flushList(idx);
        blocks.push(
            <div key={`p-${idx}`}>
                {renderInlineMarkdown(trimmed, `p-${idx}`, codeMap, onOpenTask)}
            </div>,
        );
    });
    flushList('end');
    return blocks;
}

export function QaDrawer({ open, onClose, qaCtx = null, onOpenTask }) {
    const { tasks } = useSupData();
    const [question, setQuestion] = useState('');
    const [busy, setBusy] = useState(false);
    const [turns, setTurns] = useState([]);
    const endRef = useRef(null);

    const codeToTaskId = useMemo(() => {
        const map = new Map();
        for (const t of tasks || []) {
            if (t?.code) map.set(String(t.code).toUpperCase(), t.id);
            if (t?.display_code) map.set(String(t.display_code).toUpperCase(), t.id);
        }
        for (const turn of turns) {
            for (const rt of turn.related_tasks || []) {
                if (rt?.code) map.set(String(rt.code).toUpperCase(), rt.id);
                if (rt?.display_code) map.set(String(rt.display_code).toUpperCase(), rt.id);
            }
        }
        return map;
    }, [tasks, turns]);

    useEffect(() => {
        if (open && endRef.current) {
            endRef.current.scrollIntoView({ behavior: 'smooth', block: 'end' });
        }
    }, [turns, open]);

    const handleJumpTask = (taskId) => {
        if (!taskId || !onOpenTask) return;
        onClose?.();
        onOpenTask(taskId);
    };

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
            const msg = e.message || '督办智能问数服务暂时不可用，请重试';
            setTurns((prev) =>
                prev.map((t) => (t.id === turnId ? { ...t, err: msg, pending: false } : t)),
            );
        } finally {
            setBusy(false);
        }
    };

    return (
        <Drawer
            open={open}
            size="m"
            title="督办智能问数"
            eyebrow="穿透实时督办台账与权限视角 · 点击编号直达事项"
            onClose={onClose}
            testId="sup-ck-qa"
            tools={
                turns.length > 0 ? (
                    <Button
                        size="sm"
                        variant="ghost"
                        disabled={busy}
                        onClick={() => setTurns([])}
                    >
                        清空对话
                    </Button>
                ) : null
            }
            footer={
                <form
                    style={{ display: 'flex', alignItems: 'center', gap: 8, width: '100%' }}
                    onSubmit={(e) => {
                        e.preventDefault();
                        ask(question);
                    }}
                >
                    <Input
                        value={question}
                        onChange={(e) => setQuestion(e.target.value)}
                        placeholder="输入问题，如：数字平台中心主办任务进展如何？"
                        style={{ flex: 1, minWidth: 0 }}
                        data-testid="sup-ck-qa-input"
                    />
                    <Button
                        type="submit"
                        variant="primary"
                        icon="send"
                        busy={busy}
                        disabled={!question.trim()}
                        data-testid="sup-ck-qa-submit"
                    >
                        提问
                    </Button>
                </form>
            }
        >
            <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }} data-testid="sup-ck-qa-ans">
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
                    <div className="q-subtle" style={{ lineHeight: 1.7, paddingTop: 4 }}>
                        点击上方预设问题或直接输入管理追问，系统将结合您当前的组织范围与驾驶舱联动口径实时统计分析，并在回答中标注可点击穿透的事项编号（如 DB-2026-001）。
                    </div>
                ) : (
                    turns.map((turn) => (
                        <div key={turn.id} style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                            <div className="sup-qa-turn__q">{turn.q}</div>
                            <div className="sup-qa-turn">
                                {turn.pending ? (
                                    <div className="q-subtle">正在结合实时台账生成统计与穿透分析…</div>
                                ) : turn.err ? (
                                    <InlineNotice
                                        tone="danger"
                                        title="问数请求未能完成"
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
                                        <div
                                            className="q-prose"
                                            style={{ display: 'flex', flexDirection: 'column', gap: 6 }}
                                        >
                                            {renderQaMarkdown(turn.answer, codeToTaskId, handleJumpTask)}
                                        </div>
                                        {turn.truncated ? (
                                            <div className="q-subtle">
                                                提示：已按关键词优先选取前 120 项关联事项生成分析。
                                            </div>
                                        ) : null}
                                        {(turn.related_tasks || []).length > 0 ? (
                                            <div
                                                style={{
                                                    display: 'flex',
                                                    gap: 6,
                                                    flexWrap: 'wrap',
                                                    alignItems: 'center',
                                                    paddingTop: 6,
                                                    borderTop: '1px solid var(--q-line)',
                                                }}
                                            >
                                                <span className="q-subtle">关联事项：</span>
                                                {turn.related_tasks.map((t) => {
                                                    const shown = displayCode(t);
                                                    return (
                                                        <Button
                                                            key={t.code || t.id}
                                                            size="sm"
                                                            variant="secondary"
                                                            data-testid={`sup-ck-qa-cite-${t.code}`}
                                                            onClick={() => handleJumpTask(t.id)}
                                                        >
                                                            {shown} · {(t.title || '').slice(0, 14)}
                                                        </Button>
                                                    );
                                                })}
                                            </div>
                                        ) : null}
                                    </>
                                )}
                            </div>
                        </div>
                    ))
                )}
                <div ref={endRef} />
            </div>
        </Drawer>
    );
}
