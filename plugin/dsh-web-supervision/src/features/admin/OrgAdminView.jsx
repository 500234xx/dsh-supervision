// 督办 2.1 组织与权限中心（源头直改零外部组织树依赖：督办成员与业务归口配置 + Excel 批量导入导出 + 全局视野策略）
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
    Button,
    DataTable,
    EmptyState,
    Field,
    Input,
    Modal,
    PersonPicker,
    SearchInput,
    Segmented,
    StatusDot,
    Switch,
    TableSkeleton,
    Tag,
    useToast,
} from '@dsh-web/ui';
import { useSupData } from '../../app/DataProvider.jsx';
import { buildRootDownloadUrl, resolveSupBase, rootApi } from '../../app/api.js';
import { buildPersonOptions } from '../../lib/helpers.js';
import { SerialLeaderPicker } from '../../shared/SerialLeaderPicker.jsx';

const _orgAdminCache = {
    orgData: null,
    membersSnap: null,
    adminUsers: [],
};

const DEFAULT_ROLE_OPTIONS = [
    { value: 'sup_admin', label: '督办管理员' },
    { value: 'inspector', label: '督办专责' },
    { value: 'principal', label: '主要负责人' },
    { value: 'leader', label: '分管领导' },
    { value: 'dept_head', label: '部门负责人' },
    { value: 'dept_admin', label: '部门管理员' },
    { value: 'executor', label: '承办人' },
];

