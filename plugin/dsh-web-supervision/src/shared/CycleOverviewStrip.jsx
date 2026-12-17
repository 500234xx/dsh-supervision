// 全仓共享总览指标条（款式 ②：居中骑缝悬浮胶囊桥「本周 | 全量」+ 轻描边连体双格 + 外侧无框超期/全部指标）
import React from 'react';
import { formatWeekRangeLabel } from '../lib/helpers.js';

export function CycleOverviewStrip({
    timeScope = 'week',
    onTimeScopeChange,
    weekStart = '',
    weekEnd = '',
    activeKey = null,
    pendingTaskCount = 0,
    pendingItemCount = 0,
    expiredTaskCount = 0,
    pendingSub = '',
    dueDone = 0,
    dueTotal = 0,
    duePendingInDue = 0,
    dueLoaded = true,
    overdueCount = 0,
    overdueSub = '主办超期未完结',
    totalCount = 0,
    totalSub = '',
    onSelectPending,
    onSelectDue,
    onSelectOverdue,
    onSelectTotal,
    testIds = {},
}) {
    const isAll = timeScope === 'all';
    const scopePrefix = isAll ? '全量' : '本周';
    const weekRange = formatWeekRangeLabel(weekStart, weekEnd);

    const effTotal = Math.max(0, Number(dueTotal || 0));
    const effDone = Math.min(effTotal, Math.max(0, Number(dueDone || 0)));
    const effUndue = Math.max(0, effTotal - effDone);
    const effPendingInDue = Math.min(effUndue, Math.max(0, Number(duePendingInDue || 0)));
    const effOtherUndue = Math.max(0, effUndue - effPendingInDue);
    const pct = effTotal > 0 ? Math.round((effDone * 100) / effTotal) : 0;
    const donePct = effTotal > 0 ? (effDone * 100) / effTotal : 0;
    const pendPct = effTotal > 0 ? (effPendingInDue * 100) / effTotal : 0;

    const effExpired = Math.max(0, Number(expiredTaskCount || 0));
    const hasMultiBranchPending = pendingItemCount > pendingTaskCount && pendingTaskCount > 0;
    const resolvedPendingSub = hasMultiBranchPending
        ? `${pendingTaskCount} 个任务（含 ${pendingItemCount} 条支线待办）`
        : pendingSub || (pendingTaskCount > 0 ? '点击按任务逐项或一键处理' : '当前已全部清零');

    return (
        <div className="sup-overview-strip" data-testid={testIds.strip || 'sup-overview-strip'}>
            {/* 左侧连体卡：居中骑缝悬浮胶囊桥「本周 MM/DD–DD | 全量」+ 轻描边双格 */}
            <div className="sup-cycle-group">
                <div
                    className="sup-cycle-bridge"
                    role="tablist"
                    aria-label="统计周期切换"
                    data-testid={testIds.scope || 'sup-cycle-time-scope'}
                >
                    <button
                        type="button"
                        role="tab"
                        aria-selected={!isAll}
                        className="sup-cycle-bridge__btn"
                        data-active={!isAll ? 'true' : 'false'}
                        data-testid={testIds.scopeWeek || 'sup-cycle-scope-week'}
                        onClick={() => onTimeScopeChange?.('week')}
                    >
                        <span>本周</span>
                        {weekRange ? <span className="sup-cycle-bridge__meta q-mono">{weekRange}</span> : null}
                    </button>
                    <button
                        type="button"
                        role="tab"
                        aria-selected={isAll}
                        className="sup-cycle-bridge__btn"
                        data-active={isAll ? 'true' : 'false'}
                        data-testid={testIds.scopeAll || 'sup-cycle-scope-all'}
                        onClick={() => onTimeScopeChange?.('all')}
                    >
                        <span>全量</span>
                    </button>
                </div>

                <div className="sup-cycle-pair">
                    <button
                        type="button"
                        className="sup-cycle-slot sup-cycle-slot--pending"
                        data-active={activeKey === 'todo' ? 'true' : 'false'}
                        data-tone={pendingTaskCount > 0 ? 'warn' : 'brand'}
                        data-expired={effExpired > 0 ? 'true' : undefined}
                        data-testid={testIds.pending || 'sup-kpi-pending'}
                        onClick={onSelectPending}
                    >
                        <div className="sup-cycle-slot__head">
                            <span className="sup-cycle-slot__label">待我处理</span>
                            {effExpired > 0 ? (
                                <span
                                    className="sup-cycle-pill"
                                    data-tone="danger"
                                    data-testid={testIds.expired || 'sup-kpi-expired-badge'}
                                >
                                    {`已过期任务 ${effExpired} 个`}
                                </span>
                            ) : (
                                <span
                                    className="sup-cycle-pill"
                                    data-tone={pendingTaskCount > 0 ? 'warn' : 'brand'}
                                >
                                    {pendingTaskCount > 0 ? '已到我这里' : '已清零'}
                                </span>
                            )}
                        </div>
                        <div className="sup-cycle-slot__figure">
                            <span
                                className="sup-cycle-slot__num q-mono"
                                data-tone={pendingTaskCount > 0 ? 'warn' : 'brand'}
                            >
                                {pendingTaskCount}
                            </span>
                            <span className="sup-cycle-slot__unit">个任务</span>
                        </div>
                        <div className="sup-cycle-slot__sub" title={resolvedPendingSub}>
                            {resolvedPendingSub}
                        </div>
                    </button>

                    <button
                        type="button"
                        className="sup-cycle-slot sup-cycle-slot--due"
                        data-active={activeKey === 'cycle' ? 'true' : 'false'}
                        data-testid={testIds.due || 'sup-kpi-due'}
                        onClick={onSelectDue}
                    >
                        <div className="sup-cycle-slot__head">
                            <span className="sup-cycle-slot__label">{`${scopePrefix}已办 / 应办`}</span>
                            <span className="sup-cycle-slot__pct q-mono">
                                {dueLoaded ? `${pct}%` : '…'}
                            </span>
                        </div>
                        <div className="sup-cycle-slot__figure">
                            <span
                                className="sup-cycle-slot__num q-mono"
                                data-tone={
                                    !dueLoaded ? 'neutral' : effUndue > 0 ? 'warn' : 'brand'
                                }
                            >
                                {dueLoaded ? `${effDone}/${effTotal}` : '…'}
                            </span>
                            {!isAll && weekRange ? (
                                <span className="sup-cycle-slot__unit q-mono">{weekRange}</span>
                            ) : null}
                        </div>
                        <div className="sup-cycle-progress">
                            <div className="sup-cycle-bar" aria-hidden="true">
                                <span
                                    className="sup-cycle-bar__seg sup-cycle-bar__seg--done"
                                    style={{ width: `${donePct}%` }}
                                />
                                <span
                                    className="sup-cycle-bar__seg sup-cycle-bar__seg--pending"
                                    style={{ width: `${pendPct}%` }}
                                />
                            </div>
                            <div className="sup-cycle-legend q-mono">
                                {!dueLoaded ? (
                                    <span className="sup-cycle-legend__item">
                                        {`统计${scopePrefix}应办中…`}
                                    </span>
                                ) : effTotal === 0 ? (
                                    <span className="sup-cycle-legend__item">
                                        {`${scopePrefix}暂无应办任务`}
                                    </span>
                                ) : (
                                    <>
                                        <span className="sup-cycle-legend__item">
                                            <i className="sup-cycle-dot sup-cycle-dot--done" />
                                            {`已办 ${effDone}`}
                                        </span>
                                        {effPendingInDue > 0 ? (
                                            <span className="sup-cycle-legend__item sup-cycle-legend__item--warn">
                                                <i className="sup-cycle-dot sup-cycle-dot--pending" />
                                                {`待我 ${effPendingInDue}`}
                                            </span>
                                        ) : null}
                                        {effOtherUndue > 0 ? (
                                            <span className="sup-cycle-legend__item">
                                                <i className="sup-cycle-dot sup-cycle-dot--other" />
                                                {`推进待交 ${effOtherUndue}`}
                                            </span>
                                        ) : null}
                                    </>
                                )}
                            </div>
                        </div>
                    </button>
                </div>
            </div>

            {/* 右侧无框轻量独立指标区：超期任务 | 全部任务（明确落在周期连体卡之外） */}
            <div className="sup-overview-side">
                <button
                    type="button"
                    className="sup-side-card sup-side-card--warn"
                    data-active={activeKey === 'risk' ? 'true' : 'false'}
                    data-testid={testIds.overdue || 'sup-kpi-overdue'}
                    onClick={onSelectOverdue}
                >
                    <span className="sup-cycle-slot__label">超期任务</span>
                    <div className="sup-cycle-slot__figure">
                        <span
                            className="sup-cycle-slot__num q-mono"
                            data-tone={overdueCount > 0 ? 'warn' : 'neutral'}
                        >
                            {overdueCount}
                        </span>
                    </div>
                    <span className="sup-cycle-slot__sub">{overdueSub}</span>
                </button>

                <button
                    type="button"
                    className="sup-side-card"
                    data-active={activeKey === 'all' || activeKey === 'ledger' ? 'true' : 'false'}
                    data-testid={testIds.total || 'sup-kpi-total'}
                    onClick={onSelectTotal}
                >
                    <span className="sup-cycle-slot__label">全部任务</span>
                    <div className="sup-cycle-slot__figure">
                        <span className="sup-cycle-slot__num q-mono" data-tone="brand">
                            {totalCount}
                        </span>
                    </div>
                    <span className="sup-cycle-slot__sub q-mono">{totalSub}</span>
                </button>
            </div>
        </div>
    );
}
