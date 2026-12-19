// 督办业务应用浏览器侧入口（Cordis 客户端插件装配：样式注入 + 侧栏待办计数徽标 + 主视图挂载）
import React, { useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { CountBadge, ensureQinghengStyles } from '@dsh-web/ui';
import SUP_CSS from './sup.css';
import { countUniqueTodoTasks } from './lib/helpers.js';
import { LOCALE_MESSAGES, NS, PANEL_ID } from './locale/zh.js';
import { Panel } from './app/Panel.jsx';

const SUP_STYLE_ID = 'dsh-sup-qingheng-css';

function ensureSupStyles() {
    ensureQinghengStyles();
    if (typeof document === 'undefined') return;
    let el = document.getElementById(SUP_STYLE_ID);
    if (!el) {
        el = document.createElement('style');
        el.id = SUP_STYLE_ID;
        el.textContent = SUP_CSS;
        document.head.appendChild(el);
    } else if (el.textContent !== SUP_CSS) {
        el.textContent = SUP_CSS;
    }
}

function SideBadge({ anchorRef, compact }) {
    const [count, setCount] = useState(0);
    const [rowEl, setRowEl] = useState(null);

    useEffect(() => {
        let alive = true;
        const poll = () =>
            fetch('api/dsh-web-supervision/todos', { credentials: 'same-origin' })
                .then((r) => (r.ok ? r.json() : null))
                .then((b) => {
                    if (!alive || !b) return;
                    if (typeof b.todo_task_count === 'number') {
                        setCount(b.todo_task_count);
                    } else {
                        setCount(countUniqueTodoTasks(b.todos));
                    }
                })
                .catch(() => {});
        const onSync = (e) => {
            if (alive && typeof e?.detail?.count === 'number') {
                setCount(e.detail.count);
            }
        };
        const onVis = () => {
            if (alive && typeof document !== 'undefined' && !document.hidden) {
                poll();
            }
        };
        poll();
        const iv = setInterval(() => {
            if (typeof document === 'undefined' || !document.hidden) {
                poll();
            }
        }, 20000);
        if (typeof window !== 'undefined') {
            window.addEventListener('dsh-sup-todos-sync', onSync);
        }
        if (typeof document !== 'undefined') {
            document.addEventListener('visibilitychange', onVis);
        }
        return () => {
            alive = false;
            clearInterval(iv);
            if (typeof window !== 'undefined') {
                window.removeEventListener('dsh-sup-todos-sync', onSync);
            }
            if (typeof document !== 'undefined') {
                document.removeEventListener('visibilitychange', onVis);
            }
        };
    }, []);

    useEffect(() => {
        if (compact) {
            setRowEl(null);
            return;
        }
        const btn = anchorRef.current && anchorRef.current.closest('button');
        setRowEl(btn || null);
    }, [compact, count, anchorRef]);

    if (!count) return null;
    const label = count > 99 ? '99+' : String(count);

    if (!compact && rowEl) {
        return createPortal(
            <span data-testid="sup-badge" style={{ marginLeft: 'auto' }}>
                <CountBadge count={label} />
            </span>,
            rowEl,
        );
    }
    return <span data-testid="sup-badge" className="sup-nav-dot" title={`${count} 项待办`} />;
}

function PanelIcon({ size = 16 }) {
    const ref = useRef(null);
    return (
        <span ref={ref} style={{ position: 'relative', display: 'inline-flex', alignItems: 'center' }}>
            <svg aria-hidden="true" width={size} height={size} viewBox="0 0 16 16" fill="none">
                <rect x="2.5" y="1.5" width="11" height="13" rx="1.8" stroke="currentColor" strokeWidth="1.25" />
                <path d="M5.2 6.2h5.6M5.2 9.4h3.8" stroke="currentColor" strokeWidth="1.25" strokeLinecap="round" />
            </svg>
            <SideBadge anchorRef={ref} compact={size > 16} />
        </span>
    );
}

export const inject = ['slots', 'locale'];

export function apply(ctx) {
    ensureSupStyles();
    ctx.locale.register(NS, LOCALE_MESSAGES);
    const t = ctx.locale.bind(NS);
    ctx.slots.register(
        { name: 'main', key: PANEL_ID, locale: NS, inject: () => ({ t }) },
        Panel,
    );
    ctx.slots.inject('sidebar.panellist', () =>
        ctx.slots.register(
            {
                name: 'sidebar.panellist',
                id: PANEL_ID,
                order: 80,
                locale: NS,
                label: () => t('panel'),
            },
            PanelIcon,
        ),
    );
}
