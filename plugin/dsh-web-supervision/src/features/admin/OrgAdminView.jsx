// 督办 2.1 组织与权限中心（源头直改零外部组织树依赖：督办成员与业务归口配置 + Excel 批量导入导出 + 全局视野策略）
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
    Button,
    CheckControl,
    CollapseBox,
    Combobox,
    DataTable,
    EmptyState,
    Field,
    FileDropzone,
    HelpTip,
    IconButton,
    InlineNotice,
    Input,
    Modal,
    NumberStepper,
    PersonPicker,
    SearchInput,
    Segmented,
    StatusDot,
    SuggestInput,
    Switch,
    TableSkeleton,
    Tag,
    useConfirm,
    useToast,
} from '@dsh-web/ui';
import { useSupData } from '../../app/DataProvider.jsx';
import { buildRootDownloadUrl, resolveSupBase, rootApi } from '../../app/api.js';
import { buildPersonOptions } from '../../lib/helpers.js';
import { Pagination, usePagination } from '../../shared/Pagination.jsx';
import { SerialLeaderPicker } from '../../shared/SerialLeaderPicker.jsx';

const _orgAdminCache = {
    orgData: null,
    membersSnap: null,
    adminUsers: [],
    deptAliasesData: null,
};

const DEFAULT_ROLE_OPTIONS = [
    { value: 'inspector', label: '督办专责' },
    { value: 'leader', label: '领导' },
    { value: 'dept_head', label: '部门负责人' },
    { value: 'executor', label: '执行人' },
];

const DASHBOARD_VIEW_OPTIONS = [
    { value: 'company_cockpit', label: '全景驾驶舱' },
    { value: 'leader_cockpit', label: '领导驾驶舱' },
    { value: 'dept', label: '部门工作台' },
    { value: 'todo', label: '个人工作台' },
];

const DASHBOARD_VIEW_LABEL_MAP = {
    company_cockpit: '全景驾驶舱',
    leader_cockpit: '领导驾驶舱',
    dept: '部门工作台',
    todo: '个人工作台',
};

let _aliasRowSeq = 0;
function stampAliasRows(rows = []) {
    return (rows || []).map((r) => (r && r._key ? r : { ...r, _key: `al-${++_aliasRowSeq}` }));
}

