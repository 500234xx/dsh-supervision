import React, { useState } from 'react';
import { Button, IconButton, InlineNotice, StatusDot, useToast } from '@dsh-web/ui';
import { supApi } from '../../../app/api.js';
import { useSupData } from '../../../app/DataProvider.jsx';
import { displayCode, uName, uSerialNames } from '../../../lib/helpers.js';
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

export function OverviewSection({ detail, isInspector, canManageLinks, onOpenOtherTask, onReloadDetail }) {
    const toast = useToast();
    const { deptNames } = useSupData();
    const [simOpen, setSimOpen] = useState(false);
    const [linkBusyCode, setLinkBusyCode] = useState('');

    const formatExtraVal = (cf, rawVal) => {
        if (rawVal == null || rawVal === '') return '—';
        if (cf.type === 'user') return uName(rawVal);
        if (cf.type === 'dept') return deptNames?.[rawVal] || deptNames?.[Number(rawVal)] || String(rawVal);
        return String(rawVal);
    };

    const catFields = detail.category_config?.fields || {};
    const customFields = detail.category_config?.custom_fields || [];
    const cls = [detail.l1_name, detail.l2_name, detail.l3_name].filter(Boolean).join(' / ');
    const links = detail.links || [];
    const respDeptNames = (detail.resp_lines || [])
        .map((l) => l.dept_name || deptNames?.[l.dept_id])
        .filter(Boolean)
        .join('、');
    const coopDeptNames = (detail.coop_lines || [])
        .map((l) => l.dept_name || deptNames?.[l.dept_id])
        .filter(Boolean)
        .join('、');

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

    const handleBindLink = async (code, itemObj) => {
        try {
            await supApi(`/tasks/${detail.id}/links`, {
                method: 'POST',
                body: { other_code: code, reason: '手工关联' },
            });
            toast?.(`已绑定关联任务 ${displayCode(itemObj) || code}`);
            await onReloadDetail();
        } catch (err) {
            toast?.(err.message || '绑定关联失败', 'danger');
        }
    };

    const handleUnlink = async (lk) => {
        if (linkBusyCode) return;
        setLinkBusyCode(lk.code);
        try {
            await supApi(`/tasks/${detail.id}/links/${encodeURIComponent(lk.code)}`, { method: 'DELETE' });
            toast?.(`已解除关联任务 ${displayCode(lk)}`);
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
                    title="周月报进展已提示办结，请同步更新台账状态"
                    testId="sup-mreport-sync-hint"
                >
                    {mismatchHintLines
                        .map(({ line, hint }) => {
                            const dName = line.dept_name || deptNames?.[line.dept_id] || '承办支线';
                            const pLbl = hint.period_label ? `（${hint.period_label}）` : '';
                            return `${dName}${pLbl}：${hint.note || '周月报已填报完成'}，请执行人在台账填报单中同步提报 100% / 已完成进入销项签批。`;
                        })
                        .join(' ')}
                </InlineNotice>
            ) : null}

            <section className="sup-section-card" data-testid="sup-overview-card">
                <div className="q-section-head">
                    <span className="q-section-title">基础信息</span>
                </div>

                <div className="sup-kv-grid">
                    {isInspector && catFields.l1_l2_l3 !== false && cls ? (
                        <div>
                            <div className="sup-kv__label">三级业务分类</div>
                            <div className="sup-kv__val">{cls}</div>
                        </div>
                    ) : null}
                    {catFields.assign_date !== false ? (
                        <div>
                            <div className="sup-kv__label">交办时间</div>
                            <div className="sup-kv__val q-mono">{detail.assign_date || '—'}</div>
                        </div>
                    ) : null}
                    <div>
                        <div className="sup-kv__label">完成时限</div>
                        <div className="sup-kv__val q-mono">{detail.deadline || '—'}</div>
                    </div>
                    <div>
                        <div className="sup-kv__label">主办部门</div>
                        <div className="sup-kv__val">{respDeptNames || '—'}</div>
                    </div>
                    {catFields.coop_depts !== false ? (
                        <div>
                            <div className="sup-kv__label">配合部门</div>
                            <div className="sup-kv__val">{coopDeptNames || '—'}</div>
                        </div>
                    ) : null}
                    {catFields.lead_leader !== false ? (
                        <div>
                            <div className="sup-kv__label">牵头领导</div>
                            <div className="sup-kv__val">{uSerialNames(detail.lead_leaders)}</div>
                        </div>
                    ) : null}
                    {catFields.issue_leader !== false ? (
                        <div>
                            <div className="sup-kv__label">任务下达领导</div>
                            <div className="sup-kv__val">{uSerialNames(detail.issue_leaders)}</div>
                        </div>
                    ) : null}
                    {catFields.progress_pct !== false ? (
                        <div>
                            <div className="sup-kv__label">主办整体进度</div>
                            <div className="sup-kv__val">
                                {detail.progress_pct != null ? `${Math.round(detail.progress_pct)}%` : '—'}
                                {detail.coop_progress_pct != null ? (
                                    <span className="q-subtle" style={{ marginLeft: 8 }}>
                                        {`（配合 ${Math.round(detail.coop_progress_pct)}%）`}
                                    </span>
                                ) : null}
                            </div>
                        </div>
                    ) : null}
                    {customFields.map((cf) => (
                        <div key={cf.key}>
                            <div className="sup-kv__label">{cf.label}</div>
                            <div className="sup-kv__val">{formatExtraVal(cf, detail.extra?.[cf.key])}</div>
                        </div>
                    ))}
                </div>
            </section>

            {(links.length > 0 || canManageLinks) ? (
                <section className="sup-section-card" data-testid="sup-links-card">
                    <div className="q-section-head">
                        <span className="q-section-title">{`关联同源任务 · ${links.length} 项`}</span>
                        {canManageLinks ? (
                            <Button size="sm" variant="ghost" icon="link" onClick={() => setSimOpen(true)}>
                                添加关联
                            </Button>
                        ) : null}
                    </div>
                    {links.length > 0 ? (
                        <div className="sup-flat-list">
                            {links.map((lk, idx) => (
                                <div
                                    key={lk.code}
                                    className="sup-todo-row sup-stagger-item"
                                    style={{ '--sup-i': idx }}
                                    onClick={() => onOpenOtherTask(lk.task_id)}
                                >
                                    <div style={{ minWidth: 0, flex: 1 }}>
                                        <div className="q-cell-title">{lk.title}</div>
                                        <div className="q-cell-meta">
                                            <span className="sup-meta-seg q-mono">{displayCode(lk)}</span>
                                            <span className="sup-meta-seg">
                                                <StatusDot
                                                    tone={lk.stage === 'archived' ? 'done' : 'active'}
                                                    label={lk.status || '推进中'}
                                                />
                                            </span>
                                            {lk.latest?.progress_note ? (
                                                <span className="sup-meta-seg">{lk.latest.progress_note}</span>
                                            ) : null}
                                        </div>
                                    </div>
                                    {canManageLinks ? (
                                        <div onClick={(e) => e.stopPropagation()}>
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
                            ))}
                        </div>
                    ) : (
                        <div className="q-subtle">尚未绑定同源关联任务，绑定后支持填报一键同步更新。</div>
                    )}
                </section>
            ) : null}

            {simOpen ? (
                <SimilarSearchModal
                    open={simOpen}
                    taskId={detail.id}
                    selectedCodes={links.map((l) => l.code)}
                    onSelectCode={async (cd, itemObj) => {
                        await handleBindLink(cd, itemObj);
                        setSimOpen(false);
                    }}
                    onClose={() => setSimOpen(false)}
                />
            ) : null}
        </>
    );
}
