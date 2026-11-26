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

export function CategoryConfigPanel() {
    const { cats, reload } = useSupData();
    const toast = useToast();
    const [createOpen, setCreateOpen] = useState(false);
    const [newName, setNewName] = useState('');
    const [newCode, setNewCode] = useState('');
    const [newFreq, setNewFreq] = useState('weekly');
    const [busyId, setBusyId] = useState(null);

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
                    <div className="q-subtle">管理预置及扩展督办类别的启用状态、默认周期频率、驾驶舱环图开关与审批角色字段</div>
                </div>
                <Button size="sm" variant="primary" icon="plus" onClick={() => setCreateOpen(true)}>
                    新建任务类别
                </Button>
            </div>

            <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
                {(cats || []).map((cat) => {
                    const fields = cat.config?.fields || {};
                    const freq = cat.config?.default_freq || 'weekly';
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
                                                    config: { ...cat.config, default_freq: v },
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
        </div>
    );
}
