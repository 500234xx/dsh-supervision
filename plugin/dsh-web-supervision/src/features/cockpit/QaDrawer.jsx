// 顶栏滑出全角色「督办助手」右侧抽屉（集成功能使用指南图文问答、分角色速查卡与管理层台账智能问数）
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Button, Drawer, EmptyState, InlineNotice, Input, Modal, SearchInput, Segmented, Skeleton, StatusDot } from '@dsh-web/ui';
import { rewriteSupGatewayUrl, sanitizeErrorMessage, supApi } from '../../app/api.js';
import { useSupData } from '../../app/DataProvider.jsx';
import { displayCode } from '../../lib/helpers.js';

const GUIDE_PRESET_QUESTIONS = [
    '填报提交错了怎么撤回重填？',
    '怎么承接任务并确认完成标准？',
    '月报怎么左右对照填写并导出 Word？',
    '如何导出台账线下修订、打分并回导或一键撤回？',
];

const LEDGER_PRESET_QUESTIONS = [
    '哪些部门主办任务存在超期？',
    '本周应办未办任务分布在哪些部门？',
    '本月即将到期的重点事项有哪些？',
    '按分类汇总当前重点督办事项推进情况',
];

const ROLE_CARD_PILLS = [
    { id: 'executor', label: '具体执行人' },
    { id: 'dept_head', label: '部门负责人' },
    { id: 'leader', label: '分管与主要领导' },
    { id: 'inspector', label: '督办专责与管理员' },
    { id: 'faq', label: '常见问题 FAQ' },
];

const ROLE_CARD_LABELS = {
    executor: '具体执行人速查卡',
    dept_head: '部门负责人速查卡',
    leader: '分管与主要领导速查卡',
    inspector: '督办专责与管理员速查卡',
};

function isSafeSameOriginUrl(url) {
    const s = String(url || '').trim();
    return s.startsWith('/') && !s.startsWith('//') && !s.includes('..');
}

function HelpShotFigure({ url, caption, onPreview, keyName }) {
    const resolvedUrl = rewriteSupGatewayUrl(url);
    if (!isSafeSameOriginUrl(resolvedUrl)) return null;
    const label = String(caption || '实机界面图示').trim();
    return (
        <figure key={keyName} className="sup-help-shot">
            <button
                type="button"
                className="sup-help-shot__btn"
                onClick={() => onPreview?.({ url: resolvedUrl, caption: label })}
                title="点击放大查看高清原图"
                data-testid="sup-help-shot-zoom"
            >
                <img src={resolvedUrl} alt={label} loading="lazy" className="sup-help-shot__img" />
            </button>
            <figcaption className="sup-help-shot__cap">
                <span>{label}</span>
                <span className="sup-help-shot__hint">点击查看大图</span>
            </figcaption>
        </figure>
    );
}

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
                    style={{ padding: '1px 5px', borderRadius: 'var(--q-r-sm)', background: 'var(--q-bg)' }}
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

function renderRichSegment(line, keyPrefix, codeMap, onOpenTask, onPreviewImage) {
    const src = String(line || '');
    const imgRe = /!\[([^\]]*)\]\(([^)\s]+)(?:\s+["'][^"']*["'])?\)/g;
    const nodes = [];
    let last = 0;
    let m;
    let idx = 0;
    while ((m = imgRe.exec(src)) !== null) {
        const before = src.slice(last, m.index).trim();
        if (before) {
            nodes.push(
                <span key={`${keyPrefix}-seg-${idx}`}>
                    {renderInlineMarkdown(before, `${keyPrefix}-in-${idx}`, codeMap, onOpenTask)}
                </span>,
            );
        }
        const alt = m[1] || '';
        const url = m[2] || '';
        if (isSafeSameOriginUrl(url)) {
            nodes.push(
                <HelpShotFigure
                    key={`${keyPrefix}-img-${idx}`}
                    keyName={`${keyPrefix}-img-${idx}`}
                    url={url}
                    caption={alt}
                    onPreview={onPreviewImage}
                />,
            );
        }
        idx += 1;
        last = m.index + m[0].length;
    }
    if (idx === 0) {
        return renderInlineMarkdown(src, keyPrefix, codeMap, onOpenTask);
    }
    const rest = src.slice(last).trim();
    if (rest) {
        nodes.push(
            <span key={`${keyPrefix}-rest`}>
                {renderInlineMarkdown(rest, `${keyPrefix}-rest-in`, codeMap, onOpenTask)}
            </span>,
        );
    }
    return nodes;
}

