// 系统管理合并入口（原「规则配置」+「组织与权限」二合一）
import React, { useState } from 'react';
import { Segmented } from '@dsh-web/ui';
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
                <div className="sup-subhead sup-stagger-item" style={{ '--sup-i': 0 }}>
                    <Segmented
                        items={tabs}
                        value={activeTab}
                        onChange={setTab}
                        testId="sup-admin-hub-tabs"
                    />
                </div>
            ) : null}
            <div key={activeTab} className="sup-stagger-item" style={{ '--sup-i': 1 }}>
                {activeTab === 'manage' ? <OrgAdminView /> : <ConfigView />}
            </div>
        </div>
    );
}
