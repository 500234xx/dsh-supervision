// 督办全局数据与全局抽屉调度上下文
import React, { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import { useToast } from '@dsh-web/ui';
import { rootApi, sanitizeErrorMessage, supApi, warmSupSession } from './api.js';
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
    const [dirUsers, setDirUsers] = useState([]);
    const [attention, setAttention] = useState([]);
    const [pendingImports, setPendingImports] = useState([]);

    const [loading, setLoading] = useState(true);
    const [revalidating, setRevalidating] = useState(false);
    const [loadError, setLoadError] = useState(null);
    const [scopeDenied, setScopeDenied] = useState(false);
    const [unauthorized, setUnauthorized] = useState(false);
    const [refreshTick, setRefreshTick] = useState(0);
    const reqSeqRef = useRef(0);
    const hydratedRef = useRef(false);

    // 全局抽屉与跨组件联动上下文状态
    const [activeTaskId, setActiveTaskId] = useState(null);
    const [createState, setCreateState] = useState(null); // null | { categoryId?: number }
    const [importState, setImportState] = useState(null); // null | { importId?, categoryId?, initialMinutesText?, initialMinutesTitle?, fromScenarioIntent? }
    const [taskListModal, setTaskListModal] = useState(null); // null | { title, tasks }
    const [activeMReportId, setActiveMReportId] = useState(null);
    const [activeMReportInputTodo, setActiveMReportInputTodo] = useState(null);
    const [jumpMReportId, setJumpMReportId] = useState(null);
    const [qaOpen, setQaOpen] = useState(false);
    const [cockpitQaCtx, setCockpitQaCtx] = useState(null);
    const [companyViewMode, setCompanyViewModeState] = useState('mine'); // 'mine' | 'company'
    const canCompanyReadonlyView = Boolean(me?.company_readonly_view);
    const setCompanyViewMode = useCallback((next) => {
        setCompanyViewModeState(next === 'company' ? 'company' : 'mine');
    }, []);

    // 监听工作台跨场景动作意图（智能会议纪要 -> 纪要智能识文立项），读取后立即清理 sessionStorage 防重复触发
    const consumeMinutesIntent = useCallback((rawIntent) => {
        if (!rawIntent) return false;
        let parsed = rawIntent;
        if (typeof rawIntent === 'string') {
            try {
                parsed = JSON.parse(rawIntent);
            } catch {
                return false;
            }
        }
        const payload = parsed?.detail && typeof parsed.detail === 'object' ? parsed.detail : parsed;
        if (!payload || payload.type !== 'create_from_minutes') return false;
        try {
            if (typeof window !== 'undefined' && window.sessionStorage) {
                window.sessionStorage.removeItem('dsh.scenario.intent');
            }
        } catch {
            // 忽略隐私模式 sessionStorage 异常
        }
        const minutesText = String(
            payload.content ?? payload.text ?? payload.minutes ?? payload.markdown ?? payload.body ?? '',
        ).trim();
        const minutesTitle = String(
            payload.title ?? payload.filename ?? payload.meetingTitle ?? '智能会议纪要定稿',
        ).trim();
        setImportState({
            categoryId: payload.categoryId ?? payload.category_id ?? undefined,
            initialMinutesText: minutesText,
            initialMinutesTitle: minutesTitle,
            fromScenarioIntent: true,
        });
        return true;
    }, []);

    useEffect(() => {
        if (typeof window === 'undefined') return undefined;
        try {
            const cached = window.sessionStorage?.getItem('dsh.scenario.intent');
            if (cached) {
                consumeMinutesIntent(cached);
            }
        } catch {
            // ignore storage read error
        }
        const onIntentEvent = (ev) => {
            consumeMinutesIntent(ev?.detail || ev);
        };
        window.addEventListener('dsh:scenario-intent', onIntentEvent);
        return () => window.removeEventListener('dsh:scenario-intent', onIntentEvent);
    }, [consumeMinutesIntent]);

    const reload = useCallback(async () => {
        const seq = ++reqSeqRef.current;
        if (!hydratedRef.current) {
            setLoading(true);
        } else {
            setRevalidating(true);
        }
        setLoadError(null);
        setScopeDenied(false);
        setUnauthorized(false);
        setRefreshTick((n) => n + 1);

        try {
            await warmSupSession();
            const tasksPath = companyViewMode === 'company' ? '/tasks?scope=company' : '/tasks';
            const [rMe, rCats, rDict, rTasks, rTodos, rStats, rDepts, rDir] = await Promise.allSettled([
                supApi('/me'),
                supApi('/categories'),
                supApi('/dict'),
                supApi(tasksPath),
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
                    (r.reason?.code === 'SUPERVISION_SCOPE_DENIED' ||
                        r.reason?.code === 'forbidden_scope' ||
                        (r.reason?.status === 403 &&
                            (String(r.reason?.message || '').includes('接入组织') ||
                                String(r.reason?.message || '').includes('成员准入名单')))),
            );
            if (denied) {
                setScopeDenied(true);
                return;
            }

            if (rMe.status === 'rejected') {
                setLoadError(sanitizeErrorMessage(rMe.reason, '加载当前登录身份失败，请点击重试'));
                return;
            }
            const meVal = rMe.value;
            hydratedRef.current = true;
            setMe(meVal);
            if (!meVal?.company_readonly_view && companyViewMode === 'company') {
                setCompanyViewModeState('mine');
            }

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
            }
            if (rDir.status === 'fulfilled') {
                const uList = rDir.value.users || [];
                setDirectoryUsers(uList);
                setDirUsers(uList);
            }

            if (rCats.status === 'rejected' || rTasks.status === 'rejected') {
                const errReason = rCats.status === 'rejected' ? rCats.reason : rTasks.reason;
                setLoadError(sanitizeErrorMessage(errReason, '加载督办数据失败，请点击重试'));
            }

            if (meVal?.inspector || meVal?.sup_admin || meVal?.platform_admin) {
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
                setLoadError(sanitizeErrorMessage(err, '加载督办数据失败，请点击重试'));
            }
        } finally {
            if (seq === reqSeqRef.current) {
                setLoading(false);
                setRevalidating(false);
            }
        }
    }, [companyViewMode]);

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
    const [ackingCoopKey, setAckingCoopKey] = useState(null);
    const [ackingNoticeId, setAckingNoticeId] = useState(null);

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

    const dismissBranchTodo = useCallback((taskId, deptId, kinds = ['branch_plan', 'branch_assign', 'coop_ack']) => {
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

    const ackCoopBranch = useCallback(
        async (taskId, deptId, { onAfter } = {}) => {
            if (!taskId || deptId == null) return;
            const key = `${taskId}-${deptId}`;
            setAckingCoopKey(key);
            try {
                await supApi(`/tasks/${taskId}/branches/${deptId}/coop-ack`, {
                    method: 'POST',
                    body: {},
                });
                toast?.('已确认知晓配合事项');
                dismissBranchTodo(taskId, deptId, ['coop_ack']);
                await reload();
                if (onAfter) await onAfter();
            } catch (err) {
                toast?.(err.message || '操作失败', 'danger');
            } finally {
                setAckingCoopKey(null);
            }
        },
        [dismissBranchTodo, reload, toast],
    );

    const ackNotice = useCallback(
        async (noticeId, { onAfter } = {}) => {
            if (!noticeId) return;
            setAckingNoticeId(noticeId);
            try {
                await supApi(`/notices/${noticeId}/ack`, { method: 'POST', body: {} });
                toast?.('已确认知晓退回提醒');
                setTodos((prev) => {
                    const next = (prev || []).filter(
                        (td) => !(td.kind === 'return_notice' && Number(td.notice_id) === Number(noticeId)),
                    );
                    if (typeof window !== 'undefined') {
                        window.dispatchEvent(new CustomEvent('dsh-sup-todos-sync', { detail: { count: next.length } }));
                    }
                    return next;
                });
                await reload();
                if (onAfter) await onAfter();
            } catch (err) {
                toast?.(err.message || '操作失败', 'danger');
            } finally {
                setAckingNoticeId(null);
            }
        },
        [reload, toast],
    );

    const value = useMemo(
        () => ({
            me,
            cats,
            dictItems,
            tasks,
            todos,
            stats,
            depts,
            deptNames,
            dirUsers,
            personList,
            attention,
            pendingImports,
            loading,
            revalidating,
            loadError,
            scopeDenied,
            unauthorized,
            refreshTick,
            reload,
            dismissBranchTodo,
            ackingDirectiveId,
            ackDirective,
            ackingCoopKey,
            ackCoopBranch,
            ackingNoticeId,
            ackNotice,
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
            activeMReportInputTodo,
            openMReportInput: (todo) => {
                if (todo && todo.mreport_id) setActiveMReportInputTodo(todo);
            },
            closeMReportInput: () => setActiveMReportInputTodo(null),
            jumpMReportId,
            setJumpMReportId,
            qaOpen,
            openQa: () => setQaOpen(true),
            closeQa: () => setQaOpen(false),
            cockpitQaCtx,
            setCockpitQaCtx,
            canCompanyReadonlyView,
            companyViewMode,
            setCompanyViewMode,
        }),
        [
            me,
            cats,
            dictItems,
            tasks,
            todos,
            stats,
            depts,
            deptNames,
            dirUsers,
            personList,
            attention,
            pendingImports,
            loading,
            revalidating,
            loadError,
            scopeDenied,
            unauthorized,
            refreshTick,
            reload,
            dismissBranchTodo,
            ackingDirectiveId,
            ackDirective,
            ackingCoopKey,
            ackCoopBranch,
            ackingNoticeId,
            ackNotice,
            activeTaskId,
            createState,
            importState,
            taskListModal,
            activeMReportId,
            activeMReportInputTodo,
            jumpMReportId,
            qaOpen,
            cockpitQaCtx,
            canCompanyReadonlyView,
            companyViewMode,
            setCompanyViewMode,
        ],
    );

    return <SupDataContext.Provider value={value}>{children}</SupDataContext.Provider>;
}

export function useSupData() {
    return useContext(SupDataContext);
}
