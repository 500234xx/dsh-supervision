// 督办应用主壳（QinghengRoot 主题根 + 吸顶千人千面单主场顶栏 + 全局抽屉调度）
import React, { useEffect, useState } from 'react';
import { Button, EmptyState, QinghengRoot, Segmented, TableSkeleton, Tag } from '@dsh-web/ui';
import { sanitizeErrorMessage } from './api.js';
import { DataProvider, useSupData } from './DataProvider.jsx';
import { useRoles } from './useRoles.js';
import { LedgerView } from '../features/ledger/LedgerView.jsx';
import { MReportInputFillModal, TodoView } from '../features/todo/TodoView.jsx';
import { DeptHomeView } from '../features/dept/DeptHomeView.jsx';
import { CockpitView } from '../features/cockpit/CockpitView.jsx';
import { MReportView } from '../features/mreport/MReportView.jsx';
import { MReportEditor } from '../features/mreport/MReportEditor.jsx';
import { ConfigView } from '../features/admin/ConfigView.jsx';
import { OrgAdminView } from '../features/admin/OrgAdminView.jsx';
import { TaskDrawer } from '../features/task/TaskDrawer.jsx';
import { CreateDrawer } from '../features/create-import/CreateDrawer.jsx';
import { ImportDrawer } from '../features/create-import/ImportDrawer.jsx';
import { TaskListDrawer } from '../features/create-import/TaskListDrawer.jsx';
import { QaDrawer } from '../features/cockpit/QaDrawer.jsx';

const SUBVIEW_TITLES = {
    mreport: '周月报工作台',
    config: '督办规则配置',
    manage: '组织与权限',
};

const PATROL_TITLES = {
    ledger: '重点工作督办',
    cockpit: '指挥驾驶舱',
    manage: '组织与权限',
};

