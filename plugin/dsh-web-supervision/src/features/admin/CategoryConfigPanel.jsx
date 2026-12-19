// 任务类别管理（完整支持新建、改名编辑、字段显隐、自定义扩展字段增删改与安全删除）
import React, { useState } from 'react';
import {
    Button,
    CollapseBox,
    Combobox,
    Field,
    HelpTip,
    Icon,
    IconButton,
    Input,
    Modal,
    Switch,
    Tag,
    useConfirm,
    useToast,
} from '@dsh-web/ui';
import { useSupData } from '../../app/DataProvider.jsx';
import { supApi } from '../../app/api.js';
import { FREQ_OPTIONS } from '../../lib/status.js';
import { EditableListTable } from '../../shared/EditableListTable.jsx';

const MREPORT_GROUP_OPTIONS = [
    { value: 'annual', label: '附表1 · 年度重点工作任务（7列）' },
    { value: 'meeting', label: '附表2 · 周月会部署任务（5列）' },
];

const INLINE_FREQ_OPTIONS = [
    { value: 'weekly', label: '按周' },
    { value: 'monthly', label: '按月' },
    { value: 'quarterly', label: '按季' },
];

const FIELD_LABELS = [
    ['assign_date', '任务下达时间'],
    ['l1_l2_l3', '一二三级分类'],
    ['standard', '完成标准'],
    ['progress_pct', '形象进度%'],
    ['dept_head', '部门负责人'],
    ['lead_leader', '牵头领导'],
    ['issue_leader', '任务下达领导'],
    ['coop_depts', '配合部门'],
];

const CUSTOM_FIELD_OPTIONS = [
    { value: 'text', label: '单行文本' },
    { value: 'number', label: '数字' },
    { value: 'date', label: '日期' },
    { value: 'select', label: '下拉单选' },
    { value: 'user', label: '人员选择' },
    { value: 'dept', label: '部门选择' },
];

const CF_TYPE_LABELS = {
    text: '文本',
    number: '数字',
    date: '日期',
    select: '单选',
    user: '人员',
    dept: '部门',
};

function resolveCatMreportGroup(cat) {
    if (cat?.config?.mreport_group === 'annual' || cat?.config?.mreport_group === 'meeting') {
        return cat.config.mreport_group;
    }
    return cat?.code === 'NDMB' || cat?.code === 'L1388_235' || cat?.code === 'YDMB' ? 'annual' : 'meeting';
}

