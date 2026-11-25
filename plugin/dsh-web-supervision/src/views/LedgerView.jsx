// 督办台账视图：四格统计卡、AI 质检预警条、顶部分类胶囊与五列清爽总表
import React from 'react';
import { API } from '../constants.js';
import { CleanTaskTable, applyFilters } from '../components/primitives.jsx';
import { TodosBlock } from './TodoView.jsx';

export function LedgerView({
    t, me, cats, tasks, todos, stats, attention, deptNames, today,
    statF, setStatF, fCat, setFCat, fDept, fStatus, ledgerKw,
    renderFilterBar, todosProps, onPickTask,
}) {
    const enabledCats = cats.filter((c) => c.enabled);
    const baseFiltered = applyFilters(tasks, statF, stats, fDept, fStatus).filter((tk) => {
        const q = ledgerKw.trim().toLowerCase();
        return !q || `${tk.code || ''} ${tk.title || ''} ${tk.progress || ''}`.toLowerCase().includes(q);
    });
    const shownTasks = baseFiltered.filter((tk) => !fCat || String(tk.category_id) === String(fCat));
    const exportHref = fCat ? `${API}/export/tasks?category_id=${fCat}` : (enabledCats[0] ? `${API}/export/tasks?category_id=${enabledCats[0].id}` : null);
    return (
        <div data-testid="sup-view-body-ledger">
            {stats && (
                <div className="dws-stats" data-testid="sup-stats">
                    {[
                        ['active', '在办事项', stats.counts.active, ''],
                        ['overdue', '超期预警', stats.counts.overdue, stats.counts.overdue > 0 ? 'bad' : ''],
                        ['due', '临期（周 / 月）', `${stats.counts.due_week}/${stats.counts.due_month}`, stats.counts.due_week > 0 ? 'warn' : ''],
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

            {me?.inspector && Array.isArray(attention) && attention.length > 0 && (
                <div data-testid="sup-attention" className="dws-attn" style={{ padding: '9px 14px' }}>
                    <div className="dws-attn-title">
                        <span>填报质检提示（{attention.length} 项）</span>
                        <span className="dws-muted" style={{ fontWeight: 400, fontSize: 12 }}>
                            {attention.slice(0, 2).map((a) => `${a.title}`).join('；')}
                        </span>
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
                    {me?.inspector && exportHref && (
                        <a data-testid="sup-export-ledger"
                            href={exportHref}
                            className="dws-mini" style={{ textDecoration: 'none' }}>
                            {t('exportLedger')}
                        </a>
                    )}
                </div>
                <CleanTaskTable tasks={shownTasks} deptNames={deptNames} cats={cats}
                    today={today} showCat={!fCat} onPickTask={onPickTask} />
            </div>
        </div>
    );
}