function ShellInner({ t }) {
    const {
        me,
        loading,
        revalidating,
        loadError,
        scopeDenied,
        unauthorized,
        reload,
        activeTaskId,
        closeTask,
        openTask,
        createState,
        openCreate,
        closeCreate,
        importState,
        openImport,
        closeImport,
        taskListModal,
        closeTaskList,
        activeMReportId,
        closeMReportEditor,
        activeMReportInputTodo,
        closeMReportInput,
        jumpMReportId,
        qaOpen,
        openQa,
        closeQa,
        cockpitQaCtx,
        canCompanyReadonlyView,
        companyViewMode,
    } = useSupData();

    const roleProfile = useRoles(me);
    const [patrolView, setPatrolView] = useState(null);
    const [subView, setSubView] = useState(null); // null | 'mreport' | 'config' | 'manage'

    useEffect(() => {
        if (jumpMReportId && roleProfile.canMReport) {
            setSubView('mreport');
        }
    }, [jumpMReportId, roleProfile.canMReport]);

    const allowedPatrol = new Set(roleProfile.patrolViews.map((x) => x.value));
    const activeMainView =
        patrolView && allowedPatrol.has(patrolView) ? patrolView : roleProfile.homeView;
    const effectiveView = subView || activeMainView;

    if (unauthorized) {
        const loginHref = `/services/platform/oauth_login?next=${encodeURIComponent(window.location.pathname)}`;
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
                        title="督办仅对已准入成员开放"
                        desc="当前账号未在督办成员准入名单内，如需开通权限请联系督办管理员在「组织与权限」中配置或批量导入。"
                    />
                </div>
            </div>
        );
    }

    if (loadError && !me) {
        const safeErrorDesc = sanitizeErrorMessage(loadError, '督办服务暂时不可用，请点击重试');
        const showReauth = /登录|认证|401|403|权限/.test(safeErrorDesc);
        const loginHref = `/services/platform/oauth_login?next=${encodeURIComponent(window.location.pathname)}`;
        return (
            <div className="sup-shell" data-testid="sup-panel">
                <div className="sup-body">
                    <EmptyState
                        icon="alert"
                        title="督办面板加载失败"
                        desc={safeErrorDesc}
                        action={
                            <div style={{ display: 'inline-flex', alignItems: 'center', gap: 8 }}>
                                <Button variant="primary" size="sm" onClick={reload}>
                                    重试
                                </Button>
                                {showReauth ? (
                                    <a href={loginHref} className="q-btn q-btn--secondary q-btn--sm">
                                        重新登录
                                    </a>
                                ) : null}
                            </div>
                        }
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

    const headTitle = subView
        ? SUBVIEW_TITLES[subView] || roleProfile.homeTitle
        : PATROL_TITLES[activeMainView] || roleProfile.homeTitle;

    return (
        <div
            className="sup-shell"
            data-testid="sup-panel"
            data-drawer-open={activeTaskId ? 'true' : undefined}
        >
            <header className="sup-head" data-testid="sup-sticky-head">
                <div className="sup-head__left">
                    {subView ? (
                        <Button
                            size="sm"
                            variant="secondary"
                            icon="arrowLeft"
                            onClick={() => setSubView(null)}
                            data-testid="sup-back-home"
                        >
                            {`返回${roleProfile.homeTitle}`}
                        </Button>
                    ) : null}

                    <h1 className="sup-head__title">{headTitle}</h1>

                    {!subView && roleProfile.patrolViews.length > 1 ? (
                        <Segmented
                            items={roleProfile.patrolViews}
                            value={activeMainView}
                            onChange={(v) => setPatrolView(v)}
                            testId="sup-patrol-switch"
                        />
                    ) : null}

                    {canCompanyReadonlyView && companyViewMode === 'company' ? (
                        <Tag tone="brand" data-testid="sup-company-readonly-tag">
                            全公司只读监督视角
                        </Tag>
                    ) : null}
                </div>

                <div className="sup-head__right">
                    {roleProfile.canMReport ? (
                        <Button
                            size="sm"
                            variant={subView === 'mreport' ? 'secondary' : 'ghost'}
                            icon="fileText"
                            onClick={() => setSubView((v) => (v === 'mreport' ? null : 'mreport'))}
                            data-testid="sup-view-mreport"
                        >
                            周月报
                        </Button>
                    ) : null}

                    {roleProfile.canConfig ? (
                        <Button
                            size="sm"
                            variant={subView === 'config' ? 'secondary' : 'ghost'}
                            icon="sliders"
                            onClick={() => setSubView((v) => (v === 'config' ? null : 'config'))}
                            data-testid="sup-view-config"
                        >
                            规则配置
                        </Button>
                    ) : null}

                    {roleProfile.canManageOrg ? (
                        <Button
                            size="sm"
                            variant={subView === 'manage' ? 'secondary' : 'ghost'}
                            icon="users"
                            onClick={() => setSubView((v) => (v === 'manage' ? null : 'manage'))}
                            data-testid="sup-view-manage"
                        >
                            组织与权限
                        </Button>
                    ) : null}

                    {roleProfile.canHelp ? (
                        <Button
                            size="sm"
                            variant="secondary"
                            icon="help"
                            onClick={openQa}
                            data-testid="sup-qa-btn"
                        >
                            督办助手
                        </Button>
                    ) : null}

                    {!subView && roleProfile.canCreateImport ? (
                        <>
                            <Button
                                size="sm"
                                variant="secondary"
                                icon="upload"
                                onClick={() => openImport({})}
                                data-testid="sup-open-import"
                            >
                                导入纪要/台账
                            </Button>
                            <Button
                                size="sm"
                                variant="primary"
                                icon="plus"
                                onClick={() => openCreate(null)}
                                data-testid="sup-create"
                            >
                                新建任务
                            </Button>
                        </>
                    ) : null}
                </div>
                {revalidating ? (
                    <div className="sup-reval-track" aria-hidden="true">
                        <div className="sup-reval-bar" />
                    </div>
                ) : null}
            </header>

            <main className={`sup-body ${effectiveView === 'cockpit' ? 'sup-body--full' : ''}`.trim()}>
                <div key={effectiveView} className="sup-view-stage">
                    {effectiveView === 'ledger' ? <LedgerView /> : null}
                    {effectiveView === 'dept' ? <DeptHomeView /> : null}
                    {effectiveView === 'todo' ? <TodoView onNavigateMReport={() => setSubView('mreport')} /> : null}
                    {effectiveView === 'cockpit' ? <CockpitView /> : null}
                    {effectiveView === 'mreport' ? <MReportView /> : null}
                    {effectiveView === 'config' ? <ConfigView /> : null}
                    {effectiveView === 'manage' ? <OrgAdminView /> : null}
                </div>
            </main>

            <QaDrawer
                open={qaOpen}
                onClose={closeQa}
                roleProfile={roleProfile}
                effectiveView={effectiveView}
                qaCtx={effectiveView === 'cockpit' ? cockpitQaCtx : null}
                onOpenTask={openTask}
            />

            {activeMReportId ? (
                <MReportEditor
                    reportId={activeMReportId}
                    me={me}
                    onClose={closeMReportEditor}
                    onSavedList={reload}
                    onOpenTask={openTask}
                />
            ) : null}

            {activeMReportInputTodo ? (
                <MReportInputFillModal
                    todo={activeMReportInputTodo}
                    onClose={closeMReportInput}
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
                    initialMinutesText={importState.initialMinutesText}
                    initialMinutesTitle={importState.initialMinutesTitle}
                    fromScenarioIntent={Boolean(importState.fromScenarioIntent)}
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
        <QinghengRoot style={{ height: '100%', width: '100%', maxWidth: '100%', minWidth: 0, overflowY: 'auto', overflowX: 'hidden' }}>
            <DataProvider>
                <ShellInner t={t} />
            </DataProvider>
        </QinghengRoot>
    );
}
