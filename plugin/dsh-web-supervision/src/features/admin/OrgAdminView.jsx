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
import { buildPersonOptions } from '../../lib/helpers.js';
import { SerialLeaderPicker } from '../../shared/SerialLeaderPicker.jsx';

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
            setAdminUsers(
                buildPersonOptions(dRes.users || [], oRes.departments || [], { respectScope: false }),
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

    const handleSaveLeaderPolicy = async (patch) => {
        try {
            await rootApi('/admin/org/leader-policy', {
                method: 'PUT',
                body: patch,
            });
            toast?.('已更新两级领导权责与驾驶舱视野配置');
            await Promise.all([loadAll(), reload()]);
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
            await Promise.all([loadAll(), reload()]);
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
    if (!orgData) {
        return (
            <EmptyState
                icon="alert"
                title="无法读取组织配置"
                desc="请检查网络连接或确认当前账号具备督办组织管理权限后重试。"
                action={<Button size="sm" onClick={loadAll}>重试</Button>}
            />
        );
    }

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
                    emptyDesc="请先在上方选定督办业务接入组织锚点并点击「保存接入范围」，或手工新增承办部门。"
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
