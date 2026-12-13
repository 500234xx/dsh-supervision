// 千人千面单主场角色矩阵：取消平铺多页签栏，按角色直达唯一核心主场，低频全局能力收敛至吸顶顶栏右侧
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
            isAnyAdmin: false,
            pureAdmin: false,
            canCompanyReadonlyView: false,
            hasCompanyView: false,
            homeView: 'todo',
            homeTitle: '我的督办',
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

    const isAnyAdmin = Boolean(me.platform_admin || me.sup_admin);
    const isInspector = Boolean(me.inspector);
    const isLeader = Boolean(
        me.is_leader || me.task_leader || (me.dept_leader_of || []).length > 0,
    );
    const isDeptHead = Boolean((me.dept_head_of || []).length > 0);
    const isDeptAdmin = Boolean((me.dept_admin_of || []).length > 0);
    const isSupervisorHead = Boolean(
        (me.supervisor_dept_ids || []).length > 0 || (me.supervisor_head_of || []).length > 0,
    );
    const isDeptManager = Boolean(isDeptHead || isDeptAdmin || isSupervisorHead);
    const hasBizRole = Boolean(isInspector || isLeader || isDeptManager);
    const pureAdmin = isAnyAdmin && !hasBizRole;
    const canCompanyReadonlyView = Boolean(me.company_readonly_view);

    const VIEW_META = {
        admin: ['系统管理', 'sup-view-admin'],
        ledger: ['全景台账', 'sup-view-ledger'],
        cockpit: ['指挥驾驶舱', 'sup-view-cockpit'],
        dept: ['部门工作台', 'sup-view-dept'],
        todo: ['我的督办', 'sup-view-todo'],
    };

    let homeView = 'todo';
    let homeTitle = '我的督办';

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
        homeTitle = '部门督办工作台';
    }

    // v2.5.2：可组合多角色导航（双角色兼任分管领导+部门负责人可自由双切，纯部门管理层不冗余暴露驾驶舱）
    const rawPatrol = [];
    const pushView = (val) => {
        if (!rawPatrol.some((x) => x.value === val)) {
            const [label, testId] = VIEW_META[val];
            rawPatrol.push({ value: val, label, testId });
        }
    };
    pushView(homeView);
    if (isInspector || isAnyAdmin) {
        pushView('ledger');
        pushView('cockpit');
    }
    if (isLeader) {
        pushView('cockpit');
    }
    if (isDeptManager) {
        pushView('dept');
    }
    if (canCompanyReadonlyView) {
        pushView('cockpit');
        pushView('ledger');
    }
    const patrolViews = rawPatrol.length > 1 ? rawPatrol : [];

    const hasCompanyView = Boolean(
        me.company_view || isInspector || isAnyAdmin,
    );

    let defaultHelpCard = 'executor';
    if (isInspector || pureAdmin) {
        defaultHelpCard = 'inspector';
    } else if (isLeader) {
        defaultHelpCard = 'leader';
    } else if (isDeptManager) {
        defaultHelpCard = 'dept_head';
    }

    const canConfig = Boolean(isInspector || isAnyAdmin);
    const canManageOrg = Boolean(isAnyAdmin && !pureAdmin);
    const canSystemAdmin = Boolean((canConfig || canManageOrg) && !pureAdmin);
    const hasCockpit = Boolean(
        homeView === 'cockpit' || patrolViews.some((v) => v.value === 'cockpit'),
    );
    const hasMemberDept = Boolean((me.member_dept_ids || []).length > 0);
    const fallbackCanMReport = Boolean(
        isInspector || isAnyAdmin || isDeptManager || (hasMemberDept && !isLeader),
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
        isAnyAdmin,
        pureAdmin,
        hasCompanyView,
        canCompanyReadonlyView,
        homeView,
        homeTitle,
        patrolViews,
        canCreateImport: Boolean(isInspector || isAnyAdmin),
        canMReport,
        canConfig,
        canManageOrg,
        canSystemAdmin,
        hasCockpit,
        canQa: Boolean(isLeader || isInspector || isDeptManager || isAnyAdmin || canCompanyReadonlyView),
        canHelp: true,
        defaultHelpCard,
    };
}

export function useRoles(me) {
    return useMemo(() => computeRoleProfile(me), [me]);
}