export function OrgAdminView() {
    const { me, reload } = useSupData();
    const toast = useToast();
    const excelInputRef = useRef(null);

    const [orgData, setOrgData] = useState(() => _orgAdminCache.orgData);
    const [membersSnap, setMembersSnap] = useState(() => _orgAdminCache.membersSnap);
    const [adminUsers, setAdminUsers] = useState(() => _orgAdminCache.adminUsers);
    const [loading, setLoading] = useState(() => !_orgAdminCache.orgData);

    const [memberFilter, setMemberFilter] = useState('all'); // 'all' | 'configured' | 'unassigned'
    const [memberKw, setMemberKw] = useState('');
    const [importBusy, setImportBusy] = useState(false);

    const [editModal, setEditModal] = useState(null);
    // { isCreate, username, display_name, unit_tag, dept_tag, roles }
    const [saveMemberBusy, setSaveMemberBusy] = useState(false);

    const [newDeptOpen, setNewDeptOpen] = useState(false);
    const [newDeptName, setNewDeptName] = useState('');
    const [newDeptUnit, setNewDeptUnit] = useState('');
    const [deptBusy, setDeptBusy] = useState(false);

    const loadAll = useCallback(async ({ silent = false } = {}) => {
        if (!silent && !_orgAdminCache.orgData) {
            setLoading(true);
        }
        try {
            const [oRes, mRes, dRes] = await Promise.all([
                rootApi('/org'),
                rootApi('/admin/members'),
                rootApi('/admin/directory'),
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
    const unitTagSuggestions = useMemo(() => {
        const set = new Set(membersSnap?.unit_tags || []);
        for (const d of orgData?.departments || []) {
            if (d.unit_tag) set.add(d.unit_tag);
        }
        return [...set].sort();
    }, [membersSnap?.unit_tags, orgData?.departments]);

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
                const hay = `${m.username || ''} ${m.display_name || ''} ${m.unit_tag || ''} ${m.dept_tag || ''} ${(m.roles_zh || []).join(' ')}`.toLowerCase();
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

    const handleImportExcel = async (e) => {
        const file = e.target.files?.[0];
        e.target.value = '';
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
                ? `，自动新增归口部门：${res.created_depts.join('、')}`
                : '';
            toast?.(`成功批量导入 ${res.imported || 0} 名成员配置${deptHint}`);
            await refreshBoth();
        } catch (err) {
            toast?.(err.message || '批量导入 Excel 失败', 'danger');
        } finally {
            setImportBusy(false);
        }
    };

    const handleToggleAccessPolicy = async (checked) => {
        try {
            await rootApi('/admin/org/access-policy', {
                method: 'PUT',
                body: { member_only_access: Boolean(checked) },
            });
            toast?.(
                checked
                    ? '已开启「仅限已配置成员名单访问督办」'
                    : '已切换为「平台全部实名启用账号均可访问督办」',
            );
            await refreshBoth();
        } catch (err) {
            toast?.(err.message || '更新成员访问策略失败', 'danger');
        }
    };

    const openEditMemberModal = (row) => {
        setEditModal({
            isCreate: false,
            username: row.username,
            display_name: row.display_name || row.username,
            unit_tag: row.unit_tag || '',
            dept_tag: row.dept_tag || '',
            roles: [...(row.roles || [])],
        });
    };

    const openCreateMemberModal = () => {
        setEditModal({
            isCreate: true,
            username: '',
            display_name: '',
            unit_tag: unitTagSuggestions[0] || '',
            dept_tag: '',
            roles: ['executor'],
        });
    };

    const handleSaveMemberModal = async () => {
        if (!editModal) return;
        const un = String(editModal.username || '').trim();
        if (!un) {
            toast?.('请选择或输入人员账号', 'danger');
            return;
        }
        setSaveMemberBusy(true);
        try {
            const res = await rootApi(`/admin/members/${encodeURIComponent(un)}`, {
                method: 'PUT',
                body: {
                    display_name: String(editModal.display_name || '').trim(),
                    unit_tag: String(editModal.unit_tag || '').trim(),
                    dept_tag: String(editModal.dept_tag || '').trim(),
                    roles: editModal.roles || [],
                },
            });
            toast?.(
                res.created_dept
                    ? `已保存「${res.member?.display_name || un}」归口与角色，并自动创建归口部门「${res.member?.dept_tag}」`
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

    const handleClearMember = async (row) => {
        try {
            await rootApi(`/admin/members/${encodeURIComponent(row.username)}`, {
                method: 'DELETE',
            });
            toast?.(`已清空「${row.display_name || row.username}」的督办内部归口与角色配置`);
            await refreshBoth();
        } catch (err) {
            toast?.(err.message || '清空成员配置失败', 'danger');
        }
    };

    const handleSavePrincipal = async (username) => {
        try {
            await rootApi('/admin/org/principal', {
                method: 'PUT',
                body: { username: username || null },
            });
            toast?.('已更新单位主要负责人');
            await refreshBoth();
        } catch (err) {
            toast?.(err.message || '保存主要负责人失败', 'danger');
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

    const handleSaveLeaderPolicy = async (patch) => {
        try {
            await rootApi('/admin/org/leader-policy', {
                method: 'PUT',
                body: patch,
            });
            toast?.('已更新两级领导权责与驾驶舱视野配置');
            await refreshBoth();
        } catch (err) {
            toast?.(err.message || '保存领导视野策略失败', 'danger');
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
            toast?.('请输入业务归口部门/专班名称', 'danger');
            return;
        }
        setDeptBusy(true);
        try {
            await rootApi('/admin/departments', {
                method: 'POST',
                body: { name: newDeptName.trim(), unit_tag: newDeptUnit.trim() },
            });
            setNewDeptName('');
            setNewDeptUnit('');
            setNewDeptOpen(false);
            toast?.('已新建业务归口部门');
            await refreshBoth();
        } catch (err) {
            toast?.(err.message || '新建归口部门失败', 'danger');
        } finally {
            setDeptBusy(false);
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
                key: 'unit_tag',
                title: '所属单位',
                priority: 2,
                width: '18%',
                render: (row) =>
                    row.unit_tag ? (
                        <span className="q-nowrap">{row.unit_tag}</span>
                    ) : (
                        <span className="q-subtle">—</span>
                    ),
            },
            {
                key: 'dept_tag',
                title: '业务归口部门',
                width: '20%',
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
                render: (row) =>
                    row.roles_zh?.length ? (
                        <div style={{ display: 'flex', gap: 4, flexWrap: 'wrap' }}>
                            {row.roles_zh.map((rz) => (
                                <Tag key={rz}>{rz}</Tag>
                            ))}
                        </div>
                    ) : (
                        <span className="q-subtle">未指定角色</span>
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
                        {row.configured && (me?.platform_admin || !(row.roles || []).includes('sup_admin')) ? (
                            <Button
                                size="sm"
                                variant="ghost"
                                onClick={() => handleClearMember(row)}
                                data-testid={`sup-admin-member-clear-${row.username}`}
                            >
                                清空
                            </Button>
                        ) : null}
                    </div>
                ),
            },
        ],
        [me?.platform_admin],
    );

    const deptColumns = useMemo(
        () => [
            {
                key: 'name',
                title: '业务归口部门 / 专班',
                width: '26%',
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
                            {row.unit_tag ? <span className="sup-meta-seg">{row.unit_tag}</span> : null}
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
            <section className="sup-panel" data-testid="sup-admin-members-panel">
                <div className="sup-panel__head">
                    <div>
                        <div className="sup-panel__title">督办成员与业务归口配置</div>
                        <div className="q-subtle">
                            仅同步平台实名账号（零依赖外部组织树）；支持按人直接编辑角色与归口，或通过标准 Excel 一键批量导入「账号 | 姓名 | 所属单位 | 业务归口部门 | 督办角色」
                        </div>
                    </div>
                    <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                        <input
                            ref={excelInputRef}
                            type="file"
                            accept=".xlsx,.xlsm"
                            style={{ display: 'none' }}
                            onChange={handleImportExcel}
                            data-testid="sup-admin-members-file-input"
                        />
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
                            onClick={() => excelInputRef.current?.click()}
                            data-testid="sup-admin-members-import-btn"
                        >
                            批量导入 Excel
                        </Button>
                        <Button
                            size="sm"
                            variant="primary"
                            icon="plus"
                            onClick={openCreateMemberModal}
                            data-testid="sup-admin-member-add-btn"
                        >
                            按人新增配置
                        </Button>
                    </div>
                </div>

                <div className="sup-toolbar" style={{ justifyContent: 'space-between' }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
                        <Segmented
                            items={[
                                { value: 'all', label: `全部人员 (${memberCounts.all})` },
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
                            placeholder="搜索账号、姓名、所属单位、归口部门或角色…"
                            style={{ width: 280 }}
                            data-testid="sup-admin-members-search"
                        />
                    </div>
                    <label
                        style={{
                            display: 'inline-flex',
                            alignItems: 'center',
                            gap: 8,
                            cursor: 'pointer',
                            fontSize: 'var(--q-fs-body-sm)',
                        }}
                    >
                        <Switch
                            checked={Boolean(membersSnap?.member_only_access)}
                            onChange={handleToggleAccessPolicy}
                            label="仅允许已配置成员名单访问督办"
                            testId="sup-admin-member-only-switch"
                        />
                        <span className="q-subtle">仅允许已配置成员访问督办</span>
                    </label>
                </div>

                <DataTable
                    columns={memberColumns}
                    rows={filteredMembers}
                    rowKey="username"
                    emptyTitle="暂无匹配的成员记录"
                    emptyDesc="可点击「按人新增配置」或下载标准 Excel 模板填写后批量导入。"
                    ariaLabel="督办成员与业务归口配置表"
                    testId="sup-admin-members-table"
                />
            </section>

            <section className="sup-panel">
                <div>
                    <div className="sup-panel__title">全局督办角色与两级领导视野配置</div>
                    <div className="q-subtle">
                        配置单位主要负责人（默认任务下达领导）、特批全局视野领导及分管/牵头领导的驾驶舱数据范围
                    </div>
                </div>
                <div className="sup-kv-grid">
                    <Field label="单位主要负责人（大领导）">
                        <PersonPicker
                            users={adminUsers}
                            value={orgData.principal || ''}
                            onChange={handleSavePrincipal}
                            placeholder="指定单位主要负责人（全局视野）"
                            testId="sup-admin-principal"
                        />
                    </Field>
                    <Field label="默认任务下达领导">
                        <SerialLeaderPicker
                            users={adminUsers}
                            value={orgData.leader_policy?.default_issue_leaders || []}
                            onChange={(v) => handleSaveLeaderPolicy({ default_issue_leaders: v || [] })}
                            placeholder={
                                orgData.principal
                                    ? '留空自动跟随主要负责人'
                                    : '指定新建/导入默认下达领导'
                            }
                            testId="sup-admin-default-issuers"
                        />
                    </Field>
                    <Field label="特批全局视野领导">
                        <PersonPicker
                            multiple
                            users={adminUsers}
                            value={orgData.leader_policy?.global_view_leaders || []}
                            onChange={(v) => handleSaveLeaderPolicy({ global_view_leaders: v || [] })}
                            placeholder="可选指定协管全局的公司领导"
                            testId="sup-admin-global-leaders"
                        />
                    </Field>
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
                <div style={{ paddingTop: 10, borderTop: '1px solid var(--q-line)' }}>
                    <label style={{ display: 'inline-flex', alignItems: 'center', gap: 8, cursor: 'pointer', fontSize: 'var(--q-fs-body-sm)' }}>
                        <Switch
                            checked={Boolean(orgData.leader_policy?.allow_company_view)}
                            onChange={(checked) => handleSaveLeaderPolicy({ allow_company_view: Boolean(checked) })}
                            label="允许分管/牵头领导切换查看全公司总览"
                            testId="sup-admin-allow-leader-all"
                        />
                        <span>允许分管/牵头领导在驾驶舱切换查看「全公司总览」（默认关闭，仅展示本人所辖分管/牵头部门下的任务）</span>
                    </label>
                </div>
            </section>

            <section className="sup-panel" data-testid="sup-admin-qc-policy-panel">
                <div>
                    <div className="sup-panel__title">空话套话质量检测模块可见范围配置</div>
                    <div className="q-subtle">
                        勾选允许查看 AI「质量诊断 · 空话套话」提示块的角色（未勾选角色在任务详情与驾驶舱均隐藏诊断提示）
                    </div>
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
                            <label
                                key={rk.key}
                                className="q-check"
                                data-testid={`sup-admin-qc-role-${rk.key}`}
                            >
                                <input
                                    type="checkbox"
                                    checked={checked}
                                    onChange={(e) => {
                                        const nextRoles = e.target.checked
                                            ? [...new Set([...curRoles, rk.key])]
                                            : curRoles.filter((x) => x !== rk.key);
                                        handleSaveQcPolicy({ roles: nextRoles });
                                    }}
                                />
                                <span>{rk.label}</span>
                            </label>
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

            <section style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
                <div className="sup-subhead">
                    <div>
                        <div className="q-section-title">业务归口部门与三角色配置</div>
                        <div className="q-subtle">
                            成员归口保存或 Excel 导入会自动同步生成归口部门；立项选中归口部门时自动带出对应的部门负责人、管理员与分管领导
                        </div>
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

            <Modal
                open={Boolean(editModal)}
                size="m"
                title={
                    editModal?.isCreate
                        ? '新增督办成员与归口配置'
                        : `编辑归口与角色 · ${editModal?.display_name || editModal?.username || ''}`
                }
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
                        {editModal.isCreate ? (
                            <div className="sup-kv-grid">
                                <Field label="从平台名录快选人员（可选）">
                                    <PersonPicker
                                        users={adminUsers}
                                        value={editModal.username}
                                        onChange={(u) => {
                                            const hit = membersList.find((m) => m.username === u);
                                            setEditModal((prev) => ({
                                                ...prev,
                                                username: u || '',
                                                display_name: hit?.display_name || prev.display_name || '',
                                                unit_tag: hit?.unit_tag || prev.unit_tag || '',
                                                dept_tag: hit?.dept_tag || prev.dept_tag || '',
                                                roles: hit?.roles?.length ? [...hit.roles] : prev.roles,
                                            }));
                                        }}
                                        placeholder="从平台启用账号中选择"
                                    />
                                </Field>
                                <Field label="登录账号（username）" required>
                                    <Input
                                        value={editModal.username}
                                        onChange={(e) =>
                                            setEditModal((prev) => ({ ...prev, username: e.target.value }))
                                        }
                                        placeholder="输入平台统一身份登录名"
                                        data-testid="sup-admin-member-username-input"
                                    />
                                </Field>
                            </div>
                        ) : null}

                        <div className="sup-kv-grid">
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
                            <Field label="所属单位（unit_tag）">
                                <Input
                                    value={editModal.unit_tag}
                                    onChange={(e) =>
                                        setEditModal((prev) => ({ ...prev, unit_tag: e.target.value }))
                                    }
                                    placeholder="如：国网重庆信通公司"
                                    data-testid="sup-admin-member-unit-input"
                                />
                            </Field>
                        </div>

                        {unitTagSuggestions.length > 0 ? (
                            <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', alignItems: 'center' }}>
                                <span className="q-subtle">已有单位快选：</span>
                                {unitTagSuggestions.map((ut) => (
                                    <button
                                        key={ut}
                                        type="button"
                                        className="sup-pill-btn"
                                        onClick={() =>
                                            setEditModal((prev) => ({ ...prev, unit_tag: ut }))
                                        }
                                    >
                                        {ut}
                                    </button>
                                ))}
                            </div>
                        ) : null}

                        <Field
                            label="业务归口部门 / 专班（dept_tag）"
                            hint="直接输入归口部门或专班名称；若尚不存在将自动创建并启用，留空则归入「待分配归口」"
                        >
                            <Input
                                value={editModal.dept_tag}
                                onChange={(e) =>
                                    setEditModal((prev) => ({ ...prev, dept_tag: e.target.value }))
                                }
                                placeholder="如：综合管理部、技术发展部、迎峰度夏保供专班"
                                data-testid="sup-admin-member-dept-input"
                            />
                        </Field>

                        {deptTagSuggestions.length > 0 ? (
                            <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', alignItems: 'center' }}>
                                <span className="q-subtle">已有归口快选：</span>
                                {deptTagSuggestions.map((dt) => (
                                    <button
                                        key={dt}
                                        type="button"
                                        className="sup-pill-btn"
                                        onClick={() =>
                                            setEditModal((prev) => ({ ...prev, dept_tag: dt }))
                                        }
                                    >
                                        {dt}
                                    </button>
                                ))}
                            </div>
                        ) : null}

                        <Field label="督办角色（可多选）">
                            <div style={{ display: 'flex', gap: 14, flexWrap: 'wrap', paddingTop: 4 }}>
                                {roleOptions.map((ro) => {
                                    const checked = (editModal.roles || []).includes(ro.value);
                                    const disabled = ro.value === 'sup_admin' && !me?.platform_admin;
                                    return (
                                        <label
                                            key={ro.value}
                                            className="q-check"
                                            data-testid={`sup-admin-member-role-${ro.value}`}
                                        >
                                            <input
                                                type="checkbox"
                                                checked={checked}
                                                disabled={disabled}
                                                onChange={(e) => {
                                                    setEditModal((prev) => {
                                                        const cur = prev.roles || [];
                                                        const next = e.target.checked
                                                            ? [...new Set([...cur, ro.value])]
                                                            : cur.filter((x) => x !== ro.value);
                                                        return { ...prev, roles: next };
                                                    });
                                                }}
                                            />
                                            <span>{ro.label}</span>
                                        </label>
                                    );
                                })}
                            </div>
                        </Field>
                    </div>
                ) : null}
            </Modal>

            <Modal
                open={newDeptOpen}
                size="s"
                title="新增业务归口部门 / 专班"
                onClose={() => setNewDeptOpen(false)}
                footer={
                    <>
                        <Button variant="ghost" onClick={() => setNewDeptOpen(false)}>取消</Button>
                        <Button variant="primary" busy={deptBusy} onClick={handleCreateDept}>确认新增</Button>
                    </>
                }
            >
                <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
                    <Field label="归口部门 / 专班名称" required>
                        <Input
                            value={newDeptName}
                            onChange={(e) => setNewDeptName(e.target.value)}
                            placeholder="如：数字平台架构中心"
                        />
                    </Field>
                    <Field label="所属单位（可选）">
                        <Input
                            value={newDeptUnit}
                            onChange={(e) => setNewDeptUnit(e.target.value)}
                            placeholder="如：国网重庆信通公司"
                        />
                    </Field>
                </div>
            </Modal>
        </div>
    );
}
