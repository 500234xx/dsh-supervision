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
            showLeaderScopeSwitch: false,
            homeView: 'todo',
            homeTitle: '我的督办',
            patrolViews: [],
            canCreateImport: false,
            canMReport: false,
            canConfig: false,
            canManageOrg: false,
            canQa: false,
            canHelp: false,
            defaultHelpCard: 'executor',
        };
    }

    const isAnyAdmin = Boolean(me.platform_admin || me.sup_admin);
    const isPrincipal = Boolean(me.principal);
    const isInspector = Boolean(me.inspector);
    const isLeader = Boolean(
        me.principal || me.task_leader || (me.dept_leader_of || []).length > 0,
    );
    const isDeptHead = Boolean((me.dept_head_of || []).length > 0);
    const isDeptAdmin = Boolean((me.dept_admin_of || []).length > 0);
    const isSupervisorHead = Boolean(
        (me.supervisor_dept_ids || []).length > 0 || (me.supervisor_head_of || []).length > 0,
    );
    const isDeptManager = Boolean(isDeptHead || isDeptAdmin || isSupervisorHead);
    const hasBizRole = Boolean(isInspector || isLeader || isDeptManager);
    const pureAdmin = isAnyAdmin && !hasBizRole;

    let homeView = 'todo';
    let homeTitle = '我的督办';
    let patrolViews = [];

    if (pureAdmin) {
        homeView = 'manage';
        homeTitle = '组织与权限';
        patrolViews = [
            { value: 'manage', label: '组织与权限', testId: 'sup-view-manage' },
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
    } else if (isDeptManager) {
        homeView = 'dept';
        homeTitle = '部门督办工作台';
        patrolViews = [
            { value: 'dept', label: '部门工作台', testId: 'sup-view-dept' },
            { value: 'cockpit', label: '指挥驾驶舱', testId: 'sup-view-cockpit' },
        ];
    } else {
        homeView = 'todo';
        homeTitle = '我的督办';
    }

    const hasCompanyView = Boolean(
        me.company_view || me.principal || isInspector || isAnyAdmin,
    );
    const showLeaderScopeSwitch = Boolean(
        isLeader && !hasCompanyView && me.allow_leader_company_switch,
    );

    let defaultHelpCard = 'executor';
    if (isInspector || pureAdmin) {
        defaultHelpCard = 'inspector';
    } else if (isLeader) {
        defaultHelpCard = 'leader';
    } else if (isDeptManager) {
        defaultHelpCard = 'dept_head';
    }

    return {
        isInspector,
        isPrincipal,
        isLeader,
        isDeptHead,
        isDeptAdmin,
        isSupervisorHead,
        isDeptManager,
        isAnyAdmin,
        pureAdmin,
        showLeaderScopeSwitch,
        homeView,
        homeTitle,
        patrolViews,
        canCreateImport: Boolean(isInspector || isAnyAdmin),
        canMReport: Boolean(isInspector || isLeader || isDeptManager || isAnyAdmin),
        canConfig: Boolean(isInspector || isAnyAdmin),
        canManageOrg: Boolean(isAnyAdmin && !pureAdmin),
        canQa: Boolean(isLeader || isInspector || isDeptManager || isAnyAdmin),
        canHelp: true,
        defaultHelpCard,
    };
}

export function useRoles(me) {
    return useMemo(() => computeRoleProfile(me), [me]);
}
