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
    Input,
    Modal,
    PersonPicker,
    SearchInput,
    Segmented,
    StatusDot,
    SuggestInput,
    Switch,
    TableSkeleton,
    Tag,
    useToast,
} from '@dsh-web/ui';
import { useSupData } from '../../app/DataProvider.jsx';
import { buildRootDownloadUrl, resolveSupBase, rootApi } from '../../app/api.js';
import { buildPersonOptions } from '../../lib/helpers.js';

const _orgAdminCache = {
    orgData: null,
    membersSnap: null,
    adminUsers: [],
    deptAliasesData: null,
};

const DEFAULT_ROLE_OPTIONS = [
    { value: 'sup_admin', label: '督办管理员' },
    { value: 'inspector', label: '督办专责' },
    { value: 'leader', label: '分管领导' },
    { value: 'dept_head', label: '部门负责人' },
    { value: 'dept_admin', label: '部门管理员' },
    { value: 'executor', label: '承办人' },
];

let _aliasRowSeq = 0;
function stampAliasRows(rows = []) {
    return (rows || []).map((r) => (r && r._key ? r : { ...r, _key: `al-${++_aliasRowSeq}` }));
}

export function OrgAdminView() {
    const { me, reload } = useSupData();
    const toast = useToast();

    const [orgData, setOrgData] = useState(() => _orgAdminCache.orgData);
    const [membersSnap, setMembersSnap] = useState(() => _orgAdminCache.membersSnap);
    const [adminUsers, setAdminUsers] = useState(() => _orgAdminCache.adminUsers);
    const [loading, setLoading] = useState(() => !_orgAdminCache.orgData);

    const [memberFilter, setMemberFilter] = useState('all'); // 'all' | 'configured' | 'unassigned'
    const [memberKw, setMemberKw] = useState('');
    const [importModalOpen, setImportModalOpen] = useState(false);
    const [importBusy, setImportBusy] = useState(false);

    const [editModal, setEditModal] = useState(null);
    // { username, display_name, dept_tag, roles, leader_dept_ids }
    const [saveMemberBusy, setSaveMemberBusy] = useState(false);

    const [newDeptOpen, setNewDeptOpen] = useState(false);
    const [newDeptName, setNewDeptName] = useState('');
    const [deptBusy, setDeptBusy] = useState(false);

    const [aliasRows, setAliasRows] = useState(() =>
        stampAliasRows(_orgAdminCache.deptAliasesData?.rows || []),
    );
    const [aliasDraftInput, setAliasDraftInput] = useState({});
    const [aliasBusy, setAliasBusy] = useState(false);

    const [requireHeadSignoff, setRequireHeadSignoff] = useState(() =>
        Boolean(_orgAdminCache.orgData?.mreport_policy?.require_head_signoff),
    );
    const [mreportPolicyBusy, setMreportPolicyBusy] = useState(false);

    const loadAll = useCallback(async ({ silent = false } = {}) => {
        if (!silent && !_orgAdminCache.orgData) {
            setLoading(true);
        }
        try {
            const [oRes, mRes, dRes, alRes, mrPolRes] = await Promise.all([
                rootApi('/org'),
                rootApi('/admin/members'),
                rootApi('/admin/directory'),
                rootApi('/admin/org/dept-aliases').catch(() => null),
                rootApi('/admin/org/mreport-policy').catch(() => null),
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
            setRequireHeadSignoff(
                Boolean(
                    mrPolRes?.require_head_signoff ??
                        oRes?.mreport_policy?.require_head_signoff,
                ),
            );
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
        setEditModal({
            username: row.username,
            display_name: row.display_name || row.username,
            dept_tag: row.dept_tag || '',
            roles: [...(row.roles || [])],
            leader_dept_ids: [...(row.leader_dept_ids || [])].map(Number),
            company_readonly_view: Boolean(row.company_readonly_view),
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
        setSaveMemberBusy(true);
        try {
            const res = await rootApi(`/admin/members/${encodeURIComponent(un)}`, {
                method: 'PUT',
                body: {
                    display_name: String(editModal.display_name || '').trim(),
                    dept_tag: String(editModal.dept_tag || '').trim(),
                    roles: nextRoles,
                    leader_dept_ids: hasLeaderRole ? (editModal.leader_dept_ids || []) : [],
                    company_readonly_view: Boolean(editModal.company_readonly_view),
                },
            });
            toast?.(
                res.created_dept
                    ? `已保存「${res.member?.display_name || un}」归口与角色，并自动创建部门中心「${res.member?.dept_tag}」`
                    : `已保存「${res.member?.display_name || un}」归口与角色配置`,
            );
            setEditModal(null);
            await refreshBoth();
        } catch (err) {
            toast?.(err.message || '保存成员归口与角色失败', 'danger');
        } finally {
            setSaveMemberBusy(false);
        }
    };

    const handleSaveInspectors = async (usernames) => {
        try {
            await rootApi('/admin/org/inspectors', {
                method: 'PUT',
                body: { usernames: usernames || [] },
            });
            toast?.('已更新督办专责名单');
            await refreshBoth();
        } catch (err) {
            toast?.(err.message || '保存督办专责失败', 'danger');
        }
    };

    const handleSaveSupAdmins = async (usernames) => {
        try {
            await rootApi('/admin/org/admins', {
                method: 'PUT',
                body: { usernames: usernames || [] },
            });
            toast?.('已更新督办场景管理员');
            await refreshBoth();
        } catch (err) {
            toast?.(err.message || '保存督办管理员失败', 'danger');
        }
    };

    const handleToggleMreportPolicy = async (next) => {
        if (mreportPolicyBusy) return;
        const boolNext = Boolean(next);
        setMreportPolicyBusy(true);
        setRequireHeadSignoff(boolNext);
        try {
            const res = await rootApi('/admin/org/mreport-policy', {
                method: 'PUT',
                body: { require_head_signoff: boolNext },
            });
            const saved = Boolean(res?.require_head_signoff ?? boolNext);
            setRequireHeadSignoff(saved);
            toast?.(
                saved
                    ? '已启用周月报部门负责人审签关（部门管理员提交后进入待主任签发）'
                    : '已切换为部门管理员可直报模式（仍可按需呈主任审签）',
            );
            await refreshBoth();
        } catch (err) {
            setRequireHeadSignoff(!boolNext);
            toast?.(err.message || '保存周月报审签策略失败', 'danger');
        } finally {
            setMreportPolicyBusy(false);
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
            await rootApi(`/admin/departments/${dept.id}/roles`, {
                method: 'PUT',
                body: {
                    admin: roleKey === 'admin' ? (val || null) : (cur.admin || null),
                    head: roleKey === 'head' ? (val || null) : (cur.head || null),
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
            toast?.('已保存部门简称与周月报短名映射配置');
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
                title: '督办角色',
                render: (row) => (
                    <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
                        {row.roles_zh?.length || row.company_readonly_view ? (
                            <div style={{ display: 'flex', gap: 4, flexWrap: 'wrap' }}>
                                {(row.roles_zh || []).map((rz) => (
                                    <Tag key={rz}>{rz}</Tag>
                                ))}
                                {row.company_readonly_view ? (
                                    <Tag tone="brand">全局只读监督</Tag>
                                ) : null}
                            </div>
                        ) : (
                            <span className="q-subtle">未指定角色</span>
                        )}
                        {row.leader_dept_names?.length ? (
                            <span className="q-subtle" style={{ fontSize: 12 }}>
                                分管：{row.leader_dept_names.join('、')}
                            </span>
                        ) : null}
                    </div>
                ),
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
                            编辑归口与角色
                        </Button>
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
                title: '部门负责人',
                width: '22%',
                render: (row) => (
                    <PersonPicker
                        users={adminUsers}
                        preferDeptName={row.name}
                        disabled={!row.enabled}
                        value={row.roles?.head || ''}
                        onChange={(v) => handleRoleChange(row, 'head', v)}
                        placeholder="选择负责人"
                    />
                ),
            },
            {
                key: 'admin',
                title: '部门管理员',
                priority: 2,
                width: '22%',
                render: (row) => (
                    <PersonPicker
                        users={adminUsers}
                        preferDeptName={row.name}
                        disabled={!row.enabled}
                        value={row.roles?.admin || ''}
                        onChange={(v) => handleRoleChange(row, 'admin', v)}
                        placeholder="选择管理员"
                    />
                ),
            },
            {
                key: 'leader',
                title: '分管领导',
                priority: 2,
                width: '22%',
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
                title: '状态',
                align: 'center',
                width: 76,
                render: (row) => (
                    <div className="sup-cell-center">
                        <Switch
                            checked={Boolean(row.enabled)}
                            onChange={() => handleToggleDept(row)}
                            label={`启用 ${row.name}`}
                        />
                    </div>
                ),
            },
        ],
        [adminUsers],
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
                title: '周月报短名',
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
                                : '填写周月报短名'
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
                                { value: 'unassigned', label: `待分配归口 (${memberCounts.unassigned})` },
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
                    rows={filteredMembers}
                    rowKey="username"
                    emptyTitle="暂无匹配的成员记录"
                    emptyDesc="人员增删与准入请在平台底座运营管控台（/ops）维护；本表支持在线编辑成员归口与角色或导入 4 列 Excel 模板。"
                    ariaLabel="督办成员与部门中心配置表"
                    testId="sup-admin-members-table"
                />
            </section>

            <section className="sup-panel sup-stagger-item" style={{ '--sup-i': 1 }}>
                <div className="sup-title-with-help">
                    <div className="sup-panel__title">全局督办角色配置</div>
                    <HelpTip text="设置督办专责（全公司台账立项/维护/巡检）及督办场景管理员；任务下达领导与牵头领导均在立项与导入时直接按需选用，所有领导平等仅查看本人下达或牵头的任务。" />
                </div>
                <div className="sup-kv-grid">
                    <Field label="督办专责（可多人）">
                        <PersonPicker
                            multiple
                            users={adminUsers}
                            value={orgData.inspectors || []}
                            onChange={handleSaveInspectors}
                            placeholder="指定督办专责"
                            testId="sup-admin-inspectors"
                        />
                    </Field>
                    {me?.platform_admin ? (
                        <Field label="督办场景管理员">
                            <PersonPicker
                                multiple
                                users={adminUsers}
                                value={orgData.sup_admins || []}
                                onChange={handleSaveSupAdmins}
                                placeholder="仅平台管理员可授撤"
                                testId="sup-admin-supadmins"
                            />
                        </Field>
                    ) : null}
                </div>
                <div
                    style={{
                        display: 'flex',
                        alignItems: 'center',
                        justifyContent: 'space-between',
                        gap: 12,
                        flexWrap: 'wrap',
                        paddingTop: 10,
                        borderTop: '1px solid var(--q-line)',
                    }}
                    data-testid="sup-admin-mreport-policy-card"
                >
                    <div className="sup-title-with-help">
                        <div className="sup-switch-label">
                            <Switch
                                checked={requireHeadSignoff}
                                disabled={mreportPolicyBusy}
                                onChange={handleToggleMreportPolicy}
                                label="周月报启用部门负责人审签关"
                                testId="sup-admin-mreport-signoff-switch"
                            />
                            <span onClick={() => !mreportPolicyBusy && handleToggleMreportPolicy(!requireHeadSignoff)}>
                                周月报启用部门负责人审签关
                            </span>
                        </div>
                        <HelpTip text="开启后，部门管理员提交周月报将先进入「待主任签发」状态，由本部门负责人审阅签发后正式上报汇总；关闭时部门管理员可直接提交（仍保留「呈主任审签」可选动作）。" />
                    </div>
                    <StatusDot
                        tone={requireHeadSignoff ? 'active' : 'idle'}
                        label={requireHeadSignoff ? '当前：须经部门负责人签发上报' : '当前：部门管理员可直报（支持可选呈签）'}
                    />
                </div>
            </section>

            <section className="sup-panel sup-stagger-item" style={{ '--sup-i': 2 }} data-testid="sup-admin-qc-policy-panel">
                <div className="sup-title-with-help">
                    <div className="sup-panel__title">空话套话质量检测模块可见范围配置</div>
                    <HelpTip text="勾选允许查看 AI「质量诊断 · 空话套话」提示块的角色（未勾选角色在任务详情与驾驶舱均隐藏诊断提示）。" />
                </div>
                <div style={{ display: 'flex', gap: 16, flexWrap: 'wrap' }}>
                    {[
                        { key: 'inspector', label: '督办专责' },
                        { key: 'sup_admin', label: '督办/平台管理员' },
                        { key: 'dept_head', label: '部门负责人' },
                        { key: 'dept_admin', label: '部门管理员' },
                        { key: 'lead_leader', label: '任务牵头领导（分管领导）' },
                        { key: 'issue_leader', label: '任务下达领导（大领导）' },
                        { key: 'executor', label: '具体执行人' },
                    ].map((rk) => {
                        const curRoles = orgData.qc_policy?.roles || ['inspector', 'sup_admin', 'dept_head'];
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
                        <div className="q-section-title">业务归口部门与三角色配置</div>
                        <HelpTip text="成员归口保存或 Excel 导入会自动同步生成归口部门；立项选中归口部门时自动带出对应的部门负责人、管理员与分管领导。" />
                    </div>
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

                <DataTable
                    columns={deptColumns}
                    rows={orgData.departments || []}
                    rowKey="id"
                    emptyTitle="尚未配置业务归口部门"
                    emptyDesc="在上方「督办成员与业务归口配置」中填写人员归口、批量导入 Excel 或点击「手工新增归口部门」即可创建。"
                    ariaLabel="业务归口部门角色矩阵"
                    testId="sup-admin-dept-table"
                />
            </section>

            <section className="sup-panel sup-stagger-item" style={{ '--sup-i': 4 }} data-testid="sup-admin-dept-aliases-panel">
                <div className="sup-panel__head">
                    <div className="sup-title-with-help">
                        <div className="sup-panel__title">部门简称与报表短名映射</div>
                        <HelpTip text="配置会议纪要 AI 智能点名识别的部门简称标签与周月报五列附表展示短名；留空时自动沿用基于当前部门集合无歧义构词派生的简称。" />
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
                    rows={aliasRows || []}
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
                            label="所属部门中心（dept_tag）"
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

                        <Field label="督办角色（可多选）">
                            <div style={{ display: 'flex', gap: 14, flexWrap: 'wrap', paddingTop: 4 }}>
                                {roleOptions.map((ro) => {
                                    const checked = (editModal.roles || []).includes(ro.value);
                                    const disabled = ro.value === 'sup_admin' && !me?.platform_admin;
                                    return (
                                        <CheckControl
                                            key={ro.value}
                                            checked={checked}
                                            disabled={disabled}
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

                        <Field
                            label="跨部门全局只读监督视野"
                            helpTip="开启后，该账号无需绑定各部门角色或介入日常审批流，即可在指挥驾驶舱、督办台账与周月报工作台切换只读总览全公司数据。"
                        >
                            <CheckControl
                                checked={Boolean(editModal.company_readonly_view)}
                                onChange={(next) =>
                                    setEditModal((p) => ({ ...p, company_readonly_view: next }))
                                }
                                testId="sup-admin-member-company-readonly"
                            >
                                授予全公司只读监督视野（免介入日常审批，可只读总览全公司驾驶舱、台账与周月报）
                            </CheckControl>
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
                        <Button variant="primary" busy={deptBusy} onClick={handleCreateDept}>确认新增</Button>
                    </>
                }
            >
                <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
                    <Field label="部门中心 / 专班名称" required>
                        <Input
                            value={newDeptName}
                            onChange={(e) => setNewDeptName(e.target.value)}
                            placeholder="如：技术发展部"
                        />
                    </Field>
                </div>
            </Modal>
        </div>
    );
}
