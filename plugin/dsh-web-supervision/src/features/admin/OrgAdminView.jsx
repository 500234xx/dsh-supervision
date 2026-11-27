import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
    Button,
    Combobox,
    DataTable,
    EmptyState,
    Field,
    Input,
    Modal,
    PersonPicker,
    StatusDot,
    Switch,
    TableSkeleton,
    useToast,
} from '@dsh-web/ui';
import { useSupData } from '../../app/DataProvider.jsx';
import { rootApi } from '../../app/api.js';

export function OrgAdminView() {
    const { me, reload } = useSupData();
    const toast = useToast();

    const [orgData, setOrgData] = useState(null);
    const [scopeTree, setScopeTree] = useState([]);
    const [adminUsers, setAdminUsers] = useState([]);
    const [loading, setLoading] = useState(true);

    const [scopeOrgId, setScopeOrgId] = useState('');
    const [scopeBusy, setScopeBusy] = useState(false);
    const [syncBusy, setSyncBusy] = useState(false);
    const [newDeptOpen, setNewDeptOpen] = useState(false);
    const [newDeptName, setNewDeptName] = useState('');
    const [deptBusy, setDeptBusy] = useState(false);

    const loadAll = useCallback(async () => {
        setLoading(true);
        try {
            const [oRes, sRes, dRes] = await Promise.all([
                rootApi('/org'),
                rootApi('/admin/org/scope'),
                rootApi('/admin/directory'),
            ]);
            setOrgData(oRes);
            setScopeTree(sRes.orgs || []);
            setScopeOrgId(sRes.scope?.scope_org_id || '');
            const memberDeptsByUser = new Map();
            for (const d of oRes.departments || []) {
                if (!d?.name) continue;
                for (const un of d.members || []) {
                    if (!memberDeptsByUser.has(un)) memberDeptsByUser.set(un, new Set());
                    memberDeptsByUser.get(un).add(d.name);
                }
            }
            setAdminUsers(
                (dRes.users || [])
                    .filter((u) => u.authorized !== false)
                    .map((u) => {
                        const nameSet = new Set(memberDeptsByUser.get(u.username) || []);
                        const paths = [u.dept_path, ...(u.dept_paths || [])].filter(Boolean);
                        for (const p of paths) {
                            for (const seg of String(p).split('/')) {
                                const s = seg.trim();
                                if (s) nameSet.add(s);
                            }
                        }
                        return {
                            username: u.username,
                            display_name: u.real_name || u.username,
                            dept_name: String(u.dept_path || '').split('/').pop() || u.company_name || '',
                            dept_names: [...nameSet],
                            title: u.position_name || u.duty || '',
                        };
                    }),
            );
        } catch (err) {
            toast?.(err.message || '加载组织与权限数据失败', 'danger');
        } finally {
            setLoading(false);
        }
    }, [toast]);

    useEffect(() => {
        loadAll();
    }, [loadAll]);

    const scopeOptions = useMemo(
        () =>
            (scopeTree || []).map((o) => ({
                value: o.bizorg_id,
                label: o.bizorg_name,
                sub: `${o.path || ''} · 含 ${o.subtree_user_count || 0} 人`,
            })),
        [scopeTree],
    );

    const handleSaveScope = async () => {
        setScopeBusy(true);
        try {
            await rootApi('/admin/org/scope', {
                method: 'PUT',
                body: { scope_org_id: scopeOrgId, sync: true, disable_outside: true },
            });
            toast?.('已更新督办接入组织锚点并同步部门');
            await Promise.all([loadAll(), reload()]);
        } catch (err) {
            toast?.(err.message || '保存接入组织范围失败', 'danger');
        } finally {
            setScopeBusy(false);
        }
    };

    const handleSyncIsc = async () => {
        setSyncBusy(true);
        try {
            const res = await rootApi('/admin/org/sync-isc', { method: 'POST', body: {} });
            toast?.(`已完成组织同步（承办部门 ${res.total_isc_depts || 0} 个，人员 ${res.synced_users || 0} 人）`);
            await Promise.all([loadAll(), reload()]);
        } catch (err) {
            toast?.(err.message || '同步组织失败', 'danger');
        } finally {
            setSyncBusy(false);
        }
    };

    const handleSavePrincipal = async (username) => {
        try {
            await rootApi('/admin/org/principal', {
                method: 'PUT',
                body: { username: username || null },
            });
            toast?.('已更新单位主要负责人');
            await Promise.all([loadAll(), reload()]);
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
            await Promise.all([loadAll(), reload()]);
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
            await Promise.all([loadAll(), reload()]);
        } catch (err) {
            toast?.(err.message || '保存督办管理员失败', 'danger');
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
            await Promise.all([loadAll(), reload()]);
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
            await Promise.all([loadAll(), reload()]);
        } catch (err) {
            toast?.(err.message || '切换部门启用状态失败', 'danger');
        }
    };

    const handleCreateDept = async () => {
        if (!newDeptName.trim()) {
            toast?.('请输入部门名称', 'danger');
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
            toast?.('已新建承办部门');
            await Promise.all([loadAll(), reload()]);
        } catch (err) {
            toast?.(err.message || '新建部门失败', 'danger');
        } finally {
            setDeptBusy(false);
        }
    };

    const deptColumns = useMemo(
        () => [
            {
                key: 'name',
                title: '承办部门',
                render: (row) => (
                    <div>
                        <div className="q-cell-title">{row.name}</div>
                        <div className="q-cell-meta">
                            <StatusDot
                                tone={row.enabled ? 'active' : 'idle'}
                                label={row.enabled ? '启用' : '停用'}
                            />
                            <span>· 成员 {(row.members || []).length} 人</span>
                        </div>
                    </div>
                ),
            },
            {
                key: 'head',
                title: '部门负责人',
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
                width: 80,
                render: (row) => (
                    <Switch
                        checked={Boolean(row.enabled)}
                        onChange={() => handleToggleDept(row)}
                        label={`启用 ${row.name}`}
                    />
                ),
            },
        ],
        [adminUsers],
    );

    if (loading && !orgData) return <TableSkeleton rows={5} />;
    if (!orgData) return <EmptyState icon="alert" title="无法读取组织配置" />;

    return (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 24 }} data-testid="sup-view-body-manage">
            <section className="sup-panel">
                <div className="sup-panel__head">
                    <div>
                        <div className="sup-panel__title">接入组织范围锚点</div>
                        <div className="q-subtle">选定督办业务服务的根组织单元，其直接下级自动映射为承办部门</div>
                    </div>
                    <div style={{ display: 'flex', gap: 8 }}>
                        <Button size="sm" variant="secondary" icon="refresh" busy={syncBusy} onClick={handleSyncIsc}>
                            立即同步组织与人员
                        </Button>
                        <Button size="sm" variant="primary" busy={scopeBusy} onClick={handleSaveScope}>
                            保存接入范围
                        </Button>
                    </div>
                </div>
                <Combobox
                    searchable
                    allowClear
                    value={scopeOrgId}
                    onChange={setScopeOrgId}
                    options={scopeOptions}
                    placeholder="选择督办业务接入的根组织节点"
                    testId="sup-admin-scope-select"
                />
            </section>

            <section className="sup-panel">
                <div className="sup-panel__title">全局督办角色授权</div>
                <div className="sup-kv-grid">
                    <Field label="单位主要负责人">
                        <PersonPicker
                            users={adminUsers}
                            value={orgData.principal || ''}
                            onChange={handleSavePrincipal}
                            placeholder="指定单位主要负责人"
                            testId="sup-admin-principal"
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
                        <Field label="督办场景管理员（仅平台管理员可授撤）">
                            <PersonPicker
                                multiple
                                users={adminUsers}
                                value={orgData.sup_admins || []}
                                onChange={handleSaveSupAdmins}
                                placeholder="指定督办场景管理员"
                                testId="sup-admin-supadmins"
                            />
                        </Field>
                    ) : null}
                </div>
            </section>

            <section style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
                <div className="sup-subhead">
                    <div>
                        <div className="q-section-title">承办部门与三角色配置</div>
                        <div className="q-subtle">立项选中部门时自动带出对应的部门负责人、管理员与分管领导</div>
                    </div>
                    <Button size="sm" variant="secondary" icon="plus" onClick={() => setNewDeptOpen(true)}>
                        手工新增部门
                    </Button>
                </div>

                <DataTable
                    columns={deptColumns}
                    rows={orgData.departments || []}
                    rowKey="id"
                    emptyTitle="尚未同步承办部门"
                    ariaLabel="承办部门角色矩阵"
                    testId="sup-admin-dept-table"
                />
            </section>

            <Modal
                open={newDeptOpen}
                size="s"
                title="新增承办部门"
                onClose={() => setNewDeptOpen(false)}
                footer={
                    <>
                        <Button variant="ghost" onClick={() => setNewDeptOpen(false)}>取消</Button>
                        <Button variant="primary" busy={deptBusy} onClick={handleCreateDept}>确认新增</Button>
                    </>
                }
            >
                <Field label="部门名称" required>
                    <Input value={newDeptName} onChange={(e) => setNewDeptName(e.target.value)} placeholder="如：数字平台架构中心" />
                </Field>
            </Modal>
        </div>
    );
}
