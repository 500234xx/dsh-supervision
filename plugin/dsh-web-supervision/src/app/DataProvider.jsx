// 督办全局数据与全局抽屉调度上下文
import React, { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import { useToast } from '@dsh-web/ui';
import { rootApi, supApi, warmSupSession } from './api.js';
import { buildPersonOptions, setDirectoryUsers } from '../lib/helpers.js';

const SupDataContext = createContext(null);

export function DataProvider({ children }) {
    const toast = useToast();
    const [me, setMe] = useState(null);
    const [cats, setCats] = useState([]);
    const [dictItems, setDictItems] = useState([]);
    const [tasks, setTasks] = useState([]);
    const [todos, setTodos] = useState([]);
    const [stats, setStats] = useState(null);
    const [depts, setDepts] = useState([]);
    const [defaultIssueLeaders, setDefaultIssueLeaders] = useState([]);
    const [dirUsers, setDirUsers] = useState([]);
    const [scopeName, setScopeName] = useState('');
    const [attention, setAttention] = useState([]);
    const [pendingImports, setPendingImports] = useState([]);

    const [loading, setLoading] = useState(true);
    const [loadError, setLoadError] = useState(null);
    const [scopeDenied, setScopeDenied] = useState(false);
    const [unauthorized, setUnauthorized] = useState(false);
    const [refreshTick, setRefreshTick] = useState(0);
    const reqSeqRef = useRef(0);

    // 全局抽屉与跨组件联动上下文状态
    const [activeTaskId, setActiveTaskId] = useState(null);
    const [createState, setCreateState] = useState(null); // null | { categoryId?: number }
    const [importState, setImportState] = useState(null); // null | { importId?: number, categoryId?: number }
    const [taskListModal, setTaskListModal] = useState(null); // null | { title, tasks }
    const [activeMReportId, setActiveMReportId] = useState(null);
    const [jumpMReportId, setJumpMReportId] = useState(null);
    const [qaOpen, setQaOpen] = useState(false);
    const [cockpitQaCtx, setCockpitQaCtx] = useState(null);
    const [leaderScopeMode, setLeaderScopeMode] = useState(null); // 'mine' | 'all' | null

    const reload = useCallback(async () => {
        const seq = ++reqSeqRef.current;
        setLoading(true);
        setLoadError(null);
        setScopeDenied(false);
        setUnauthorized(false);
        setRefreshTick((n) => n + 1);

        try {
            await warmSupSession();
            const [rMe, rCats, rDict, rTasks, rTodos, rStats, rDepts, rDir] = await Promise.allSettled([
                supApi('/me'),
                supApi('/categories'),
                supApi('/dict'),
                supApi('/tasks'),
                supApi('/todos'),
                supApi('/stats'),
                supApi('/depts'),
                rootApi('/directory'),
            ]);
            if (seq !== reqSeqRef.current) return;

            const all = [rMe, rCats, rTasks, rTodos, rDir];
            const unauth = all.find((r) => r.status === 'rejected' && r.reason?.status === 401);
            if (unauth) {
                setUnauthorized(true);
                return;
            }
            const denied = all.find(
                (r) =>
                    r.status === 'rejected' &&
                    (r.reason?.code === 'forbidden_scope' ||
                        (r.reason?.status === 403 && String(r.reason?.message || '').includes('接入组织'))),
            );
            if (denied) {
                setScopeDenied(true);
                return;
            }

            if (rMe.status === 'rejected') {
                setLoadError(rMe.reason?.message || '加载当前登录身份失败');
                return;
            }
            const meVal = rMe.value;
            setMe(meVal);

            if (rCats.status === 'fulfilled') setCats(rCats.value.categories || []);
            if (rDict.status === 'fulfilled') setDictItems(rDict.value.items || []);
            if (rTasks.status === 'fulfilled') setTasks(rTasks.value.tasks || []);
            if (rTodos.status === 'fulfilled') {
                const nextTodos = rTodos.value.todos || [];
                setTodos(nextTodos);
                if (typeof window !== 'undefined') {
                    window.dispatchEvent(
                        new CustomEvent('dsh-sup-todos-sync', { detail: { count: nextTodos.length } }),
                    );
                }
            }
            if (rStats.status === 'fulfilled') setStats(rStats.value || null);
            if (rDepts.status === 'fulfilled') {
                setDepts(rDepts.value.departments || []);
                const defIls =
                    rDepts.value.default_issue_leaders ||
                    meVal?.default_issue_leaders ||
                    (rDepts.value.principal ? [rDepts.value.principal] : []);
                setDefaultIssueLeaders(Array.isArray(defIls) ? defIls : []);
            } else if (Array.isArray(meVal?.default_issue_leaders)) {
                setDefaultIssueLeaders(meVal.default_issue_leaders);
            }
            if (rDir.status === 'fulfilled') {
                const uList = rDir.value.users || [];
                setDirectoryUsers(uList);
                setDirUsers(uList);
                setScopeName(rDir.value.scope?.scope_org_name || '');
            }

            if (rCats.status === 'rejected' || rTasks.status === 'rejected') {
                const errReason = rCats.status === 'rejected' ? rCats.reason : rTasks.reason;
                setLoadError(errReason?.message || '加载督办数据失败，请重试');
            }

            if (meVal?.inspector) {
                const [rAtt, rImp] = await Promise.allSettled([supApi('/attention'), supApi('/imports')]);
                if (seq !== reqSeqRef.current) return;
                if (rAtt.status === 'fulfilled') setAttention(rAtt.value.items || []);
                else setAttention([]);
                if (rImp.status === 'fulfilled') {
                    const pend = (rImp.value.imports || []).filter(
                        (x) => x.status === 'pending' || x.status === 'candidates',
                    );
                    setPendingImports(pend);
                } else {
                    setPendingImports([]);
                }
            } else {
                setAttention([]);
                setPendingImports([]);
            }
        } catch (err) {
            if (seq === reqSeqRef.current) {
                setLoadError(err?.message || '加载督办数据失败，请重试');
            }
        } finally {
            if (seq === reqSeqRef.current) {
                setLoading(false);
            }
        }
    }, []);

    useEffect(() => {
        reload();
    }, [reload]);

    const deptNames = useMemo(() => {
        const map = {};
        for (const d of depts) {
            map[d.id] = d.name;
        }
        return map;
    }, [depts]);

    const personList = useMemo(
        () => buildPersonOptions(dirUsers, depts, { respectScope: true }),
        [dirUsers, depts],
    );

    const [ackingDirectiveId, setAckingDirectiveId] = useState(null);

    const ackDirective = useCallback(
        async (directiveId, { onAfter } = {}) => {
            if (!directiveId) return;
            setAckingDirectiveId(directiveId);
            try {
                await supApi(`/directives/${directiveId}/ack`, { method: 'POST', body: {} });
                toast?.('已签收最新要求');
                await reload();
                if (onAfter) await onAfter();
            } catch (err) {
                toast?.(err.message || '操作失败', 'danger');
            } finally {
                setAckingDirectiveId(null);
            }
        },
        [reload, toast],
    );

    const dismissBranchTodo = useCallback((taskId, deptId, kinds = ['branch_plan', 'branch_assign']) => {
        setTodos((prev) => {
            const next = (prev || []).filter(
                (td) =>
                    !(
                        kinds.includes(td.kind) &&
                        Number(td.task_id) === Number(taskId) &&
                        (deptId == null || Number(td.dept_id) === Number(deptId))
                    ),
            );
            if (typeof window !== 'undefined') {
                window.dispatchEvent(new CustomEvent('dsh-sup-todos-sync', { detail: { count: next.length } }));
            }
            return next;
        });
    }, []);

    const value = useMemo(
        () => ({
            me,
            cats,
            dictItems,
            tasks,
            todos,
            stats,
            depts,
            defaultIssueLeaders,
            deptNames,
            dirUsers,
            personList,
            scopeName,
            attention,
            pendingImports,
            loading,
            loadError,
            scopeDenied,
            unauthorized,
            refreshTick,
            reload,
            dismissBranchTodo,
            ackingDirectiveId,
            ackDirective,
            activeTaskId,
            openTask: (taskOrId) => {
                const id = typeof taskOrId === 'object' ? taskOrId?.id || taskOrId?.task_id : taskOrId;
                if (id) setActiveTaskId(Number(id));
            },
            closeTask: () => setActiveTaskId(null),
            createState,
            openCreate: (categoryId = null) => setCreateState({ categoryId }),
            closeCreate: () => setCreateState(null),
            importState,
            openImport: (opts = {}) => setImportState(opts),
            closeImport: () => setImportState(null),
            taskListModal,
            openTaskList: (title, list) => setTaskListModal({ title, tasks: list || [] }),
            closeTaskList: () => setTaskListModal(null),
            activeMReportId,
            openMReportEditor: (id) => {
                if (id) setActiveMReportId(Number(id));
            },
            closeMReportEditor: () => setActiveMReportId(null),
            jumpMReportId,
            setJumpMReportId,
            qaOpen,
            openQa: () => setQaOpen(true),
            closeQa: () => setQaOpen(false),
            cockpitQaCtx,
            setCockpitQaCtx,
            leaderScopeMode,
            setLeaderScopeMode,
        }),
        [
            me,
            cats,
            dictItems,
            tasks,
            todos,
            stats,
            depts,
            defaultIssueLeaders,
            deptNames,
            dirUsers,
            personList,
            scopeName,
            attention,
            pendingImports,
            loading,
            loadError,
            scopeDenied,
            unauthorized,
            refreshTick,
            reload,
            dismissBranchTodo,
            ackingDirectiveId,
            ackDirective,
            activeTaskId,
            createState,
            importState,
            taskListModal,
            activeMReportId,
            jumpMReportId,
            qaOpen,
            cockpitQaCtx,
            leaderScopeMode,
        ],
    );

    return <SupDataContext.Provider value={value}>{children}</SupDataContext.Provider>;
}

export function useSupData() {
    return useContext(SupDataContext);
}