export function renderQaMarkdown(
    answer,
    codeMap = new Map(),
    onOpenTask = null,
    onPreviewImage = null,
) {
    const lines = String(answer || '').replace(/\r\n/g, '\n').split('\n');
    const blocks = [];
    let listType = null;
    let listStart = 1;
    let listItems = [];
    let tableRows = [];

    const parseTableRow = (ln) =>
        ln
            .replace(/^\|/, '')
            .replace(/\|$/, '')
            .split('|')
            .map((c) => c.trim());

    const isSepRow = (ln) => /^\|?(\s*:?-{3,}:?\s*\|)+\s*:?-{3,}:?\s*\|?$/.test(ln);

    const flushTable = (keySuffix) => {
        if (!tableRows.length) return;
        const rows = tableRows;
        tableRows = [];
        if (rows.length >= 2 && isSepRow(rows[1])) {
            const headerCells = parseTableRow(rows[0]);
            const bodyRows = rows.slice(2).map(parseTableRow);
            blocks.push(
                <div key={`tbl-${keySuffix}`} style={{ overflowX: 'auto', margin: '4px 0' }}>
                    <table
                        style={{
                            width: '100%',
                            borderCollapse: 'collapse',
                            fontSize: 'var(--q-fs-caption)',
                            border: '1px solid var(--q-line)',
                        }}
                    >
                        <thead>
                            <tr style={{ background: 'var(--q-surface-1)' }}>
                                {headerCells.map((hc, ci) => (
                                    <th
                                        key={ci}
                                        style={{
                                            textAlign: 'left',
                                            padding: '6px 8px',
                                            borderBottom: '1px solid var(--q-line)',
                                            fontWeight: 600,
                                        }}
                                    >
                                        {renderInlineMarkdown(hc, `th-${keySuffix}-${ci}`, codeMap, onOpenTask)}
                                    </th>
                                ))}
                            </tr>
                        </thead>
                        <tbody>
                            {bodyRows.map((br, ri) => (
                                <tr key={ri}>
                                    {headerCells.map((_, ci) => (
                                        <td
                                            key={ci}
                                            style={{
                                                padding: '6px 8px',
                                                borderBottom: '1px solid var(--q-line)',
                                                verticalAlign: 'top',
                                            }}
                                        >
                                            {renderInlineMarkdown(br[ci] || '', `td-${keySuffix}-${ri}-${ci}`, codeMap, onOpenTask)}
                                        </td>
                                    ))}
                                </tr>
                            ))}
                        </tbody>
                    </table>
                </div>,
            );
            return;
        }
        rows.forEach((raw, rIdx) => {
            blocks.push(
                <div key={`pt-${keySuffix}-${rIdx}`}>
                    {renderRichSegment(raw, `pt-${keySuffix}-${rIdx}`, codeMap, onOpenTask, onPreviewImage)}
                </div>,
            );
        });
    };

    const flushList = (keySuffix) => {
        if (!listItems.length) return;
        const TagName = listType === 'ol' ? 'ol' : 'ul';
        blocks.push(
            <TagName
                key={`lst-${keySuffix}`}
                start={listType === 'ol' && listStart > 1 ? listStart : undefined}
                style={{
                    margin: '2px 0',
                    paddingLeft: listType === 'ol' ? 20 : 18,
                    display: 'flex',
                    flexDirection: 'column',
                    gap: 6,
                }}
            >
                {listItems.map((it, i) => (
                    <li key={i}>
                        {renderRichSegment(it, `li-${keySuffix}-${i}`, codeMap, onOpenTask, onPreviewImage)}
                    </li>
                ))}
            </TagName>,
        );
        listType = null;
        listStart = 1;
        listItems = [];
    };

    lines.forEach((rawLine, idx) => {
        const trimmed = rawLine.trim();
        if (!trimmed) {
            flushList(idx);
            flushTable(idx);
            return;
        }
        if (trimmed.includes('|') && (trimmed.startsWith('|') || trimmed.endsWith('|'))) {
            flushList(idx);
            tableRows.push(trimmed);
            return;
        }
        flushTable(idx);
        const soloImg = trimmed.match(/^!\[([^\]]*)\]\(([^)\s]+)(?:\s+["'][^"']*["'])?\)$/);
        if (soloImg) {
            flushList(idx);
            if (isSafeSameOriginUrl(soloImg[2])) {
                blocks.push(
                    <HelpShotFigure
                        key={`shot-${idx}`}
                        keyName={`shot-${idx}`}
                        url={soloImg[2]}
                        caption={soloImg[1]}
                        onPreview={onPreviewImage}
                    />,
                );
            }
            return;
        }
        const headingMatch = trimmed.match(/^#{1,6}\s+(.+)$/);
        if (headingMatch) {
            flushList(idx);
            blocks.push(
                <div key={`h-${idx}`} style={{ fontWeight: 600, marginTop: blocks.length ? 6 : 0 }}>
                    {renderRichSegment(headingMatch[1], `h-${idx}`, codeMap, onOpenTask, onPreviewImage)}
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
        const olMatch = trimmed.match(/^(\d+)[.)、]\s*(.+)$/);
        if (olMatch) {
            if (listType && listType !== 'ol') flushList(idx);
            if (!listType) {
                listType = 'ol';
                listStart = Number(olMatch[1]) || 1;
            }
            listItems.push(olMatch[2]);
            return;
        }
        flushList(idx);
        blocks.push(
            <div key={`p-${idx}`}>
                {renderRichSegment(trimmed, `p-${idx}`, codeMap, onOpenTask, onPreviewImage)}
            </div>,
        );
    });
    flushList('end');
    flushTable('end');
    return blocks;
}

