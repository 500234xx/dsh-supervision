import React, { useState } from 'react';
import { Button, Combobox, IconButton, InlineNotice, StatusDot, Tag, useToast } from '@dsh-web/ui';
import { supApi } from '../../../app/api.js';
import { useSupData } from '../../../app/DataProvider.jsx';
import {
    displayCode,
    LINK_RELATION_LABELS,
    LINK_RELATION_OPTIONS,
    uName,
    uSerialNames,
} from '../../../lib/helpers.js';
import { SimilarSearchModal } from '../SimilarSearchModal.jsx';

function parseSyncHint(raw) {
    if (!raw) return null;
    if (typeof raw === 'object') return raw;
    if (typeof raw === 'string') {
        try {
            const parsed = JSON.parse(raw);
            return parsed && typeof parsed === 'object' ? parsed : null;
        } catch {
            return null;
        }
    }
    return null;
}

export function OverviewSection({ detail, canManageLinks, onOpenOtherTask, onReloadDetail }) {
    const toast = useToast();
    const { deptNames } = useSupData();
    const [simOpen, setSimOpen] = useState(false);
    const [linkBusyCode, setLinkBusyCode] = useState('');

    const formatExtraVal = (cf, rawVal) => {
        if (rawVal == null || rawVal === '') return '';
        if (cf.type === 'user') return uName(rawVal);
        if (cf.type === 'dept') return deptNames?.[rawVal] || deptNames?.[Number(rawVal)] || String(rawVal);
        return String(rawVal);
    };

    const catFields = detail.category_config?.fields || {};
    const customFields = (detail.category_config?.custom_fields || [])
        .map((cf) => ({ cf, val: formatExtraVal(cf, detail.extra?.[cf.key]) }))
        .filter((x) => x.val !== '');
    const l1Name = String(detail.l1_name || '').trim();
    const l2Name = String(detail.l2_name || '').trim();
    const l3Name = String(detail.l3_name || '').trim();
    const links = detail.links || [];
    const respDeptNames = (detail.resp_lines || [])
        .map((l) => l.dept_name || deptNames?.[l.dept_id])
        .filter(Boolean)
        .join('、');
    const coopDeptNames = (detail.coop_lines || [])
        .map((l) => l.dept_name || deptNames?.[l.dept_id])
        .filter(Boolean)
        .join('、');
    const hasLeadLeaders = (detail.lead_leaders || []).length > 0;
    const hasIssueLeaders = (detail.issue_leaders || []).length > 0;

    const firstActionDeptId = (detail.my_actions || [])[0]?.dept_id;
    const firstActionBranch =
        firstActionDeptId != null
            ? (detail.lines || []).find((l) => Number(l.dept_id) === Number(firstActionDeptId))
            : null;
    const myActionAlreadyShowsHint = Boolean(
        parseSyncHint(firstActionBranch?.mreport_sync_hint || (detail.my_actions || [])[0]?.mreport_sync_hint)?.suggest_done,
    );
    const mismatchHintLines = (detail.lines || [])
        .map((ln) => ({ line: ln, hint: parseSyncHint(ln.mreport_sync_hint) }))
        .filter(({ hint }) => Boolean(hint?.suggest_done));

    const handleBindLink = async (code, itemObj, relation = 'equal') => {
        try {
            await supApi(`/tasks/${detail.id}/links`, {
                method: 'POST',
                body: { other_code: code, relation, reason: '手工关联' },
            });
            const relTxt = LINK_RELATION_LABELS[relation] || '等于';
            toast?.(`已关联 ${displayCode(itemObj) || code}（${relTxt}）`);
            await onReloadDetail();
        } catch (err) {
            toast?.(err.message || '绑定关联失败', 'danger');
        }
    };

    const handleChangeRelation = async (lk, nextRel) => {
        if (!nextRel || nextRel === (lk.relation || 'equal') || linkBusyCode) return;
        setLinkBusyCode(lk.code);
        try {
            await supApi(`/tasks/${detail.id}/links`, {
                method: 'POST',
                body: { other_code: lk.code, relation: nextRel, reason: lk.reason || '调整关联关系' },
            });
            toast?.(`已更新为「${LINK_RELATION_LABELS[nextRel] || nextRel}」关系`);
            await onReloadDetail();
        } catch (err) {
            toast?.(err.message || '更新关系失败', 'danger');
        } finally {
            setLinkBusyCode('');
        }
    };

    const handleUnlink = async (lk) => {
        if (linkBusyCode) return;
        setLinkBusyCode(lk.code);
        try {
            await supApi(`/tasks/${detail.id}/links/${encodeURIComponent(lk.code)}`, { method: 'DELETE' });
            toast?.(`已解除关联 ${displayCode(lk)}`);
            await onReloadDetail();
        } catch (err) {
            toast?.(err.message || '解除关联失败', 'danger');
        } finally {
            setLinkBusyCode('');
        }
    };

    return (
        <>
            {!myActionAlreadyShowsHint && mismatchHintLines.length > 0 ? (
                <InlineNotice
                    tone="warn"
                    title="月报进展已提示办结，请同步更新台账状态"
                    testId="sup-mreport-sync-hint"
                >
                    {mismatchHintLines
                        .map(({ line, hint }) => {
                            const dName = line.dept_name || deptNames?.[line.dept_id] || '承办支线';
                            const pLbl = hint.period_label ? `（${hint.period_label}）` : '';
                            return `${dName}${pLbl}：${hint.note || '月报已填报完成'}，请执行人在台账填报单中同步提报 100% / 已完成进入销项签批。`;
                        })
                        .join(' ')}
                </InlineNotice>
            ) : null}

            <section className="sup-section-card" data-testid="sup-overview-card">
                <div className="q-section-head">
                    <span className="q-section-title">基础信息</span>
                </div>

                <div className="sup-kv-grid">
                    {detail.deadline ? (
                        <div>
                            <div className="sup-kv__label">完成时限</div>
                            <div className="sup-kv__val q-mono">{detail.deadline}</div>
                        </div>
                    ) : null}
                    {catFields.issue_leader !== false && hasIssueLeaders ? (
                        <div>
                            <div className="sup-kv__label">任务下达领导</div>
                            <div className="sup-kv__val">{uSerialNames(detail.issue_leaders)}</div>
                        </div>
                    ) : null}
                    {catFields.lead_leader !== false && hasLeadLeaders ? (
                        <div>
                            <div className="sup-kv__label">牵头领导</div>
                            <div className="sup-kv__val">{uSerialNames(detail.lead_leaders)}</div>
                        </div>
                    ) : null}
                    {respDeptNames ? (
                        <div>
                            <div className="sup-kv__label">主办部门</div>
                            <div className="sup-kv__val">{respDeptNames}</div>
                        </div>
                    ) : null}
                    {catFields.coop_depts !== false && coopDeptNames ? (
                        <div style={{ gridColumn: '1 / -1' }}>
                            <div className="sup-kv__label">配合部门</div>
                            <div className="sup-kv__val">{coopDeptNames}</div>
                        </div>
                    ) : null}
                    {catFields.progress_pct !== false && detail.progress_pct != null ? (
                        <div>
                            <div className="sup-kv__label">整体进度</div>
                            <div className="sup-kv__val q-mono">{`${Math.round(detail.progress_pct)}%`}</div>
                        </div>
                    ) : null}
                    {catFields.assign_date !== false && detail.assign_date ? (
                        <div>
                            <div className="sup-kv__label">任务下达时间</div>
                            <div className="sup-kv__val q-mono">{detail.assign_date}</div>
                        </div>
                    ) : null}
                    {catFields.l1_l2_l3 !== false && l1Name ? (
                        <div data-testid="sup-overview-l1">
                            <div className="sup-kv__label">一级分类</div>
                            <div className="sup-kv__val">{l1Name}</div>
                        </div>
                    ) : null}
                    {catFields.l1_l2_l3 !== false && l2Name ? (
                        <div data-testid="sup-overview-l2">
                            <div className="sup-kv__label">二级分类</div>
                            <div className="sup-kv__val">{l2Name}</div>
                        </div>
                    ) : null}
                    {catFields.l1_l2_l3 !== false && l3Name ? (
                        <div data-testid="sup-overview-l3">
                            <div className="sup-kv__label">三级分类</div>
                            <div className="sup-kv__val">{l3Name}</div>
                        </div>
                    ) : null}
                    {customFields.map(({ cf, val }) => (
                        <div key={cf.key}>
                            <div className="sup-kv__label">{cf.label}</div>
                            <div className="sup-kv__val">{val}</div>
                        </div>
                    ))}
                </div>
            </section>

            {(links.length > 0 || canManageLinks) ? (
                <section className="sup-section-card" data-testid="sup-links-card">
                    <div className="q-section-head">
                        <span className="q-section-title">{`关联任务 · ${links.length} 项`}</span>
                        {canManageLinks ? (
                            <Button size="sm" variant="ghost" icon="link" onClick={() => setSimOpen(true)}>
                                添加关联
                            </Button>
                        ) : null}
                    </div>
                    {links.length > 0 ? (
                        <div className="sup-flat-list">
                            {links.map((lk, idx) => {
                                const rel = lk.relation || 'equal';
                                const relLabel = lk.relation_label || LINK_RELATION_LABELS[rel] || '等于';
                                return (
                                    <div
                                        key={lk.code}
                                        className="sup-todo-row sup-stagger-item"
                                        style={{ '--sup-i': idx }}
                                        onClick={() => onOpenOtherTask(lk.task_id)}
                                    >
                                        <div style={{ minWidth: 0, flex: 1 }}>
                                            <div className="q-cell-title" style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
                                                {!canManageLinks ? (
                                                    <Tag tone={rel === 'equal' ? 'brand' : undefined}>{relLabel}</Tag>
                                                ) : null}
                                                <span>{lk.title}</span>
                                            </div>
                                            <div className="q-cell-meta">
                                                <span className="sup-meta-seg q-mono">{displayCode(lk)}</span>
                                                <span className="sup-meta-seg">
                                                    <StatusDot
                                                        tone={lk.stage === 'archived' ? 'done' : 'active'}
                                                        label={lk.status || '推进中'}
                                                    />
                                                </span>
                                                {lk.latest?.progress_pct != null ? (
                                                    <span className="sup-meta-seg q-mono">{`${Math.round(lk.latest.progress_pct)}%`}</span>
                                                ) : null}
                                                {lk.latest?.progress_note ? (
                                                    <span className="sup-meta-seg">{lk.latest.progress_note}</span>
                                                ) : null}
                                            </div>
                                        </div>
                                        {canManageLinks ? (
                                            <div
                                                style={{ display: 'flex', alignItems: 'center', gap: 6, flexShrink: 0 }}
                                                onClick={(e) => e.stopPropagation()}
                                            >
                                                <Combobox
                                                    inline
                                                    value={rel}
                                                    disabled={linkBusyCode === lk.code}
                                                    onChange={(v) => handleChangeRelation(lk, v)}
                                                    options={LINK_RELATION_OPTIONS.map((o) => ({
                                                        value: o.value,
                                                        label: LINK_RELATION_LABELS[o.value],
                                                    }))}
                                                    testId={`sup-link-rel-${lk.code}`}
                                                />
                                                <IconButton
                                                    icon="unlink"
                                                    label="解除关联"
                                                    size="sm"
                                                    disabled={linkBusyCode === lk.code}
                                                    onClick={() => handleUnlink(lk)}
                                                />
                                            </div>
                                        ) : null}
                                    </div>
                                );
                            })}
                        </div>
                    ) : (
                        <div className="q-subtle">暂无关联任务（支持设置「等于 / 包含 / 被包含」关系）</div>
                    )}
                </section>
            ) : null}

            {simOpen ? (
                <SimilarSearchModal
                    open={simOpen}
                    taskId={detail.id}
                    selectedCodes={links.map((l) => l.code)}
                    onSelectCode={async (cd, itemObj, relation) => {
                        await handleBindLink(cd, itemObj, relation);
                        setSimOpen(false);
                    }}
                    onClose={() => setSimOpen(false)}
                />
            ) : null}
        </>
    );
}
