// S-Shell 督办应用主壳（QinghengRoot 主题根 + 角色自适应顶栏 Tabs + 全局抽屉调度）
import React, { useState } from 'react';
import { Button, EmptyState, QinghengRoot, TableSkeleton, Tabs } from '@dsh-web/ui';
import { DataProvider, useSupData } from './DataProvider.jsx';
import { SUP_BASE } from './api.js';
import { useRoles } from './useRoles.js';
import { LedgerView } from '../features/ledger/LedgerView.jsx';
import { TodoView } from '../features/todo/TodoView.jsx';
import { CockpitView } from '../features/cockpit/CockpitView.jsx';
import { MReportView } from '../features/mreport/MReportView.jsx';
import { ConfigView } from '../features/admin/ConfigView.jsx';
import { OrgAdminView } from '../features/admin/OrgAdminView.jsx';
import { TaskDrawer } from '../features/task/TaskDrawer.jsx';
import { CreateDrawer } from '../features/create-import/CreateDrawer.jsx';
import { ImportDrawer } from '../features/create-import/ImportDrawer.jsx';
import { TaskListDrawer } from '../features/create-import/TaskListDrawer.jsx';
import { QaBar } from '../features/cockpit/QaBar.jsx';

const QA_TABS = new Set(['cockpit', 'ledger', 'todo', 'mreport']);

function ShellInner({ t }) {
    const {
        me,
        todos,
        scopeName,
        loading,
        loadError,
        scopeDenied,
        unauthorized,
        reload,
        activeTaskId,
        closeTask,
        openTask,
        createState,
        closeCreate,
        importState,
        openImport,
        closeImport,
        taskListModal,
        closeTaskList,
        cockpitQaCtx,
    } = useSupData();

    const roleProfile = useRoles(me, (todos || []).length);
    const [activeTab, setActiveTab] = useState(null);

    const validSet = new Set(roleProfile.tabs.map((x) => x.value));
    const currentTab =
        activeTab && validSet.has(activeTab) ? activeTab : roleProfile.defaultTab;

    if (unauthorized) {
        const loginHref = `${SUP_BASE}/oauth_login?next=${encodeURIComponent(window.location.pathname)}`;
        return (
            <div className="sup-shell" data-testid="sup-panel">
                <div className="sup-body">
                    <EmptyState
                        icon="lock"
                        title="登录状态已过期"
                        desc={t ? t('needLogin') : '请先完成统一身份认证后再进入督办面板。'}
                        action={
                            <a href={loginHref} className="q-btn q-btn--primary q-btn--md" data-testid="sup-login">
                                {t ? t('loginPlatform') : '前往登录'}
                            </a>
                        }
                    />
                </div>
            </div>
        );
    }

    if (scopeDenied) {
        return (
            <div className="sup-shell" data-testid="sup-panel">
                <div className="sup-body">
                    <EmptyState
                        icon="shield"
                        title="督办仅对接入组织开放"
                        desc="当前账号不属于督办业务锚定的组织范围，如需开通权限请联系督办管理员。"
                    />
                </div>
            </div>
        );
    }

    if (loadError && !me) {
        return (
            <div className="sup-shell" data-testid="sup-panel">
                <div className="sup-body">
                    <EmptyState
                        icon="alert"
                        title="督办面板加载失败"
                        desc={loadError}
                        action={<Button variant="primary" size="sm" onClick={reload}>重试</Button>}
                    />
                </div>
            </div>
        );
    }

    if (loading && !me) {
        return (
            <div className="sup-shell" data-testid="sup-panel">
                <div className="sup-body">
                    <TableSkeleton rows={6} />
                </div>
            </div>
        );
    }

    return (
        <div className="sup-shell" data-testid="sup-panel">
            <header className="sup-head">
                <div className="sup-head__left">
                    <h1 className="sup-head__title">督办</h1>
                    {scopeName ? <span className="sup-head__scope">{scopeName}</span> : null}
                    {!roleProfile.singleView ? (
                        <Tabs
                            items={roleProfile.tabs}
                            value={currentTab}
                            onChange={setActiveTab}
                            testId="sup-top-tabs"
                        />
                    ) : null}
                </div>
            </header>

            <main className={`sup-body ${currentTab === 'cockpit' ? 'sup-body--full' : ''}`.trim()}>
                {currentTab === 'ledger' ? <LedgerView /> : null}
                {currentTab === 'todo' ? <TodoView onNavigateTab={setActiveTab} /> : null}
                {currentTab === 'cockpit' ? <CockpitView /> : null}
                {currentTab === 'mreport' ? <MReportView /> : null}
                {currentTab === 'config' ? <ConfigView /> : null}
                {currentTab === 'manage' ? <OrgAdminView /> : null}
            </main>

            {QA_TABS.has(currentTab) ? (
                <QaBar
                    qaCtx={currentTab === 'cockpit' ? cockpitQaCtx : null}
                    hasOverlayOpen={Boolean(activeTaskId || createState || importState || taskListModal)}
                    onOpenTask={openTask}
                />
            ) : null}

            {activeTaskId ? (
                <TaskDrawer key={activeTaskId} taskId={activeTaskId} onClose={closeTask} />
            ) : null}

            {createState ? (
                <CreateDrawer
                    open={Boolean(createState)}
                    initialCategoryId={createState.categoryId}
                    onClose={closeCreate}
                    onSwitchImport={(cid) => {
                        closeCreate();
                        openImport({ categoryId: cid });
                    }}
                />
            ) : null}

            {importState ? (
                <ImportDrawer
                    open={Boolean(importState)}
                    initialImportId={importState.importId}
                    initialCategoryId={importState.categoryId}
                    onClose={closeImport}
                />
            ) : null}

            {taskListModal ? (
                <TaskListDrawer
                    modal={taskListModal}
                    onClose={closeTaskList}
                    onOpenTask={openTask}
                />
            ) : null}
        </div>
    );
}

export function Panel({ t }) {
    return (
        <QinghengRoot style={{ height: '100%', overflowY: 'auto' }}>
            <DataProvider>
                <ShellInner t={t} />
            </DataProvider>
        </QinghengRoot>
    );
}
