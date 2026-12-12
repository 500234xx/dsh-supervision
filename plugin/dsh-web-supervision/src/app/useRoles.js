// 千人千面单主场角色矩阵：取消平铺多页签栏，按角色直达唯一核心主场，低频全局能力收敛至吸顶顶栏右侧
import { useMemo } from 'react';

function computeRoleProfile(me) {
    if (!me) {
        return {
            isInspector: false,
            isPrincipal: false,
            isLeader: false,
            isDeptHead: false,
            isDeptAdmin: false,
            isSupervisorHead: false,
            isDeptManager: false,
            isAnyAdmin: false,
            pureAdmin: false,
            canCompanyReadonlyView: false,
            showLeaderScopeSwitch: false,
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

    let homeView = 'todo';
    let homeTitle = '我的督办';
    let patrolViews = [];

    if (pureAdmin) {
        homeView = 'admin';
        homeTitle = '系统管理';
        patrolViews = [
            { value: 'admin', label: '系统管理', testId: 'sup-view-admin' },
            { value: 'ledger', label: '全景台账', testId: 'sup-view-ledger' },
            { value: 'cockpit', label: '指挥驾驶舱', testId: 'sup-view-cockpit' },
        ];
    } else if (isInspector) {
        homeView = 'ledger';
        homeTitle = '重点工作督办';
        patrolViews = [
            { value: 'ledger', label: '全景台账', testId: 'sup-view-ledger' },
            { value: 'cockpit', label: '指挥驾驶舱', testId: 'sup-view-cockpit' },
        ];
    } else if (isLeader) {
        homeView = 'cockpit';
        homeTitle = '指挥驾驶舱';
        if (canCompanyReadonlyView) {
            patrolViews = [
                { value: 'cockpit', label: '指挥驾驶舱', testId: 'sup-view-cockpit' },
                { value: 'ledger', label: '全景台账', testId: 'sup-view-ledger' },
            ];
        }
    } else if (isDeptManager) {
        homeView = 'dept';
        homeTitle = '部门督办工作台';
        patrolViews = canCompanyReadonlyView
            ? [
                  { value: 'dept', label: '部门工作台', testId: 'sup-view-dept' },
                  { value: 'cockpit', label: '指挥驾驶舱', testId: 'sup-view-cockpit' },
                  { value: 'ledger', label: '全景台账', testId: 'sup-view-ledger' },
              ]
            : [
                  { value: 'dept', label: '部门工作台', testId: 'sup-view-dept' },
                  { value: 'cockpit', label: '指挥驾驶舱', testId: 'sup-view-cockpit' },
              ];
    } else {
        homeView = 'todo';
        homeTitle = '我的督办';
        if (canCompanyReadonlyView) {
            patrolViews = [
                { value: 'todo', label: '我的督办', testId: 'sup-view-todo' },
                { value: 'cockpit', label: '指挥驾驶舱', testId: 'sup-view-cockpit' },
                { value: 'ledger', label: '全景台账', testId: 'sup-view-ledger' },
            ];
        }
    }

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
        isInspector ||
            isAnyAdmin ||
            isDeptManager ||
            (hasMemberDept && !isLeader) ||
            (canCompanyReadonlyView && !isLeader),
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
