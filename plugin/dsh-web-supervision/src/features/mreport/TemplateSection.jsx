import React, { useCallback, useEffect, useState } from 'react';
import {
    Button,
    Combobox,
    EmptyState,
    Field,
    IconButton,
    Input,
    Modal,
    StatusDot,
    Switch,
    TableSkeleton,
    Textarea,
    useToast,
} from '@dsh-web/ui';
import { supApi } from '../../app/api.js';

const DEFAULT_SECTIONS = ['上月工作开展情况', '本月工作计划', '工作提醒', '存在问题及建议'];
const DEFAULT_TABLES = [
    {
        name: '一、本部门主办重点工作开展情况表',
        role_kind: 'resp',
        columns: ['任务编号', '分类', '任务内容', '完成时限', '工作进展', '完成状态'],
    },
    {
        name: '二、本部门配合协同工作开展情况表',
        role_kind: 'coop',
        columns: ['任务编号', '主办部门', '任务内容', '完成时限', '工作进展', '完成状态'],
    },
];

export function TemplateSection({ canEdit = true }) {
    const toast = useToast();
    const [templates, setTemplates] = useState([]);
    const [loading, setLoading] = useState(true);
    const [editing, setEditing] = useState(null); // null | { id?, name, sectionsText, tables }
    const [busy, setBusy] = useState(false);
    const [rowBusyId, setRowBusyId] = useState(null);

    const load = useCallback(async () => {
        setLoading(true);
        try {
            const res = await supApi('/mreport/templates');
            setTemplates(res.templates || []);
        } catch (err) {
            toast?.(err.message || '加载月报模板失败', 'danger');
        } finally {
            setLoading(false);
        }
    }, [toast]);

    useEffect(() => {
        load();
    }, [load]);

    const openCreate = () => {
        setEditing({
            id: null,
            name: '部门月度重点工作汇报模板',
            sectionsText: DEFAULT_SECTIONS.join('\n'),
            tables: DEFAULT_TABLES.map((t) => ({ ...t, columnsText: t.columns.join('、') })),
        });
    };

    const openEdit = (tpl) => {
        const secs = tpl.config?.sections || DEFAULT_SECTIONS;
        const tbs = (tpl.config?.tables || DEFAULT_TABLES).map((t) => ({
            name: t.name || '',
            role_kind: t.role_kind || 'resp',
            columnsText: (t.columns || []).join('、'),
        }));
        setEditing({
            id: tpl.id,
            name: tpl.name || '',
            sectionsText: secs.join('\n'),
            tables: tbs,
        });
    };

    const handleSave = async () => {
        if (!editing.name.trim()) {
            toast?.('模板名称不能为空', 'danger');
            return;
        }
        const sections = editing.sectionsText
            .split('\n')
            .map((s) => s.trim())
            .filter(Boolean);
        if (sections.length === 0) {
            toast?.('请至少配置一个正文章节', 'danger');
            return;
        }
        const tables = editing.tables.map((t) => ({
            name: t.name.trim(),
            role_kind: t.role_kind,
            columns: t.columnsText
                .split(/[、,，\s]+/)
                .map((c) => c.trim())
                .filter(Boolean),
        }));
        for (let i = 0; i < tables.length; i += 1) {
            const tb = tables[i];
            if (!tb.name) {
                toast?.(`请填写附表 ${i + 1} 名称`, 'danger');
                return;
            }
            if (tb.columns.length === 0) {
                toast?.(`请为「${tb.name}」至少配置 1 个列头`, 'danger');
                return;
            }
            if (tb.columns.length > 6) {
                toast?.(`「${tb.name}」最多支持 6 列（当前 ${tb.columns.length} 列）`, 'danger');
                return;
            }
        }
        setBusy(true);
        try {
            if (editing.id) {
                await supApi(`/mreport/templates/${editing.id}`, {
                    method: 'PUT',
                    body: { name: editing.name.trim(), config: { sections, tables } },
                });
                toast?.('月报模板已更新');
            } else {
                await supApi('/mreport/templates', {
                    method: 'POST',
                    body: { name: editing.name.trim(), config: { sections, tables } },
                });
                toast?.('已新建月报模板');
            }
            setEditing(null);
            await load();
        } catch (err) {
            toast?.(err.message || '保存模板失败', 'danger');
        } finally {
            setBusy(false);
        }
    };

    const handleToggleEnabled = async (tpl) => {
        if (rowBusyId) return;
        setRowBusyId(tpl.id);
        try {
            await supApi(`/mreport/templates/${tpl.id}`, {
                method: 'PUT',
                body: { enabled: !tpl.enabled },
            });
            await load();
        } catch (err) {
            toast?.(err.message || '更新状态失败', 'danger');
        } finally {
            setRowBusyId(null);
        }
    };

    const handleDelete = async (tpl) => {
        if (rowBusyId) return;
        setRowBusyId(tpl.id);
        try {
            const res = await supApi(`/mreport/templates/${tpl.id}`, { method: 'DELETE' });
            toast?.(res.disabled ? '该模板已被历史期次引用，已自动停用' : '已删除模板');
            await load();
        } catch (err) {
            toast?.(err.message || '删除模板失败', 'danger');
        } finally {
            setRowBusyId(null);
        }
    };

    if (loading) return <TableSkeleton rows={3} />;

    return (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }} data-testid="sup-mreport-templates">
            <div className="sup-subhead">
                <div>
                    <div className="q-section-title">周月报公文模板配置</div>
                    <div className="q-subtle">定义月报正文章节与主办、配合分章附表列头（公文附表最多 6 列）</div>
                </div>
                {canEdit ? (
                    <Button size="sm" variant="primary" icon="plus" onClick={openCreate}>
                        新建模板
                    </Button>
                ) : null}
            </div>

            {templates.length === 0 ? (
                <EmptyState
                    icon="fileText"
                    title="尚未自定义月报模板"
                    desc="发起月报期次时将默认使用标准主办、配合双附表公文模板。"
                />
            ) : (
                <div className="sup-flat-list">
                    {templates.map((tpl) => (
                        <div key={tpl.id} className="sup-todo-row" style={{ cursor: 'default' }}>
                            <div style={{ minWidth: 0, flex: 1 }}>
                                <div className="q-cell-title">{tpl.name}</div>
                                <div className="q-cell-meta">
                                    <StatusDot
                                        tone={tpl.enabled !== false ? 'active' : 'idle'}
                                        label={tpl.enabled !== false ? '启用中' : '已停用'}
                                    />
                                    <span>·</span>
                                    <span>章节：{(tpl.config?.sections || []).join(' / ')}</span>
                                </div>
                            </div>
                            {canEdit ? (
                                <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                                    <Switch
                                        checked={tpl.enabled !== false}
                                        disabled={rowBusyId === tpl.id}
                                        onChange={() => handleToggleEnabled(tpl)}
                                        label="启用模板"
                                    />
                                    <Button size="sm" variant="ghost" disabled={rowBusyId === tpl.id} onClick={() => openEdit(tpl)}>
                                        编辑
                                    </Button>
                                    <IconButton
                                        icon="trash"
                                        label="删除模板"
                                        size="sm"
                                        disabled={rowBusyId === tpl.id}
                                        onClick={() => handleDelete(tpl)}
                                    />
                                </div>
                            ) : null}
                        </div>
                    ))}
                </div>
            )}

            {editing ? (
                <Modal
                    open
                    size="l"
                    title={editing.id ? '编辑月报模板' : '新建月报模板'}
                    onClose={() => setEditing(null)}
                    footer={
                        <>
                            <Button variant="ghost" onClick={() => setEditing(null)}>取消</Button>
                            <Button variant="primary" busy={busy} onClick={handleSave}>保存模板</Button>
                        </>
                    }
                >
                    <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
                        <Field label="模板名称" required>
                            <Input
                                value={editing.name}
                                onChange={(e) => setEditing((p) => ({ ...p, name: e.target.value }))}
                            />
                        </Field>
                        <Field label="正文章节（每行一个章节标题）" required>
                            <Textarea
                                rows={4}
                                value={editing.sectionsText}
                                onChange={(e) => setEditing((p) => ({ ...p, sectionsText: e.target.value }))}
                            />
                        </Field>
                        {editing.tables.map((tb, idx) => (
                            <div key={idx} className="sup-branch-card">
                                <div className="sup-kv-grid">
                                    <Field label={`附表 ${idx + 1} 名称`} required>
                                        <Input
                                            value={tb.name}
                                            onChange={(e) => {
                                                const next = [...editing.tables];
                                                next[idx] = { ...next[idx], name: e.target.value };
                                                setEditing((p) => ({ ...p, tables: next }));
                                            }}
                                        />
                                    </Field>
                                    <Field label="数据归集角色">
                                        <Combobox
                                            value={tb.role_kind}
                                            onChange={(v) => {
                                                const next = [...editing.tables];
                                                next[idx] = { ...next[idx], role_kind: v };
                                                setEditing((p) => ({ ...p, tables: next }));
                                            }}
                                            options={[
                                                { value: 'resp', label: '本部门主办重点任务' },
                                                { value: 'coop', label: '本部门配合协同任务' },
                                            ]}
                                        />
                                    </Field>
                                </div>
                                <Field label="列头配置（顿号分隔，最多 6 列）" required>
                                    <Input
                                        value={tb.columnsText}
                                        onChange={(e) => {
                                            const next = [...editing.tables];
                                            next[idx] = { ...next[idx], columnsText: e.target.value };
                                            setEditing((p) => ({ ...p, tables: next }));
                                        }}
                                    />
                                </Field>
                            </div>
                        ))}
                    </div>
                </Modal>
            ) : null}
        </div>
    );
}