export function QaDrawer({
    open,
    onClose,
    roleProfile = null,
    qaCtx = null,
    onOpenTask,
}) {
    const { tasks } = useSupData();
    const canQa = Boolean(roleProfile?.canQa);
    const defaultRoleCard = roleProfile?.defaultHelpCard || 'executor';

    const [userPickedMode, setUserPickedMode] = useState(null);
    const [userCardId, setUserCardId] = useState(null);
    const [faqQuery, setFaqQuery] = useState('');

    const [guideInput, setGuideInput] = useState('');
    const [guideBusy, setGuideBusy] = useState(false);
    const [guideTurns, setGuideTurns] = useState([]);

    const [ledgerInput, setLedgerInput] = useState('');
    const [ledgerBusy, setLedgerBusy] = useState(false);
    const [ledgerTurns, setLedgerTurns] = useState([]);

    const [helpDocs, setHelpDocs] = useState(null);
    const [docsLoading, setDocsLoading] = useState(false);
    const [docsErr, setDocsErr] = useState(null);

    const [previewShot, setPreviewShot] = useState(null);
    const endRef = useRef(null);

    const activeMode = useMemo(() => {
        if (!canQa) {
            return userPickedMode === 'guide' ? 'guide' : 'cards';
        }
        if (userPickedMode && ['cards', 'guide', 'ledger'].includes(userPickedMode)) {
            return userPickedMode;
        }
        return qaCtx ? 'ledger' : 'cards';
    }, [canQa, userPickedMode, qaCtx]);

    const selectedCardId = userCardId || defaultRoleCard;

    const loadHelpDocs = useCallback(async () => {
        setDocsLoading(true);
        setDocsErr(null);
        try {
            const res = await supApi('/help/docs');
            setHelpDocs(res);
        } catch (e) {
            setDocsErr(sanitizeErrorMessage(e, '督办帮助速查卡加载失败'));
        } finally {
            setDocsLoading(false);
        }
    }, []);

    useEffect(() => {
        if (open && !helpDocs && !docsLoading && !docsErr) {
            loadHelpDocs();
        }
    }, [open, helpDocs, docsLoading, docsErr, loadHelpDocs]);

    const codeToTaskId = useMemo(() => {
        const map = new Map();
        for (const t of tasks || []) {
            if (t?.code) map.set(String(t.code).toUpperCase(), t.id);
            if (t?.display_code) map.set(String(t.display_code).toUpperCase(), t.id);
        }
        for (const turn of ledgerTurns) {
            for (const rt of turn.related_tasks || []) {
                if (rt?.code) map.set(String(rt.code).toUpperCase(), rt.id);
                if (rt?.display_code) map.set(String(rt.display_code).toUpperCase(), rt.id);
            }
        }
        return map;
    }, [tasks, ledgerTurns]);

    useEffect(() => {
        if (open && activeMode !== 'cards' && endRef.current) {
            endRef.current.scrollIntoView({ behavior: 'smooth', block: 'end' });
        }
    }, [guideTurns, ledgerTurns, activeMode, open]);

    const handleJumpTask = (taskId) => {
        if (!taskId || !onOpenTask) return;
        onClose?.();
        onOpenTask(taskId);
    };

    const handleJumpCard = (cardId) => {
        setUserCardId(cardId);
        setUserPickedMode('cards');
    };

    const askGuide = async (qText, retryTurnId = null) => {
        const q = String(qText ?? guideInput).trim();
        if (!q || guideBusy) return;
        const turnId = retryTurnId || `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
        if (!retryTurnId) {
            setGuideInput('');
            setGuideTurns((prev) => [
                ...prev,
                { id: turnId, q, answer: '', related_cards: [], err: null, pending: true },
            ]);
        } else {
            setGuideTurns((prev) =>
                prev.map((t) => (t.id === turnId ? { ...t, err: null, pending: true } : t)),
            );
        }
        setGuideBusy(true);
        try {
            const recentHistory = guideTurns
                .filter((t) => !t.pending && !t.err && t.answer && t.id !== retryTurnId)
                .slice(-4)
                .map((t) => ({ q: t.q, answer: t.answer }));
            const res = await supApi('/help/qa', {
                method: 'POST',
                body: { question: q, history: recentHistory },
            });
            setGuideTurns((prev) =>
                prev.map((t) =>
                    t.id === turnId
                        ? {
                              ...t,
                              answer: res.answer || '',
                              related_cards: res.related_cards || [],
                              err: null,
                              pending: false,
                          }
                        : t,
                ),
            );
        } catch (e) {
            const msg = sanitizeErrorMessage(e, '功能使用指南问答服务暂时不可用，请重试');
            setGuideTurns((prev) =>
                prev.map((t) => (t.id === turnId ? { ...t, err: msg, pending: false } : t)),
            );
        } finally {
            setGuideBusy(false);
        }
    };

    const askLedger = async (qText, retryTurnId = null) => {
        const q = String(qText ?? ledgerInput).trim();
        if (!q || ledgerBusy) return;
        const turnId = retryTurnId || `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
        if (!retryTurnId) {
            setLedgerInput('');
            setLedgerTurns((prev) => [
                ...prev,
                { id: turnId, q, answer: '', related_tasks: [], truncated: false, err: null, pending: true },
            ]);
        } else {
            setLedgerTurns((prev) =>
                prev.map((t) => (t.id === turnId ? { ...t, err: null, pending: true } : t)),
            );
        }
        setLedgerBusy(true);
        try {
            const recentHistory = ledgerTurns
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
            setLedgerTurns((prev) =>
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
            const msg = sanitizeErrorMessage(e, '督办智能问数服务暂时不可用，请重试');
            setLedgerTurns((prev) =>
                prev.map((t) => (t.id === turnId ? { ...t, err: msg, pending: false } : t)),
            );
        } finally {
            setLedgerBusy(false);
        }
    };

    const modeItems = useMemo(() => {
        const base = [
            { value: 'cards', label: '分角色速查卡', testId: 'sup-help-mode-cards' },
            { value: 'guide', label: '功能使用指南', testId: 'sup-help-mode-guide' },
        ];
        if (canQa) {
            base.push({ value: 'ledger', label: '台账智能问数', testId: 'sup-help-mode-ledger' });
        }
        return base;
    }, [canQa]);

    const eyebrowText =
        activeMode === 'ledger'
            ? '穿透实时督办台账与权限视角 · 点击编号直达事项'
            : activeMode === 'cards'
              ? '四类岗位一页极速上手指南与常见排障问答 · 点击截图高清放大'
              : '场景内置图文使用指南知识库 · 分步指引与实机截图直达';

    const currentTurns = activeMode === 'ledger' ? ledgerTurns : guideTurns;
    const currentBusy = activeMode === 'ledger' ? ledgerBusy : guideBusy;
    const currentQuestion = activeMode === 'ledger' ? ledgerInput : guideInput;
    const setCurrentQuestion = activeMode === 'ledger' ? setLedgerInput : setGuideInput;
    const submitCurrent = activeMode === 'ledger' ? askLedger : askGuide;

    const activeCardObj = useMemo(() => {
        if (!helpDocs?.cards) return null;
        return helpDocs.cards.find((c) => c.id === selectedCardId) || helpDocs.cards[0] || null;
    }, [helpDocs, selectedCardId]);

    const filteredFaq = useMemo(() => {
        const all = helpDocs?.faq || [];
        const q = faqQuery.trim().toLowerCase();
        if (!q) return all;
        return all.filter(
            (it) =>
                String(it.question || '').toLowerCase().includes(q) ||
                String(it.answer || '').toLowerCase().includes(q),
        );
    }, [helpDocs, faqQuery]);

    const guidePresets = helpDocs?.preset_questions?.length
        ? helpDocs.preset_questions
        : GUIDE_PRESET_QUESTIONS;

    return (
        <>
            <Drawer
                open={open}
                size="l"
                title="督办助手"
                eyebrow={eyebrowText}
                onClose={onClose}
                testId="sup-ck-qa"
                tools={
                    activeMode !== 'cards' && currentTurns.length > 0 ? (
                        <Button
                            size="sm"
                            variant="ghost"
                            disabled={currentBusy}
                            onClick={() => {
                                if (activeMode === 'ledger') setLedgerTurns([]);
                                else setGuideTurns([]);
                            }}
                        >
                            清空对话
                        </Button>
                    ) : null
                }
                footer={
                    activeMode !== 'cards' ? (
                        <form
                            style={{ display: 'flex', alignItems: 'center', gap: 8, width: '100%' }}
                            onSubmit={(e) => {
                                e.preventDefault();
                                submitCurrent(currentQuestion);
                            }}
                        >
                            <Input
                                value={currentQuestion}
                                onChange={(e) => setCurrentQuestion(e.target.value)}
                                placeholder={
                                    activeMode === 'ledger'
                                        ? '输入台账问数问题，如：哪些部门有超期任务？'
                                        : '输入操作疑问，如：填报提交错了怎么撤回重填？'
                                }
                                style={{ flex: 1, minWidth: 0 }}
                                data-testid="sup-ck-qa-input"
                            />
                            <Button
                                type="submit"
                                variant="primary"
                                icon="send"
                                busy={currentBusy}
                                disabled={!currentQuestion.trim()}
                                data-testid="sup-ck-qa-submit"
                            >
                                提问
                            </Button>
                        </form>
                    ) : null
                }
            >
                <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }} data-testid="sup-ck-qa-ans">
                    <div className="sup-help-mode-bar">
                        <Segmented
                            items={modeItems}
                            value={activeMode}
                            onChange={(v) => setUserPickedMode(v)}
                            testId="sup-help-mode-switch"
                        />
                    </div>

                    {activeMode === 'guide' ? (
                        <>
                            <div className="sup-qa-win__presets">
                                {guidePresets.map((pq) => (
                                    <Button
                                        key={pq}
                                        size="sm"
                                        variant="secondary"
                                        className="sup-qa-chip"
                                        disabled={guideBusy}
                                        onClick={() => askGuide(pq)}
                                    >
                                        {pq}
                                    </Button>
                                ))}
                            </div>

                            {guideTurns.length === 0 ? (
                                <div className="sup-help-welcome">
                                    <div className="sup-help-welcome__title">就地图文答疑 · 即问即会</div>
                                    <div className="q-subtle" style={{ lineHeight: 1.7 }}>
                                        点击上方常用操作问题或直接输入您的使用疑问，督办助手将检索本应用内置功能指南知识库，返回分步操作指引与可点击放大的高清实机截图；您也可切换至「分角色速查卡」直接查阅本岗位一页极速上手指南。
                                    </div>
                                    <div>
                                        <Button
                                            size="sm"
                                            variant="secondary"
                                            icon="book"
                                            onClick={() => handleJumpCard(defaultRoleCard)}
                                            data-testid="sup-help-open-my-card"
                                        >
                                            {`查看当前岗位速查卡（${ROLE_CARD_LABELS[defaultRoleCard] || '本岗位'}）`}
                                        </Button>
                                    </div>
                                </div>
                            ) : (
                                guideTurns.map((turn) => (
                                    <div key={turn.id} style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                                        <div className="sup-qa-turn__q">{turn.q}</div>
                                        <div className="sup-qa-turn">
                                            {turn.pending ? (
                                                <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
                                                    <StatusDot tone="active" label="正在检索督办使用指南知识库并匹配界面配图…" />
                                                    <Skeleton width="84%" height={13} />
                                                    <Skeleton width="62%" height={13} />
                                                </div>
                                            ) : turn.err ? (
                                                <InlineNotice
                                                    tone="danger"
                                                    title="指南问答未能完成"
                                                    action={
                                                        <Button
                                                            size="sm"
                                                            variant="secondary"
                                                            busy={guideBusy}
                                                            onClick={() => askGuide(turn.q, turn.id)}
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
                                                        style={{ display: 'flex', flexDirection: 'column', gap: 8 }}
                                                    >
                                                        {renderQaMarkdown(turn.answer, codeToTaskId, handleJumpTask, setPreviewShot)}
                                                    </div>
                                                    {(turn.related_cards || []).length > 0 ? (
                                                        <div className="sup-help-related-bar">
                                                            <span className="q-subtle">关联岗位速查卡：</span>
                                                            {turn.related_cards.map((cid) => (
                                                                <Button
                                                                    key={cid}
                                                                    size="sm"
                                                                    variant="secondary"
                                                                    icon="book"
                                                                    data-testid={`sup-help-jump-${cid}`}
                                                                    onClick={() => handleJumpCard(cid)}
                                                                >
                                                                    {ROLE_CARD_LABELS[cid] || cid}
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
                        </>
                    ) : null}

                    {activeMode === 'cards' ? (
                        <div className="sup-help-cards-wrap" data-testid="sup-help-cards-panel">
                            <div className="sup-help-pills" role="tablist" data-testid="sup-help-role-pills">
                                {ROLE_CARD_PILLS.map((pill) => {
                                    const active = selectedCardId === pill.id;
                                    const isMine = pill.id === defaultRoleCard;
                                    return (
                                        <button
                                            key={pill.id}
                                            type="button"
                                            role="tab"
                                            aria-selected={active ? 'true' : 'false'}
                                            className="sup-help-pill"
                                            data-active={active ? 'true' : undefined}
                                            data-testid={`sup-help-pill-${pill.id}`}
                                            onClick={() => setUserCardId(pill.id)}
                                        >
                                            <span>{pill.label}</span>
                                            {isMine ? <span className="sup-help-pill__tag">当前岗位</span> : null}
                                        </button>
                                    );
                                })}
                            </div>

                            {docsLoading && !helpDocs ? (
                                <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
                                    <Skeleton height={86} />
                                    <Skeleton height={160} />
                                    <Skeleton height={180} />
                                </div>
                            ) : docsErr && !helpDocs ? (
                                <InlineNotice
                                    tone="danger"
                                    title="帮助知识库加载失败"
                                    action={
                                        <Button size="sm" variant="secondary" onClick={loadHelpDocs}>
                                            重试
                                        </Button>
                                    }
                                >
                                    {docsErr}
                                </InlineNotice>
                            ) : selectedCardId === 'faq' ? (
                                <div className="sup-help-faq-list" data-testid="sup-help-faq-list">
                                    <SearchInput
                                        value={faqQuery}
                                        onChange={setFaqQuery}
                                        className="sup-search sup-search--full"
                                        placeholder="检索高频问题关键字（如：撤回重填、五列附表、双轨编号、403）…"
                                    />
                                    {filteredFaq.length === 0 ? (
                                        <EmptyState
                                            icon="inbox"
                                            title="未找到匹配的常见问题，可直接输入问题向督办助手提问"
                                            action={
                                                <Button
                                                    size="sm"
                                                    variant="secondary"
                                                    icon="message"
                                                    onClick={() => {
                                                        if (faqQuery.trim()) setGuideInput(faqQuery.trim());
                                                        setUserPickedMode('guide');
                                                    }}
                                                >
                                                    向督办助手提问
                                                </Button>
                                            }
                                        />
                                    ) : (
                                        filteredFaq.map((fq, idx) => (
                                            <article
                                                key={fq.id || idx}
                                                className="sup-help-faq-card sup-stagger-item"
                                                style={{ '--sup-i': idx }}
                                            >
                                                <div className="sup-help-faq-card__q">
                                                    <span className="sup-help-step__num">{`Q${idx + 1}`}</span>
                                                    <span>{fq.question}</span>
                                                </div>
                                                <div className="sup-help-faq-card__a">{fq.answer}</div>
                                                {(fq.images || []).length > 0 ? (
                                                    <div className="sup-help-shot-grid">
                                                        {fq.images.map((im) => (
                                                            <HelpShotFigure
                                                                key={im.filename}
                                                                keyName={im.filename}
                                                                url={im.url}
                                                                caption={im.caption}
                                                                onPreview={setPreviewShot}
                                                            />
                                                        ))}
                                                    </div>
                                                ) : null}
                                            </article>
                                        ))
                                    )}
                                </div>
                            ) : activeCardObj ? (
                                <div
                                    key={activeCardObj.id}
                                    className="sup-help-role-card sup-view-stage"
                                    data-testid={`sup-help-card-${activeCardObj.id}`}
                                >
                                    <div className="sup-help-role-card__hero">
                                        <div className="sup-help-role-card__head">
                                            <div>
                                                <h3 className="sup-help-role-card__title">{activeCardObj.title}</h3>
                                                <div className="sup-help-role-card__meta">
                                                    <span>{`适用对象：${activeCardObj.audience}`}</span>
                                                    <span>{`默认单主场：${activeCardObj.home_view}`}</span>
                                                </div>
                                            </div>
                                            <Button
                                                size="sm"
                                                variant="secondary"
                                                icon="message"
                                                onClick={() => setUserPickedMode('guide')}
                                            >
                                                去指南追问
                                            </Button>
                                        </div>
                                        <div className="sup-help-role-card__summary">{activeCardObj.summary}</div>
                                    </div>

                                    <section className="sup-help-section">
                                        <div className="sup-help-section__title">核心操作步骤</div>
                                        <div className="sup-help-steps">
                                            {(activeCardObj.steps || []).map((st, sIdx) => (
                                                <div
                                                    key={st.step_no}
                                                    className="sup-help-step sup-stagger-item"
                                                    style={{ '--sup-i': sIdx }}
                                                >
                                                    <span className="sup-help-step__num">{st.step_no}</span>
                                                    <div className="sup-help-step__body">
                                                        <div className="sup-help-step__title">{st.title}</div>
                                                        <div className="sup-help-step__desc">{st.detail}</div>
                                                    </div>
                                                </div>
                                            ))}
                                        </div>
                                    </section>

                                    <section className="sup-help-section">
                                        <div className="sup-help-section__title">关键业务规则与防呆要点</div>
                                        <ul className="sup-help-rules">
                                            {(activeCardObj.rules || []).map((rule, rIdx) => (
                                                <li key={rIdx}>{rule}</li>
                                            ))}
                                        </ul>
                                    </section>

                                    {(activeCardObj.images || []).length > 0 ? (
                                        <section className="sup-help-section">
                                            <div className="sup-help-section__title">实机界面图解（点击配图放大查看）</div>
                                            <div className="sup-help-shot-grid">
                                                {activeCardObj.images.map((im) => (
                                                    <HelpShotFigure
                                                        key={im.filename}
                                                        keyName={im.filename}
                                                        url={im.url}
                                                        caption={im.caption}
                                                        onPreview={setPreviewShot}
                                                    />
                                                ))}
                                            </div>
                                        </section>
                                    ) : null}
                                </div>
                            ) : null}
                        </div>
                    ) : null}

                    {activeMode === 'ledger' && canQa ? (
                        <>
                            <div className="sup-qa-win__presets">
                                {LEDGER_PRESET_QUESTIONS.map((pq) => (
                                    <Button
                                        key={pq}
                                        size="sm"
                                        variant="secondary"
                                        className="sup-qa-chip"
                                        disabled={ledgerBusy}
                                        onClick={() => askLedger(pq)}
                                    >
                                        {pq}
                                    </Button>
                                ))}
                            </div>

                            {ledgerTurns.length === 0 ? (
                                <div className="q-subtle" style={{ lineHeight: 1.7, paddingTop: 4 }}>
                                    点击上方预设问题或直接输入管理追问，系统将结合您当前的组织范围与驾驶舱联动口径实时统计分析，并在回答中标注可点击穿透的事项编号（如 DB-2026-001）。
                                </div>
                            ) : (
                                ledgerTurns.map((turn) => (
                                    <div key={turn.id} style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                                        <div className="sup-qa-turn__q">{turn.q}</div>
                                        <div className="sup-qa-turn">
                                            {turn.pending ? (
                                                <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
                                                    <StatusDot tone="active" label="正在结合实时台账生成统计与穿透分析…" />
                                                    <Skeleton width="88%" height={13} />
                                                    <Skeleton width="56%" height={13} />
                                                </div>
                                            ) : turn.err ? (
                                                <InlineNotice
                                                    tone="danger"
                                                    title="问数请求未能完成"
                                                    action={
                                                        <Button
                                                            size="sm"
                                                            variant="secondary"
                                                            busy={ledgerBusy}
                                                            onClick={() => askLedger(turn.q, turn.id)}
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
                                                        {renderQaMarkdown(turn.answer, codeToTaskId, handleJumpTask, setPreviewShot)}
                                                    </div>
                                                    {turn.truncated ? (
                                                        <div className="q-subtle">
                                                            提示：已按关键词优先选取前 120 项关联事项生成分析。
                                                        </div>
                                                    ) : null}
                                                    {(turn.related_tasks || []).length > 0 ? (
                                                        <div className="sup-help-related-bar">
                                                            <span className="q-subtle">关联事项：</span>
                                                            {turn.related_tasks.map((t) => {
                                                                const shown = displayCode(t);
                                                                const rawTitle = String(t.title || '');
                                                                const shortTitle =
                                                                    rawTitle.length > 14 ? `${rawTitle.slice(0, 14)}…` : rawTitle;
                                                                return (
                                                                    <Button
                                                                        key={t.code || t.id}
                                                                        size="sm"
                                                                        variant="secondary"
                                                                        title={`${shown} · ${rawTitle}`}
                                                                        data-testid={`sup-ck-qa-cite-${t.code}`}
                                                                        onClick={() => handleJumpTask(t.id)}
                                                                    >
                                                                        {`${shown} · ${shortTitle}`}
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
                        </>
                    ) : null}

                    <div ref={endRef} />
                </div>
            </Drawer>

            {previewShot ? (
                <Modal
                    open
                    size="l"
                    title={previewShot.caption || '实机界面大图预览'}
                    onClose={() => setPreviewShot(null)}
                    footer={
                        <Button size="sm" variant="secondary" onClick={() => setPreviewShot(null)}>
                            关闭预览
                        </Button>
                    }
                    testId="sup-help-shot-modal"
                >
                    <div className="sup-help-lightbox">
                        <img
                            src={previewShot.url}
                            alt={previewShot.caption || '实机界面大图预览'}
                            className="sup-help-lightbox__img"
                        />
                    </div>
                </Modal>
            ) : null}
        </>
    );
}
