// 系统管理合并入口（原「规则配置」+「组织与权限」二合一 · L1 简洁下划线导航与 L2 胶囊分段清晰分层）
import React, { useState } from 'react';
import { ConfigView } from './ConfigView.jsx';
import { OrgAdminView } from './OrgAdminView.jsx';

export function AdminHubView({ canConfig = true, canManageOrg = true, initialTab = null }) {
    const tabs = [];
    if (canConfig) {
        tabs.push({ value: 'config', label: '规则与分类配置', testId: 'sup-admin-hub-config' });
    }
    if (canManageOrg) {
        tabs.push({ value: 'manage', label: '组织与权限管理', testId: 'sup-admin-hub-manage' });
    }
    const defaultTab =
        (initialTab && tabs.some((t) => t.value === initialTab) ? initialTab : tabs[0]?.value) ||
        'config';
    const [tab, setTab] = useState(defaultTab);
    const activeTab = tabs.some((t) => t.value === tab) ? tab : defaultTab;

    return (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }} data-testid="sup-view-body-admin">
            {tabs.length > 1 ? (
                <div
                    className="sup-admin-l1-tabs sup-stagger-item"
                    style={{ '--sup-i': 0 }}
                    role="tablist"
                    aria-label="系统管理分区"
                    data-testid="sup-admin-hub-tabs"
                >
                    {tabs.map((t) => {
                        const isActive = t.value === activeTab;
                        return (
                            <button
                                key={t.value}
                                type="button"
                                role="tab"
                                aria-selected={isActive}
                                className="sup-admin-l1-tab"
                                data-active={isActive ? 'true' : undefined}
                                data-testid={t.testId}
                                onClick={() => setTab(t.value)}
                            >
                                {t.label}
                            </button>
                        );
                    })}
                </div>
            ) : null}
            <div key={activeTab} className="sup-stagger-item" style={{ '--sup-i': 1 }}>
                {activeTab === 'manage' ? <OrgAdminView /> : <ConfigView />}
            </div>
        </div>
    );
}
