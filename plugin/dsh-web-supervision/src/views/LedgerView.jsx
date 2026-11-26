// 智慧督办 2.0 督办台账总视图：四格统计卡、AI 质检「需要关注」预警条、5大+自定义类别胶囊与幂等 Excel 导出
import React from 'react';
import { API } from '../constants.js';
import { CleanTaskTable, Pill, applyFilters } from '../components/primitives.jsx';
import { TodosBlock } from './TodoView.jsx';

export function LedgerView({
    t, me, cats, tasks, todos, stats, attention, pendingImports, onResumeImport,
    deptNames, today, statF, setStatF, fCat, setFCat, fDept, fStatus, ledgerKw,
    renderFilterBar, todosProps, onPickTask,
}) {
    const enabledCats = (cats || []).filter((c) => c.enabled);
    const baseFiltered = applyFilters(tasks || [], statF, stats, fDept, fStatus).filter((tk) => {
        const q = ledgerKw.trim().toLowerCase();
        return !q || `${tk.code || ''} ${tk.title || ''} ${tk.l1_cat || ''} ${tk.l2_cat || ''} ${tk.l3_cat || ''} ${tk.progress || ''}`.toLowerCase().includes(q);
    });
    const shownTasks = baseFiltered.filter((tk) => !fCat || String(tk.category_id) === String(fCat));
    const exportHref = fCat ? `${API}/export/tasks?category_id=${fCat}` : `${API}/export/tasks`;

    return (
        <div data-testid="sup-view-body-ledger">
            {stats && (
                <div className="dws-stats" data-testid="sup-stats">
                    {[
                        ['active', '在办事项（编号去重）', stats.counts.active, ''],
                        ['overdue', '主办超期预警', stats.counts.overdue, stats.counts.overdue > 0 ? 'bad' : ''],
                        ['due', '临期（本周 / 本月）', `${stats.counts.due_week} / ${stats.counts.due_month}`, stats.counts.due_week > 0 ? 'warn' : ''],
                        ['todo', '我的待办', stats.counts.todo, stats.counts.todo > 0 ? 'warn' : ''],
                    ].map(([k, label, n, tone]) => (
                        <button key={k} type="button"
                            data-testid={`sup-stat-${k}`}
                            onClick={() => setStatF(statF === k ? null : k)}
                            className={`dws-stat ${statF === k ? 'on' : ''}`}>
                            <span className={`dws-stat-num ${tone}`}>{n}</span>
                            <span className="dws-stat-label">{label}</span>
                        </button>
                    ))}
                </div>
            )}

            <TodosBlock {...todosProps} items={todos} collapsible={true} />

            {/* 督办专责专属：待核对确认入库的 AI 纪要/Excel 导入候选批次 */}
            {me?.inspector && Array.isArray(pendingImports) && pendingImports.length > 0 && (
                <div className="dws-notice-bar" data-testid="sup-pending-imports-bar">
                    <Pill tone="info">待核对立项 {pendingImports.length}</Pill>
                    <span style={{ fontWeight: 500, color: '#14201E' }}>
                        存在未确认发布的导入立项批次（{pendingImports[0].filename} 等），待核定「是否纳入督办」后正式下发
                    </span>
                    <span style={{ flex: 1 }} />
                    <button type="button" className="dws-mini pri"
                        data-testid={`sup-resume-import-${pendingImports[0].id}`}
                        onClick={() => onResumeImport && onResumeImport(pendingImports[0].id)}>
                        打开核对并发布
                    </button>
                </div>
            )}

            {/* 督办专责专属：AI 填报三类异常质检「需要关注」提醒栏 */}
            {me?.inspector && Array.isArray(attention) && attention.length > 0 && (
                <div data-testid="sup-attention" className="dws-attn">
                    <div className="dws-attn-title">
                        <span>⚠️ 需要关注 · AI 填报质检风险提示（{attention.length} 项）</span>
                    </div>
                    <div style={{ display: 'flex', flexDirection: 'column', gap: 5, marginTop: 6 }}>
                        {attention.slice(0, 5).map((a) => (
                            <div key={a.report_id} className="dws-row"
                                style={{ display: 'flex', alignItems: 'center', gap: 8, padding: '4px 6px', borderRadius: 6 }}
                                onClick={() => {
                                    const tk = (tasks || []).find((x) => x.id === a.task_id) || { id: a.task_id, code: a.code, title: a.title };
                                    onPickTask(tk);
                                }}>
                                <span className="dws-code">{a.code}</span>
                                <Pill tone={a.branch_kind === 'coop' ? 'muted' : 'info'}>
                                    {a.branch_kind === 'coop' ? '配合' : '主办'}·{a.dept_name}
                                </Pill>
                                <span style={{ fontWeight: 500 }}>{a.title}</span>
                                <span style={{ color: '#C43228', fontSize: 12 }}>— {a.note}</span>
                            </div>
                        ))}
                    </div>
                </div>
            )}

            <div className="dws-card">
                <div className="dws-card-head static" style={{ gap: 10 }}>
                    <div className="dws-cat-tabs" data-testid="sup-cat-tabs">
                        <button type="button"
                            className={`dws-cat-tab ${!fCat ? 'on' : ''}`}
                            onClick={() => setFCat('')}>
                            <span>全部事项</span>
                            <span className="dws-cat-tab-n">{baseFiltered.length}</span>
                        </button>
                        {enabledCats.map((c) => {
                            const cnt = baseFiltered.filter((x) => x.category_id === c.id).length;
                            return (
                                <button key={c.id} type="button"
                                    data-testid={`sup-cat-${c.id}`}
                                    className={`dws-cat-tab ${String(fCat) === String(c.id) ? 'on' : ''}`}
                                    onClick={() => setFCat(String(fCat) === String(c.id) ? '' : String(c.id))}>
                                    <span>{c.name}</span>
                                    <span className="dws-cat-tab-n">{cnt}</span>
                                </button>
                            );
                        })}
                    </div>
                    <span style={{ flex: 1 }} />
                    {renderFilterBar(true)}
                    {me?.inspector && (
                        <a data-testid="sup-export-ledger"
                            href={exportHref}
                            className="dws-mini" style={{ textDecoration: 'none' }}>
                            ⬇ {t('exportLedger')}
                        </a>
                    )}
                </div>
                <CleanTaskTable
                    tasks={shownTasks}
                    deptNames={deptNames}
                    cats={cats}
                    today={today}
                    showCat={!fCat}
                    onPickTask={onPickTask} />
            </div>
        </div>
    );
}
