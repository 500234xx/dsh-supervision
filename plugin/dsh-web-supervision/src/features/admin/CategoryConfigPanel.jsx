import React, { useState } from 'react';
import {
    Button,
    CollapseBox,
    Combobox,
    Field,
    HelpTip,
    Icon,
    Input,
    Modal,
    Switch,
    Tag,
    useToast,
} from '@dsh-web/ui';
import { useSupData } from '../../app/DataProvider.jsx';
import { supApi } from '../../app/api.js';
import { FREQ_OPTIONS } from '../../lib/status.js';
import { EditableListTable } from '../../shared/EditableListTable.jsx';

const MREPORT_GROUP_OPTIONS = [
    { value: 'annual', label: '年度重点目标表' },
    { value: 'meeting', label: '例会与批示临时工作' },
];

const FIELD_LABELS = [
    ['assign_date', '交办时间'],
    ['l1_l2_l3', '三级分类'],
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

export function CategoryConfigPanel() {
    const { cats, reload } = useSupData();
    const toast = useToast();
    const [createOpen, setCreateOpen] = useState(false);
    const [newName, setNewName] = useState('');
    const [newCode, setNewCode] = useState('');
    const [newFreq, setNewFreq] = useState('weekly');
    const [newMreportGroup, setNewMreportGroup] = useState('meeting');
    const [busyId, setBusyId] = useState(null);

    // 扩展字段弹窗状态
    const [cfTargetCat, setCfTargetCat] = useState(null);
    const [cfLabel, setCfLabel] = useState('');
    const [cfKey, setCfKey] = useState('');
    const [cfType, setCfType] = useState('text');
    const [cfRequired, setCfRequired] = useState(false);
    const [cfOptions, setCfOptions] = useState(['']);

    const patchCat = async (cat, patch) => {
        setBusyId(cat.id);
        try {
            await supApi(`/categories/${cat.id}`, {
                method: 'PATCH',
                body: patch,
            });
            await reload();
        } catch (err) {
            toast?.(err.message || '更新类别配置失败', 'danger');
        } finally {
            setBusyId(null);
        }
    };

    const toggleField = (cat, fieldKey) => {
        const curFields = cat.config?.fields || {};
        const nextVal = curFields[fieldKey] === false;
        patchCat(cat, {
            config: {
                ...cat.config,
                fields: {
                    ...curFields,
                    [fieldKey]: nextVal,
                },
            },
        });
    };

    const openAddCustomField = (cat) => {
        setCfTargetCat(cat);
        setCfLabel('');
        setCfKey('');
        setCfType('text');
        setCfRequired(false);
        setCfOptions(['']);
    };

    const handleAddCustomField = async () => {
        if (!cfTargetCat) return;
        const lbl = cfLabel.trim();
        if (!lbl) {
            toast?.('请输入扩展字段显示名称', 'danger');
            return;
        }
        const existingCfs = cfTargetCat.config?.custom_fields || [];
        const rawKey = cfKey.trim();
        const safeKey = rawKey
            ? rawKey.replace(/[^a-zA-Z0-9_-]/g, '')
            : `cf_${existingCfs.length + 1}_${Date.now().toString(36).slice(-4)}`;
        if (!safeKey) {
            toast?.('字段标识仅支持字母、数字、下划线或连字符', 'danger');
            return;
        }
        if (existingCfs.some((f) => f.key === safeKey)) {
            toast?.(`字段标识 ${safeKey} 已存在`, 'danger');
            return;
        }
        let opts = undefined;
        if (cfType === 'select') {
            opts = (cfOptions || [])
                .map((s) => String(s || '').trim())
                .filter(Boolean);
            if (opts.length === 0) {
                toast?.('下拉单选字段请至少填写一个候选项', 'danger');
                return;
            }
        }
        const nextCf = {
            key: safeKey,
            label: lbl,
            type: cfType,
            required: Boolean(cfRequired),
            ...(opts ? { options: opts } : {}),
        };
        await patchCat(cfTargetCat, {
            config: {
                ...cfTargetCat.config,
                custom_fields: [...existingCfs, nextCf],
            },
        });
        setCfTargetCat(null);
        toast?.(`已添加扩展字段「${lbl}」`);
    };

    const handleRemoveCustomField = async (cat, key) => {
        const existingCfs = cat.config?.custom_fields || [];
        await patchCat(cat, {
            config: {
                ...cat.config,
                custom_fields: existingCfs.filter((f) => f.key !== key),
            },
        });
        toast?.('已移除扩展字段');
    };

    const handleCreate = async () => {
        if (!newName.trim()) {
            toast?.('请输入类别名称', 'danger');
            return;
        }
        setBusyId('create');
        try {
            await supApi('/categories', {
                method: 'POST',
                body: {
                    name: newName.trim(),
                    code: newCode.trim().toUpperCase(),
                    config: {
                        default_freq: newFreq,
                        mreport_group: newMreportGroup,
                        cockpit_collapse: newFreq === 'monthly' || newFreq === 'quarterly',
                        in_cockpit_chart: true,
                        sources: ['upload', 'sheet', 'manual'],
                    },
                },
            });
            setNewName('');
            setNewCode('');
            setNewMreportGroup('meeting');
            setCreateOpen(false);
            toast?.('已新增任务类别');
            await reload();
        } catch (err) {
            toast?.(err.message || '新增类别失败', 'danger');
        } finally {
            setBusyId(null);
        }
    };

    return (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }} data-testid="sup-cat-admin">
            <div className="sup-subhead">
                <div className="sup-title-with-help">
                    <div className="q-section-title">任务类别与字段显隐矩阵</div>
                    <HelpTip text="管理预置及扩展督办类别的启用状态、默认周期频率、月报归集分组、字段显隐与自定义扩展字段；全部已发布任务均全量计入指挥驾驶舱。" />
                </div>
                <Button size="sm" variant="primary" icon="plus" onClick={() => setCreateOpen(true)}>
                    新建任务类别
                </Button>
            </div>

            <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
                {(cats || []).map((cat, idx) => {
                    const fields = cat.config?.fields || {};
                    const freq = cat.config?.default_freq || 'weekly';
                    const mgroup =
                        cat.config?.mreport_group === 'annual' ||
                        cat.code === 'NDMB' ||
                        cat.code === 'L1388_235' ||
                        cat.code === 'YDMB'
                            ? 'annual'
                            : 'meeting';
                    const customFields = cat.config?.custom_fields || [];
                    return (
                        <div
                            key={cat.id}
                            className="sup-branch-card sup-stagger-item"
                            style={{ '--sup-i': idx }}
                        >
                            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12, flexWrap: 'wrap' }}>
                                <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                                    <span style={{ fontWeight: 600, fontSize: 'var(--q-fs-title-sm)' }}>{cat.name}</span>
                                    <span className="q-mono q-subtle" style={{ fontSize: 'var(--q-fs-caption)' }}>
                                        {cat.code}
                                    </span>
                                </div>

                                <div style={{ display: 'flex', alignItems: 'center', gap: 14, flexWrap: 'wrap' }}>
                                    <div style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 'var(--q-fs-body-sm)' }}>
                                        <span className="q-subtle">默认周期</span>
                                        <Combobox
                                            inline
                                            disabled={busyId === cat.id}
                                            value={freq}
                                            onChange={(v) =>
                                                patchCat(cat, {
                                                    config: {
                                                        ...cat.config,
                                                        default_freq: v,
                                                        cockpit_collapse: v === 'monthly' || v === 'quarterly',
                                                    },
                                                })
                                            }
                                            options={FREQ_OPTIONS}
                                        />
                                    </div>
                                    <div style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 'var(--q-fs-body-sm)' }}>
                                        <span className="q-subtle">月报归集</span>
                                        <Combobox
                                            inline
                                            disabled={busyId === cat.id}
                                            value={cat.config?.mreport_group || mgroup}
                                            onChange={(v) =>
                                                patchCat(cat, {
                                                    config: {
                                                        ...cat.config,
                                                        mreport_group: v,
                                                    },
                                                })
                                            }
                                            options={MREPORT_GROUP_OPTIONS}
                                            testId={`sup-cat-mgroup-${cat.code}`}
                                        />
                                    </div>
                                    <div className="sup-switch-label">
                                        <Switch
                                            checked={cat.enabled !== false}
                                            disabled={busyId === cat.id}
                                            onChange={(v) => patchCat(cat, { enabled: v })}
                                            label="启用该类别"
                                        />
                                        <span
                                            onClick={() => {
                                                if (busyId !== cat.id) {
                                                    patchCat(cat, { enabled: cat.enabled === false });
                                                }
                                            }}
                                        >
                                            {cat.enabled !== false ? '已启用' : '已停用'}
                                        </span>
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
                                            <Tag
                                                key={cf.key}
                                                onRemove={
                                                    busyId === cat.id
                                                        ? undefined
                                                        : () => handleRemoveCustomField(cat, cf.key)
                                                }
                                            >
                                                {`${cf.label}（${CF_TYPE_LABELS[cf.type] || cf.type}${cf.required ? '·必填' : ''}）`}
                                            </Tag>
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
                open={createOpen}
                size="s"
                title="新建自定义任务类别"
                onClose={() => setCreateOpen(false)}
                footer={
                    <>
                        <Button variant="ghost" onClick={() => setCreateOpen(false)}>取消</Button>
                        <Button variant="primary" busy={busyId === 'create'} onClick={handleCreate}>
                            确认创建
                        </Button>
                    </>
                }
            >
                <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
                    <Field label="类别名称" required>
                        <Input value={newName} onChange={(e) => setNewName(e.target.value)} placeholder="如：专项攻坚任务" />
                    </Field>
                    <Field label="类别编码（可选，留空自动生成）">
                        <Input value={newCode} onChange={(e) => setNewCode(e.target.value)} placeholder="如：ZXGJ" />
                    </Field>
                    <Field label="默认反馈频率">
                        <Combobox value={newFreq} onChange={setNewFreq} options={FREQ_OPTIONS} />
                    </Field>
                    <Field
                        label="月报归集分组"
                        helpTip="决定该类别任务在月报附表中归入「年度重点目标表」还是文末「例会与批示临时工作」。"
                    >
                        <Combobox
                            value={newMreportGroup}
                            onChange={setNewMreportGroup}
                            options={MREPORT_GROUP_OPTIONS}
                            testId="sup-cat-create-mgroup"
                        />
                    </Field>
                </div>
            </Modal>

            <Modal
                open={Boolean(cfTargetCat)}
                size="s"
                title={cfTargetCat ? `添加扩展字段 · ${cfTargetCat.name}` : '添加扩展字段'}
                onClose={() => setCfTargetCat(null)}
                footer={
                    <>
                        <Button variant="ghost" onClick={() => setCfTargetCat(null)}>取消</Button>
                        <Button
                            variant="primary"
                            busy={cfTargetCat && busyId === cfTargetCat.id}
                            onClick={handleAddCustomField}
                            data-testid="sup-cf-confirm"
                        >
                            确认添加
                        </Button>
                    </>
                }
            >
                <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
                    <Field label="字段显示名称" required>
                        <Input
                            value={cfLabel}
                            onChange={(e) => setCfLabel(e.target.value)}
                            placeholder="如：保供风险等级"
                            data-testid="sup-cf-label"
                        />
                    </Field>
                    <div className="sup-kv-grid">
                        <Field label="字段类型">
                            <Combobox value={cfType} onChange={setCfType} options={CUSTOM_FIELD_OPTIONS} />
                        </Field>
                        <Field label="字段标识（可选，留空自动生成）">
                            <Input
                                value={cfKey}
                                onChange={(e) => setCfKey(e.target.value)}
                                placeholder="如：cf_risk"
                            />
                        </Field>
                    </div>
                    <CollapseBox open={cfType === 'select'} testId="sup-cf-options-collapse">
                        <Field label="下拉单选候选项" required>
                            <EditableListTable
                                items={cfOptions}
                                onChange={setCfOptions}
                                prefixHeader="项序"
                                valueHeader="选项值"
                                placeholder="如：Ⅰ级特保"
                                addLabel="添加候选项"
                                testId="sup-cf-options"
                            />
                        </Field>
                    </CollapseBox>
                    <div className="sup-switch-label">
                        <Switch checked={cfRequired} onChange={setCfRequired} label="设为必填扩展字段" />
                        <span onClick={() => setCfRequired((v) => !v)}>立项时必填</span>
                    </div>
                </div>
            </Modal>
        </div>
    );
}
