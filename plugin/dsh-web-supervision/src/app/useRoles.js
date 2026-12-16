// 4 大标准业务角色无冲突叠加矩阵（v2.5.5：督办专责［含系统管理］/ 领导 / 部门负责人［含部门管理能力］/ 执行人）
import { useMemo } from 'react';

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

    // v2.5.5：督办场景管理员与督办专责完全统一为「督办专责（inspector）」；
    // 底座 platform_admin 仅提供「系统管理」兜底入口，绝不隐式授予督办专责全景台账或全公司任务视野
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
    const hasBizRole = Boolean(isInspector || isLeader || isDeptManager || hasExplicitExec);
    const pureAdmin = isPlatformAdmin && !hasBizRole;
    const isExecutor = Boolean(hasExplicitExec || (!pureAdmin && !isInspector && !isLeader && !isDeptManager));
    const canCompanyReadonlyView = Boolean(me.company_readonly_view);

    const VIEW_META = {
        admin: ['系统管理', 'sup-view-admin'],
        ledger: ['全景台账', 'sup-view-ledger'],
        cockpit: [isLeader ? '指挥驾驶舱' : '督办驾驶舱', 'sup-view-cockpit'],
        dept: ['部门工作台', 'sup-view-dept'],
        todo: ['个人工作台', 'sup-view-todo'],
    };

    let homeView = 'todo';
    let homeTitle = '个人工作台';

    if (pureAdmin) {
        homeView = 'admin';
        homeTitle = '系统管理';
    } else if (isInspector) {
        homeView = 'ledger';
        homeTitle = '重点工作督办';
    } else if (isLeader) {
        homeView = 'cockpit';
        homeTitle = '指挥驾驶舱';
    } else if (isDeptManager) {
        homeView = 'dept';
        homeTitle = '部门工作台';
    }

    // 4 大角色严格按并集叠加主视图，互不冲突、绝不丢待办：
    // - 督办专责：全景台账 + 督办驾驶舱（含领导身份时称指挥驾驶舱）
    // - 领导：指挥驾驶舱（+ 按需全公司只读监督视野）
    // - 部门负责人：部门工作台（+ 无驾驶舱时保留个人工作台）
    // - 执行人：个人工作台（与领导/专责叠加且非部门负责人时亦显式保留）
    const rawPatrol = [];
    const pushView = (val) => {
        if (!rawPatrol.some((x) => x.value === val)) {
            const [label, testId] = VIEW_META[val];
            rawPatrol.push({ value: val, label, testId });
        }
    };
    pushView(homeView);
    if (isInspector) {
        pushView('ledger');
        pushView('cockpit');
    }
    if (isLeader) {
        pushView('cockpit');
    }
    if (isDeptManager) {
        pushView('dept');
        if (!isInspector && !isLeader) {
            pushView('todo');
        }
    }
    if (hasExplicitExec && !isDeptManager) {
        pushView('todo');
    }
    if (canCompanyReadonlyView) {
        pushView('cockpit');
        pushView('ledger');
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

    // 督办专责已统一含完整「系统管理」（规则与分类配置 + 组织与权限管理）；平台管理员保留兜底系统管理
    const canConfig = Boolean(isInspector || isPlatformAdmin);
    const canManageOrg = Boolean(isInspector || isPlatformAdmin);
    const canSystemAdmin = Boolean((canConfig || canManageOrg) && !pureAdmin);
    const hasCockpit = Boolean(
        homeView === 'cockpit' || patrolViews.some((v) => v.value === 'cockpit'),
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
        homeView,
        homeTitle,
        patrolViews,
        canCreateImport: Boolean(isInspector),
        canMReport,
        canConfig,
        canManageOrg,
        canSystemAdmin,
        hasCockpit,
        canQa: Boolean(isLeader || isInspector || isDeptManager || canCompanyReadonlyView),
        canHelp: true,
        defaultHelpCard,
    };
}

export function useRoles(me) {
    return useMemo(() => computeRoleProfile(me), [me]);
}
