// 4 大标准业务角色无冲突叠加矩阵 + 按人可配置模块化驾驶舱与工作台（v2.5.15）
import { useMemo } from 'react';

const VIEW_META = {
    admin: ['系统管理', 'sup-view-admin'],
    ledger: ['全景台账', 'sup-view-ledger'],
    company_cockpit: ['全景驾驶舱', 'sup-view-company-cockpit'],
    leader_cockpit: ['领导驾驶舱', 'sup-view-leader-cockpit'],
    dept: ['部门工作台', 'sup-view-dept'],
    todo: ['个人工作台', 'sup-view-todo'],
};

function computeRoleProfile(me) {
    if (!me) {
        return {
            isInspector: false,
            isLeader: false,
            isDeptHead: false,
            isDeptAdmin: false,
            isSupervisorHead: false,
            isDeptManager: false,
            isExecutor: false,
            isPlatformAdmin: false,
            isAnyAdmin: false,
            pureAdmin: false,
            canCompanyReadonlyView: false,
            hasCompanyView: false,
            dashboardViews: [],
            homeView: 'todo',
            homeTitle: '个人工作台',
            patrolViews: [],
            canCreateImport: false,
            canMReport: false,
            canConfig: false,
            canManageOrg: false,
            canSystemAdmin: false,
            hasCockpit: false,
            canQa: false,
            canHelp: false,
            defaultHelpCard: 'executor',
        };
    }

    // 督办场景管理员与督办专责完全统一为「督办专责（inspector）」；
    // 底座 platform_admin 仅提供「系统管理」兜底入口，绝不隐式授予全景台账或全公司视野
    const isInspector = Boolean(me.inspector);
    const isPlatformAdmin = Boolean(me.platform_admin);
    const isAnyAdmin = Boolean(isPlatformAdmin || isInspector);
    const isLeader = Boolean(
        me.is_leader || me.task_leader || (me.dept_leader_of || []).length > 0,
    );
    const isDeptHead = Boolean((me.dept_head_of || []).length > 0);
    const isDeptAdmin = Boolean((me.dept_admin_of || []).length > 0);
    const isSupervisorHead = Boolean(
        (me.supervisor_dept_ids || []).length > 0 || (me.supervisor_head_of || []).length > 0,
    );
    const isDeptManager = Boolean(isDeptHead || isDeptAdmin || isSupervisorHead);
    const hasExplicitExec = Boolean(me.is_executor || me.has_executor_tasks);
    const hasCustomViews = Array.isArray(me.dashboard_views_custom) && me.dashboard_views_custom.length > 0;
    const hasBizRole = Boolean(isInspector || isLeader || isDeptManager || hasExplicitExec || hasCustomViews);
    const pureAdmin = isPlatformAdmin && !hasBizRole && !me.company_readonly_view;
    const isExecutor = Boolean(hasExplicitExec || (!pureAdmin && !isInspector && !isLeader && !isDeptManager));

    // 解析后端下发的可配置模块化驾驶舱与工作台列表（缺省按角色默认推导）
    let configuredViews = [];
    if (Array.isArray(me.dashboard_views)) {
        configuredViews = me.dashboard_views.filter((v) => Object.prototype.hasOwnProperty.call(VIEW_META, v) && v !== 'ledger' && v !== 'admin');
    } else {
        if (isInspector || me.company_readonly_view) configuredViews.push('company_cockpit');
        if (isLeader) configuredViews.push('leader_cockpit');
        if (isDeptManager) {
            configuredViews.push('dept');
            if (!isInspector && !isLeader) configuredViews.push('todo');
        }
        if (hasExplicitExec && !configuredViews.includes('todo')) configuredViews.push('todo');
        if (configuredViews.length === 0 && !pureAdmin) configuredViews.push('todo');
    }

    const canCompanyReadonlyView = Boolean(
        !isInspector && (me.company_readonly_view || configuredViews.includes('company_cockpit')),
    );

    let homeView = 'todo';
    let homeTitle = '个人工作台';
    if (pureAdmin && configuredViews.length === 0) {
        homeView = 'admin';
        homeTitle = '系统管理';
    } else if (isInspector) {
        homeView = 'ledger';
        homeTitle = '重点工作督办';
    } else if (isLeader && configuredViews.includes('leader_cockpit')) {
        homeView = 'leader_cockpit';
        homeTitle = '领导驾驶舱';
    } else if (configuredViews.includes('company_cockpit')) {
        homeView = 'company_cockpit';
        homeTitle = '全景驾驶舱';
    } else if (configuredViews.includes('leader_cockpit')) {
        homeView = 'leader_cockpit';
        homeTitle = '领导驾驶舱';
    } else if (configuredViews.includes('dept')) {
        homeView = 'dept';
        homeTitle = '部门工作台';
    } else if (configuredViews.includes('todo')) {
        homeView = 'todo';
        homeTitle = '个人工作台';
    }

    // 顶栏页签严格按「默认主场 + 可配置驾驶舱/工作台并集」构造：
    // - 督办专责：全景台账 + 全景驾驶舱（兼任或配置领导驾驶舱时同栏叠加）
    // - 领导：领导驾驶舱（管理员手动配置全景驾驶舱时，同栏叠加「领导驾驶舱 | 全景驾驶舱」，绝不附带全景台账写入口）
    // - 部门负责人 / 执行人：按角色默认或管理员定制叠加
    const rawPatrol = [];
    const pushView = (val) => {
        if (!VIEW_META[val]) return;
        if (!rawPatrol.some((x) => x.value === val)) {
            const [label, testId] = VIEW_META[val];
            rawPatrol.push({ value: val, label, testId });
        }
    };
    pushView(homeView);
    if (isInspector) {
        pushView('ledger');
    }
    for (const v of configuredViews) {
        pushView(v);
    }
    if (!me.dashboard_views_custom && isDeptManager && !isInspector && !isLeader) {
        pushView('todo');
    }
    const patrolViews = rawPatrol.length > 1 ? rawPatrol : [];

    const hasCompanyView = Boolean(me.company_view || isInspector);

    let defaultHelpCard = 'executor';
    if (isInspector || pureAdmin) {
        defaultHelpCard = 'inspector';
    } else if (isLeader) {
        defaultHelpCard = 'leader';
    } else if (isDeptManager) {
        defaultHelpCard = 'dept_head';
    }

    const canConfig = Boolean(isInspector || isPlatformAdmin);
    const canManageOrg = Boolean(isInspector || isPlatformAdmin);
    const canSystemAdmin = Boolean((canConfig || canManageOrg) && !pureAdmin);
    const hasCockpit = Boolean(
        homeView === 'company_cockpit' ||
            homeView === 'leader_cockpit' ||
            patrolViews.some((v) => v.value === 'company_cockpit' || v.value === 'leader_cockpit'),
    );
    const hasMemberDept = Boolean((me.member_dept_ids || []).length > 0);
    const fallbackCanMReport = Boolean(
        isInspector || isDeptManager || (isExecutor && hasMemberDept),
    );
    const canMReport =
        typeof me.can_mreport === 'boolean' ? Boolean(me.can_mreport) : fallbackCanMReport;

    return {
        isInspector,
        isLeader,
        isDeptHead,
        isDeptAdmin,
        isSupervisorHead,
        isDeptManager,
        isExecutor,
        isPlatformAdmin,
        isAnyAdmin,
        pureAdmin,
        hasCompanyView,
        canCompanyReadonlyView,
        dashboardViews: configuredViews,
        homeView,
        homeTitle,
        patrolViews,
        canCreateImport: Boolean(isInspector),
        canMReport,
        canConfig,
        canManageOrg,
        canSystemAdmin,
        hasCockpit,
        canQa: Boolean(isLeader || isInspector || isDeptManager || canCompanyReadonlyView || hasCockpit),
        canHelp: true,
        defaultHelpCard,
    };
}

export function useRoles(me) {
    return useMemo(() => computeRoleProfile(me), [me]);
}
