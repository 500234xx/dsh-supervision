// 两级领导驾驶舱视图与悬浮督办智能问答（FloatingQA）
import React, { useEffect, useRef, useState } from 'react';
import { api } from '../api.js';
import { STATUS_TONES, uName } from '../constants.js';
import { Button, EChart, Pill } from '../components/primitives.jsx';

function renderQaInline(text) {
    const parts = String(text || '').split(/(\*\*[^*]+\*\*)/g);
    return parts.map((p, i) => (p.startsWith('**') && p.endsWith('**')
        ? <strong key={i} style={{ color: '#0E3F37' }}>{p.slice(2, -2)}</strong>
        : <React.Fragment key={i}>{p}</React.Fragment>));
}

// 右下角督办智能问答浮窗（替代占满页面的内嵌问答卡）
export function FloatingQA({ tasks, scopeLabel, onPickTask }) {
    const [open, setOpen] = useState(false);
    const [q, setQ] = useState('');
    const [busy, setBusy] = useState(false);
    const [res, setRes] = useState(null);
    const [err, setErr] = useState(null);
    const presets = [
        '本月到期未完成的重点任务有哪些？',
        '各部门办结率排名及超期情况汇总',
        '本周需要重点督办与协调的事项',
    ];
    const ask = async (question) => {
        const text = (question ?? q).trim();
        if (!text || busy) return;
        setQ(text);
        setBusy(true);
        setErr(null);
        try {
            const b = await api('/cockpit/qa', {
                method: 'POST',
                body: JSON.stringify({ question: text }),
            });
            setRes({ question: text, ...b });
        } catch (e) {
            setErr(e.message || '问答请求失败');
        } finally {
            setBusy(false);
        }
    };
    const renderAnswer = (ans) => {
        const lines = String(ans || '').split('\n').filter((l) => l.trim() !== '');
        const blocks = [];
        let list = [];
        const flush = () => {
            if (list.length) {
                blocks.push(<ul key={`ul-${blocks.length}`}>{list.map((it, idx) => (
                    <li key={idx}>{renderQaInline(it)}</li>
                ))}</ul>);
                list = [];
            }
        };
        for (const raw of lines) {
            const line = raw.trim();
            if (/^#{1,4}\s+/.test(line)) {
                flush();
                blocks.push(
                    <div key={`h-${blocks.length}`} style={{ fontWeight: 600, color: '#111B19', margin: '6px 0 3px', fontSize: 13 }}>
                        {renderQaInline(line.replace(/^#{1,4}\s+/, ''))}
                    </div>,
                );
            } else if (/^[-•*]\s+/.test(line)) {
                list.push(line.replace(/^[-•*]\s+/, ''));
            } else {
                flush();
                blocks.push(<p key={`p-${blocks.length}`} style={{ margin: '4px 0' }}>{renderQaInline(line)}</p>);
            }
        }
        flush();
        return blocks;
    };
    return (
        <>
            <button type="button"
                className={`dws-qa-fab ${open ? 'open' : ''}`}
                data-testid="sup-qa-fab"
                onClick={() => setOpen(!open)}>
                <span style={{ fontSize: 14 }}>{open ? '✕' : '✦'}</span>
                <span>{open ? '收起问答' : '督办问答'}</span>
            </button>
            {open && (
                <div className="dws-qa-pop" data-testid="sup-cockpit-qa">
                    <div className="dws-qa-hd">
                        <div>
                            <div className="dws-chart-title">
                                <span className="dws-chart-dot" />
                                督办智能问答
                            </div>
                            <div className="dws-muted" style={{ fontSize: 11.5, marginTop: 2 }}>
                                {scopeLabel || '按当前可见范围实时查数，不跳转页面'}
                            </div>
                        </div>
                        <button type="button" className="dws-mini" onClick={() => setOpen(false)}>✕</button>
                    </div>
                    <div className="dws-qa-body">
                        <div className="dws-qa-presets">
                            {presets.map((p, idx) => (
                                <button key={idx} type="button" className="dws-qa-preset"
                                    data-testid={`sup-qa-preset-${idx}`}
                                    disabled={busy}
                                    onClick={() => ask(p)}>{p}</button>
                            ))}
                        </div>
                        {err && <div className="dws-err" style={{ margin: 0 }}>{err}</div>}
                        {busy && !res && (
                            <div className="dws-info" style={{ margin: 0 }}>正在检索督办台账并生成解答…</div>
                        )}
                        {res && (
                            <div className="dws-qa-ans" data-testid="sup-qa-answer">
                                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 4, fontSize: 11.5, color: '#5A6966' }}>
                                    <span>问：{res.question}</span>
                                    <button type="button" className="dws-mini" style={{ height: 22, padding: '0 7px' }} onClick={() => setRes(null)}>清空</button>
                                </div>
                                {renderAnswer(res.answer)}
                                {(res.related_tasks || []).length > 0 && (
                                    <div className="dws-qa-tasks" data-testid="sup-qa-tasks">
                                        {res.related_tasks.map((rt) => (
                                            <button key={rt.id} type="button" className="dws-qa-task"
                                                style={rt.overdue ? { borderColor: '#E9B1AD' } : undefined}
                                                onClick={() => {
                                                    const full = (tasks || []).find((x) => x.id === rt.id) || rt;
                                                    onPickTask(full);
                                                }}>
                                                <span className="dws-code">{rt.code}</span>
                                                <span className="dws-qa-task-t" title={rt.title}>{rt.title}</span>
                                                {rt.overdue && <Pill tone="danger">超期</Pill>}
                                            </button>
                                        ))}
                                    </div>
                                )}
                            </div>
                        )}
                        {!res && !busy && !err && (
                            <div className="dws-muted" style={{ fontSize: 12, padding: '6px 2px', lineHeight: 1.6 }}>
                                点击上方快捷问题或直接提问，系统将实时汇总超期预警、部门办结率及具体事项进展。
                            </div>
                        )}
                    </div>
                    <div className="dws-qa-foot">
                        <form className="dws-qa-form" onSubmit={(e) => { e.preventDefault(); ask(); }}>
                            <input className="dws-in" data-testid="sup-qa-input"
                                placeholder="输入问题，如：通信建设中心有哪些超期任务？"
                                value={q} onChange={(e) => setQ(e.target.value)} />
                            <Button variant="primary" disabled={busy || !q.trim()}
                                data-testid="sup-qa-submit"
                                onClick={() => ask()}>{busy ? '查询中…' : '提问'}</Button>
                        </form>
                    </div>
                </div>
            )}
        </>
    );
}

export function CockpitAnalytics({ t, tasks, deptNames, today, onPickTask, onOpenList, onMeta }) {
    const [data, setData] = useState(null);
    const [tab, setTab] = useState('focus'); // focus | cal | cat
    const [day, setDay] = useState(null);
    const [hiddenCats, setHiddenCats] = useState(() => new Set());
    useEffect(() => {
        api('/charts').then((b) => {
            setData(b);
            if (onMeta) onMeta({ scope_level: b.scope_level, scope_dept_names: b.scope_dept_names || [] });
        }).catch(() => {});
    }, []);
    if (!data) return null;
    const cs = getComputedStyle(document.body);
    const fg = cs.color || '#1A2422';
    const mut = cs.getPropertyValue('--fg-muted').trim() || '#64726F';
    const brand = '#006B5B';
    const palette = ['#006B5B', '#2A8C7D', '#C98A1B', '#2F6DB5', '#6B5CA5', '#3A8296', '#B85D6E', '#64726F'];
    const grid = { left: 42, right: 36, top: 28, bottom: 36 };
    const base = { textStyle: { color: fg }, tooltip: { trigger: 'axis' } };
    const now = new Date();
    const year = now.getFullYear();
    const month = now.getMonth();
    const todayDate = now.getDate();
    const first = new Date(year, month, 1);
    const days = new Date(year, month + 1, 0).getDate();
    const offset = (first.getDay() + 6) % 7;
    const dueMap = {};
    for (const d of (data.due_days || [])) {
        const dayN = Number(d.date.slice(8, 10));
        dueMap[dayN] = d.task_ids;
    }
    const dayTasks = day
        ? (dueMap[day] || []).map((id) => (tasks || []).find((x) => x.id === id)).filter(Boolean)
        : [];
    const visCats = (data.categories || []).filter((c) => !hiddenCats.has(c.name));
    const toggleCat = (name) => {
        const next = new Set(hiddenCats);
        if (next.has(name)) next.delete(name); else next.add(name);
        setHiddenCats(next);
    };
    const isDeptLevel = data.scope_level === 'dept' && (data.executors || []).length > 0;
    const leftList = isDeptLevel ? data.executors : (data.departments || []);
    const leftTitle = isDeptLevel ? '本部门执行人承办数与办结率' : t('chartDept');
    const leftUnit = isDeptLevel ? `${leftList.length} 名执行人` : `${leftList.length} 个部门/中心`;
    const activeTasks = (tasks || []).filter((x) => x.included !== false && x.stage !== 'archived' && x.status !== '已完成');
    const urgentTasks = [...activeTasks].sort((a, b) => {
        const ao = today && a.deadline && a.deadline < today ? 0 : 1;
        const bo = today && b.deadline && b.deadline < today ? 0 : 1;
        if (ao !== bo) return ao - bo;
        return String(a.deadline || '9999').localeCompare(String(b.deadline || '9999'));
    }).slice(0, 5);
    return (
        <div className="dws-charts" style={{ marginBottom: 16 }} data-testid="sup-charts">
            <div className="dws-chart-card" data-testid="sup-chart-dept">
                <div className="dws-chart-head">
                    <span className="dws-chart-title"><span className="dws-chart-dot" />{leftTitle}</span>
                    <span className="dws-count">{leftUnit}</span>
                </div>
                <EChart height={240} option={{
                    ...base, grid, color: [brand, '#18794E'],
                    legend: { top: 0, right: 0, textStyle: { color: mut, fontSize: 11 } },
                    xAxis: {
                        type: 'category',
                        data: leftList.map((d) => d.name),
                        axisLabel: { interval: 0, color: mut, fontSize: 11, rotate: leftList.length > 4 ? 16 : 0 },
                    },
                    yAxis: [
                        { type: 'value', minInterval: 1, axisLabel: { color: mut, fontSize: 11 }, splitLine: { lineStyle: { color: '#EDF2F0' } } },
                        { type: 'value', max: 100, axisLabel: { color: mut, fontSize: 11, formatter: '{value}%' }, splitLine: { show: false } },
                    ],
                    series: [
                        { name: t('chartTotal'), type: 'bar', barMaxWidth: 24, data: leftList.map((d) => d.total), itemStyle: { borderRadius: [4, 4, 0, 0] } },
                        { name: t('chartRate'), type: 'line', yAxisIndex: 1, data: leftList.map((d) => d.rate), smooth: false, symbolSize: 5, lineStyle: { width: 2 } },
                    ],
                }} />
            </div>
            <div className="dws-chart-card">
                <div className="dws-chart-head">
                    <span className="dws-chart-title">
                        <span className="dws-chart-dot" />
                        {tab === 'focus' ? '重点关注（超期与临期）' : tab === 'cal' ? `${year}年${month + 1}月到期日历` : t('chartCat')}
                    </span>
                    <div className="dws-tabs-sm">
                        <button type="button" className={tab === 'focus' ? 'on' : ''} onClick={() => setTab('focus')}>重点关注</button>
                        <button type="button" className={tab === 'cal' ? 'on' : ''} onClick={() => setTab('cal')}>到期日历</button>
                        <button type="button" className={tab === 'cat' ? 'on' : ''} onClick={() => setTab('cat')}>类别占比</button>
                    </div>
                </div>
                {tab === 'focus' && (
                    <div style={{ display: 'flex', flexDirection: 'column', gap: 7, paddingTop: 2 }}>
                        {urgentTasks.length === 0 ? (
                            <div className="dws-empty" style={{ padding: '32px 12px' }}>当前暂无超期或临期在办事项</div>
                        ) : urgentTasks.map((tk) => {
                            const isLate = Boolean(today && tk.deadline && tk.deadline < today);
                            return (
                                <div key={tk.id} className="dws-cat-item" style={{ padding: '8px 10px' }}
                                    onClick={() => onPickTask(tk)}>
                                    <Pill tone={isLate ? 'danger' : (STATUS_TONES[tk.status] || 'info')}>
                                        {isLate ? '超期' : (tk.status || '推进中')}
                                    </Pill>
                                    <span className="dws-cat-item-t" style={{ fontWeight: 500 }} title={tk.title}>{tk.title}</span>
                                    <span className="dws-muted" style={{ fontSize: 11.5, flexShrink: 0 }}>
                                        {(deptNames || {})[tk.dept_id] || ''}
                                        {tk.deadline ? ` · ${tk.deadline.slice(5)}` : ''}
                                    </span>
                                </div>
                            );
                        })}
                        {activeTasks.length > urgentTasks.length && onOpenList && (
                            <div style={{ textAlign: 'right', marginTop: 2 }}>
                                <button type="button" className="dws-mini"
                                    onClick={() => onOpenList({ title: '在办重点事项清单', tasks: activeTasks })}>
                                    查看全部 {activeTasks.length} 项在办 →
                                </button>
                            </div>
                        )}
                    </div>
                )}
                {tab === 'cal' && (
                    <div data-testid="sup-chart-cal">
                        <div className="dws-cal">
                            {t('calWeekDays').split(',').map((w) => <div key={w} className="dws-cal-h">{w}</div>)}
                            {Array.from({ length: offset }).map((_, i) => <div key={`e${i}`} />)}
                            {Array.from({ length: days }).map((_, i) => {
                                const d = i + 1;
                                const n = (dueMap[d] || []).length;
                                return (
                                    <div key={d} data-testid={`sup-cal-${d}`}
                                        className={`dws-cal-d ${d === todayDate ? 'today' : ''} ${n ? 'has' : ''} ${day === d ? 'on' : ''}`}
                                        onClick={() => n && setDay(day === d ? null : d)}>
                                        {d}{n ? <span className="dws-cal-n">{n}</span> : ''}
                                    </div>
                                );
                            })}
                        </div>
                        {day && (
                            <div style={{ marginTop: 8 }} data-testid="sup-cal-list">
                                {dayTasks.length === 0 && <div className="dws-empty">{t('noTasks')}</div>}
                                {dayTasks.map((x) => (
                                    <div key={x.id} className="dws-cat-item" style={{ marginTop: 4 }}
                                        onClick={() => onPickTask(x)}>
                                        <span className="dws-code">{x.code}</span>
                                        <span className="dws-cat-item-t">{x.title}</span>
                                        <Pill tone={STATUS_TONES[x.status] || 'muted'}>{x.status}</Pill>
                                    </div>
                                ))}
                            </div>
                        )}
                    </div>
                )}
                {tab === 'cat' && (
                    <div data-testid="sup-chart-cat">
                        <div className="dws-cat-chips">
                            {(data.categories || []).map((c, idx) => (
                                <span key={c.name}
                                    className={`dws-cat-chip ${hiddenCats.has(c.name) ? 'off' : ''}`}
                                    onClick={() => toggleCat(c.name)}>
                                    <span style={{ width: 6, height: 6, borderRadius: 2, background: palette[idx % palette.length] }} />
                                    {c.name} ({c.total})
                                </span>
                            ))}
                        </div>
                        <EChart height={196} option={{
                            ...base, color: palette,
                            tooltip: { trigger: 'item', formatter: '{b}: {c} ({d}%)' },
                            series: [{
                                type: 'pie', radius: ['45%', '70%'],
                                itemStyle: { borderColor: '#fff', borderWidth: 2 },
                                data: visCats.map((c) => ({ name: c.name, value: c.total })),
                                label: { color: fg, fontSize: 11.5, formatter: '{b} {d}%' },
                            }],
                        }} />
                    </div>
                )}
            </div>
        </div>
    );
}


export function CockpitView({
    t, me, tasks, cats, stats, deptNames, today, scopeName, myViews,
    cockpitMeta, setCockpitMeta, setListModal, setView, onPickTask,
}) {
    const myDepts = new Set([
        ...(me?.dept_head_of || []),
        ...(me?.dept_admin_of || []),
        ...(me?.dept_leader_of || []),
    ]);
    const scoped = tasks.filter((x) => {
        if (me?.principal || me?.inspector) return true;
        if (
            x.lead_leader === me?.username
            || x.issue_leader === me?.username
            || (x.line_lead_leaders || []).includes(me?.username)
            || (x.line_dept_heads || []).includes(me?.username)
        ) return true;
        if (myDepts.size && (
            myDepts.has(x.dept_id)
            || (x.dept_ids || []).some((d) => myDepts.has(d))
        )) return true;
        return false;
    });
    const incScoped = scoped.filter((x) => x.included !== false);
    const doneCnt = incScoped.filter((x) => x.stage === 'archived' || x.status === '已完成').length;
    const activeList = incScoped.filter((x) => x.stage !== 'archived');
    const overdueList = activeList.filter((x) => today && x.deadline && x.deadline < today && x.status !== '已完成');
    const dueMonthEnd = stats?.bounds?.month_end || '';
    const dueList = activeList.filter((x) => today && dueMonthEnd && x.deadline >= today && x.deadline <= dueMonthEnd);
    const dueWeekCnt = stats?.counts?.due_week ?? 0;
    const dueMonthCnt = stats?.counts?.due_month ?? dueList.length;
    const dueRep = stats?.counts?.due_reported ?? 0;
    const dueTot = stats?.counts?.due ?? 0;
    const todoCnt = stats?.counts?.todo ?? 0;
    const doneRate = incScoped.length ? Math.round((doneCnt * 100) / incScoped.length) : 0;
    const enabledCats = cats.filter((c) => c.enabled);
    const cockpitScopeLabel = (me?.principal || me?.inspector)
        ? `公司级驾驶舱 · ${scopeName || '全公司'}`
        : (me?.dept_leader_of || []).length
            ? `分管领导驾驶舱 · ${(cockpitMeta?.scope_dept_names || []).join('、') || '分管条线'}`
            : `部门中心驾驶舱 · ${(cockpitMeta?.scope_dept_names || []).join('、') || '本部门'}`;
    return (
        <div data-testid="sup-view-body-cockpit">
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 10, gap: 8, flexWrap: 'wrap' }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
                    <span style={{ fontSize: 13.5, fontWeight: 600, color: '#14201E' }}>{cockpitScopeLabel}</span>
                    <span className="dws-muted" style={{ fontSize: 12 }}>整体办结率 {doneRate}%（累计 {incScoped.length} 项）</span>
                </div>
                <Button variant="outline" data-testid="sup-open-all-list"
                    onClick={() => setListModal({ title: `${cockpitScopeLabel} · 全部督办事项`, tasks: incScoped })}>
                    查看全部明细（{incScoped.length}）→
                </Button>
            </div>

            <div className="dws-kpi-strip" data-testid="sup-stats">
                <button type="button" data-testid="sup-stat-active"
                    className="dws-kpi-cell lead"
                    onClick={() => setListModal({ title: '在办督办事项', tasks: activeList })}>
                    <span className="dws-kpi-lbl">在办事项</span>
                    <span className="dws-kpi-val brand">{activeList.length}</span>
                    <span className="dws-kpi-sub">办结 {doneCnt} 项 · 点此查在办清单</span>
                </button>
                <button type="button" data-testid="sup-stat-overdue"
                    className="dws-kpi-cell"
                    onClick={() => setListModal({ title: '超期预警事项', tasks: overdueList })}>
                    <span className="dws-kpi-lbl">超期预警</span>
                    <span className={`dws-kpi-val ${overdueList.length > 0 ? 'bad' : ''}`}>{overdueList.length}</span>
                    <span className="dws-kpi-sub">{overdueList.length > 0 ? '点此查看超期明细' : '当前零超期'}</span>
                </button>
                <button type="button" data-testid="sup-stat-due"
                    className="dws-kpi-cell"
                    onClick={() => setListModal({ title: '本月临期事项', tasks: dueList })}>
                    <span className="dws-kpi-lbl">临期（本周 / 本月）</span>
                    <span className={`dws-kpi-val ${dueWeekCnt > 0 ? 'warn' : ''}`}>{dueWeekCnt}/{dueMonthCnt}</span>
                    <span className="dws-kpi-sub">点此查看近期到期事项</span>
                </button>
                <button type="button" data-testid="sup-stat-todo"
                    className="dws-kpi-cell"
                    onClick={() => {
                        if (myViews.some(([k]) => k === 'todo')) setView('todo');
                        else setListModal({ title: '待处理相关事项', tasks: activeList });
                    }}>
                    <span className="dws-kpi-lbl">待办与周期反馈</span>
                    <span className={`dws-kpi-val ${todoCnt > 0 ? 'warn' : ''}`}>{todoCnt}</span>
                    <span className="dws-kpi-sub">本周已报 {dueRep}/{dueTot} · 点此处理</span>
                </button>
            </div>

            <CockpitAnalytics t={t} tasks={scoped} deptNames={deptNames} today={today}
                onPickTask={onPickTask}
                onOpenList={setListModal}
                onMeta={setCockpitMeta} />

            <div className="dws-sec" style={{ marginTop: 4 }}>
                <span>各类别推进概览</span>
                <span className="dws-muted" style={{ fontSize: 12, fontWeight: 400 }}>点击任意类别卡片抽屉查阅该类明细</span>
            </div>
            <div className="dws-cat-grid" data-testid="sup-cockpit-cats" style={{ marginBottom: 4 }}>
                {enabledCats.map((c) => {
                    const cTasks = incScoped.filter((x) => x.category_id === c.id);
                    const cActive = cTasks.filter((x) => x.stage !== 'archived');
                    const cDone = cTasks.filter((x) => x.stage === 'archived' || x.status === '已完成').length;
                    const cOver = cActive.filter((x) => today && x.deadline && x.deadline < today && x.status !== '已完成');
                    const cRate = cTasks.length ? Math.round((cDone * 100) / cTasks.length) : 0;
                    return (
                        <div key={c.id} className="dws-cat-card" style={{ cursor: 'pointer', padding: '13px 16px', gap: 8 }}
                            data-testid={`sup-cockpit-cat-${c.id}`}
                            onClick={() => setListModal({ title: `${c.name} · 事项清单`, tasks: cTasks, hideCat: true })}>
                            <div className="dws-cat-card-hd">
                                <span className="dws-cat-card-nm">{c.name}</span>
                                <span style={{ display: 'inline-flex', gap: 5, alignItems: 'center' }}>
                                    {cOver.length > 0 && <Pill tone="danger">超期 {cOver.length}</Pill>}
                                    <span className="dws-count">在办 {cActive.length}/{cTasks.length}</span>
                                </span>
                            </div>
                            <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                                <div className="dws-pbar"><div className="dws-pbar-fill" style={{ width: `${cRate}%` }} /></div>
                                <span className="dws-muted" style={{ fontSize: 11.5, fontVariantNumeric: 'tabular-nums' }}>办结 {cRate}%</span>
                            </div>
                        </div>
                    );
                })}
            </div>
        </div>
    );
}