export function OrgAdminView() {
    const { reload } = useSupData();
    const toast = useToast();
    const confirm = useConfirm();

    const [orgData, setOrgData] = useState(() => _orgAdminCache.orgData);
    const [membersSnap, setMembersSnap] = useState(() => _orgAdminCache.membersSnap);
    const [adminUsers, setAdminUsers] = useState(() => _orgAdminCache.adminUsers);
    const [loading, setLoading] = useState(() => !_orgAdminCache.orgData);

    const [memberFilter, setMemberFilter] = useState('all'); // 'all' | 'configured' | 'unassigned'
    const [memberKw, setMemberKw] = useState('');
    const [importModalOpen, setImportModalOpen] = useState(false);
    const [importBusy, setImportBusy] = useState(false);

    const [editModal, setEditModal] = useState(null);
    const [mergeMemberModal, setMergeMemberModal] = useState(null); // { sourceUsername, sourceName, targetUsername }
    const [mergeMemberBusy, setMergeMemberBusy] = useState(false);
    const [saveMemberBusy, setSaveMemberBusy] = useState(false);

    const [rosterModalOpen, setRosterModalOpen] = useState(false);
    const [rosterBusy, setRosterBusy] = useState(false);

    const [newDeptOpen, setNewDeptOpen] = useState(false);
    const [newDeptName, setNewDeptName] = useState('');
    const [editDeptModal, setEditDeptModal] = useState(null); // { id, name, sort_no }
    const [mergeDeptModal, setMergeDeptModal] = useState(null); // { id, name, targetId }
    const [deptBusy, setDeptBusy] = useState(false);

    const [aliasRows, setAliasRows] = useState(() =>
        stampAliasRows(_orgAdminCache.deptAliasesData?.rows || []),
    );
    const [aliasDraftInput, setAliasDraftInput] = useState({});
    const [aliasBusy, setAliasBusy] = useState(false);

    const loadAll = useCallback(async ({ silent = false } = {}) => {
        if (!silent && !_orgAdminCache.orgData) {
            setLoading(true);
        }
        try {
            const [oRes, mRes, dRes, alRes] = await Promise.all([
                rootApi('/org'),
                rootApi('/admin/members'),
                rootApi('/admin/directory'),
                rootApi('/admin/org/dept-aliases').catch(() => null),
            ]);
            const nextUsers = buildPersonOptions(dRes.users || mRes.members || [], oRes.departments || [], {
                respectScope: false,
            });
            _orgAdminCache.orgData = oRes;
            _orgAdminCache.membersSnap = mRes;
            _orgAdminCache.adminUsers = nextUsers;
            setOrgData(oRes);
            setMembersSnap(mRes);
            setAdminUsers(nextUsers);
            if (alRes && Array.isArray(alRes.rows)) {
                const stamped = stampAliasRows(alRes.rows);
                _orgAdminCache.deptAliasesData = { ...alRes, rows: stamped };
                setAliasRows(stamped);
            }
        } catch (err) {
            toast?.(err.message || '加载督办成员与归口数据失败', 'danger');
        } finally {
            setLoading(false);
        }
    }, [toast]);

    useEffect(() => {
        loadAll({ silent: Boolean(_orgAdminCache.orgData) });
    }, [loadAll]);

    const refreshBoth = useCallback(async () => {
        await Promise.all([loadAll({ silent: true }), reload()]);
    }, [loadAll, reload]);

    const membersList = membersSnap?.members || [];
    const roleOptions = membersSnap?.role_options || DEFAULT_ROLE_OPTIONS;

    const deptTagSuggestions = useMemo(() => {
        const set = new Set(membersSnap?.dept_tags || []);
        for (const d of orgData?.departments || []) {
            if (d.enabled !== false && d.name) set.add(d.name);
        }
        return [...set].sort();
    }, [membersSnap?.dept_tags, orgData?.departments]);

    const memberCounts = useMemo(() => {
        let configured = 0;
        let unassigned = 0;
        for (const m of membersList) {
            if (m.configured) configured += 1;
            if (!m.dept_tag) unassigned += 1;
        }
        return { all: membersList.length, configured, unassigned };
    }, [membersList]);

    const filteredMembers = useMemo(() => {
        const q = memberKw.trim().toLowerCase();
        return membersList.filter((m) => {
            if (memberFilter === 'configured' && !m.configured) return false;
            if (memberFilter === 'unassigned' && Boolean(m.dept_tag)) return false;
            if (q) {
                const hay = `${m.username || ''} ${m.display_name || ''} ${m.dept_tag || ''} ${(m.roles_zh || []).join(' ')} ${(m.leader_dept_names || []).join(' ')} ${m.company_readonly_view ? '全局只读监督' : ''}`.toLowerCase();
                if (!hay.includes(q)) return false;
            }
            return true;
        });
    }, [membersList, memberFilter, memberKw]);

    const membersPag = usePagination(filteredMembers, {
        defaultPageSize: 15,
        pageSizeOptions: [15, 30, 50],
        resetKey: `${memberFilter}|${memberKw}`,
    });
    const deptsList = orgData?.departments || [];
    const deptsPag = usePagination(deptsList, {
        defaultPageSize: 15,
        pageSizeOptions: [15, 30, 50],
    });
    const aliasesPag = usePagination(aliasRows || [], {
        defaultPageSize: 15,
        pageSizeOptions: [15, 30, 50],
    });

    const handleDownloadTemplate = async () => {
        await resolveSupBase();
        const url = buildRootDownloadUrl('/admin/members/template');
        window.open(url, '_blank', 'noopener');
    };

    const handleImportExcelFiles = async (files) => {
        const file = files?.[0];
        if (!file) return;
        setImportBusy(true);
        try {
            const fd = new FormData();
            fd.append('file', file);
            const res = await rootApi('/admin/members/import', {
                method: 'POST',
                body: fd,
            });
            const deptHint = res.created_depts?.length
                ? `，自动新增部门中心：${res.created_depts.join('、')}`
                : '';
            setImportModalOpen(false);
            toast?.(`成功批量导入 ${res.imported || 0} 名成员配置${deptHint}`);
            await refreshBoth();
        } catch (err) {
            toast?.(err.message || '批量导入 Excel 失败', 'danger');
        } finally {
            setImportBusy(false);
        }
    };

    const openEditMemberModal = (row) => {
        const isInsp = (row.roles || []).includes('inspector');
        const hasCustom =
            Array.isArray(row.dashboard_views_custom) ||
            (!isInsp && Boolean(row.company_readonly_view));
        const effViews = Array.isArray(row.dashboard_views) ? [...row.dashboard_views] : [];
        const initViews = Array.isArray(row.dashboard_views_custom)
            ? [...row.dashboard_views_custom]
            : effViews;
        setEditModal({
            username: row.username,
            display_name: row.display_name || row.username,
            dept_tag: row.dept_tag || '',
            roles: [...(row.roles || [])],
            leader_dept_ids: [...(row.leader_dept_ids || [])].map(Number),
            sort_no: row.sort_no != null ? String(row.sort_no) : '1000',
            useCustomViews: hasCustom,
            dashboard_views: initViews,
            default_dashboard_views: Array.isArray(row.default_dashboard_views) ? [...row.default_dashboard_views] : effViews,
        });
    };

    const handleSaveMemberModal = async () => {
        if (!editModal) return;
        const un = String(editModal.username || '').trim();
        if (!un) {
            toast?.('人员账号不能为空', 'danger');
            return;
        }
        const nextRoles = editModal.roles || [];
        const hasLeaderRole = nextRoles.includes('leader');
        const nextCustomViews = editModal.useCustomViews ? (editModal.dashboard_views || []) : null;
        const parsedSort = Number(editModal.sort_no);
        const sortNoPayload = Number.isFinite(parsedSort) ? Math.round(parsedSort) : 1000;
        const crvPayload = Boolean(
            nextCustomViews
                ? nextCustomViews.includes('company_cockpit') && !nextRoles.includes('inspector')
                : false,
        );
        setSaveMemberBusy(true);
        try {
            const res = await rootApi(`/admin/members/${encodeURIComponent(un)}`, {
                method: 'PUT',
                body: {
                    display_name: String(editModal.display_name || '').trim(),
                    dept_tag: String(editModal.dept_tag || '').trim(),
                    roles: nextRoles,
                    leader_dept_ids: hasLeaderRole ? (editModal.leader_dept_ids || []) : [],
                    sort_no: sortNoPayload,
                    dashboard_views: nextCustomViews,
                    company_readonly_view: crvPayload,
                },
            });
            toast?.(
                res.created_dept
                    ? `已保存「${res.member?.display_name || un}」归口、角色与驾驶舱配置，并自动创建部门中心「${res.member?.dept_tag}」`
                    : `已保存「${res.member?.display_name || un}」归口、角色与驾驶舱配置`,
            );
            setEditModal(null);
            await refreshBoth();
        } catch (err) {
            toast?.(err.message || '保存成员配置失败', 'danger');
        } finally {
            setSaveMemberBusy(false);
        }
    };

    const handleMergeMember = async () => {
        if (!mergeMemberModal?.sourceUsername || !mergeMemberModal?.targetUsername) {
            toast?.('请选择保留的目标通讯录正式账号', 'danger');
            return;
        }
        setMergeMemberBusy(true);
        try {
            await rootApi('/admin/members/merge', {
                method: 'POST',
                body: {
                    source_username: mergeMemberModal.sourceUsername,
                    target_username: mergeMemberModal.targetUsername,
                },
            });
            toast?.(`已将「${mergeMemberModal.sourceUsername}」的历史任务、审批步骤与角色无损迁移至「${mergeMemberModal.targetUsername}」`);
            setMergeMemberModal(null);
            await refreshBoth();
        } catch (err) {
            toast?.(err.message || '合并重名账号失败', 'danger');
        } finally {
            setMergeMemberBusy(false);
        }
    };

    const handleImportRosterFiles = async (files) => {
        const file = files?.[0];
        if (!file) return;
        setRosterBusy(true);
        try {
            const fd = new FormData();
            fd.append('file', file);
            const res = await rootApi('/admin/org/import-roster', {
                method: 'POST',
                body: fd,
            });
            setRosterModalOpen(false);
            toast?.(
                `已按通讯录顺序更新 ${res.dept_updated || 0} 个部门中心及 ${res.member_updated || 0} 名成员的看板排序`,
            );
            await refreshBoth();
        } catch (err) {
            toast?.(err.message || '导入通讯录排序失败', 'danger');
        } finally {
            setRosterBusy(false);
        }
    };

    const handleSaveQcPolicy = async (patch) => {
        try {
            await rootApi('/admin/org/qc-policy', {
                method: 'PUT',
                body: patch,
            });
            toast?.('已更新空话套话质量检测可见范围');
            await refreshBoth();
        } catch (err) {
            toast?.(err.message || '保存质量检测可见范围失败', 'danger');
        }
    };

    const handleRoleChange = async (dept, roleKey, val) => {
        try {
            const cur = dept.roles || {};
            const curHeads = Array.isArray(cur.heads) ? cur.heads : cur.head ? [cur.head] : [];
            const nextHeads = roleKey === 'heads' ? (Array.isArray(val) ? val : []) : curHeads;
            await rootApi(`/admin/departments/${dept.id}/roles`, {
                method: 'PUT',
                body: {
                    admin: roleKey === 'admin' ? (val || null) : (cur.admin || null),
                    heads: nextHeads,
                    head: nextHeads[0] || null,
                    leader: roleKey === 'leader' ? (val || null) : (cur.leader || null),
                },
            });
            toast?.(`已更新「${dept.name}」角色绑定`);
            await refreshBoth();
        } catch (err) {
            toast?.(err.message || '保存部门角色失败', 'danger');
        }
    };

    const handleToggleDept = async (dept) => {
        try {
            await rootApi(`/admin/departments/${dept.id}`, {
                method: 'PATCH',
                body: { enabled: !dept.enabled },
            });
            await refreshBoth();
        } catch (err) {
            toast?.(err.message || '切换部门启用状态失败', 'danger');
        }
    };

    const handleCreateDept = async () => {
        if (!newDeptName.trim()) {
            toast?.('请输入部门中心名称', 'danger');
            return;
        }
        setDeptBusy(true);
        try {
            await rootApi('/admin/departments', {
                method: 'POST',
                body: { name: newDeptName.trim() },
            });
            setNewDeptName('');
            setNewDeptOpen(false);
            toast?.('已新建部门中心');
            await refreshBoth();
        } catch (err) {
            toast?.(err.message || '新建部门中心失败', 'danger');
        } finally {
            setDeptBusy(false);
        }
    };

    const handleRenameDept = async () => {
        if (!editDeptModal) return;
        const nm = String(editDeptModal.name || '').trim();
        if (!nm) {
            toast?.('部门名称不能为空', 'danger');
            return;
        }
        const snNum = Number(editDeptModal.sort_no);
        const body = { name: nm };
        if (Number.isFinite(snNum)) body.sort_no = Math.round(snNum);
        setDeptBusy(true);
        try {
            await rootApi(`/admin/departments/${editDeptModal.id}`, {
                method: 'PATCH',
                body,
            });
            setEditDeptModal(null);
            toast?.(`已保存部门「${nm}」信息与排序`);
            await refreshBoth();
        } catch (err) {
            toast?.(err.message || '修改部门信息失败', 'danger');
        } finally {
            setDeptBusy(false);
        }
    };

    const handleDeleteDept = async (dept) => {
        if (confirm) {
            const ok = await confirm({
                title: `确认删除部门「${dept.name}」？`,
                body: '仅可删除尚未关联任务支线、月报记录及成员归口的空闲部门；若已有历史关联，请改用启停开关停用。',
                confirmText: '确认删除',
                cancelText: '取消',
                tone: 'danger',
            });
            if (!ok) return;
        }
        setDeptBusy(true);
        try {
            await rootApi(`/admin/departments/${dept.id}`, { method: 'DELETE' });
            toast?.(`已删除部门「${dept.name}」`);
            await refreshBoth();
        } catch (err) {
            toast?.(err.message || '删除部门失败', 'danger');
        } finally {
            setDeptBusy(false);
        }
    };

    const handleMergeDept = async () => {
        if (!mergeDeptModal?.id || !mergeDeptModal?.targetId) {
            toast?.('请选择要并入的目标正式部门', 'danger');
            return;
        }
        const srcName = mergeDeptModal.name;
        const targetObj = (orgData?.departments || []).find(
            (d) => Number(d.id) === Number(mergeDeptModal.targetId),
        );
        const dstName = targetObj?.name || '';
        setDeptBusy(true);
        try {
            const res = await rootApi(`/admin/departments/${mergeDeptModal.id}/merge`, {
                method: 'POST',
                body: { target_dept_id: Number(mergeDeptModal.targetId) },
            });
            const m = res?.merged || {};
            toast?.(
                `已将「${srcName}」无损并入「${dstName}」（迁移成员 ${m.members || 0} 人、任务支线 ${(m.branches || 0) + (m.branches_deduped || 0)} 条，并自动登记别名）`,
            );
            setMergeDeptModal(null);
            await refreshBoth();
        } catch (err) {
            toast?.(err.message || '合并部门失败', 'danger');
        } finally {
            setDeptBusy(false);
        }
    };

    const enabledDeptOptions = useMemo(
        () =>
            (orgData?.departments || [])
                .filter((d) => d.enabled !== false && d.name)
                .map((d) => ({ value: d.name, label: d.name })),
        [orgData?.departments],
    );

    const handleBringSuggestedAliases = () => {
        const derivedAbbrev = _orgAdminCache.deptAliasesData?.derived_abbrev_map || {};
        const derivedShort = _orgAdminCache.deptAliasesData?.derived_short_map || {};
        const byDeptDerived = {};
        for (const [abbr, full] of Object.entries(derivedAbbrev)) {
            if (!byDeptDerived[full]) byDeptDerived[full] = [];
            byDeptDerived[full].push(abbr);
        }
        const existingDepts = new Set((aliasRows || []).map((r) => r.dept_name).filter(Boolean));
        const nextRows = (aliasRows || []).map((r) => {
            const sugAliases = byDeptDerived[r.dept_name] || r.derived_aliases || [];
            const sugShort = derivedShort[r.dept_name] || r.derived_short_name || '';
            return {
                ...r,
                aliases: r.aliases?.length ? r.aliases : sugAliases.slice(0, 3),
                short_name: r.short_name || (sugShort && sugShort !== r.dept_name ? sugShort : ''),
            };
        });
        for (const opt of enabledDeptOptions) {
            if (!existingDepts.has(opt.value)) {
                const sugAliases = byDeptDerived[opt.value] || [];
                const sugShort = derivedShort[opt.value] || '';
                nextRows.push({
                    dept_name: opt.value,
                    aliases: sugAliases.slice(0, 3),
                    short_name: sugShort && sugShort !== opt.value ? sugShort : '',
                    derived_aliases: sugAliases,
                    derived_short_name: sugShort || opt.value,
                });
            }
        }
        setAliasRows(stampAliasRows(nextRows));
        toast?.('已带入当前部门自动派生的无歧义简称建议，请核对后点击保存');
    };

    const handleAddAliasRow = () => {
        const used = new Set((aliasRows || []).map((r) => r.dept_name).filter(Boolean));
        const unused = enabledDeptOptions.find((o) => !used.has(o.value))?.value || '';
        const nextCount = (aliasRows || []).length + 1;
        setAliasRows((prev) =>
            stampAliasRows([
                ...(prev || []),
                {
                    dept_name: unused,
                    aliases: [],
                    short_name: '',
                    derived_aliases: [],
                    derived_short_name: unused,
                },
            ]),
        );
        aliasesPag.setPage(Math.max(1, Math.ceil(nextCount / aliasesPag.pageSize)));
    };

    const handleSaveDeptAliases = async () => {
        setAliasBusy(true);
        try {
            const cleanedRows = (aliasRows || [])
                .filter((r) => String(r.dept_name || '').trim())
                .map((r) => ({
                    dept_name: String(r.dept_name).trim(),
                    aliases: (r.aliases || []).map((a) => String(a || '').trim()).filter(Boolean),
                    short_name: String(r.short_name || '').trim(),
                }));
            const res = await rootApi('/admin/org/dept-aliases', {
                method: 'PUT',
                body: { rows: cleanedRows },
            });
            const stamped = stampAliasRows(res.rows || []);
            _orgAdminCache.deptAliasesData = { ...res, rows: stamped };
            setAliasRows(stamped);
            setAliasDraftInput({});
            toast?.('已保存部门简称与月报短名映射配置');
        } catch (err) {
            toast?.(err.message || '保存部门简称映射失败', 'danger');
        } finally {
            setAliasBusy(false);
        }
    };

    const memberColumns = useMemo(
        () => [
            {
                key: 'person',
                title: '姓名 / 账号',
                width: '18%',
                render: (row) => (
                    <div>
                        <div className="q-cell-title q-nowrap">{row.display_name || row.username}</div>
                        <div className="q-cell-meta">
                            <span className="sup-meta-seg q-mono">{row.username}</span>
                            {row.authorized === false ? (
                                <span className="sup-meta-seg">
                                    <StatusDot tone="danger" label="账号已停用" />
                                </span>
                            ) : null}
                        </div>
                    </div>
                ),
            },
            {
                key: 'dept_tag',
                title: '部门中心',
                width: '24%',
                render: (row) =>
                    row.dept_tag ? (
                        <StatusDot tone="active" label={row.dept_tag} />
                    ) : (
                        <StatusDot tone="warn" label="待分配归口" />
                    ),
            },
            {
                key: 'roles',
                title: '督办角色与驾驶舱',
                render: (row) => {
                    const effViews = Array.isArray(row.dashboard_views) ? row.dashboard_views : [];
                    const isCustomViews = Array.isArray(row.dashboard_views_custom);
                    return (
                        <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
                            {row.roles_zh?.length ? (
                                <div style={{ display: 'flex', gap: 4, flexWrap: 'wrap' }}>
                                    {(row.roles_zh || []).map((rz) => (
                                        <Tag key={rz}>{rz}</Tag>
                                    ))}
                                    {row.sort_no != null && Number(row.sort_no) < 1000 ? (
                                        <Tag>{`序 ${row.sort_no}`}</Tag>
                                    ) : null}
                                </div>
                            ) : (
                                <span className="q-subtle">未指定角色</span>
                            )}
                            {effViews.length > 0 ? (
                                <div style={{ display: 'flex', gap: 4, flexWrap: 'wrap', alignItems: 'center' }}>
                                    {effViews.map((vk) => (
                                        <Tag key={vk} tone={isCustomViews ? 'brand' : undefined}>
                                            {DASHBOARD_VIEW_LABEL_MAP[vk] || vk}
                                        </Tag>
                                    ))}
                                    {isCustomViews ? <span className="q-subtle" style={{ fontSize: 11 }}>已定制</span> : null}
                                </div>
                            ) : null}
                            {row.leader_dept_names?.length ? (
                                <span className="q-subtle" style={{ fontSize: 12 }}>
                                    分管：{row.leader_dept_names.join('、')}
                                </span>
                            ) : null}
                        </div>
                    );
                },
            },
            {
                key: 'actions',
                title: '配置操作',
                isActions: true,
                alwaysShowActions: true,
                render: (row) => (
                    <div className="q-actions">
                        <Button
                            size="sm"
                            variant="secondary"
                            icon="pencil"
                            onClick={() => openEditMemberModal(row)}
                            data-testid={`sup-admin-member-edit-${row.username}`}
                        >
                            编辑配置
                        </Button>
                        <IconButton
                            icon="layers"
                            label={`将重名账号 ${row.username} 合并至正式账号`}
                            size="sm"
                            onClick={() =>
                                setMergeMemberModal({
                                    sourceUsername: row.username,
                                    sourceName: row.display_name || row.username,
                                    targetUsername: '',
                                })
                            }
                            data-testid={`sup-admin-member-merge-${row.username}`}
                        />
                    </div>
                ),
            },
        ],
        [],
    );

    const deptColumns = useMemo(
        () => [
            {
                key: 'name',
                title: '部门中心 / 专班',
                width: '24%',
                render: (row) => (
                    <div>
                        <div className="q-cell-title">{row.name}</div>
                        <div className="q-cell-meta">
                            <span className="sup-meta-seg q-mono">{`序 ${row.sort_no ?? 1000}`}</span>
                            <span className="sup-meta-seg">
                                <StatusDot
                                    tone={row.enabled ? 'active' : 'idle'}
                                    label={row.enabled ? '启用' : '停用'}
                                />
                            </span>
                            <span className="sup-meta-seg q-nowrap">承办人 {(row.members || []).length} 人</span>
                        </div>
                    </div>
                ),
            },
            {
                key: 'head',
                title: '部门负责人（可多选 · 或签）',
                width: '32%',
                render: (row) => {
                    const curHeads = Array.isArray(row.roles?.heads)
                        ? row.roles.heads
                        : row.roles?.head
                          ? [row.roles.head]
                          : [];
                    return (
                        <SerialLeaderPicker
                            users={adminUsers}
                            preferDeptName={row.name}
                            disabled={!row.enabled}
                            value={curHeads}
                            onChange={(v) => handleRoleChange(row, 'heads', v)}
                            placeholder="可多选多位部门负责人"
                            testId={`sup-admin-dept-heads-${row.id}`}
                        />
                    );
                },
            },
            {
                key: 'leader',
                title: '分管领导',
                priority: 2,
                width: '26%',
                render: (row) => (
                    <PersonPicker
                        users={adminUsers}
                        disabled={!row.enabled}
                        value={row.roles?.leader || ''}
                        onChange={(v) => handleRoleChange(row, 'leader', v)}
                        placeholder="选择分管领导"
                    />
                ),
            },
            {
                key: 'enabled',
                title: '状态与操作',
                align: 'center',
                width: 176,
                render: (row) => (
                    <div style={{ display: 'inline-flex', alignItems: 'center', gap: 6, justifyContent: 'center' }}>
                        <Switch
                            checked={Boolean(row.enabled)}
                            disabled={deptBusy}
                            onChange={() => handleToggleDept(row)}
                            label={`启用 ${row.name}`}
                        />
                        <IconButton
                            icon="pencil"
                            label={`编辑 ${row.name} 名称与排序`}
                            size="sm"
                            disabled={deptBusy}
                            onClick={() =>
                                setEditDeptModal({
                                    id: row.id,
                                    name: row.name || '',
                                    sort_no: String(row.sort_no ?? 1000),
                                })
                            }
                            data-testid={`sup-admin-dept-edit-${row.id}`}
                        />
                        <IconButton
                            icon="layers"
                            label={`将 ${row.name} 合并至其他部门`}
                            size="sm"
                            disabled={deptBusy}
                            onClick={() => setMergeDeptModal({ id: row.id, name: row.name || '', targetId: '' })}
                            data-testid={`sup-admin-dept-merge-${row.id}`}
                        />
                        <IconButton
                            icon="trash"
                            label={`删除 ${row.name}`}
                            size="sm"
                            disabled={deptBusy}
                            onClick={() => handleDeleteDept(row)}
                            data-testid={`sup-admin-dept-del-${row.id}`}
                        />
                    </div>
                ),
            },
        ],
        [adminUsers, deptBusy],
    );

    const aliasColumns = useMemo(
        () => [
            {
                key: 'dept_name',
                title: '目标归口部门',
                width: '24%',
                render: (row) => (
                    <Combobox
                        value={row.dept_name || ''}
                        options={enabledDeptOptions}
                        onChange={(val) =>
                            setAliasRows((prev) =>
                                prev.map((item) =>
                                    item._key === row._key ? { ...item, dept_name: val } : item,
                                ),
                            )
                        }
                        placeholder="选择归口部门"
                    />
                ),
            },
            {
                key: 'aliases',
                title: '纪要常用简称',
                render: (row) => {
                    const rKey = row._key;
                    const draftVal = aliasDraftInput[rKey] || '';
                    const addAliasChip = () => {
                        const token = draftVal.trim();
                        if (!token) return;
                        setAliasRows((prev) =>
                            prev.map((item) =>
                                item._key === rKey
                                    ? {
                                          ...item,
                                          aliases: item.aliases?.includes(token)
                                              ? item.aliases
                                              : [...(item.aliases || []), token],
                                      }
                                    : item,
                            ),
                        );
                        setAliasDraftInput((prev) => ({ ...prev, [rKey]: '' }));
                    };
                    return (
                        <div className="sup-alias-chips">
                            {(row.aliases || []).map((al) => (
                                <Tag
                                    key={al}
                                    onRemove={() =>
                                        setAliasRows((prev) =>
                                            prev.map((item) =>
                                                item._key === rKey
                                                    ? {
                                                          ...item,
                                                          aliases: (item.aliases || []).filter(
                                                              (x) => x !== al,
                                                          ),
                                                      }
                                                    : item,
                                            ),
                                        )
                                    }
                                >
                                    {al}
                                </Tag>
                            ))}
                            {(row.derived_aliases || [])
                                .filter((da) => !(row.aliases || []).includes(da))
                                .slice(0, 3)
                                .map((da) => (
                                    <Tag key={`drv-${da}`} tone="idle">
                                        {`自动:${da}`}
                                    </Tag>
                                ))}
                            <div className="sup-alias-add">
                                <Input
                                    size="sm"
                                    value={draftVal}
                                    onChange={(e) =>
                                        setAliasDraftInput((prev) => ({
                                            ...prev,
                                            [rKey]: e.target.value,
                                        }))
                                    }
                                    onKeyDown={(e) => {
                                        if (e.key === 'Enter') {
                                            e.preventDefault();
                                            addAliasChip();
                                        }
                                    }}
                                    placeholder="输入简称后回车"
                                />
                                <Button size="sm" variant="ghost" icon="plus" onClick={addAliasChip}>
                                    添加
                                </Button>
                            </div>
                        </div>
                    );
                },
            },
            {
                key: 'short_name',
                title: '月报短名',
                width: '22%',
                render: (row) => (
                    <Input
                        value={row.short_name || ''}
                        onChange={(e) =>
                            setAliasRows((prev) =>
                                prev.map((item) =>
                                    item._key === row._key
                                        ? { ...item, short_name: e.target.value }
                                        : item,
                                ),
                            )
                        }
                        placeholder={
                            row.derived_short_name
                                ? `自动：${row.derived_short_name}`
                                : '填写月报短名'
                        }
                    />
                ),
            },
            {
                key: 'actions',
                title: '操作',
                align: 'center',
                width: 76,
                isActions: true,
                alwaysShowActions: true,
                render: (row) => (
                    <div className="q-actions">
                        <IconButton
                            icon="trash"
                            label="删除映射行"
                            size="sm"
                            onClick={() =>
                                setAliasRows((prev) =>
                                    prev.filter((item) => item._key !== row._key),
                                )
                            }
                        />
                    </div>
                ),
            },
        ],
        [aliasDraftInput, enabledDeptOptions],
    );

    if (loading && !orgData) return <TableSkeleton rows={5} />;
    if (!orgData) {
        return (
            <EmptyState
                icon="alert"
                title="无法读取督办成员与归口配置"
                desc="请检查网络连接或确认当前账号具备督办管理权限后重试。"
                action={<Button size="sm" onClick={() => loadAll()}>重试</Button>}
            />
        );
    }

    return (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 24 }} data-testid="sup-view-body-manage">
            <section className="sup-panel sup-stagger-item" style={{ '--sup-i': 0 }} data-testid="sup-admin-members-panel">
                <div className="sup-panel__head">
                    <div className="sup-title-with-help">
                        <div className="sup-panel__title">督办成员与部门中心配置</div>
                        <HelpTip text="仅从平台底座 /ops 同步获授本场景权限的在用实名账号（不在 /ops 授权范围的外部账号自动过滤）；支持按人编辑部门中心、分管范围与督办角色，或下载标准 Excel 模板一键批量导入「账号 | 姓名 | 部门中心 | 督办角色」。" />
                    </div>
                    <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                        <Button
                            size="sm"
                            variant="secondary"
                            icon="download"
                            onClick={handleDownloadTemplate}
                            data-testid="sup-admin-members-template-btn"
                        >
                            下载 Excel 模板
                        </Button>
                        <Button
                            size="sm"
                            variant="secondary"
                            icon="upload"
                            busy={importBusy}
                            onClick={() => setImportModalOpen(true)}
                            data-testid="sup-admin-members-import-btn"
                        >
                            批量导入 Excel
                        </Button>
                    </div>
                </div>

                <div className="sup-toolbar" style={{ justifyContent: 'space-between' }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
                        <Segmented
                            items={[
                                { value: 'all', label: `全部授权人员 (${memberCounts.all})` },
                                { value: 'configured', label: `已配归口/角色 (${memberCounts.configured})` },
                                { value: 'unassigned', label: `未配部门 (${memberCounts.unassigned})` },
                            ]}
                            value={memberFilter}
                            onChange={setMemberFilter}
                            testId="sup-admin-members-filter"
                        />
                        <SearchInput
                            value={memberKw}
                            onChange={setMemberKw}
                            placeholder="搜索账号、姓名、部门中心或角色…"
                            className="sup-search"
                            data-testid="sup-admin-members-search"
                        />
                    </div>
                </div>

                <DataTable
                    columns={memberColumns}
                    rows={membersPag.pageItems}
                    rowKey="username"
                    emptyTitle="暂无匹配的成员记录"
                    emptyDesc="人员增删与准入请在平台底座运营管控台（/ops）维护；本表支持在线编辑成员归口与角色或导入 4 列 Excel 模板。"
                    ariaLabel="督办成员与部门中心配置表"
                    testId="sup-admin-members-table"
                />
                <Pagination
                    total={membersPag.total}
                    page={membersPag.page}
                    pageSize={membersPag.pageSize}
                    pageSizeOptions={membersPag.pageSizeOptions}
                    onPageChange={membersPag.setPage}
                    onPageSizeChange={membersPag.setPageSize}
                    testId="sup-admin-members-pagination"
                />
            </section>

            <section className="sup-panel sup-stagger-item" style={{ '--sup-i': 1 }} data-testid="sup-admin-qc-policy-panel">
                <div className="sup-title-with-help">
                    <div className="sup-panel__title">空话套话质量检测模块可见范围配置</div>
                    <HelpTip text="勾选允许查看 AI「质量诊断 · 空话套话」提示块的角色（未勾选角色在任务详情与驾驶舱均隐藏诊断提示）。" />
                </div>
                <div style={{ display: 'flex', gap: 16, flexWrap: 'wrap' }}>
                    {[
                        { key: 'inspector', label: '督办专责' },
                        { key: 'dept_head', label: '部门负责人' },
                        { key: 'lead_leader', label: '任务牵头领导（分管领导）' },
                        { key: 'issue_leader', label: '任务下达领导（大领导）' },
                        { key: 'executor', label: '执行人' },
                    ].map((rk) => {
                        const curRoles = orgData.qc_policy?.roles || ['inspector', 'dept_head'];
                        const checked = curRoles.includes(rk.key);
                        return (
                            <CheckControl
                                key={rk.key}
                                checked={checked}
                                onChange={(next) => {
                                    const nextRoles = next
                                        ? [...new Set([...curRoles, rk.key])]
                                        : curRoles.filter((x) => x !== rk.key);
                                    handleSaveQcPolicy({ roles: nextRoles });
                                }}
                                testId={`sup-admin-qc-role-${rk.key}`}
                            >
                                {rk.label}
                            </CheckControl>
                        );
                    })}
                </div>
                <Field label="特批可见人员名单（可选，不受角色勾选限制）">
                    <PersonPicker
                        multiple
                        users={adminUsers}
                        value={orgData.qc_policy?.users || []}
                        onChange={(v) => handleSaveQcPolicy({ users: v || [] })}
                        placeholder="可选指定额外允许查看质量诊断的人员"
                        testId="sup-admin-qc-users"
                    />
                </Field>
            </section>

            <section className="sup-stagger-item" style={{ '--sup-i': 3, display: 'flex', flexDirection: 'column', gap: 12 }}>
                <div className="sup-subhead">
                    <div className="sup-title-with-help">
                        <div className="q-section-title">业务归口部门与角色配置</div>
                        <HelpTip text="成员归口保存或 Excel 导入会自动同步生成归口部门；立项选中归口部门时自动带出对应的部门负责人（含部门管理能力）与分管领导。" />
                    </div>
                    <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                        <Button
                            size="sm"
                            variant="secondary"
                            icon="upload"
                            busy={rosterBusy}
                            onClick={() => setRosterModalOpen(true)}
                            data-testid="sup-admin-roster-import-btn"
                        >
                            导入通讯录排序
                        </Button>
                        <Button
                            size="sm"
                            variant="secondary"
                            icon="plus"
                            onClick={() => setNewDeptOpen(true)}
                            data-testid="sup-admin-dept-add-btn"
                        >
                            手工新增归口部门
                        </Button>
                    </div>
                </div>

                <DataTable
                    columns={deptColumns}
                    rows={deptsPag.pageItems}
                    rowKey="id"
                    emptyTitle="尚未配置业务归口部门"
                    emptyDesc="在上方「督办成员与业务归口配置」中填写人员归口、批量导入 Excel 或点击「手工新增归口部门」即可创建。"
                    ariaLabel="业务归口部门角色矩阵"
                    testId="sup-admin-dept-table"
                />
                <Pagination
                    total={deptsPag.total}
                    page={deptsPag.page}
                    pageSize={deptsPag.pageSize}
                    pageSizeOptions={deptsPag.pageSizeOptions}
                    onPageChange={deptsPag.setPage}
                    onPageSizeChange={deptsPag.setPageSize}
                    testId="sup-admin-dept-pagination"
                />
            </section>

            <section className="sup-panel sup-stagger-item" style={{ '--sup-i': 4 }} data-testid="sup-admin-dept-aliases-panel">
                <div className="sup-panel__head">
                    <div className="sup-title-with-help">
                        <div className="sup-panel__title">部门简称与报表短名映射</div>
                        <HelpTip text="配置会议纪要 AI 智能点名识别的部门简称标签与月报附表展示短名；留空时自动沿用基于当前部门集合无歧义构词派生的简称。" />
                    </div>
                    <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                        <Button
                            size="sm"
                            variant="secondary"
                            icon="spark"
                            onClick={handleBringSuggestedAliases}
                            data-testid="sup-admin-aliases-suggest-btn"
                        >
                            一键带入建议行
                        </Button>
                        <Button
                            size="sm"
                            variant="secondary"
                            icon="plus"
                            onClick={handleAddAliasRow}
                            data-testid="sup-admin-aliases-add-btn"
                        >
                            新增映射行
                        </Button>
                        <Button
                            size="sm"
                            variant="primary"
                            busy={aliasBusy}
                            onClick={handleSaveDeptAliases}
                            data-testid="sup-admin-aliases-save-btn"
                        >
                            保存映射配置
                        </Button>
                    </div>
                </div>
                <DataTable
                    columns={aliasColumns}
                    rows={aliasesPag.pageItems}
                    rowKey="_key"
                    compact
                    emptyTitle="暂未配置自定义部门简称映射"
                    emptyDesc="点击右上角「一键带入建议行」可自动带入无歧义部门简称建议。"
                    emptyAction={
                        <Button
                            size="sm"
                            variant="secondary"
                            icon="spark"
                            onClick={handleBringSuggestedAliases}
                        >
                            一键带入建议行
                        </Button>
                    }
                    ariaLabel="部门简称与报表短名映射表"
                    testId="sup-admin-dept-aliases-table"
                />
                <Pagination
                    total={aliasesPag.total}
                    page={aliasesPag.page}
                    pageSize={aliasesPag.pageSize}
                    pageSizeOptions={aliasesPag.pageSizeOptions}
                    onPageChange={aliasesPag.setPage}
                    onPageSizeChange={aliasesPag.setPageSize}
                    testId="sup-admin-aliases-pagination"
                />
            </section>

            <Modal
                open={importModalOpen}
                size="s"
                title="批量导入成员归口与角色"
                onClose={() => !importBusy && setImportModalOpen(false)}
                testId="sup-admin-members-import-modal"
                footer={
                    <>
                        <Button
                            variant="secondary"
                            icon="download"
                            disabled={importBusy}
                            onClick={handleDownloadTemplate}
                            data-testid="sup-admin-members-modal-template-btn"
                        >
                            下载 4 列标准模板
                        </Button>
                        <div style={{ flex: 1 }} />
                        <Button
                            variant="ghost"
                            disabled={importBusy}
                            onClick={() => setImportModalOpen(false)}
                        >
                            关闭
                        </Button>
                    </>
                }
            >
                <FileDropzone
                    accept=".xlsx,.xlsm"
                    disabled={importBusy}
                    label={
                        importBusy
                            ? '正在校验并导入成员归口配置…'
                            : '拖拽或选择 4 列标准成员配置 Excel（.xlsx）'
                    }
                    hint="列格式：账号 | 姓名 | 部门中心 | 督办角色；新部门中心将自动创建并启用"
                    onFiles={handleImportExcelFiles}
                    testId="sup-admin-members-dropzone"
                />
            </Modal>

            <Modal
                open={Boolean(editModal)}
                size="m"
                title={`编辑归口与角色 · ${editModal?.display_name || editModal?.username || ''}`}
                onClose={() => setEditModal(null)}
                testId="sup-admin-member-modal"
                footer={
                    <>
                        <Button variant="ghost" onClick={() => setEditModal(null)}>
                            取消
                        </Button>
                        <Button
                            variant="primary"
                            busy={saveMemberBusy}
                            onClick={handleSaveMemberModal}
                            data-testid="sup-admin-member-save-btn"
                        >
                            保存归口与角色
                        </Button>
                    </>
                }
            >
                {editModal ? (
                    <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
                        <Field label="人员展示姓名">
                            <Input
                                value={editModal.display_name}
                                onChange={(e) =>
                                    setEditModal((prev) => ({ ...prev, display_name: e.target.value }))
                                }
                                placeholder="留空默认使用平台实名"
                                data-testid="sup-admin-member-name-input"
                            />
                        </Field>

                        <Field
                            label="所属部门中心"
                            helpTip="直接输入或点选部门中心名称；若尚不存在将自动创建并启用，留空则归入「待分配归口」。"
                        >
                            <SuggestInput
                                value={editModal.dept_tag}
                                onChange={(val) =>
                                    setEditModal((prev) => ({ ...prev, dept_tag: val }))
                                }
                                options={deptTagSuggestions}
                                placeholder="如：综合管理部、技术发展部"
                                testId="sup-admin-member-dept-input"
                            />
                        </Field>

                        {deptTagSuggestions.length > 0 ? (
                            <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', alignItems: 'center' }}>
                                <span className="q-subtle">已有部门快选：</span>
                                {deptTagSuggestions.map((dt) => (
                                    <Button
                                        key={dt}
                                        size="sm"
                                        variant="secondary"
                                        className="sup-pill-btn"
                                        onClick={() =>
                                            setEditModal((prev) => ({ ...prev, dept_tag: dt }))
                                        }
                                    >
                                        {dt}
                                    </Button>
                                ))}
                            </div>
                        ) : null}

                        <Field label="督办角色（4 大标准角色可自由叠加）">
                            <div style={{ display: 'flex', gap: 14, flexWrap: 'wrap', paddingTop: 4 }}>
                                {roleOptions.map((ro) => {
                                    const checked = (editModal.roles || []).includes(ro.value);
                                    return (
                                        <CheckControl
                                            key={ro.value}
                                            checked={checked}
                                            onChange={(next) => {
                                                setEditModal((prev) => {
                                                    const cur = prev.roles || [];
                                                    const nextRoles = next
                                                        ? [...new Set([...cur, ro.value])]
                                                        : cur.filter((x) => x !== ro.value);
                                                    return { ...prev, roles: nextRoles };
                                                });
                                            }}
                                            testId={`sup-admin-member-role-${ro.value}`}
                                        >
                                            {ro.label}
                                        </CheckControl>
                                    );
                                })}
                            </div>
                        </Field>

                        <CollapseBox
                            open={(editModal?.roles || []).includes('leader')}
                            testId="sup-admin-member-leader-collapse"
                        >
                            <Field
                                label="分管部门中心（可多选，可选）"
                                helpTip="用于新建或导入任务选中对应部门中心时自动建议其牵头领导；不授予未参办任务的越权查看视野，大领导可全部不选。"
                            >
                                <div
                                    style={{ display: 'flex', gap: 12, flexWrap: 'wrap', paddingTop: 4 }}
                                    data-testid="sup-admin-member-leader-depts"
                                >
                                    {(orgData?.departments || [])
                                        .filter((d) => d.enabled !== false)
                                        .map((d) => {
                                            const did = Number(d.id);
                                            const checked = (editModal.leader_dept_ids || []).includes(did);
                                            return (
                                                <CheckControl
                                                    key={did}
                                                    checked={checked}
                                                    onChange={(next) => {
                                                        setEditModal((prev) => {
                                                            const cur = (prev.leader_dept_ids || []).map(Number);
                                                            const nextIds = next
                                                                ? [...new Set([...cur, did])]
                                                                : cur.filter((x) => x !== did);
                                                            return { ...prev, leader_dept_ids: nextIds };
                                                        });
                                                    }}
                                                    testId={`sup-admin-member-leader-dept-${did}`}
                                                >
                                                    {d.name}
                                                </CheckControl>
                                            );
                                        })}
                                </div>
                            </Field>
                        </CollapseBox>

                        <div className="sup-kv-grid">
                            <Field
                                label="看板排序号（越小越靠前）"
                                helpTip="用于控制领导驾驶舱/全景驾驶舱中「按牵头领导」与成员列表的展示顺序，亦可通过「导入通讯录排序」一键同步。"
                            >
                                <NumberStepper
                                    value={editModal.sort_no ?? '1000'}
                                    onChange={(v) => setEditModal((p) => ({ ...p, sort_no: v }))}
                                    min={1}
                                    max={99999}
                                    step={10}
                                    testId="sup-admin-member-sort-input"
                                />
                            </Field>
                        </div>

                        <Field
                            label="可见驾驶舱与工作台（支持按人模块化配置）"
                            helpTip="默认按用户所属角色自动派生；切换为「自定义配置」后可为任意领导额外叠加「全景驾驶舱（只读监督）」或自由增减各类工作台模块。"
                        >
                            <div style={{ display: 'flex', flexDirection: 'column', gap: 10, paddingTop: 4 }}>
                                <Segmented
                                    size="sm"
                                    items={[
                                        { value: 'default', label: '跟随角色默认', testId: 'sup-admin-views-default' },
                                        { value: 'custom', label: '按人自定义配置', testId: 'sup-admin-views-custom' },
                                    ]}
                                    value={editModal.useCustomViews ? 'custom' : 'default'}
                                    onChange={(modeVal) =>
                                        setEditModal((p) => ({
                                            ...p,
                                            useCustomViews: modeVal === 'custom',
                                            dashboard_views:
                                                modeVal === 'custom'
                                                    ? p.dashboard_views?.length
                                                        ? p.dashboard_views
                                                        : [...(p.default_dashboard_views || [])]
                                                    : [...(p.default_dashboard_views || [])],
                                        }))
                                    }
                                    testId="sup-admin-member-views-mode"
                                />
                                <div style={{ display: 'flex', gap: 14, flexWrap: 'wrap' }}>
                                    {DASHBOARD_VIEW_OPTIONS.map((vo) => {
                                        const activeList = editModal.useCustomViews
                                            ? editModal.dashboard_views || []
                                            : editModal.default_dashboard_views || [];
                                        const checked = activeList.includes(vo.value);
                                        return (
                                            <CheckControl
                                                key={vo.value}
                                                checked={checked}
                                                onChange={(next) => {
                                                    setEditModal((prev) => {
                                                        const base = prev.useCustomViews
                                                            ? prev.dashboard_views || []
                                                            : prev.default_dashboard_views || [];
                                                        const nextList = next
                                                            ? [...new Set([...base, vo.value])]
                                                            : base.filter((x) => x !== vo.value);
                                                        return {
                                                            ...prev,
                                                            useCustomViews: true,
                                                            dashboard_views: nextList,
                                                        };
                                                    });
                                                }}
                                                testId={`sup-admin-member-view-${vo.value}`}
                                            >
                                                {vo.label}
                                            </CheckControl>
                                        );
                                    })}
                                </div>
                                <span className="q-subtle" style={{ fontSize: 12 }}>
                                    {editModal.useCustomViews
                                        ? '提示：非督办专责勾选「全景驾驶舱」后自动以全公司只读监督视角展示，绝不附带全景台账修改与删单权限。'
                                        : '当前按角色自动派生；直接勾选或取消任意板块将自动切换为按人自定义配置。'}
                                </span>
                            </div>
                        </Field>
                    </div>
                ) : null}
            </Modal>

            <Modal
                open={newDeptOpen}
                size="s"
                title="新增部门中心 / 专班"
                onClose={() => setNewDeptOpen(false)}
                footer={
                    <>
                        <Button variant="ghost" onClick={() => setNewDeptOpen(false)}>取消</Button>
                        <Button variant="primary" busy={deptBusy} onClick={handleCreateDept} data-testid="sup-admin-dept-create-save">确认新增</Button>
                    </>
                }
            >
                <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
                    <Field label="部门中心 / 专班名称" required>
                        <Input
                            value={newDeptName}
                            onChange={(e) => setNewDeptName(e.target.value)}
                            placeholder="如：技术发展部"
                            data-testid="sup-admin-dept-create-input"
                        />
                    </Field>
                </div>
            </Modal>

            <Modal
                open={Boolean(editDeptModal)}
                size="s"
                title="编辑部门中心名称与排序"
                onClose={() => !deptBusy && setEditDeptModal(null)}
                testId="sup-admin-dept-rename-modal"
                footer={
                    <>
                        <Button variant="ghost" disabled={deptBusy} onClick={() => setEditDeptModal(null)}>取消</Button>
                        <Button variant="primary" busy={deptBusy} onClick={handleRenameDept} data-testid="sup-admin-dept-rename-save">保存修改</Button>
                    </>
                }
            >
                <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
                    <Field label="部门中心 / 专班名称" required>
                        <Input
                            value={editDeptModal?.name || ''}
                            onChange={(e) => setEditDeptModal((p) => (p ? { ...p, name: e.target.value } : p))}
                            placeholder="请输入官方全称"
                            data-testid="sup-admin-dept-rename-input"
                        />
                    </Field>
                    <Field label="看板排序号（越小越靠前）">
                        <NumberStepper
                            value={editDeptModal?.sort_no ?? '1000'}
                            onChange={(v) => setEditDeptModal((p) => (p ? { ...p, sort_no: v } : p))}
                            min={1}
                            max={99999}
                            step={10}
                            testId="sup-admin-dept-sort-input"
                        />
                    </Field>
                </div>
            </Modal>

            <Modal
                open={rosterModalOpen}
                size="s"
                title="导入单位通讯录刷新看板排序"
                onClose={() => !rosterBusy && setRosterModalOpen(false)}
                testId="sup-admin-roster-import-modal"
                footer={
                    <Button variant="ghost" disabled={rosterBusy} onClick={() => setRosterModalOpen(false)}>
                        关闭
                    </Button>
                }
            >
                <FileDropzone
                    accept=".xlsx,.xlsm"
                    disabled={rosterBusy}
                    label={
                        rosterBusy
                            ? '正在解析通讯录并更新看板排序…'
                            : '拖拽或选择单位通讯录 Excel（.xlsx）'
                    }
                    hint="系统将按通讯录内出现的部门/中心与领导/成员顺序自动写入 sort_no，全景/领导驾驶舱实时按此顺序展示。"
                    onFiles={handleImportRosterFiles}
                    testId="sup-admin-roster-dropzone"
                />
            </Modal>

            <Modal
                open={Boolean(mergeMemberModal)}
                size="m"
                title={`合并重名账号「${mergeMemberModal?.sourceName || ''}（${mergeMemberModal?.sourceUsername || ''}）」`}
                onClose={() => !mergeMemberBusy && setMergeMemberModal(null)}
                testId="sup-admin-member-merge-modal"
                footer={
                    <>
                        <Button variant="ghost" disabled={mergeMemberBusy} onClick={() => setMergeMemberModal(null)}>取消</Button>
                        <Button
                            variant="primary"
                            busy={mergeMemberBusy}
                            disabled={!mergeMemberModal?.targetUsername}
                            onClick={handleMergeMember}
                            data-testid="sup-admin-member-merge-confirm"
                        >
                            确认无损迁移
                        </Button>
                    </>
                }
            >
                <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
                    <InlineNotice tone="info" title="重名旧账号无损归并">
                        确认后，「{mergeMemberModal?.sourceUsername || ''}」名下的全部任务领导/执行人归属、在途审批步骤、填报与月报记录及角色配置将完整迁移至目标通讯录正式账号。
                    </InlineNotice>
                    <Field label="选择保留的通讯录正式账号" required>
                        <PersonPicker
                            users={adminUsers.filter((u) => u.username !== mergeMemberModal?.sourceUsername)}
                            value={mergeMemberModal?.targetUsername || ''}
                            onChange={(val) =>
                                setMergeMemberModal((p) => (p ? { ...p, targetUsername: val || '' } : p))
                            }
                            placeholder="搜索并选择目标正式账号"
                            testId="sup-admin-member-merge-target"
                        />
                    </Field>
                </div>
            </Modal>

            <Modal
                open={Boolean(mergeDeptModal)}
                size="m"
                title={`合并重复部门「${mergeDeptModal?.name || ''}」`}
                onClose={() => !deptBusy && setMergeDeptModal(null)}
                testId="sup-admin-dept-merge-modal"
                footer={
                    <>
                        <Button variant="ghost" disabled={deptBusy} onClick={() => setMergeDeptModal(null)}>取消</Button>
                        <Button
                            variant="primary"
                            busy={deptBusy}
                            disabled={!mergeDeptModal?.targetId}
                            onClick={handleMergeDept}
                            data-testid="sup-admin-dept-merge-confirm"
                        >
                            确认无损合并
                        </Button>
                    </>
                }
            >
                <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
                    <InlineNotice tone="info" title="无损迁移并自动建立别名归口">
                        合并后，「{mergeDeptModal?.name || ''}」名下的全部督办任务、填报与流转记录、月报、部门成员及空缺岗位将完整并入目标部门，原名称自动登记为该部门的识别别名，避免后续成员同步再次分裂。
                    </InlineNotice>
                    <Field label="选择保留的目标正式部门" required>
                        <Combobox
                            searchable
                            value={mergeDeptModal?.targetId ? String(mergeDeptModal.targetId) : ''}
                            onChange={(val) =>
                                setMergeDeptModal((p) => (p ? { ...p, targetId: val || '' } : p))
                            }
                            options={(orgData?.departments || [])
                                .filter((d) => Number(d.id) !== Number(mergeDeptModal?.id))
                                .map((d) => ({ value: String(d.id), label: d.name }))}
                            placeholder="请选择要保留的唯一正式部门"
                            testId="sup-admin-dept-merge-target"
                        />
                    </Field>
                </div>
            </Modal>
        </div>
    );
}