export function CategoryConfigPanel() {
    const { cats, reload } = useSupData();
    const toast = useToast();
    const confirm = useConfirm();

    const [busyId, setBusyId] = useState(null);

    // 新建 / 编辑类别弹窗
    const [catModal, setCatModal] = useState(null);
    // { mode: 'create' | 'edit', id, name, code, freq, mreportGroup, origConfig }

    // 新增 / 编辑扩展字段弹窗
    const [cfModal, setCfModal] = useState(null);
    // { cat, editKey: string | null, label, key, type, required, options }

    const patchCat = async (cat, patch, successMsg = '') => {
        setBusyId(cat.id);
        try {
            await supApi(`/categories/${cat.id}`, {
                method: 'PATCH',
                body: patch,
            });
            if (successMsg) toast?.(successMsg);
            await reload();
            return true;
        } catch (err) {
            toast?.(err.message || '更新类别配置失败', 'danger');
            return false;
        } finally {
            setBusyId(null);
        }
    };

    const toggleField = (cat, fieldKey) => {
        const curFields = cat.config?.fields || {};
        const nextVal = curFields[fieldKey] === false;
        const label = FIELD_LABELS.find(([k]) => k === fieldKey)?.[1] || fieldKey;
        patchCat(
            cat,
            {
                config: {
                    ...cat.config,
                    fields: {
                        ...curFields,
                        [fieldKey]: nextVal,
                    },
                },
            },
            `已${nextVal ? '显示' : '隐藏'}「${cat.name}」的「${label}」字段`,
        );
    };

    const openCreateCat = () => {
        setCatModal({
            mode: 'create',
            id: null,
            name: '',
            code: '',
            freq: 'weekly',
            mreportGroup: 'meeting',
            origConfig: {},
        });
    };

    const openEditCat = (cat) => {
        setCatModal({
            mode: 'edit',
            id: cat.id,
            name: cat.name || '',
            code: cat.code || '',
            freq: cat.config?.default_freq || 'weekly',
            mreportGroup: resolveCatMreportGroup(cat),
            origConfig: cat.config || {},
        });
    };

    const handleSaveCatModal = async () => {
        if (!catModal) return;
        const nm = catModal.name.trim();
        if (!nm) {
            toast?.('请输入类别名称', 'danger');
            return;
        }
        setBusyId(catModal.id || 'create');
        try {
            if (catModal.mode === 'create') {
                await supApi('/categories', {
                    method: 'POST',
                    body: {
                        name: nm,
                        code: catModal.code.trim().toUpperCase(),
                        config: {
                            default_freq: catModal.freq,
                            mreport_group: catModal.mreportGroup,
                            cockpit_collapse: catModal.freq === 'monthly' || catModal.freq === 'quarterly',
                            in_cockpit_chart: true,
                            sources: ['upload', 'sheet', 'manual'],
                        },
                    },
                });
                toast?.(`已新增任务类别「${nm}」`);
            } else {
                await supApi(`/categories/${catModal.id}`, {
                    method: 'PATCH',
                    body: {
                        name: nm,
                        config: {
                            ...catModal.origConfig,
                            default_freq: catModal.freq,
                            mreport_group: catModal.mreportGroup,
                            cockpit_collapse: catModal.freq === 'monthly' || catModal.freq === 'quarterly',
                        },
                    },
                });
                toast?.(`已保存任务类别「${nm}」`);
            }
            setCatModal(null);
            await reload();
        } catch (err) {
            toast?.(err.message || '保存任务类别失败', 'danger');
        } finally {
            setBusyId(null);
        }
    };

    const handleDeleteCat = async (cat) => {
        if (confirm) {
            const ok = await confirm({
                title: `确认删除任务类别「${cat.name}」？`,
                body: '仅可删除尚未被任何督办任务引用的类别；若该类别已有历史任务，系统将自动拦阻并提示您改为停用。',
                confirmText: '确认删除',
                cancelText: '取消',
                tone: 'danger',
            });
            if (!ok) return;
        }
        setBusyId(cat.id);
        try {
            await supApi(`/categories/${cat.id}`, { method: 'DELETE' });
            toast?.(`已删除任务类别「${cat.name}」`);
            await reload();
        } catch (err) {
            toast?.(err.message || '删除任务类别失败', 'danger');
        } finally {
            setBusyId(null);
        }
    };

    const openAddCustomField = (cat) => {
        setCfModal({
            cat,
            editKey: null,
            label: '',
            key: '',
            type: 'text',
            required: false,
            options: [''],
        });
    };

    const openEditCustomField = (cat, cf) => {
        setCfModal({
            cat,
            editKey: cf.key,
            label: cf.label || '',
            key: cf.key || '',
            type: cf.type || 'text',
            required: Boolean(cf.required),
            options: Array.isArray(cf.options) && cf.options.length > 0 ? [...cf.options] : [''],
        });
    };

    const handleSaveCustomField = async () => {
        if (!cfModal) return;
        const lbl = cfModal.label.trim();
        if (!lbl) {
            toast?.('请输入扩展字段显示名称', 'danger');
            return;
        }
        const existingCfs = cfModal.cat.config?.custom_fields || [];
        const rawKey = cfModal.key.trim();
        const safeKey = cfModal.editKey
            ? cfModal.editKey
            : rawKey
              ? rawKey.replace(/[^a-zA-Z0-9_-]/g, '')
              : `cf_${existingCfs.length + 1}_${Date.now().toString(36).slice(-4)}`;
        if (!safeKey) {
            toast?.('字段标识仅支持字母、数字、下划线或连字符', 'danger');
            return;
        }
        if (!cfModal.editKey && existingCfs.some((f) => f.key === safeKey)) {
            toast?.(`字段标识 ${safeKey} 已存在`, 'danger');
            return;
        }
        let opts = undefined;
        if (cfModal.type === 'select') {
            opts = (cfModal.options || []).map((s) => String(s || '').trim()).filter(Boolean);
            if (opts.length === 0) {
                toast?.('下拉单选字段请至少填写一个候选项', 'danger');
                return;
            }
        }
        const nextCf = {
            key: safeKey,
            label: lbl,
            type: cfModal.type,
            required: Boolean(cfModal.required),
            ...(opts ? { options: opts } : {}),
        };
        const nextList = cfModal.editKey
            ? existingCfs.map((f) => (f.key === cfModal.editKey ? nextCf : f))
            : [...existingCfs, nextCf];
        const ok = await patchCat(cfModal.cat, {
            config: {
                ...cfModal.cat.config,
                custom_fields: nextList,
            },
        });
        if (ok) {
            toast?.(cfModal.editKey ? `已更新扩展字段「${lbl}」` : `已添加扩展字段「${lbl}」`);
            setCfModal(null);
        }
    };

    const handleRemoveCustomField = async (cat, cf) => {
        if (confirm) {
            const ok = await confirm({
                title: `确认移除扩展字段「${cf.label}」？`,
                body: '移除后新建与编辑界面将不再展示该扩展字段，已有任务的历史扩展值仍保留在归档记录中。',
                confirmText: '确认移除',
                cancelText: '取消',
                tone: 'danger',
            });
            if (!ok) return;
        }
        const existingCfs = cat.config?.custom_fields || [];
        const ok = await patchCat(cat, {
            config: {
                ...cat.config,
                custom_fields: existingCfs.filter((f) => f.key !== cf.key),
            },
        });
        if (ok) toast?.(`已移除扩展字段「${cf.label}」`);
    };

    return (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }} data-testid="sup-cat-admin">
            <div className="sup-subhead">
                <div className="sup-title-with-help">
                    <div className="q-section-title">任务类别与字段显隐矩阵</div>
                    <HelpTip text="支持新建、编辑改名、启停及安全删除未引用任务类别，并按类别独立配置默认周期、月报归集、字段显隐与自定义扩展字段。" />
                </div>
                <Button size="sm" variant="primary" icon="plus" onClick={openCreateCat} data-testid="sup-cat-create-btn">
                    新建任务类别
                </Button>
            </div>

            <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
                {(cats || []).map((cat, idx) => {
                    const fields = cat.config?.fields || {};
                    const freq = cat.config?.default_freq || 'weekly';
                    const mgroup = resolveCatMreportGroup(cat);
                    const customFields = cat.config?.custom_fields || [];
                    return (
                        <div
                            key={cat.id}
                            className="sup-branch-card sup-stagger-item"
                            style={{ '--sup-i': idx }}
                            data-testid={`sup-cat-card-${cat.id}`}
                        >
                            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12, flexWrap: 'wrap' }}>
                                <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                                    <span style={{ fontWeight: 600, fontSize: 'var(--q-fs-title-sm)' }}>{cat.name}</span>
                                </div>

                                <div style={{ display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
                                    <div style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 'var(--q-fs-body-sm)' }}>
                                        <span className="q-subtle">默认周期</span>
                                        <Combobox
                                            inline
                                            disabled={busyId === cat.id}
                                            value={freq}
                                            onChange={(v) =>
                                                patchCat(
                                                    cat,
                                                    {
                                                        config: {
                                                            ...cat.config,
                                                            default_freq: v,
                                                            cockpit_collapse: v === 'monthly' || v === 'quarterly',
                                                        },
                                                    },
                                                    `已更新「${cat.name}」默认反馈周期`,
                                                )
                                            }
                                            options={INLINE_FREQ_OPTIONS}
                                        />
                                    </div>
                                    <div style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 'var(--q-fs-body-sm)' }}>
                                        <span className="q-subtle">月报归集</span>
                                        <Combobox
                                            inline
                                            disabled={busyId === cat.id}
                                            value={mgroup}
                                            onChange={(v) =>
                                                patchCat(
                                                    cat,
                                                    {
                                                        config: {
                                                            ...cat.config,
                                                            mreport_group: v,
                                                        },
                                                    },
                                                    `已更新「${cat.name}」月报附表归集分组`,
                                                )
                                            }
                                            options={MREPORT_GROUP_OPTIONS}
                                            testId={`sup-cat-mgroup-${cat.code}`}
                                        />
                                    </div>
                                    <div className="sup-switch-label">
                                        <Switch
                                            checked={cat.enabled !== false}
                                            disabled={busyId === cat.id}
                                            onChange={(v) =>
                                                patchCat(cat, { enabled: v }, v ? `已启用「${cat.name}」` : `已停用「${cat.name}」`)
                                            }
                                            label="启用该类别"
                                        />
                                        <span
                                            onClick={() => {
                                                if (busyId !== cat.id) {
                                                    const nextOn = cat.enabled === false;
                                                    patchCat(
                                                        cat,
                                                        { enabled: nextOn },
                                                        nextOn ? `已启用「${cat.name}」` : `已停用「${cat.name}」`,
                                                    );
                                                }
                                            }}
                                        >
                                            {cat.enabled !== false ? '已启用' : '已停用'}
                                        </span>
                                    </div>
                                    <div style={{ display: 'inline-flex', alignItems: 'center', gap: 4 }}>
                                        <IconButton
                                            icon="pencil"
                                            label={`编辑类别 ${cat.name}`}
                                            size="sm"
                                            disabled={busyId === cat.id}
                                            onClick={() => openEditCat(cat)}
                                            data-testid={`sup-cat-edit-${cat.id}`}
                                        />
                                        <IconButton
                                            icon="trash"
                                            label={`删除类别 ${cat.name}`}
                                            size="sm"
                                            disabled={busyId === cat.id}
                                            onClick={() => handleDeleteCat(cat)}
                                            data-testid={`sup-cat-del-${cat.id}`}
                                        />
                                    </div>
                                </div>
                            </div>

                            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', paddingTop: 6 }}>
                                {FIELD_LABELS.map(([fk, flbl]) => {
                                    const on = fields[fk] !== false;
                                    return (
                                        <button
                                            key={fk}
                                            type="button"
                                            className="sup-field-chip"
                                            data-on={on ? 'true' : undefined}
                                            disabled={busyId === cat.id}
                                            onClick={() => toggleField(cat, fk)}
                                        >
                                            {on ? <Icon name="check" size={13} /> : null}
                                            <span>{flbl}</span>
                                        </button>
                                    );
                                })}
                            </div>

                            <div
                                style={{
                                    display: 'flex',
                                    alignItems: 'center',
                                    justifyContent: 'space-between',
                                    gap: 8,
                                    flexWrap: 'wrap',
                                    paddingTop: 6,
                                    borderTop: '1px solid var(--q-line)',
                                }}
                            >
                                <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
                                    <span className="q-subtle">扩展字段：</span>
                                    {customFields.length === 0 ? (
                                        <span className="q-subtle">暂无</span>
                                    ) : (
                                        customFields.map((cf) => (
                                            <span key={cf.key} style={{ display: 'inline-flex', alignItems: 'center', gap: 2 }}>
                                                <Tag
                                                    onRemove={
                                                        busyId === cat.id
                                                            ? undefined
                                                            : () => handleRemoveCustomField(cat, cf)
                                                    }
                                                >
                                                    {`${cf.label}（${CF_TYPE_LABELS[cf.type] || cf.type}${cf.required ? '·必填' : ''}）`}
                                                </Tag>
                                                <IconButton
                                                    icon="pencil"
                                                    label={`编辑扩展字段 ${cf.label}`}
                                                    size="sm"
                                                    disabled={busyId === cat.id}
                                                    onClick={() => openEditCustomField(cat, cf)}
                                                />
                                            </span>
                                        ))
                                    )}
                                </div>
                                <Button
                                    size="sm"
                                    variant="ghost"
                                    icon="plus"
                                    disabled={busyId === cat.id}
                                    onClick={() => openAddCustomField(cat)}
                                    data-testid={`sup-cat-add-cf-${cat.id}`}
                                >
                                    添加扩展字段
                                </Button>
                            </div>
                        </div>
                    );
                })}
            </div>

            <Modal
                open={Boolean(catModal)}
                size="s"
                title={catModal?.mode === 'edit' ? '编辑任务类别' : '新建自定义任务类别'}
                onClose={() => !busyId && setCatModal(null)}
                testId="sup-cat-modal"
                footer={
                    <>
                        <Button variant="ghost" disabled={Boolean(busyId)} onClick={() => setCatModal(null)}>取消</Button>
                        <Button
                            variant="primary"
                            busy={busyId === (catModal?.id || 'create')}
                            onClick={handleSaveCatModal}
                            data-testid="sup-cat-modal-save"
                        >
                            {catModal?.mode === 'edit' ? '保存修改' : '确认创建'}
                        </Button>
                    </>
                }
            >
                {catModal ? (
                    <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
                        <Field label="类别名称" required>
                            <Input
                                value={catModal.name}
                                onChange={(e) => setCatModal((p) => ({ ...p, name: e.target.value }))}
                                placeholder="如：专项攻坚任务"
                                data-testid="sup-cat-modal-name"
                            />
                        </Field>
                        <Field label="默认反馈频率">
                            <Combobox
                                value={catModal.freq}
                                onChange={(v) => setCatModal((p) => ({ ...p, freq: v }))}
                                options={FREQ_OPTIONS}
                            />
                        </Field>
                        <Field
                            label="月报归集分组"
                            helpTip="决定该类别任务在月报中归入「附表1 · 年度重点工作任务（7列）」还是「附表2 · 周月会部署任务（5列）」。"
                        >
                            <Combobox
                                value={catModal.mreportGroup}
                                onChange={(v) => setCatModal((p) => ({ ...p, mreportGroup: v }))}
                                options={MREPORT_GROUP_OPTIONS}
                                testId="sup-cat-create-mgroup"
                            />
                        </Field>
                    </div>
                ) : null}
            </Modal>

            <Modal
                open={Boolean(cfModal)}
                size="s"
                title={
                    cfModal
                        ? `${cfModal.editKey ? '编辑扩展字段' : '添加扩展字段'} · ${cfModal.cat.name}`
                        : '扩展字段'
                }
                onClose={() => !busyId && setCfModal(null)}
                footer={
                    <>
                        <Button variant="ghost" disabled={Boolean(busyId)} onClick={() => setCfModal(null)}>取消</Button>
                        <Button
                            variant="primary"
                            busy={cfModal && busyId === cfModal.cat.id}
                            onClick={handleSaveCustomField}
                            data-testid="sup-cf-confirm"
                        >
                            {cfModal?.editKey ? '保存修改' : '确认添加'}
                        </Button>
                    </>
                }
            >
                {cfModal ? (
                    <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
                        <Field label="字段显示名称" required>
                            <Input
                                value={cfModal.label}
                                onChange={(e) => setCfModal((p) => ({ ...p, label: e.target.value }))}
                                placeholder="如：保供风险等级"
                                data-testid="sup-cf-label"
                            />
                        </Field>
                        <Field label="字段类型">
                            <Combobox
                                value={cfModal.type}
                                onChange={(v) => setCfModal((p) => ({ ...p, type: v }))}
                                options={CUSTOM_FIELD_OPTIONS}
                            />
                        </Field>
                        <CollapseBox open={cfModal.type === 'select'} testId="sup-cf-options-collapse">
                            <Field label="下拉单选候选项" required>
                                <EditableListTable
                                    items={cfModal.options}
                                    onChange={(opts) => setCfModal((p) => ({ ...p, options: opts }))}
                                    prefixHeader="项序"
                                    valueHeader="选项值"
                                    placeholder="如：Ⅰ级特保"
                                    addLabel="添加候选项"
                                    testId="sup-cf-options"
                                />
                            </Field>
                        </CollapseBox>
                        <div className="sup-switch-label">
                            <Switch
                                checked={cfModal.required}
                                onChange={(v) => setCfModal((p) => ({ ...p, required: v }))}
                                label="设为必填扩展字段"
                            />
                            <span onClick={() => setCfModal((p) => ({ ...p, required: !p.required }))}>立项时必填</span>
                        </div>
                    </div>
                ) : null}
            </Modal>
        </div>
    );
}
