// 角色自适应导航页签矩阵（严守 Decision A1 / A4：一线执行人单页隐藏页签栏；督办专责第5页签「配置」；管理员可见「组织与权限 · 驾驶舱 · 台账」）
import { useMemo } from 'react';

export function computeRoleProfile(me, todoCount = 0) {
    if (!me) {
        return {
            isInspector: false,
            isLeader: false,
            isDeptHead: false,
            isDeptAdmin: false,
            isSupervisorHead: false,
            isAnyAdmin: false,
            pureAdmin: false,
            tabs: [{ value: 'todo', label: '我的待办', testId: 'sup-view-todo' }],
            defaultTab: 'todo',
            singleView: true,
        };
    }

    const isAnyAdmin = Boolean(me.platform_admin || me.sup_admin);
    const isInspector = Boolean(me.inspector);
    const isLeader = Boolean(me.principal || me.task_leader || (me.dept_leader_of || []).length > 0);
    const isDeptHead = Boolean((me.dept_head_of || []).length > 0);
    const isDeptAdmin = Boolean((me.dept_admin_of || []).length > 0);
    const isSupervisorHead = Boolean((me.supervisor_dept_ids || []).length > 0);
    const hasBizRole = Boolean(isInspector || isLeader || isDeptHead || isDeptAdmin || isSupervisorHead);
    const pureAdmin = isAnyAdmin && !hasBizRole;

    const todoTab = {
        value: 'todo',
        label: '我的待办',
        count: todoCount > 0 ? todoCount : undefined,
        testId: 'sup-view-todo',
    };
    const ledgerTab = { value: 'ledger', label: '台账', testId: 'sup-view-ledger' };
    const cockpitTab = { value: 'cockpit', label: '驾驶舱', testId: 'sup-view-cockpit' };
    const mreportTab = { value: 'mreport', label: '周月报', testId: 'sup-view-mreport' };
    const configTab = { value: 'config', label: '配置', testId: 'sup-view-config' };
    const manageTab = { value: 'manage', label: '组织与权限', testId: 'sup-view-manage' };

    let tabs;
    let defaultTab;

    if (pureAdmin) {
        // Decision A4：管理员默认进入「组织与权限」，同时可直接查阅「驾驶舱 · 台账」
        tabs = [manageTab, cockpitTab, ledgerTab];
        defaultTab = 'manage';
    } else if (isInspector) {
        // Decision A1：督办专责「台账 · 我的待办 · 驾驶舱 · 周月报 · 配置」（若兼任管理员可在配置页或附加组织与权限维护）
        tabs = [
            ledgerTab,
            todoTab,
            cockpitTab,
            mreportTab,
            configTab,
            ...(isAnyAdmin ? [manageTab] : []),
        ];
        defaultTab = 'ledger';
    } else if (isLeader) {
        tabs = [
            cockpitTab,
            todoTab,
            ledgerTab,
            ...(isDeptHead || isDeptAdmin || isSupervisorHead ? [mreportTab] : []),
            ...(isAnyAdmin ? [manageTab] : []),
        ];
        defaultTab = 'cockpit';
    } else if (isDeptHead || isDeptAdmin || isSupervisorHead) {
        tabs = [
            todoTab,
            ledgerTab,
            cockpitTab,
            mreportTab,
            ...(isAnyAdmin ? [manageTab] : []),
        ];
        defaultTab = 'todo';
    } else {
        // 纯一线执行人：仅「我的待办」单视图，不渲染顶部页签栏
        tabs = [todoTab];
        defaultTab = 'todo';
    }

    return {
        isInspector,
        isLeader,
        isDeptHead,
        isDeptAdmin,
        isSupervisorHead,
        isAnyAdmin,
        pureAdmin,
        tabs,
        defaultTab,
        singleView: tabs.length <= 1,
    };
}

export function useRoles(me, todoCount = 0) {
    return useMemo(() => computeRoleProfile(me, todoCount), [me, todoCount]);
}
