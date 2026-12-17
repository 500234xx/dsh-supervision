// 督办应用主壳（QinghengRoot 主题根 + 吸顶千人千面单主场顶栏 + 全局抽屉调度）
import React, { useState } from 'react';
import { Button, EmptyState, QinghengRoot, Segmented, TableSkeleton, Tag } from '@dsh-web/ui';
import { sanitizeErrorMessage } from './api.js';
import { DataProvider, useSupData } from './DataProvider.jsx';
import { useRoles } from './useRoles.js';
import { countUniqueTodoTasks } from '../lib/helpers.js';
import { LedgerView } from '../features/ledger/LedgerView.jsx';
import { TodoView } from '../features/todo/TodoView.jsx';
import { DeptHomeView } from '../features/dept/DeptHomeView.jsx';
import { CockpitView } from '../features/cockpit/CockpitView.jsx';
import { WorkCalendarDrawer } from '../features/cockpit/TrendCalendarPanel.jsx';
import { MReportView } from '../features/mreport/MReportView.jsx';
import { MReportEditor } from '../features/mreport/MReportEditor.jsx';
import { AdminHubView } from '../features/admin/AdminHubView.jsx';
import { TaskDrawer } from '../features/task/TaskDrawer.jsx';
import { CreateDrawer } from '../features/create-import/CreateDrawer.jsx';
import { ImportDrawer } from '../features/create-import/ImportDrawer.jsx';
import { TaskListDrawer } from '../features/create-import/TaskListDrawer.jsx';
import { QaDrawer } from '../features/cockpit/QaDrawer.jsx';

const SUBVIEW_TITLES = {
    mreport: '月报工作台',
    admin: '系统管理',
};

const PATROL_TITLES = {
    ledger: '重点工作督办',
    company_cockpit: '全景驾驶舱',
    leader_cockpit: '领导驾驶舱',
    dept: '部门工作台',
    todo: '个人工作台',
    admin: '系统管理',
};

function ShellInner({ t }) {
    const {
        me,
        todos,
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
        qaOpen,
        openQa,
        closeQa,
        cockpitQaCtx,
        canCompanyReadonlyView,
    } = useSupData();

    const roleProfile = useRoles(me);
    const [patrolView, setPatrolView] = useState(null);
    const [subView, setSubView] = useState(null); // null | 'mreport' | 'admin'
    const [calDrawerOpen, setCalDrawerOpen] = useState(false);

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
        : roleProfile.patrolViews.length > 1
          ? '重点工作督办'
          : PATROL_TITLES[activeMainView] || roleProfile.homeTitle;

    // 督办专责的个人待办统一收口至驾驶舱首格，顶栏页签角标严格按唯一任务数计
    const todoTaskCount = countUniqueTodoTasks(todos);
    const hasCompanyTab = roleProfile.patrolViews.some((x) => x.value === 'company_cockpit');
    const patrolItems = roleProfile.patrolViews.map((it) => {
        const isPrimaryCockpitTab =
            (it.value === 'company_cockpit' && roleProfile.homeView !== 'company_cockpit') ||
            (!hasCompanyTab && it.value === 'leader_cockpit' && roleProfile.homeView !== 'leader_cockpit');
        if (isPrimaryCockpitTab && todoTaskCount > 0) {
            return { ...it, count: todoTaskCount };
        }
        return it;
    });
    const isCockpitView = effectiveView === 'company_cockpit' || effectiveView === 'leader_cockpit';
    const showTopbarCalendar = Boolean(
        !subView &&
            effectiveView !== 'admin' &&
            (!isCockpitView && (!roleProfile.hasCockpit || effectiveView === 'dept' || effectiveView === 'todo')),
    );
    const showCompanyReadonlyBadge = Boolean(
        !roleProfile.isInspector && effectiveView === 'company_cockpit' && canCompanyReadonlyView,
    );
    const calendarViewArg =
        effectiveView === 'company_cockpit'
            ? 'company'
            : effectiveView === 'leader_cockpit'
              ? 'leader'
              : effectiveView;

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

                    {!subView && patrolItems.length > 1 ? (
                        <Segmented
                            items={patrolItems}
                            value={activeMainView}
                            onChange={(v) => setPatrolView(v)}
                            testId="sup-patrol-switch"
                        />
                    ) : null}

                    {showCompanyReadonlyBadge ? (
                        <Tag tone="brand" data-testid="sup-company-readonly-tag">
                            全公司只读监督视角
                        </Tag>
                    ) : null}
                </div>

                <div className="sup-head__right">
                    {showTopbarCalendar ? (
                        <Button
                            size="sm"
                            variant="ghost"
                            icon="calendar"
                            onClick={() => setCalDrawerOpen(true)}
                            data-testid="sup-topbar-calendar-btn"
                        >
                            工作日历
                        </Button>
                    ) : null}

                    {roleProfile.canMReport ? (
                        <Button
                            size="sm"
                            variant={subView === 'mreport' ? 'primary' : 'ghost'}
                            icon="fileText"
                            onClick={() => setSubView((v) => (v === 'mreport' ? null : 'mreport'))}
                            data-testid="sup-view-mreport"
                        >
                            月报
                        </Button>
                    ) : null}

                    {roleProfile.canSystemAdmin ? (
                        <Button
                            size="sm"
                            variant={subView === 'admin' ? 'primary' : 'ghost'}
                            icon="sliders"
                            onClick={() => setSubView((v) => (v === 'admin' ? null : 'admin'))}
                            data-testid="sup-view-admin"
                        >
                            系统管理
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

            <main className={`sup-body ${isCockpitView ? 'sup-body--full' : ''}`.trim()}>
                <div key={effectiveView} className="sup-view-stage">
                    {effectiveView === 'ledger' ? <LedgerView /> : null}
                    {effectiveView === 'dept' ? <DeptHomeView /> : null}
                    {effectiveView === 'todo' ? <TodoView /> : null}
                    {effectiveView === 'company_cockpit' ? <CockpitView key="company" mode="company" /> : null}
                    {effectiveView === 'leader_cockpit' ? <CockpitView key="leader" mode="leader" /> : null}
                    {effectiveView === 'mreport' ? <MReportView /> : null}
                    {effectiveView === 'admin' ? (
                        <AdminHubView
                            canConfig={roleProfile.canConfig}
                            canManageOrg={roleProfile.canManageOrg || roleProfile.pureAdmin}
                            initialTab={roleProfile.pureAdmin ? 'manage' : 'config'}
                        />
                    ) : null}
                </div>
            </main>

            <WorkCalendarDrawer
                open={calDrawerOpen}
                onClose={() => setCalDrawerOpen(false)}
                onOpenTask={openTask}
                view={calendarViewArg}
            />

            <QaDrawer
                open={qaOpen}
                onClose={closeQa}
                roleProfile={roleProfile}
                qaCtx={isCockpitView ? cockpitQaCtx : null}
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
