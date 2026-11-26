// 通用差异化分类折叠批量签批手风琴（供 TodoView 与驾驶舱 WeeklyDueDrawer 统一复用，消除重复实现）
import React, { useMemo, useState } from 'react';
import { api } from '../api.js';

export function CategoryStepAccordion({
    cats,
    groups,
    rates,
    deptNames,
    defaultOpenFn,
    alwaysShowRate = false,
    groupTestIdPrefix = 'sup-approve-group',
    batchTestIdPrefix = 'sup-approve-batch',
    rateTestIdPrefix,
    fallbackTitle = '督办审批事项',
    getStepId,
    getCode,
    getDeptLabel,
    needsScoring,
    renderRow,
    onActed,
}) {
    const [closed, setClosed] = useState({});
    const [busy, setBusy] = useState(false);
    const [err, setErr] = useState(null);

    const catById = useMemo(() => new Map((cats || []).map((c) => [c.id, c])), [cats]);

    const approveOne = async (stepId) => {
        setBusy(true);
        setErr(null);
        try {
            await api(`/steps/${stepId}`, {
                method: 'POST',
                body: JSON.stringify({ action: 'approve' }),
            });
            if (onActed) onActed();
        } catch (e) {
            setErr(e.message);
        } finally {
            setBusy(false);
        }
    };

    const batchApprove = async (rows) => {
        setBusy(true);
        setErr(null);
        const failed = [];
        for (const row of rows) {
            const code = getCode ? getCode(row) : (row.code || '');
            if (needsScoring && needsScoring(row)) {
                failed.push(`${code}: 办结销项需逐单四档打分`);
                continue;
            }
            const stepId = getStepId ? getStepId(row) : row.step_id;
            try {
                await api(`/steps/${stepId}`, {
                    method: 'POST',
                    body: JSON.stringify({ action: 'approve' }),
                });
            } catch (e) {
                failed.push(`${code}: ${e.message}`);
            }
        }
        if (failed.length) setErr(`以下事项需逐条处理：${failed.join('；')}`);
        setBusy(false);
        if (onActed) onActed();
    };

    return (
        <div>
            {err && <div className="dws-err">{err}</div>}
            {(groups || []).map(([cid, rows]) => {
                const cat = catById.get(cid);
                const isWeekly = cat?.config?.default_freq === 'weekly' || (cat?.name || '').includes('周月会');
                const defaultOpen = defaultOpenFn ? defaultOpenFn(cat, isWeekly) : true;
                const isOpen = closed[cid] === undefined ? defaultOpen : !closed[cid];
                const rInfo = (rates || {})[cid] || (rates || {})[String(cid)];
                const rPct = rInfo && rInfo.total > 0 ? Math.round((rInfo.reported * 100) / rInfo.total) : null;
                const showRate = rPct !== null && (alwaysShowRate || !isWeekly);
                const deptSummary = [
                    ...new Set(
                        rows
                            .map((r) => (getDeptLabel ? getDeptLabel(r) : (r.dept_name || deptNames?.[r.dept_id])))
                            .filter(Boolean),
                    ),
                ].slice(0, 4).join('、');

                return (
                    <div key={cid} className="dws-approve-group" data-testid={`${groupTestIdPrefix}-${cid}`}>
                        <div className="dws-approve-head"
                            onClick={() => setClosed({ ...closed, [cid]: isOpen })}>
                            <span className="dws-caret">{isOpen ? '▾' : '▸'}</span>
                            <b>{cat?.name || fallbackTitle}</b>
                            {showRate && (
                                <span
                                    className="dws-rate"
                                    data-testid={rateTestIdPrefix ? `${rateTestIdPrefix}-${cid}` : undefined}>
                                    上报率 {rPct}%（{rInfo.reported}/{rInfo.total}）
                                </span>
                            )}
                            {deptSummary && (
                                <span className="dws-muted" style={{ fontSize: 12 }}>
                                    涉及：{deptSummary}
                                </span>
                            )}
                            <span className="dws-count">{rows.length} 件待审</span>
                            <span style={{ flex: 1 }} />
                            <button
                                type="button"
                                className="dws-mini pri"
                                disabled={busy}
                                data-testid={`${batchTestIdPrefix}-${cid}`}
                                onClick={(e) => { e.stopPropagation(); batchApprove(rows); }}>
                                收齐一键批量通过
                            </button>
                        </div>
                        {isOpen && (
                            <div style={{ marginTop: 6 }}>
                                {rows.map((row) => renderRow(row, { busy, approveOne }))}
                            </div>
                        )}
                    </div>
                );
            })}
        </div>
    );
}
