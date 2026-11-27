import React, { useState } from 'react';
import {
    Button,
    Combobox,
    Field,
    Input,
    Modal,
    StatusDot,
    Switch,
    Tag,
    useToast,
} from '@dsh-web/ui';
import { useSupData } from '../../app/DataProvider.jsx';
import { supApi } from '../../app/api.js';
import { FREQ_OPTIONS } from '../../lib/status.js';

const FIELD_LABELS = [
    ['assign_date', '交办时间'],
    ['l1_l2_l3', '三级分类'],
    ['standard', '完成标准'],
    ['progress_pct', '形象进度%'],
    ['supervisor_head', '任务监管主任'],
    ['dept_head', '部门负责人'],
    ['lead_leader', '牵头领导'],
    ['issue_leader', '任务下达领导'],
    ['coop_depts', '配合部门'],
    ['remark', '备注'],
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
    const [busyId, setBusyId] = useState(null);

    // 扩展字段弹窗状态
    const [cfTargetCat, setCfTargetCat] = useState(null);
    const [cfLabel, setCfLabel] = useState('');
    const [cfKey, setCfKey] = useState('');
    const [cfType, setCfType] = useState('text');
    const [cfRequired, setCfRequired] = useState(false);
    const [cfOptionsStr, setCfOptionsStr] = useState('');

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
        setCfOptionsStr('');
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
            opts = cfOptionsStr
                .split(/[,，、;；\n]+/)
                .map((s) => s.trim())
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
                        cockpit_collapse: newFreq === 'monthly' || newFreq === 'quarterly',
                        in_cockpit_chart: true,
                        sources: ['upload', 'sheet', 'manual'],
                    },
                },
            });
            setNewName('');
            setNewCode('');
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
                <div>
                    <div className="q-section-title">任务类别与字段显隐矩阵</div>
                    <div className="q-subtle">管理预置及扩展督办类别的启用状态、默认周期频率、驾驶舱环图开关、审批角色与自定义扩展字段</div>
                </div>
                <Button size="sm" variant="primary" icon="plus" onClick={() => setCreateOpen(true)}>
                    新建任务类别
                </Button>
            </div>

            <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
                {(cats || []).map((cat) => {
                    const fields = cat.config?.fields || {};
                    const freq = cat.config?.default_freq || 'weekly';
                    const customFields = cat.config?.custom_fields || [];
                    return (
                        <div key={cat.id} className="sup-branch-card">
                            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12, flexWrap: 'wrap' }}>
                                <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                                    <span style={{ fontWeight: 600, fontSize: 'var(--q-fs-title-sm)' }}>{cat.name}</span>
                                    <Tag>{cat.code}</Tag>
                                    <StatusDot
                                        tone={cat.enabled !== false ? 'active' : 'idle'}
                                        label={cat.enabled !== false ? '启用' : '停用'}
                                    />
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
                                    <label style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: 'var(--q-fs-body-sm)' }}>
                                        <Switch
                                            checked={cat.in_cockpit_chart !== false}
                                            disabled={busyId === cat.id}
                                            onChange={(v) => patchCat(cat, { in_cockpit_chart: v })}
                                            label="计入驾驶舱环图"
                                        />
                                        <span>计入驾驶舱统计</span>
                                    </label>
                                    <label style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: 'var(--q-fs-body-sm)' }}>
                                        <Switch
                                            checked={cat.enabled !== false}
                                            disabled={busyId === cat.id}
                                            onChange={(v) => patchCat(cat, { enabled: v })}
                                            label="启用该类别"
                                        />
                                        <span>启用</span>
                                    </label>
                                </div>
                            </div>

                            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', paddingTop: 6 }}>
                                {FIELD_LABELS.map(([fk, flbl]) => {
                                    const on = fields[fk] !== false;
                                    return (
                                        <Button
                                            key={fk}
                                            size="sm"
                                            variant={on ? 'secondary' : 'ghost'}
                                            icon={on ? 'check' : undefined}
                                            disabled={busyId === cat.id}
                                            onClick={() => toggleField(cat, fk)}
                                        >
                                            {flbl}
                                        </Button>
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
                    {cfType === 'select' ? (
                        <Field label="候选项（用逗号或顿号分隔）" required>
                            <Input
                                value={cfOptionsStr}
                                onChange={(e) => setCfOptionsStr(e.target.value)}
                                placeholder="如：Ⅰ级特保、Ⅱ级重点、Ⅲ级常态"
                                data-testid="sup-cf-options"
                            />
                        </Field>
                    ) : null}
                    <label style={{ display: 'inline-flex', alignItems: 'center', gap: 8, cursor: 'pointer' }}>
                        <Switch checked={cfRequired} onChange={setCfRequired} label="设为必填扩展字段" />
                        <span style={{ fontSize: 'var(--q-fs-body-sm)' }}>立项时必填</span>
                    </label>
                </div>
            </Modal>
        </div>
    );
}
